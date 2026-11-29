"""Renaming by date taken (docs/stack/renaming.md): new names for the library's pictures from the
moment each was taken, proposed for the owner's review, and given once they approve.

- A proposal is made from what the scan read of each picture (its date taken; a camera RAW's as
  its reader read it) and what's in its folder now (every file there, sidecars among them), by
  mado/core/renaming.py: the sub-seconds and offsets are read only of shots sharing a second. It's
  kept in memory for the review, which pages through it, and made again when the owner changes
  the pattern, from what was gathered (for a few minutes at most).
- Renaming goes through mado/changes.py a unit at a time: each picture checked just before it's
  renamed (where the review showed it, as it was, its drive connected, not waiting in the queue,
  not open in another app, its new name free), its History line written before its files move,
  then its records following it (mado/library.py, mado/history.py), all under History's MOVES
  and the library's CHANGING, so a scan never takes it for one picture gone and another found:
  all that's its own (favourites, History, search's words and vectors, its duplicates) stays.
- Pictures from outside the library are never renamed by this, and nothing is renamed till the
  owner says.
"""

import logging
import os
import re
import secrets
import sqlite3
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Literal

from mado import history
from mado.changes import Changes, Left, Outcome, Run
from mado.core.files import kind_of
from mado.core.renaming import (
    PATTERNS,
    Moment,
    Now,
    Pattern,
    Renaming,
    Row,
    Shot,
    Unit,
    crowded,
    plan,
    problem,
    stem_of,
    together,
    units,
    with_partners,
)
from mado.jobs import drive_of, drive_there
from mado.library import CHANGING, file_time, follow_file, holder
from mado.moves import MovesError, denied, in_use, rename_together, taken
from mado.pictures import read_moment
from mado.quarantine import movable

type Why = Literal[
    "undated", "unread", "broken", "queued", "paired", "away", "outside", "long", "unlisted"
]

log = logging.getLogger(__name__)

GATHERED_FOR = 300.0  # seconds what was gathered for a review serves another pattern
KEPT = 4  # proposals kept for reviews at once
_CHUNK = 900  # numbers asked of SQLite at once
_EXAMPLE = datetime(2026, 11, 14, 18, 42, 7)  # the moment the patterns are shown by, with none
_COLUMNS = (
    "id, folder_id, dir, path, name, raw, read_at, problem, width, taken_at, taken_from, size, "
    "modified, camera"
)


class RenamingError(Exception):
    """A review Mado can't rename from, with a sentence saying why."""


@dataclass(frozen=True)
class Pick:
    """The pictures the owner asked about: the whole library, a folder with the folders in it,
    or those ticked in the Library."""

    how: Literal["library", "folder", "ticked"]
    folder: int | None = None
    dir: str = ""  # the folders between the library folder and the one asked about: "2026/Trip"
    ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class Folder:
    path: Path
    units: tuple[Unit, ...]
    names: tuple[str, ...]  # every file in it as it was gathered


@dataclass(frozen=True)
class Gathered:
    """What proposals are made from: each folder's units and files, the moments read of shots of
    one second, and the pictures left out before any name is planned, each with why."""

    pick: Pick
    folders: tuple[Folder, ...]  # by their paths
    moments: Mapping[int, Moment]
    left: tuple[tuple[Why, str], ...]
    at: float  # when, by the monotonic clock


@dataclass(frozen=True)
class Placed:
    folder: Path
    row: Row


@dataclass(frozen=True)
class Proposal:
    """New names for the review: a row for each unit, folders by their paths, each folder's
    oldest first; what's left out, by why."""

    id: str
    pick: Pick
    pattern: Pattern
    guesses: bool
    rows: tuple[Placed, ...]
    left: Mapping[Why, tuple[str, ...]]
    named: int  # pictures named so already
    guessed: int  # pictures named by their file's time, a guess
    examples: Mapping[Pattern, str]  # what each pattern names the first picture

    @property
    def pictures(self) -> int:
        return sum(len(placed.row.pictures) for placed in self.rows)


