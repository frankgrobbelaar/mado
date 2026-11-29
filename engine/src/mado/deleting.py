"""Deleting pictures (docs/stack/deleting.md): what goes when the owner deletes pictures, asked
first, then set aside into quarantine a picture at a time once they say so.

- A plan names what goes for the dialog that asks: the pictures (each as it was shown: a picture
  changed since is left out, saying why), the files beside them that go with them, a camera's
  RAW or JPEG of the same moment that wasn't asked for (asked about, staying unless the owner
  says both), which of them are favourites or on the desktop, and what can't go now and why. It's
  kept in memory for the dialog to delete from.
- Deleting goes through mado/changes.py a unit at a time (a picture, or a RAW and its JPEG asked
  for together, with the files beside them): each checked just before it goes (where it was
  shown, as it was, its drive connected, not waiting in the queue, not open in another app), its
  History lines written before its files move, its files moved into its drive's quarantine as
  one (mado/moves.py, all or none), then the library forgetting it, all under History's MOVES
  and the library's CHANGING. Its record stays, so History puts it back as it was, and only the
  30-day clear-out, or the owner emptying a quarantine, deletes it for good.
- A picture from outside the library is deleted the same way; one pasted (Mado's own copy) or
  waiting in a quarantine already isn't.
"""

import logging
import os
import secrets
import sqlite3
import threading
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Literal

from mado import history
from mado.changes import Changes, Left, Outcome, Run
from mado.core.deleting import Going, Now, going, problem, with_partners
from mado.core.renaming import Shot
from mado.jobs import drive_of, drive_there
from mado.library import CHANGING, file_time
from mado.moves import MovesError, denied, in_use, move_together
from mado.previews import version
from mado.quarantine import Quarantine, movable

log = logging.getLogger(__name__)

type Why = Literal["gone", "changed", "pasted", "aside", "queued", "away", "unlisted"]

KEPT = 4  # plans kept for dialogs at once
_CHUNK = 900  # numbers asked of SQLite at once


class DeletingError(Exception):
    """A plan Mado can't delete from, with a sentence saying why."""


@dataclass(frozen=True)
class Asked:
    """A picture as the owner was shown it: its number, and its version then."""

    id: int
    version: str


@dataclass(frozen=True)
class Deletable:
    """Pictures that go together, in their folder: a unit of the change."""

    folder: Path
    going: Going
    outside: bool  # from outside the library

    @property
    def name(self) -> str:
        return self.going.name

    @property
    def pictures(self) -> int:
        return self.going.pictures

    def paths(self) -> list[Path]:
        return [self.folder / shot.name for shot in self.going.shots]


@dataclass(frozen=True)
class Plan:
    """What deleting the pictures asked for takes: those alone, or with the pictures of the same
    moment beside them (`partners`); what can't go now, by why; and what the dialog says of them."""

    id: str
    alone: tuple[Deletable, ...]
    together: tuple[Deletable, ...]
    partners: tuple[Shot, ...]
    left: tuple[tuple[Why, str], ...]
    sizes: Mapping[str, int]  # each file beside them, by its path in one case: its size
    favourites: frozenset[int]  # of the pictures it takes (with partners too)

    def units(self, partners: bool) -> tuple[Deletable, ...]:
        return self.together if partners else self.alone

    def pictures(self, partners: bool) -> int:
        return sum(each.pictures for each in self.units(partners))

    def bytes(self, partners: bool) -> int:
        return sum(
            sum(shot.size for shot in each.going.shots)
            + sum(
                self.sizes.get(str(each.folder / side.name).casefold(), 0)
                for side in each.going.sidecars
            )
            for each in self.units(partners)
        )


class Deletes:
    """The plans made for the dialogs that ask, and deleting what the owner approves."""

    def __init__(
        self,
        changes: Changes,
        quarantine: Quarantine,
        *,
        now: Callable[[], datetime],
        ended: Callable[[Run], None] = lambda _run: None,
    ) -> None:
        """`ended` hears once a deleting is over, however it ends."""
        self._changes = changes
        self._quarantine = quarantine
        self._now = now
        self._ended = ended
        self._lock = threading.Lock()
        self._plans: OrderedDict[str, Plan] = OrderedDict()
        self._away: set[str] = set()  # drives found not connected while deleting
        self._refused: set[str] = set()  # folders Windows didn't let Mado move pictures out of

    def plan(self, conn: sqlite3.Connection, asked: Sequence[Asked]) -> Plan:
        """What deleting the pictures asked for takes, for the dialog that asks: kept for it to
        delete from."""
        found = plan(conn, asked, self._quarantine)
        with self._lock:
            self._plans[found.id] = found
            while len(self._plans) > KEPT:
                self._plans.popitem(last=False)
        return found

    def plan_of(self, plan_id: str) -> Plan | None:
        with self._lock:
            return self._plans.get(plan_id)

    def forget(self) -> None:
        """Lets go of the plans (a deleting ended: the library changed)."""
        with self._lock:
            self._plans.clear()

    def delete(self, plan_id: str, partners: bool) -> Run:
        """Deletes what a plan takes (with the pictures of the same moment, when `partners`), in
        the background. Raises DeletingError, or BusyError while a change runs."""
        found = self.plan_of(plan_id)
        if found is None:
            raise DeletingError(
                "Mado let go of what it was asked to delete: it restarted, or deleted pictures "
                "since. Ask again."
            )
        chosen = found.units(partners)
        if not chosen:
            raise DeletingError("None of those pictures can go now, so nothing was deleted.")
        how = {"partners": partners}
        return self._changes.run(
            "delete", how, chosen, self._delete, starting=self._afresh, ended=self._over
        )

    def _afresh(self) -> None:
        with self._lock:
            self._away.clear()
            self._refused.clear()

    def _over(self, run: Run) -> None:
        self.forget()
        self._ended(run)

    def _delete(self, conn: sqlite3.Connection, change_id: int, unit: Deletable) -> Outcome:
        """One unit into its drive's quarantine: checked first, its History lines written, its
        files moved as one (all or none), then the library forgetting it."""
        with history.MOVES, CHANGING:
            why = self._check(conn, unit)
            if why is not None:
                return Outcome(0, (Left(unit.name, why),))
            now = self._now()
            folder = unit.folder
            claimed: list[str] = []
            gone: list[history.Gone] = []
            pairs: list[tuple[Path, Path]] = []
            for shot in unit.going.shots:
                original = folder / shot.name
                aside = self._quarantine.place(original, now, claimed=claimed)
                claimed.append(aside.name)
                beside: list[tuple[str, Path]] = []
                for side in unit.going.sidecars:
                    path = folder / side.name
                    if side.shot != shot.id or not path.exists():
                        continue  # another's, or taken away since: its picture goes without it
                    waits = self._quarantine.place(path, now, claimed=claimed)
                    claimed.append(waits.name)
                    beside.append((side.name, waits))
                sizes = sum(_size(folder / name) for name, _waits in beside)
                bytes_ = shot.size + sizes
                gone.append(history.Gone(original, aside, tuple(beside), shot.id, bytes_))
                pairs.append((original, aside))
                pairs.extend((folder / name, waits) for name, waits in beside)
            day = gone[0].aside.parent
            try:
                day.mkdir(parents=True, exist_ok=True)
            except OSError as error:
                said = (
                    f"Mado couldn't make its quarantine folder {day}: {error.strerror or error}. "
                    f"{unit.name} is as it was."
                )
                return Outcome(0, (Left(unit.name, said),))
            lines = history.deleting(conn, now=now, change_id=change_id, pictures=gone)
            try:
                move_together(pairs)
            except MovesError as error:
                if error.back:
                    history.forget_all(conn, lines)
                return Outcome(0, (Left(unit.name, self._why_not(unit, error)),))
            try:
                stamp = now.isoformat(timespec="seconds")
                with conn:  # the library forgets them till they're put back
                    conn.executemany(
                        "UPDATE pictures SET gone_at = ? WHERE id = ?",
                        [(stamp, shot.id) for shot in unit.going.shots],
                    )
                    history.moved(conn, lines)
            except sqlite3.Error as error:  # its lines still say it's moving: settled later
                log.exception("Mado deleted %s but couldn't note it", unit.name)
                said = (
                    f"Mado set {unit.name} aside in quarantine but couldn't note it in its records "
                    f"({error}): it sets them right as it next looks through your folders."
                )
                return Outcome(0, (Left(unit.name, said),))
            return Outcome(unit.pictures)

    def _check(self, conn: sqlite3.Connection, unit: Deletable) -> str | None:
        """Why a unit can't go now, said of the file that stops it, or None."""
        folder = unit.folder
        drive = drive_of(folder)
        names = [shot.name for shot in unit.going.shots]
        if drive in self._away or not drive_there(folder):
            with self._lock:
                self._away.add(drive)
            said = problem(unit.name, Now(connected=False), drive=drive)
            return with_partners(said or "", names[1:])
        if str(folder).casefold() in self._refused:
            return _refused(unit)
        for shot in unit.going.shots:
            path = folder / shot.name
            record = conn.execute(
                "SELECT path, size, modified FROM pictures WHERE id = ? AND gone_at IS NULL",
                (shot.id,),
            ).fetchone()
            recorded = record is not None and str(record["path"]).casefold() == str(path).casefold()
            as_shown = record is not None and (record["size"], record["modified"]) == (
                shot.size,
                shot.modified,
            )
            try:
                stat = path.stat()
                there, same = True, (stat.st_size, stat.st_mtime_ns) == (shot.size, shot.modified)
            except OSError:
                there, same = False, False
            now = Now(
                recorded=recorded,
                there=there,
                same=same and as_shown,
                queued=_queued(conn, shot.id, path),
                in_use=there and not movable(path),
            )
            if (said := problem(shot.name, now, drive=drive)) is not None:
                return with_partners(said, [each for each in names if each != shot.name])
        for side in unit.going.sidecars:
            path = folder / side.name
            if path.exists() and not movable(path):
                said = problem(side.name, Now(in_use=True), drive=drive) or ""
                return with_partners(said, names)
        return None

    def _why_not(self, unit: Deletable, error: MovesError) -> str:
        """Why a unit's files couldn't go after all, said of the file that stopped them."""
        folder = unit.folder
        name = error.source.name
        names = [shot.name for shot in unit.going.shots if shot.name != name]
        if not drive_there(folder):
            drive = drive_of(folder)
            with self._lock:
                self._away.add(drive)
            said = problem(name, Now(connected=False), drive=drive) or ""
        elif in_use(error.error):
            said = problem(name, Now(in_use=True), drive="") or ""
        elif denied(error.error):
            with self._lock:
                self._refused.add(str(folder).casefold())
            said = _refused(unit)
            names = []
        else:
            said = f"Mado couldn't move {name} into quarantine: "
            said += f"{error.error.strerror or error.error}. It's as it was."
        text = with_partners(said, names)
        if not error.back:
            text += (
                " Some of the files that go with it stayed in quarantine: Mado sets them right "
                "as it next starts."
            )
        return text