@dataclass(frozen=True)
class Renamable:
    """A unit as it's renamed: its folder, its pictures renamed as the review showed them, every
    file's old and new name, the picture each file beside them goes with, and those of the unit
    keeping theirs."""

    name: str
    folder: Path
    shots: tuple[Shot, ...]
    renamings: tuple[Renaming, ...]  # each of `shots`' names, in their order
    sidecars: tuple[Renaming, ...]
    owners: Mapping[str, int]  # a sidecar's old name: the picture whose line it goes in
    stays: tuple[str, ...]

    @property
    def pictures(self) -> int:
        return len(self.renamings)


class Renames:
    """The proposals made for reviews, and renaming what the owner approves."""

    def __init__(
        self,
        changes: Changes,
        *,
        now: Callable[[], datetime],
        ended: Callable[[Run], None] = lambda _run: None,
    ) -> None:
        """`ended` hears once a renaming is over, however it ends."""
        self._changes = changes
        self._now = now
        self._ended = ended
        self._lock = threading.Lock()
        self._gathered: Gathered | None = None
        self._gathered_era = 0  # counts the times what was gathered was let go
        self._reviews_era = 0  # and the times the reviews were (a renaming ended)
        self._proposals: OrderedDict[str, Proposal] = OrderedDict()
        self._away: set[str] = set()  # drives found not connected while renaming
        self._refused: set[str] = set()  # folders Windows didn't let Mado change names in

    def propose(
        self, conn: sqlite3.Connection, pick: Pick, pattern: Pattern, guesses: bool
    ) -> Proposal:
        """New names for the pictures picked, for the review: from what was gathered for the
        pick lately (another pattern, the guesses), else gathered afresh; kept for the review to
        page through and rename from."""
        proposal, kept = self._proposed(conn, pick, pattern, guesses, keep=False)
        if not kept:  # a renaming ended while it was made: the folders changed, so once more
            proposal, _kept = self._proposed(conn, pick, pattern, guesses, keep=True)
        return proposal

    def _proposed(
        self, conn: sqlite3.Connection, pick: Pick, pattern: Pattern, guesses: bool, *, keep: bool
    ) -> tuple[Proposal, bool]:
        """A proposal, and whether it was kept: always when `keep`, else unless a renaming ended
        while it was made."""
        with self._lock:
            gathered, seen, reviews = self._gathered, self._gathered_era, self._reviews_era
        if (
            gathered is None
            or gathered.pick != pick
            or time.monotonic() - gathered.at > GATHERED_FOR
        ):
            gathered = gather(conn, pick)
            with self._lock:
                if self._gathered_era == seen:  # nothing let it go while it was gathered
                    self._gathered = gathered
        proposal = propose_from(gathered, pattern, guesses)
        with self._lock:
            if not keep and self._reviews_era != reviews:
                return proposal, False
            self._proposals[proposal.id] = proposal
            while len(self._proposals) > KEPT:
                self._proposals.popitem(last=False)
        return proposal, True

    def forget(self) -> None:
        """Lets go of what reviews were gathered from (a scan ended, a name was put back): the
        next one looks at the library again. A review being looked at stays, to page through:
        renaming checks every picture just before it's renamed."""
        with self._lock:
            self._gathered_era += 1
            self._gathered = None

    def proposal(self, proposal_id: str) -> Proposal | None:
        with self._lock:
            return self._proposals.get(proposal_id)

    def rename(self, proposal_id: str, leave_out: Collection[int]) -> Run:
        """Renames what a review proposed, but the units the owner ticked off (`leave_out`, by
        their keys), in the background. Raises RenamingError, or BusyError while a change runs."""
        found = self.proposal(proposal_id)
        if found is None:
            raise RenamingError(_LET_GO)
        out = set(leave_out)
        chosen = [
            renamable(placed)
            for placed in found.rows
            if placed.row.unit.key not in out and placed.row.pictures
        ]
        if not chosen:
            raise RenamingError("Every picture is ticked off, so there's nothing to rename.")
        how = {"pattern": found.pattern, "guesses": found.guesses}
        return self._changes.run(
            "rename", how, chosen, self._rename, starting=self._afresh, ended=self._over
        )

    def _afresh(self) -> None:
        """A renaming started (never one refused while another runs): it finds drives away and
        folders Windows refuses for itself."""
        with self._lock:
            self._away.clear()
            self._refused.clear()

    def _over(self, run: Run) -> None:
        with self._lock:  # the folders changed: a review asked for next looks at them again
            self._gathered_era += 1
            self._reviews_era += 1
            self._gathered = None
            self._proposals.clear()
        self._ended(run)

    def _rename(self, conn: sqlite3.Connection, change_id: int, unit: Renamable) -> Outcome:
        """One unit renamed: checked first, its History lines written, its files renamed
        together (all or none), its records following."""
        with history.MOVES, CHANGING:
            why = self._check(conn, unit)
            if why is not None:
                return Outcome(0, (Left(unit.name, why),))
            folder = unit.folder
            beside = [each for each in unit.sidecars if (folder / each.old).exists()]
            moving = [
                history.Moved(
                    folder / renaming.old,
                    folder / renaming.new,
                    tuple((s.old, s.new) for s in beside if unit.owners.get(s.old) == shot.id),
                    shot.id,
                )
                for shot, renaming in zip(unit.shots, unit.renamings, strict=True)
            ]
            lines = history.renaming(conn, now=self._now(), change_id=change_id, pictures=moving)
            try:
                rename_together(
                    [(folder / each.old, folder / each.new) for each in (*unit.renamings, *beside)]
                )
            except MovesError as error:
                if error.back:
                    history.forget_all(conn, lines)
                return Outcome(0, (Left(unit.name, self._why_not(unit, error)),))
            try:
                with conn:
                    for each in unit.renamings:
                        follow_file(conn, folder / each.old, folder / each.new)
                        history.follow_lines(conn, folder / each.old, folder / each.new)
                    history.moved(conn, lines)
            except sqlite3.Error as error:  # its lines still say it's moving: settled later
                log.exception("Mado renamed %s but couldn't note it", unit.name)
                first = unit.renamings[0]
                said = (
                    f"Mado renamed {first.old} to {first.new} but couldn't note it in its records "
                    f"({error}): it sets them right as it next looks through your folders."
                )
                return Outcome(0, (Left(unit.name, said),))
            return Outcome(len(unit.renamings))

    def _check(self, conn: sqlite3.Connection, unit: Renamable) -> str | None:
        """Why a unit can't be renamed now, said of the file that stops it, or None."""
        folder = unit.folder
        drive = drive_of(folder)
        if drive in self._away or not drive_there(folder):
            self._away.add(drive)
            said = problem(unit.name, Now(connected=False), drive=drive)
            return with_partners(said or "", _others(unit, unit.name))
        if str(folder).casefold() in self._refused:
            return _refused(unit)
        for shot, renaming in zip(unit.shots, unit.renamings, strict=True):
            old, new = folder / renaming.old, folder / renaming.new
            record = conn.execute(
                "SELECT path, size, modified FROM pictures WHERE id = ? AND gone_at IS NULL",
                (shot.id,),
            ).fetchone()
            recorded = record is not None and str(record["path"]).casefold() == str(old).casefold()
            as_shown = (
                record is not None
                and recorded
                and (record["size"], record["modified"]) == (shot.size, shot.modified)
            )
            try:
                stat = old.stat()
                there, same = True, (stat.st_size, stat.st_mtime_ns) == (shot.size, shot.modified)
            except OSError:
                there, same = False, False
            now = Now(
                recorded=recorded,
                there=there,
                same=same and as_shown,
                queued=_queued(conn, shot.id, old),
                in_use=there and not movable(old),
                taken=new.name if new.exists() else None,
                kept=new.name if holder(conn, new, shot.id) is not None else None,
            )
            if (said := problem(renaming.old, now, drive=drive)) is not None:
                return with_partners(said, _others(unit, renaming.old))
        for each in unit.sidecars:
            old, new = folder / each.old, folder / each.new
            if not old.exists():
                continue  # taken away since: its picture goes without it
            now = Now(in_use=not movable(old), taken=new.name if new.exists() else None)
            if (said := problem(each.old, now, drive=drive)) is not None:
                return with_partners(said, _others(unit, each.old))
        return None

    def _why_not(self, unit: Renamable, error: MovesError) -> str:
        """Why a unit's files couldn't be renamed after all, said of the file that stopped them."""
        folder = unit.folder
        name = error.source.name
        if not drive_there(folder):
            drive = drive_of(folder)
            with self._lock:
                self._away.add(drive)
            said = problem(name, Now(connected=False), drive=drive)
        elif in_use(error.error):
            said = problem(name, Now(in_use=True), drive="")
        elif taken(error.error):
            said = problem(name, Now(taken=error.target.name), drive="")
        elif denied(error.error):
            with self._lock:
                self._refused.add(str(folder).casefold())
            return _refused(unit)
        else:
            said = f"Mado couldn't rename {name}: {error.error.strerror or error.error}."
            said += " It's as it was."
        text = with_partners(said or "", _others(unit, name))
        if not error.back:
            text += (
                " Some of the files that go with it kept their new names: Mado sets them right "
                "as it next looks through your folders."
            )
        return text