def plan(conn: sqlite3.Connection, asked: Sequence[Asked], quarantine: Quarantine) -> Plan:
    """What deleting the pictures asked for takes from their folders, as they are now, and what
    can't go and why."""
    order = {each.id: at for at, each in enumerate(asked)}
    shown = {each.id: each.version for each in asked}
    left: list[tuple[Why, str]] = []
    rows = _records(conn, list(order))
    queued_ids, queued_paths = _waiting(conn)
    wanted: dict[str, tuple[Path, set[int]]] = {}
    outside: set[int] = set()
    for picture_id in order:
        row = rows.get(picture_id)
        if row is None or row["gone_at"] is not None:
            left.append(("gone", row["name"] if row is not None else f"Picture {picture_id}"))
            continue
        path = Path(row["path"])
        if version(row["modified"], row["size"]) != shown[picture_id]:
            left.append(("changed", row["name"]))
        elif row["pasted"]:
            left.append(("pasted", row["name"]))
        elif quarantine.holds(path):
            left.append(("aside", row["name"]))
        elif picture_id in queued_ids or str(path).casefold() in queued_paths:
            left.append(("queued", row["name"]))
        elif not drive_there(path):
            left.append(("away", row["name"]))
        else:
            key = str(path.parent).casefold()
            wanted.setdefault(key, (path.parent, set()))[1].add(picture_id)
            if row["folder_id"] is None:
                outside.add(picture_id)
    alone: list[Deletable] = []
    together: list[Deletable] = []
    partners: list[Shot] = []
    sizes: dict[str, int] = {}
    for folder, ids in wanted.values():
        try:
            with os.scandir(folder) as entries:
                names = [entry.name for entry in entries]
        except OSError:
            left.extend(
                ("unlisted", rows[each]["name"]) for each in sorted(ids, key=order.__getitem__)
            )
            continue
        shots = [_shot(row) for row in _in_folder(conn, folder)]
        choice = going(shots, names, ids)
        for one, both in zip(choice.alone, choice.together, strict=True):
            if any(shot.id in order and shot.id not in ids for shot in both.shots):
                both = one  # its partner was asked for and can't go: it isn't offered again
            alone.append(Deletable(folder, one, one.shots[0].id in outside))
            together.append(Deletable(folder, both, both.shots[0].id in outside))
            partners += [shot for shot in both.shots if shot.id not in ids]
            for side in both.sidecars:
                sizes[str(folder / side.name).casefold()] = _size(folder / side.name)

    def first(unit: Deletable) -> int:
        return min(order.get(shot.id, len(order)) for shot in unit.going.shots)

    taken = {shot.id for unit in together for shot in unit.going.shots}
    return Plan(
        id=secrets.token_hex(8),
        alone=tuple(sorted(alone, key=first)),
        together=tuple(sorted(together, key=first)),
        partners=tuple(partners),
        left=tuple(left),
        sizes=sizes,
        favourites=frozenset(_favourites(conn, taken)),
    )


def _records(conn: sqlite3.Connection, ids: list[int]) -> dict[int, sqlite3.Row]:
    found: dict[int, sqlite3.Row] = {}
    for start in range(0, len(ids), _CHUNK):
        some = ids[start : start + _CHUNK]
        marks = ", ".join("?" for _ in some)
        for row in conn.execute(
            f"SELECT * FROM pictures WHERE id IN ({marks})",  # noqa: S608 - ?s
            some,
        ):
            found[row["id"]] = row
    return found


def _in_folder(conn: sqlite3.Connection, folder: Path) -> list[sqlite3.Row]:
    """The pictures Mado knows in a folder (not those in the folders inside it), there now."""
    prefix = str(folder).rstrip("\\") + "\\"
    rows = conn.execute(
        """SELECT id, name, path, raw, taken_at, taken_from, size, modified, camera
           FROM pictures WHERE path >= ? AND path < ? AND gone_at IS NULL""",
        (prefix, prefix[:-1] + "]"),  # every path starting with the folder's, by its index
    ).fetchall()
    inside = str(folder).casefold()
    return [row for row in rows if str(PureWindowsPath(row["path"]).parent).casefold() == inside]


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


def _queued(conn: sqlite3.Connection, picture_id: int, path: Path) -> bool:
    found = conn.execute(
        """SELECT 1 FROM jobs WHERE state IN ('queued', 'running')
           AND (picture_id = ? OR source = ? COLLATE NOCASE) LIMIT 1""",
        (picture_id, str(path)),
    ).fetchone()
    return found is not None


def _favourites(conn: sqlite3.Connection, ids: set[int]) -> set[int]:
    wanted = list(ids)
    found: set[int] = set()
    for start in range(0, len(wanted), _CHUNK):
        some = wanted[start : start + _CHUNK]
        marks = ", ".join("?" for _ in some)
        found |= {
            row[0]
            for row in conn.execute(
                f"SELECT picture_id FROM favourites WHERE picture_id IN ({marks})",  # noqa: S608 - ?s
                some,
            )
        }
    return found


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _refused(unit: Deletable) -> str:
    return (
        f"Windows doesn't let Mado move pictures out of {unit.folder}, so {unit.name} and the "
        "rest there stayed."
    )