def gather(conn: sqlite3.Connection, pick: Pick) -> Gathered:
    """What proposals for the pictures picked are made from: the library's pictures (a picture
    from outside it is never renamed by this), each folder's files as they are now, and the
    sub-seconds and offsets of shots of one second; those that can't be named yet left out, each
    with why, with the pictures they rename with (a RAW waiting for its reader keeps its JPEG's
    name as it is, so the two can have one name later). Every name in a folder that a file has, or
    that Mado's record of a picture keeps (one set aside comes back to it), is taken."""
    rows, left = _picked(conn, pick)
    queued_ids, queued_paths = _waiting(conn)
    by_folder: dict[str, tuple[Path, list[Shot]]] = {}
    held: dict[int, Why] = {}
    for row in rows:
        why = _not_yet(row, queued_ids, queued_paths)
        if why is not None:
            held[row["id"]] = why
        path = Path(row["path"])
        key = str(path.parent).casefold()
        by_folder.setdefault(key, (path.parent, []))[1].append(_shot(row))
    folders: list[Folder] = []
    moments: dict[int, Moment] = {}
    for _key, (path, shots) in sorted(by_folder.items(), key=lambda item: _natural(item[0])):
        if not drive_there(path):
            left.extend((_held(held, shot, "away"), shot.name) for shot in shots)
            continue
        try:
            with os.scandir(path) as entries:
                there = [entry.name for entry in entries]
        except OSError:
            left.extend((_held(held, shot, "unlisted"), shot.name) for shot in shots)
            continue
        names = tuple(dict.fromkeys(there + _kept(conn, path)))  # every name that's taken
        ready: list[Unit] = []
        for unit in units(shots, there):  # sidecars go by the pictures there now
            if not any(shot.id in held for shot in unit.shots):
                ready.append(unit)
                continue
            for shot in unit.shots:  # a camera's RAW and its JPEG wait for each other
                left.append((_held(held, shot, "paired"), shot.name))
        for shot in crowded(ready):
            moments[shot.id] = read_moment(path / shot.name, kind_of(shot.name) or "picture")
        folders.append(Folder(path, tuple(ready), names))
    return Gathered(pick, tuple(folders), moments, tuple(left), time.monotonic())


def _held(held: Mapping[int, Why], shot: Shot, otherwise: Why) -> Why:
    """Why a picture is left out: what holds it back, else what stops its whole folder."""
    return held.get(shot.id, otherwise)


def _kept(conn: sqlite3.Connection, folder: Path) -> list[str]:
    """The names Mado's records keep in a folder, of pictures there or gone from it since."""
    prefix = str(folder).rstrip("\\") + "\\"
    rows = conn.execute(
        "SELECT path, name FROM pictures WHERE path >= ? AND path < ?",
        (prefix, prefix[:-1] + "]"),  # every path starting with the folder's, by its index
    ).fetchall()
    inside = str(folder).casefold()
    return [
        row["name"] for row in rows if str(PureWindowsPath(row["path"]).parent).casefold() == inside
    ]


def propose_from(gathered: Gathered, pattern: Pattern, guesses: bool) -> Proposal:
    """New names, by `pattern`, for what was gathered: a picture without a date taken named by
    its file's time when `guesses`."""
    rows: list[Placed] = []
    left: dict[Why, list[str]] = {}
    for why, name in gathered.left:
        left.setdefault(why, []).append(name)
    named = guessed = 0
    for folder in gathered.folders:
        found = plan(
            str(folder.path), folder.units, gathered.moments, folder.names, pattern, guesses=guesses
        )
        rows.extend(Placed(folder.path, row) for row in found.rows)
        guessed += sum(len(row.pictures) for row in found.rows if row.guess)
        for each in found.left:
            if each.why == "named":
                named += 1
            else:
                left.setdefault(each.why, []).append(each.shot.name)
    first = rows[0].row if rows else None
    return Proposal(
        id=secrets.token_hex(8),
        pick=gathered.pick,
        pattern=pattern,
        guesses=guesses,
        rows=tuple(rows),
        left={why: tuple(names) for why, names in left.items()},
        named=named,
        guessed=guessed,
        examples={each: _example(each, first) for each in PATTERNS},
    )


def renamable(placed: Placed) -> Renamable:
    """A review's row as it's renamed."""
    row = placed.row
    by_name = {shot.name: shot for shot in row.unit.shots}
    shots = tuple(by_name[each.old] for each in row.pictures)
    renamed = {shot.id for shot in shots}
    owners = {
        sidecar.name: sidecar.shot if sidecar.shot in renamed else shots[0].id
        for sidecar in row.unit.sidecars
    }
    return Renamable(
        name=row.pictures[0].old,
        folder=placed.folder,
        shots=shots,
        renamings=row.pictures,
        sidecars=row.sidecars,
        owners=owners,
        stays=tuple(shot.name for shot in row.unit.shots if shot.id not in renamed),
    )


def told(run: Run) -> tuple[str, str]:
    """What the notification says of a renaming that finished by itself."""
    title = f"Renamed {run.done:,} {'picture' if run.done == 1 else 'pictures'} by date taken"
    body = "History puts every name back."
    if run.left:
        kept = len(run.left)
        names = "its name" if kept == 1 else "their names"
        body += f" {kept:,} kept {names}: History says why."
    return title, body


def chunks[T](items: Sequence[T], size: int = _CHUNK) -> Iterator[Sequence[T]]:
    for at in range(0, len(items), size):
        yield items[at : at + size]


_LET_GO = (
    "That review was let go: Mado restarted, or renamed pictures since. Ask for it again from "
    "the Library."
)


def _picked(
    conn: sqlite3.Connection, pick: Pick
) -> tuple[list[sqlite3.Row], list[tuple[Why, str]]]:
    """The library's pictures picked (ticked ones with the pictures they rename with), and the
    ticked pictures from outside the library, left out."""
    left: list[tuple[Why, str]] = []
    rows: list[sqlite3.Row] = []
    match pick.how:
        case "library":
            rows = conn.execute(
                f"""SELECT {_COLUMNS} FROM pictures
                    WHERE folder_id IS NOT NULL AND gone_at IS NULL"""  # noqa: S608 - fixed columns
            ).fetchall()
        case "folder":
            inside = pick.dir.strip("/")
            rows = conn.execute(
                f"""SELECT {_COLUMNS} FROM pictures
                    WHERE folder_id = ? AND gone_at IS NULL
                      AND (? = '' OR dir = ? OR substr(dir, 1, ?) = ?)""",  # noqa: S608 - fixed columns
                (pick.folder, inside, inside, len(inside) + 1, f"{inside}/"),
            ).fetchall()
        case "ticked":
            for some in chunks(list(dict.fromkeys(pick.ids))):
                marks = ", ".join("?" for _ in some)
                found = conn.execute(
                    f"SELECT {_COLUMNS} FROM pictures WHERE id IN ({marks}) AND gone_at IS NULL",  # noqa: S608 - ?s
                    tuple(some),
                ).fetchall()
                left.extend(("outside", row["name"]) for row in found if row["folder_id"] is None)
                rows.extend(row for row in found if row["folder_id"] is not None)
            rows = _with_partners(conn, rows)
    return rows, left


def _with_partners(conn: sqlite3.Connection, ticked: list[sqlite3.Row]) -> list[sqlite3.Row]:
    """Ticked pictures and the pictures beside them that rename with them (a camera's RAW and its
    JPEG of one moment), so a pair is never split by a tick."""
    chosen = {row["id"]: row for row in ticked}
    by_place: dict[tuple[str, str], list[Shot]] = {}
    for row in ticked:
        by_place.setdefault(_place(row), []).append(_shot(row))
    for folder_id, inside in {(row["folder_id"], row["dir"]) for row in ticked}:
        for row in conn.execute(
            f"""SELECT {_COLUMNS} FROM pictures
                WHERE folder_id = ? AND dir = ? AND gone_at IS NULL""",  # noqa: S608 - fixed columns
            (folder_id, inside),
        ):
            other = _shot(row)
            if row["id"] not in chosen and any(
                together(other, each) for each in by_place.get(_place(row), [])
            ):
                chosen[row["id"]] = row
    return list(chosen.values())


def _place(row: sqlite3.Row) -> tuple[str, str]:
    """A picture's folder and its name before the extension, in one case."""
    path = PureWindowsPath(row["path"])
    return str(path.parent).casefold(), path.stem.casefold()


def _waiting(conn: sqlite3.Connection) -> tuple[set[int], set[str]]:
    """The pictures the queue waits to make, or is making: by number, and by path."""
    ids: set[int] = set()
    paths: set[str] = set()
    for row in conn.execute(
        "SELECT picture_id, source FROM jobs WHERE state IN ('queued', 'running')"
    ):
        if row["picture_id"] is not None:
            ids.add(row["picture_id"])
        paths.add(str(row["source"]).casefold())
    return ids, paths


def _not_yet(row: sqlite3.Row, queued_ids: set[int], queued_paths: set[str]) -> Why | None:
    """Why a picture can't be named yet: not read (or a camera RAW waiting for its reader), it
    won't open, or the queue is making it."""
    if row["read_at"] is None or (row["raw"] and row["width"] is None and row["problem"] is None):
        return "unread"
    if row["problem"] is not None:
        return "broken"
    if row["id"] in queued_ids or str(row["path"]).casefold() in queued_paths:
        return "queued"
    return None


def _shot(row: sqlite3.Row) -> Shot:
    taken = datetime.fromisoformat(row["taken_at"]) if row["taken_from"] == "camera" else None
    return Shot(
        id=row["id"],
        name=row["name"],
        raw=bool(row["raw"]),
        taken=taken.replace(tzinfo=None) if taken is not None else None,
        file_time=datetime.fromisoformat(file_time(row["modified"])),
        size=row["size"],
        modified=row["modified"],
        camera=row["camera"],
    )


def _queued(conn: sqlite3.Connection, picture_id: int, path: Path) -> bool:
    found = conn.execute(
        """SELECT 1 FROM jobs WHERE state IN ('queued', 'running')
           AND (picture_id = ? OR source = ? COLLATE NOCASE) LIMIT 1""",
        (picture_id, str(path)),
    ).fetchone()
    return found is not None


def _others(unit: Renamable, name: str) -> list[str]:
    """The pictures of a unit but the one named, which keep their names with it."""
    names = [each.old for each in unit.renamings] + list(unit.stays)
    return [each for each in names if each != name]


def _refused(unit: Renamable) -> str:
    return (
        f"Windows doesn't let Mado change names in {unit.folder}, so {unit.name} and the rest "
        "there kept their names."
    )


def _example(pattern: Pattern, row: Row | None) -> str:
    """What a pattern names the first picture of a review (a made-up one when there's none)."""
    if row is None:
        return f"{stem_of(pattern, _EXAMPLE, 'IMG_4821')}.jpg"
    shot = row.unit.shots[-1]
    return f"{stem_of(pattern, row.taken, row.unit.stem)}{shot.extension}"


def _natural(text: str) -> tuple[tuple[int, int, str], ...]:
    return tuple(
        (0, int(part), "") if part[0] in "0123456789" else (1, 0, part)
        for part in re.split(r"([0-9]+)", text)
        if part
    )
