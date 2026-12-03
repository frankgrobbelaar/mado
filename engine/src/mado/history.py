"""History: what Mado did, newest first, a week of days at a time, and its undo.

Each picture made is a line: a new picture beside its original, which History can take away
(into quarantine, and put back from there till the clear-out), or an original replaced, which
History puts back (the made picture going into quarantine in its place). A picture set aside
from a group of duplicates or a burst is a line too, put back from there; a review's lines
are put back together. A picture renamed by date taken is a line, under its change (one line
for the change in the window), its name and the names of the files beside it put back, never
over a file that has taken one since. A picture the owner deleted is a line under its change too,
set aside into its drive's quarantine with the files beside it, and put back from there with them
(a RAW and its JPEG deleted together come back together), never over a file that has taken its
place since; the library knows it again as it was. Emptying a drive's quarantine by hand is a
line too; that can't be undone. Clearing History forgets lines, never pictures: a line whose
picture still waits in quarantine stays, so it can be put back, as does one whose files are
moving.

A line written before its files move says so (`moving`) till its records follow them: a stop in
between is settled by what's on the disk (`settle`), as the engine starts and before each scan.
"""

import json
import logging
import sqlite3
import threading
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path, PureWindowsPath
from typing import Literal, cast

from mado.core.naming import QUARANTINE, in_quarantine
from mado.core.shrinking import PARTIAL, format_of_name
from mado.library import CHANGING, follow_file, follow_lines, follow_shrunk, holder
from mado.moves import MovesError, denied, in_use, move_together, rename_together, taken
from mado.quarantine import MoveError, Quarantine, movable, tidy_day

log = logging.getLogger(__name__)

type Kind = Literal["made", "replaced", "emptied", "aside", "renamed", "deleted", "shrunk"]
type Moving = Literal["forth", "back"]

DAYS_A_PAGE = 7
# Held while a picture's line is written and its pictures move (mado/making.py), and while a
# line is undone or done again, so an undo never comes between a line and its moves.
MOVES = threading.RLock()


@dataclass(frozen=True)
class Entry:
    id: int
    at: str  # local time, with its offset
    kind: Kind
    name: str  # the original's file name; the drive, for a quarantine emptied
    made_for: str | None  # what its size made it for: "TV 8K"; None without a size
    original: str | None
    result: str | None
    aside: str | None  # what waits in quarantine for it now
    aside_at: str | None
    cleared_at: str | None
    cleared_by: Literal["days", "owner"] | None  # the clear-out after its days, or the owner
    undone_at: str | None
    bytes: int | None
    look: str | None = None  # what it was made with: "Warm film at 60%"
    batch_id: int | None = None  # the batch it was made in, when it was
    kept: str | None = None  # 'aside': the picture of its group that was kept
    review_id: int | None = None  # 'aside': the review it was set aside in
    edit: str | None = None  # what was edited first: "erased a part"
    fix: str | None = None  # what the fixes did: "took out noise"
    depth: str | None = None  # the depth tools: "portrait blur at f/2.8", or "into a 3D photo"
    restore: str | None = None  # what restoring did: "filled its scratches and dust"
    change_id: int | None = None  # the change it was part of (renaming, deleting)
    # Files beside it: 'renamed', their names before and after; 'deleted', each one's name and
    # where it waits in quarantine.
    sidecars: tuple[tuple[str, str], ...] = ()
    moving: Moving | None = None  # its files are moving now: 'forth', or 'back' (put back)
    picture_id: int | None = None  # 'renamed', 'deleted': the picture, by its number
    unit_id: int | None = None  # 'deleted': the first line of the pictures deleted with it
    size: int | None = None  # its file's size and last-written time (ns) as renamed or deleted:
    modified: int | None = None  # its name goes back to that file; its record comes back as it was
    result_size: int | None = None  # 'shrunk': the new file's size and time (ns) as Mado wrote
    result_modified: int | None = None  # it: taken away when it's put back only while it's that
    note: str | None = None  # 'shrunk': what putting it back left as it was, in a sentence
    result_aside: str | None = None  # 'shrunk': where the new file goes as it's put back


@dataclass(frozen=True)
class Moved:
    """A picture Mado renames: where it was and where it goes, with the files beside it that go
    with it (their names before and after, in its folder)."""

    original: Path
    result: Path
    sidecars: tuple[tuple[str, str], ...] = ()
    picture: int | None = None  # its record's number: its name is put back only on it


@dataclass(frozen=True)
class Gone:
    """A picture Mado deletes: where it was and where it waits in quarantine, with the files
    beside it that go with it (each one's name, and where it waits)."""

    original: Path
    aside: Path
    sidecars: tuple[tuple[str, Path], ...] = ()
    picture: int | None = None  # its record's number: the library knows it again by it
    bytes: int = 0  # its file's and the files' beside it


@dataclass(frozen=True)
class Shrunk:
    """A picture Mado shrinks: where it is, the new file that takes its place, where the original
    waits in quarantine, the files beside it renamed with it (named after its whole name: their
    names before and after), its record's number and what the new file frees."""

    original: Path
    result: Path
    aside: Path
    sidecars: tuple[tuple[str, str], ...] = ()
    picture: int | None = None
    freed: int = 0


@dataclass(frozen=True)
class Page:
    entries: list[Entry]  # newest first
    older: str | None  # the day the next page starts before ("2026-11-15"); None: that's all


class UndoError(Exception):
    """A line History can't undo now, with a sentence saying why."""


def made(
    conn: sqlite3.Connection,
    *,
    now: datetime,
    job_id: int | None,
    name: str,
    made_for: str | None,
    original: Path,
    result: Path,
    look: str | None = None,
    edit: str | None = None,
    fix: str | None = None,
    depth: str | None = None,
    restore: str | None = None,
) -> int:
    """A new picture made beside (or away from) its original (or a 3D photo's video)."""
    return _insert(
        conn,
        now,
        "made",
        job_id,
        name,
        (made_for, look, edit, fix, depth, restore),
        original,
        result,
        None,
    )


def replaced(
    conn: sqlite3.Connection,
    *,
    now: datetime,
    job_id: int | None,
    name: str,
    made_for: str | None,
    original: Path,
    result: Path,
    aside: Path,
    look: str | None = None,
    edit: str | None = None,
    fix: str | None = None,
    depth: str | None = None,
    restore: str | None = None,
) -> int:
    """An original replaced by a picture made from it, the original set aside."""
    return _insert(
        conn,
        now,
        "replaced",
        job_id,
        name,
        (made_for, look, edit, fix, depth, restore),
        original,
        result,
        aside,
    )


def aside(
    conn: sqlite3.Connection,
    *,
    now: datetime,
    name: str,
    original: Path,
    kept: Path,
    aside: Path,
    size: int,
    review_id: int,
) -> int:
    """A picture set aside from a group of duplicates or a burst, the one `kept` beside it."""
    stamp = now.isoformat(timespec="seconds")
    with conn:
        row = conn.execute(
            """INSERT INTO history (at, kind, name, original, aside, aside_at, bytes, kept,
                                    review_id)
               VALUES (?, 'aside', ?, ?, ?, ?, ?, ?, ?) RETURNING id""",
            (stamp, name, str(original), str(aside), stamp, size, str(kept), review_id),
        ).fetchone()
    entry_id: int = row["id"]
    return entry_id


def forget(conn: sqlite3.Connection, entry_id: int) -> None:
    """Forgets a line whose change didn't happen after all."""
    with conn:
        conn.execute("DELETE FROM history WHERE id = ?", (entry_id,))


def renaming(
    conn: sqlite3.Connection, *, now: datetime, change_id: int | None, pictures: Sequence[Moved]
) -> list[int]:
    """Lines for pictures about to be renamed together, each saying its files are moving
    (`moved` says once they went and their records followed), written before they move so a stop
    in between leaves lines to settle by."""
    stamp = now.isoformat(timespec="seconds")
    files = [_file(each.original) for each in pictures]  # as checked, just before they move
    with conn:
        return [
            conn.execute(
                """INSERT INTO history (at, kind, name, original, result, change_id, sidecars,
                                        moving, picture_id, size, modified)
                   VALUES (?, 'renamed', ?, ?, ?, ?, ?, 'forth', ?, ?, ?) RETURNING id""",
                (
                    stamp,
                    each.original.name,
                    str(each.original),
                    str(each.result),
                    change_id,
                    json.dumps([list(pair) for pair in each.sidecars]),
                    each.picture,
                    *file,
                ),
            ).fetchone()["id"]
            for each, file in zip(pictures, files, strict=True)
        ]


def deleting(
    conn: sqlite3.Connection, *, now: datetime, change_id: int | None, pictures: Sequence[Gone]
) -> list[int]:
    """Lines for pictures about to be deleted together, each saying its files are moving till
    they've gone and the library forgot them (`moved`), written before they move so a stop in
    between leaves lines to settle by."""
    stamp = now.isoformat(timespec="seconds")
    files = [_file(each.original) for each in pictures]  # as checked, just before they go
    with conn:
        ids: list[int] = [
            conn.execute(
                """INSERT INTO history (at, kind, name, original, aside, aside_at, bytes,
                                        change_id, sidecars, moving, picture_id, size, modified)
                   VALUES (?, 'deleted', ?, ?, ?, ?, ?, ?, ?, 'forth', ?, ?, ?) RETURNING id""",
                (
                    stamp,
                    each.original.name,
                    str(each.original),
                    str(each.aside),
                    stamp,
                    each.bytes,
                    change_id,
                    json.dumps([[name, str(waits)] for name, waits in each.sidecars]),
                    each.picture,
                    *file,
                ),
            ).fetchone()["id"]
            for each, file in zip(pictures, files, strict=True)
        ]
        # They go back together, as they went: their unit is the first line's number.
        conn.executemany(
            "UPDATE history SET unit_id = ? WHERE id = ?", [(ids[0], each) for each in ids]
        )
        return ids


def shrinking(
    conn: sqlite3.Connection, *, now: datetime, change_id: int | None, picture: Shrunk
) -> int:
    """The line for a picture about to be shrunk, saying its files are moving till the new file
    is in place, the original in quarantine and the library follows (`moved`); written before
    the new file is, so a stop at any point leaves a line to settle by."""
    stamp = now.isoformat(timespec="seconds")
    size, modified = _file(picture.original)  # as checked, just before it changes
    with conn:
        row = conn.execute(
            """INSERT INTO history (at, kind, name, original, result, aside, aside_at, bytes,
                                    change_id, sidecars, moving, picture_id, size, modified)
               VALUES (?, 'shrunk', ?, ?, ?, ?, ?, ?, ?, ?, 'forth', ?, ?, ?) RETURNING id""",
            (
                stamp,
                picture.original.name,
                str(picture.original),
                str(picture.result),
                str(picture.aside),
                stamp,
                picture.freed,
                change_id,
                json.dumps([list(pair) for pair in picture.sidecars]),
                picture.picture,
                size,
                modified,
            ),
        ).fetchone()
    entry_id: int = row["id"]
    return entry_id


def written(conn: sqlite3.Connection, entry_id: int, made: Path) -> None:
    """A shrunk picture's new file, written and checked: its size and time as Mado wrote it."""
    size, modified = _file(made)
    with conn:
        conn.execute(
            "UPDATE history SET result_size = ?, result_modified = ? WHERE id = ?",
            (size, modified, entry_id),
        )


def _file(path: Path) -> tuple[int | None, int | None]:
    """A file's size and last-written time (ns), by which its renamed line knows it."""
    try:
        stat = path.stat()
    except OSError:
        return None, None
    return stat.st_size, stat.st_mtime_ns


def moved(conn: sqlite3.Connection, entry_ids: Sequence[int]) -> None:
    """Their files went and their records followed: the lines stand. Within the caller's
    transaction, with the records."""
    conn.executemany("UPDATE history SET moving = NULL WHERE id = ?", [(i,) for i in entry_ids])


def forget_all(conn: sqlite3.Connection, entry_ids: Sequence[int]) -> None:
    """Forgets lines whose files didn't move after all."""
    with conn:
        conn.executemany("DELETE FROM history WHERE id = ?", [(i,) for i in entry_ids])


def renamed(conn: sqlite3.Connection, entry_id: int, result: Path) -> None:
    """The picture a line made going to another name: the one it was to have was taken."""
    with conn:
        conn.execute("UPDATE history SET result = ? WHERE id = ?", (str(result), entry_id))


def for_job(conn: sqlite3.Connection, job_id: int) -> Entry | None:
    """The line a job wrote, if it got that far."""
    row = conn.execute(
        "SELECT * FROM history WHERE job_id = ? ORDER BY id DESC LIMIT 1", (job_id,)
    ).fetchone()
    return _entry(row) if row is not None else None


def entry(conn: sqlite3.Connection, entry_id: int) -> Entry | None:
    row = conn.execute("SELECT * FROM history WHERE id = ?", (entry_id,)).fetchone()
    return _entry(row) if row is not None else None


def page(
    conn: sqlite3.Connection, *, before: str | None = None, query: str = "", days: int = DAYS_A_PAGE
) -> Page:
    """The lines on the `days` latest days with any, before the day `before` ("2026-11-22";
    None: from today). With a `query`, only lines naming a picture or folder with every word."""
    words = query.casefold().split()
    rows = [
        _entry(row)
        for row in conn.execute(
            "SELECT h.*, j.batch_id FROM history AS h LEFT JOIN jobs AS j ON j.id = h.job_id"
            " WHERE (?1 IS NULL OR substr(h.at, 1, 10) < ?1)"
            " AND h.moving IS NULL"  # files moving: shown once they've gone, or come back
            " ORDER BY h.at DESC, h.id DESC",
            (before,),
        )
    ]
    found = [each for each in rows if _names(each, words)]
    on = list(dict.fromkeys(each.at[:10] for each in found))
    shown = set(on[:days])
    return Page(
        entries=[each for each in found if each.at[:10] in shown],
        older=on[days - 1] if len(on) > days else None,
    )


def undo(conn: sqlite3.Connection, quarantine: Quarantine, entry_id: int, now: datetime) -> Entry:
    """Takes a new picture away (into quarantine), or puts a replaced original back (the made
    picture going into quarantine in its place). Raises UndoError."""
    with MOVES:
        return _undo(conn, quarantine, entry_id, now)


def _undo(conn: sqlite3.Connection, quarantine: Quarantine, entry_id: int, now: datetime) -> Entry:
    found = entry(conn, entry_id)
    if found is None:
        raise UndoError("History has no such line any more.")
    if found.undone_at is not None:
        raise UndoError("That's undone already.")
    if found.kind == "aside":
        _put_aside_back(conn, quarantine, found, now)
        return entry(conn, entry_id) or found
    if found.kind == "renamed":
        _put_names_back(conn, found, now)
        return entry(conn, entry_id) or found
    if found.kind == "deleted":
        _put_deleted_back(conn, found, now)
        return entry(conn, entry_id) or found
    if found.kind == "shrunk":
        _put_shrunk_back(conn, quarantine, found, now)
        return entry(conn, entry_id) or found
    if found.kind != "emptied":
        _first_newer(conn, found, found.result)
    stamp = now.isoformat(timespec="seconds")
    match found.kind:
        case "made":
            result = Path(found.result or "")
            if result_gone(found):
                aside = result_aside(conn, found)
                if aside is not None:
                    raise UndoError(
                        f"{result.name} is in quarantine already: {_WHY_ASIDE[aside]}, so "
                        "there's nothing to take away."
                    )
                raise UndoError(
                    f"{result.name} isn't there any more: it was moved or deleted outside Mado, "
                    "so there's nothing to take away."
                )
            try:
                aside = quarantine.set_aside(result, now)
            except MoveError as error:
                raise UndoError(str(error)) from None
            _update(conn, entry_id, aside=str(aside), aside_at=stamp, undone_at=stamp)
        case "replaced":
            if found.cleared_at is not None:
                raise UndoError(_gone(found))
            if not found.aside:
                raise UndoError(_NOTHING_ASIDE)
            _put_original_back(conn, quarantine, found, now)
        case "emptied":
            raise UndoError("What was emptied out of quarantine is gone for good.")
    return entry(conn, entry_id) or found


def result_gone(found: Entry) -> bool:
    """Whether the picture a line made isn't where it was any more: moved or deleted outside
    Mado (in File Explorer, say), its drive there. A picture moved within the library is
    followed there (mado/library.py, `follow_lines`), so it's never this."""
    if not found.result:
        return False
    result = Path(found.result)
    return not result.exists() and (not result.anchor or Path(result.anchor).exists())


def result_aside(conn: sqlite3.Connection, found: Entry) -> Literal["deleted", "aside"] | None:
    """How Mado itself set aside the picture a line made, when it did: deleted in the Library, or
    set aside from its duplicates. It waits in quarantine, and its own line puts it back."""
    if not found.result:
        return None
    match _comes_back(conn, Path(found.result)):
        case "deleted":
            return "deleted"
        case "aside":
            return "aside"
        case _:
            return None


_WHY_ASIDE = {"deleted": "you deleted it", "aside": "it was set aside from its duplicates"}


def _put_aside_back(
    conn: sqlite3.Connection, quarantine: Quarantine, found: Entry, now: datetime
) -> None:
    """A picture set aside from its group, back where it was. One a stop caught between its
    line and its move never left: its line is simply undone."""
    if found.cleared_at is not None:
        raise UndoError(_gone(found))
    if not found.aside or not found.original:
        raise UndoError(_NOTHING_ASIDE)
    aside_at, original = Path(found.aside), Path(found.original)
    for path in (aside_at, original):
        if path.anchor and not Path(path.anchor).exists():
            drive = PureWindowsPath(path).drive or path.anchor
            raise UndoError(
                f"{drive} isn't connected, so Mado can't put {found.name} back. Connect it, "
                "then try again."
            )
    if not aside_at.exists() and original.exists() and Path(aside_at.anchor).exists():
        _update(conn, found.id, aside=None, aside_at=None, undone_at=_stamp(now))
        return
    try:
        quarantine.put_back(aside_at, original)
    except MoveError as error:
        raise UndoError(str(error)) from None
    _update(conn, found.id, aside=None, aside_at=None, undone_at=_stamp(now))


def _put_deleted_back(
    conn: sqlite3.Connection, found: Entry, now: datetime, unit: Sequence[Entry] | None = None
) -> int:
    """A deleted picture back where it was, with the pictures deleted with it (a camera's RAW and
    its JPEG) and the files beside them, each checked first (its drive there, waiting in
    quarantine, every place free) and never over a file that has taken one since; all of them
    or none. The library knows each again by its number, as it was. One a stop caught between
    its line and its move never left: its line is simply undone. Says how many came back."""
    unit = list(unit) if unit is not None else _deleted_with(conn, found)
    if any(each.moving is not None for each in unit):
        raise UndoError("Mado is still deleting it. Try again in a moment.")
    for each in unit:
        if each.cleared_at is not None:
            raise UndoError(_gone(each))
        if not each.aside or not each.original:
            raise UndoError(_NOTHING_ASIDE)
    for each in unit:
        for path in (Path(each.aside or ""), Path(each.original or "")):
            if path.anchor and not Path(path.anchor).exists():
                drive = PureWindowsPath(path).drive or path.anchor
                raise UndoError(
                    f"{drive} isn't connected, so Mado can't put {found.name} back. Connect it, "
                    "then try again."
                )
    pairs: list[tuple[Path, Path]] = []
    for each in unit:
        aside, original = Path(each.aside or ""), Path(each.original or "")
        if not aside.exists():
            if _file(original) != (each.size, each.modified):  # another file, or none
                raise UndoError(
                    f"{each.name} isn't in quarantine any more: it was moved or deleted from "
                    "there, so Mado can't put it back."
                )
            # It never went (a stop between its line and its move): its line is simply undone,
            # what went beside it coming back with it.
        else:
            pairs.append((aside, original))
        pairs.extend(
            (Path(waits), original.parent / name)
            for name, waits in each.sidecars
            if Path(waits).exists()  # one never set aside (a stop) is where it was
        )
    names = [each.name for each in unit]
    for _there, back in pairs:
        if back.exists():
            raise UndoError(_place_taken(names, back.name))
    ids = [each.id for each in unit]
    with CHANGING:
        try:
            for folder in {back.parent for _there, back in pairs}:
                folder.mkdir(parents=True, exist_ok=True)  # a folder emptied and removed since
        except OSError as error:
            raise UndoError(
                f"Mado couldn't make the folder {found.name} was in again: "
                f"{error.strerror or error}. It's still in quarantine."
            ) from None
        with conn:
            conn.executemany("UPDATE history SET moving = 'back' WHERE id = ?", [(i,) for i in ids])
        try:
            move_together(pairs)
        except MovesError as error:
            if error.back:
                with conn:
                    conn.executemany(
                        "UPDATE history SET moving = NULL WHERE id = ?", [(i,) for i in ids]
                    )
            raise UndoError(_could_not_bring_back(found.name, error)) from None
        stamp = _stamp(now)
        with conn:
            for each in unit:
                _known_again(conn, each, stamp)
            conn.executemany(
                """UPDATE history SET undone_at = ?, aside = NULL, aside_at = NULL, moving = NULL
                   WHERE id = ?""",
                [(stamp, i) for i in ids],
            )
    for day in {there.parent for there, _back in pairs}:
        tidy_day(day)
    return len(unit)


def _put_shrunk_back(
    conn: sqlite3.Connection, quarantine: Quarantine, found: Entry, now: datetime
) -> None:
    """A shrunk picture's original back from quarantine, in its place, the files beside it named
    after it again. The new file goes into quarantine in its place, while it's still the file
    Mado wrote (by its size and time); changed since, it stays beside the original, which comes
    back as a picture of its own, and the line says so (`note`). Never over a file that has taken
    the original's place since, nor onto a name Mado's records keep for another picture; all of it
    or none. Where the new file goes is written on the line before anything moves, so a stop
    halfway is finished by `settle`."""
    if found.moving is not None:
        raise UndoError("Mado is still shrinking it. Try again in a moment.")
    if found.cleared_at is not None:
        raise UndoError(_gone(found))
    if not found.aside or not found.original or not found.result:
        raise UndoError(_NOTHING_ASIDE)
    aside, original, made = Path(found.aside), Path(found.original), Path(found.result)
    for path in (aside, original):
        if path.anchor and not Path(path.anchor).exists():
            drive = PureWindowsPath(path).drive or path.anchor
            raise UndoError(
                f"{drive} isn't connected, so Mado can't put {found.name} back. Connect it, "
                "then try again."
            )
    if not aside.exists():
        raise UndoError(
            f"{found.name} isn't in quarantine any more: it was moved or deleted from there, so "
            "Mado can't put it back."
        )
    if original.exists():
        raise UndoError(
            f"Another file named {original.name} is in its place now, so Mado left the original "
            "in quarantine. Move or rename that one, then put it back."
        )
    stale = holder(conn, original, found.picture_id)
    if stale is not None and (stale["gone_at"] is None or _comes_back(conn, original)):
        raise UndoError(
            f"Mado keeps the name {original.name} for another picture, which goes back to it, so "
            f"it left {found.name} in quarantine. Put that one back first, or let it be cleared "
            "out of quarantine."
        )
    if made.exists() and _in_the_queue(conn, made, found.picture_id):
        raise UndoError(
            f"{made.name} is waiting in the queue, so Mado left it as it is: put the original back "
            "once it's made."
        )
    ours = made.is_file() and _file(made) == (found.result_size, found.result_modified)
    folder = original.parent
    pairs: list[tuple[Path, Path]] = [(aside, original)]
    note: str | None = None
    away_to: Path | None = None
    if ours:
        if not movable(made):
            raise UndoError(
                f"{made.name} is open in another app, so Mado left {found.name} in quarantine. "
                "Close it there, then try again."
            )
        away_to = quarantine.place(made, now)
        pairs.append((made, away_to))
        for before, after in found.sidecars:  # named after the new file: named after it again
            if (folder / after).exists():
                if (folder / before).exists():
                    raise UndoError(
                        f"A file named {before} is there now, so Mado left {found.name} in "
                        "quarantine. Rename or move that one, then try again."
                    )
                pairs.append((folder / after, folder / before))
    elif made.exists():
        note = _stayed(made, found)
    else:
        note = f"{made.name} wasn't there any more, so Mado put {found.name} back by itself."
    with CHANGING:
        try:
            folder.mkdir(parents=True, exist_ok=True)  # a folder emptied and removed since
            if away_to is not None:
                away_to.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise UndoError(
                f"Mado couldn't make the folder {found.name} goes back to: "
                f"{error.strerror or error}. It's still in quarantine."
            ) from None
        with conn:
            conn.execute(
                "UPDATE history SET moving = 'back', result_aside = ? WHERE id = ?",
                (str(away_to) if away_to else None, found.id),
            )
        try:
            move_together(pairs)
        except MovesError as error:
            if error.back:
                with conn:
                    conn.execute(
                        "UPDATE history SET moving = NULL, result_aside = NULL WHERE id = ?",
                        (found.id,),
                    )
            raise UndoError(_could_not_bring_back(found.name, error)) from None
        try:
            with conn:
                if stale is not None:  # a record of a picture gone from that name: no file
                    conn.execute("DELETE FROM pictures WHERE id = ?", (stale["id"],))
                _shrunk_back(conn, found, now, away_to=away_to, note=note)
        except sqlite3.Error as error:  # its line still says it's moving back: settled later
            log.exception("Mado put %s back but couldn't note it", found.name)
            raise UndoError(
                f"Mado put {found.name} back but couldn't note it in its records ({error}): it "
                "sets them right as it next looks through your folders."
            ) from None
    tidy_day(aside.parent)


def _stayed(made: Path, found: Entry) -> str:
    return (
        f"{made.name} changed since Mado made it, so it stays beside {found.name}, which came "
        "back as a picture of its own."
    )


def _shrunk_back(
    conn: sqlite3.Connection,
    found: Entry,
    now: datetime,
    *,
    away_to: Path | None,
    note: str | None,
) -> None:
    """A shrunk picture's line undone and its record back with its original (unless its new file
    stayed, changed: the record stays with that), within the caller's transaction. The line is
    undone first, so the lines naming the file that follow it never take the line itself."""
    stamp = _stamp(now)
    conn.execute(
        """UPDATE history SET undone_at = ?, aside = ?, aside_at = ?, note = ?, moving = NULL,
                              result_aside = NULL WHERE id = ?""",
        (stamp, str(away_to) if away_to else None, stamp if away_to else None, note, found.id),
    )
    made = Path(found.result or "")
    if note is None or not made.exists():  # its record goes back to the original
        _shrunk_record(conn, found, made, Path(found.original or ""), back=True)


def shrunk_follows(conn: sqlite3.Connection, entry_id: int) -> None:
    """A shrunk picture's record follows it to its new file, within the caller's transaction,
    with the lines naming it."""
    found = entry(conn, entry_id)
    if found is not None and found.original and found.result:
        _shrunk_record(conn, found, Path(found.original), Path(found.result), back=False)


def _shrunk_record(
    conn: sqlite3.Connection, found: Entry, there: Path, to: Path, *, back: bool
) -> None:
    """A shrunk picture's record following its file, from `there` to `to`: to the new file as
    it's shrunk, back to the original as it's put back. Only the record still at `there` and
    not gone: another's (or one gone since) is left for a scan to set right."""
    if found.picture_id is None:
        return
    row = conn.execute(
        "SELECT path, gone_at FROM pictures WHERE id = ?", (found.picture_id,)
    ).fetchone()
    if row is None or row["gone_at"] is not None:
        return
    if str(row["path"]).casefold() != str(there).casefold():
        return
    if back:
        size, modified = found.size, found.modified
    else:
        size, modified = _file(to)
    if size is None or modified is None:
        return
    follow_shrunk(
        conn,
        found.picture_id,
        old=there,
        new=to,
        size=size,
        modified=modified,
        format_=format_of_name(to.name) or to.suffix[1:].upper(),
    )
    follow_lines(conn, there, to)


def _deleted_with(conn: sqlite3.Connection, found: Entry) -> list[Entry]:
    """A deleted line and the lines of the pictures deleted with it (its unit, as it went),
    still to put back."""
    if found.unit_id is None:
        return [found]
    rows = conn.execute(
        "SELECT * FROM history WHERE unit_id = ? AND kind = 'deleted' ORDER BY id",
        (found.unit_id,),
    ).fetchall()
    return _together_from(found, [_entry(row) for row in rows])


def _together_from(found: Entry, lines: Sequence[Entry]) -> list[Entry]:
    """`found` and the deleted lines among `lines` deleted with it, still to put back."""
    if found.unit_id is None:
        return [found]
    return [found] + [
        each
        for each in lines
        if each.kind == "deleted"
        and each.id != found.id
        and each.undone_at is None
        and each.unit_id == found.unit_id
    ]


def _known_again(conn: sqlite3.Connection, line: Entry, stamp: str) -> bool:
    """The library knows a picture put back again, by its number, as it was when it was deleted
    (its favourite, History, search's words and vectors, its edits all its own still), within the
    caller's transaction. False when its record went or changed since (its folder taken out, a
    file found in its place meanwhile): a scan reads it then."""
    if line.picture_id is None:
        return False
    row = conn.execute(
        "SELECT path, size, modified, gone_at FROM pictures WHERE id = ?", (line.picture_id,)
    ).fetchone()
    if row is None or row["gone_at"] is None:
        return False
    if str(row["path"]).casefold() != (line.original or "").casefold():
        return False
    if (row["size"], row["modified"]) != (line.size, line.modified):
        return False
    conn.execute(
        "UPDATE pictures SET gone_at = NULL, seen_at = ? WHERE id = ?", (stamp, line.picture_id)
    )
    return True


def unknown_again(conn: sqlite3.Connection, entry_ids: Sequence[int]) -> bool:
    """Whether a deleted picture put back has no record the library knows again (its folder taken
    out and added since, say): a scan finds it."""
    for each in entry_ids:
        row = conn.execute(
            """SELECT p.gone_at, p.id FROM history AS h
               LEFT JOIN pictures AS p ON p.id = h.picture_id
               WHERE h.id = ? AND h.kind = 'deleted' AND h.undone_at IS NOT NULL""",
            (each,),
        ).fetchone()
        if row is not None and (row["id"] is None or row["gone_at"] is not None):
            return True
    return False


def _place_taken(names: Sequence[str], taken_by: str) -> str:
    """Why deleted pictures (a unit's, `names`) stayed in quarantine: a file has one's name since,
    or the name of a file that goes back beside them."""
    them = " and ".join(names)
    it = "it" if len(names) == 1 else "them"
    if any(taken_by.casefold() == name.casefold() for name in names):
        kept = "the one you deleted" if len(names) == 1 else them
        return (
            f"Another file named {taken_by} is in its place now, so Mado left {kept} in "
            f"quarantine. Move or rename that one, then put {it} back."
        )
    return (
        f"A file named {taken_by} is where a file beside {them} goes back, so Mado left {it} in "
        f"quarantine. Move or rename that one, then put {it} back."
    )


def _could_not_bring_back(name: str, error: MovesError) -> str:
    said = error.error.strerror or str(error.error)
    if in_use(error.error):
        return (
            f"{error.source.name} is open in another app, so Mado left {name} in quarantine. "
            "Close it there, then try again."
        )
    if taken(error.error):
        return _place_taken([name], error.target.name)
    if denied(error.error):
        return (
            f"Windows doesn't let Mado put pictures back in {error.target.parent}, so {name} is "
            "still in quarantine."
        )
    if not error.back:
        return (
            f"Mado couldn't put {name} back ({said}), and some of the files that go with it "
            "stayed where they went: Mado sees to them as it next starts."
        )
    return f"Mado couldn't put {name} back: {said}. It's still in quarantine."


def _put_names_back(conn: sqlite3.Connection, found: Entry, now: datetime) -> int:
    """A renamed picture's name back, with the pictures renamed with it (a camera's RAW and its
    JPEG: one name, so they go back together) and the files beside them that went with them:
    each checked first (its drive there, the picture where its line says and the same picture,
    not in the queue, every old name free) and never over a file that has taken one since; all
    of them or none. Says how many pictures got their names back."""
    unit = _renamed_with(conn, found)
    if any(each.moving is not None or not each.original or not each.result for each in unit):
        raise UndoError("Mado is still renaming it. Try again in a moment.")
    old = Path(found.original or "")
    if old.anchor and not Path(old.anchor).exists():
        drive = PureWindowsPath(old).drive or old.anchor
        raise UndoError(
            f"{drive} isn't connected, so Mado can't put {found.name}'s name back. Connect it, "
            "then try again."
        )
    checked = [_checked(conn, each) for each in unit]
    pairs = [pair for each in checked for pair in each.pairs]
    for there, back in pairs:
        if back.exists():
            raise UndoError(
                f"A file named {back.name} is there now, so Mado left {there.name} as it is. "
                "Rename or move that one, then try again."
            )
    with CHANGING:
        ids = [each.id for each in unit]
        with conn:
            conn.executemany("UPDATE history SET moving = 'back' WHERE id = ?", [(i,) for i in ids])
        try:
            rename_together(pairs)
        except MovesError as error:
            if error.back:
                with conn:
                    conn.executemany(
                        "UPDATE history SET moving = NULL WHERE id = ?", [(i,) for i in ids]
                    )
            raise UndoError(_could_not_put_back(Path(found.result or ""), error)) from None
        with conn:
            for each in checked:
                if each.stale is not None:  # a record of a picture gone from that name: no file
                    conn.execute("DELETE FROM pictures WHERE id = ?", (each.stale,))
                follow_file(conn, each.new, each.old)
                follow_lines(conn, each.new, each.old)
            conn.executemany(
                "UPDATE history SET undone_at = ?, moving = NULL WHERE id = ?",
                [(_stamp(now), i) for i in ids],
            )
    return len(unit)


@dataclass(frozen=True)
class _Back:
    """A renamed picture checked to get its name back: its files' names now and before (the
    picture first), and the record of a picture gone from its old name, to forget."""

    id: int
    old: Path
    new: Path
    pairs: tuple[tuple[Path, Path], ...]
    stale: int | None


def _renamed_with(conn: sqlite3.Connection, found: Entry) -> list[Entry]:
    """A renamed line and the lines of the pictures renamed with it, still to put back: one
    change, one folder, one name before the extension."""
    if found.change_id is None or not found.original:
        return [found]
    old = PureWindowsPath(found.original)
    folder, stem = str(old.parent).casefold(), old.stem.casefold()
    return [found] + [
        each
        for each in of_change(conn, found.change_id)
        if each.kind == "renamed"
        and each.id != found.id
        and each.undone_at is None
        and each.original
        and str(PureWindowsPath(each.original).parent).casefold() == folder
        and PureWindowsPath(each.original).stem.casefold() == stem
    ]


def _checked(conn: sqlite3.Connection, found: Entry) -> _Back:
    """A renamed picture, checked before its name goes back. Raises UndoError."""
    old, new = Path(found.original or ""), Path(found.result or "")
    if not new.exists():
        raise UndoError(_not_there(conn, found, new))
    record = conn.execute(
        "SELECT id, found_at, gone_at FROM pictures WHERE path = ?", (str(new),)
    ).fetchone()
    if not _renamed_one(found, new, record):
        raise UndoError(
            f"{new.name} isn't the picture Mado renamed: that one was moved or deleted since, and "
            "another has its name now. Mado left it as it is."
        )
    if _in_the_queue(conn, new, record["id"] if record is not None else None):
        raise UndoError(
            f"{new.name} is waiting in the queue, so Mado left its name as it is: put its name "
            "back once it's made."
        )
    folder = old.parent
    beside = tuple(
        (folder / after, folder / before)
        for before, after in found.sidecars
        if (folder / after).exists()  # one taken away since stays away
    )
    stale = holder(conn, old, record["id"] if record is not None else None)
    waiting = _comes_back(conn, old) if stale is not None else None
    if stale is not None and (stale["gone_at"] is None or waiting):
        whose = (
            "a picture you deleted"
            if waiting == "deleted"
            else "a picture set aside from its duplicates"
        )
        raise UndoError(
            f"Mado keeps the name {old.name} for {whose}, which goes back to it, so it left "
            f"{new.name} as it is. Put that one back first, or let it be cleared out of "
            "quarantine."
        )
    return _Back(found.id, old, new, ((new, old), *beside), stale["id"] if stale else None)


def _renamed_one(found: Entry, new: Path, record: sqlite3.Row | None) -> bool:
    """Whether the file at a renamed line's new name is the picture it renamed: the file itself,
    by its size and time as it was renamed (however its record went and came back since: set
    aside and put back, its folder taken out of the library and added again); else, as an app
    may have written it since, its record by its number, there since before the rename (a record
    found again after it went is another file's now). With neither, there's none to tell by."""
    if found.size is not None and _file(new) == (found.size, found.modified):
        return True
    if record is None or found.picture_id is None:
        return True
    if record["id"] != found.picture_id or record["gone_at"] is not None:
        return False
    try:  # History keeps whole seconds: a record found in the rename's second was there before
        there = datetime.fromisoformat(record["found_at"]).replace(microsecond=0)
        return there <= datetime.fromisoformat(found.at)
    except TypeError, ValueError:  # a time it can't compare: its number says enough
        return True


def _in_the_queue(conn: sqlite3.Connection, path: Path, picture_id: int | None) -> bool:
    """Whether the queue waits to make (or is making) a picture: it finds its file by its path."""
    found = conn.execute(
        """SELECT 1 FROM jobs WHERE state IN ('queued', 'running')
           AND (source = ? COLLATE NOCASE OR picture_id IS ?) LIMIT 1""",
        (str(path), picture_id if picture_id is not None else -1),
    ).fetchone()
    return found is not None


def _comes_back(conn: sqlite3.Connection, path: Path) -> str | None:
    """The kind of line ('aside': set aside from its duplicates; 'deleted') of a picture waiting
    in quarantine to go back to `path`, if one is."""
    found = conn.execute(
        """SELECT kind FROM history WHERE kind IN ('aside', 'deleted') AND undone_at IS NULL
           AND cleared_at IS NULL AND aside IS NOT NULL AND original = ? COLLATE NOCASE LIMIT 1""",
        (str(path),),
    ).fetchone()
    return str(found["kind"]) if found is not None else None


def _not_there(conn: sqlite3.Connection, found: Entry, new: Path) -> str:
    """Why a renamed picture isn't where its line says: renamed again since (that's put back
    first), or moved or deleted outside Mado."""
    newer = conn.execute(
        """SELECT 1 FROM history WHERE id > ? AND kind = 'renamed' AND undone_at IS NULL
           AND original = ? COLLATE NOCASE""",
        (found.id, str(new)),
    ).fetchone()
    if newer is not None:
        return (
            f"{new.name} was renamed again since. Put that name back first: History puts a "
            "picture's names back newest first."
        )
    return (
        f"{new.name} isn't there any more: it was moved, renamed or deleted since, so Mado can't "
        "put its name back."
    )


def _could_not_put_back(new: Path, error: MovesError) -> str:
    name = error.source.name
    if in_use(error.error):
        return (
            f"{name} is open in another app, so Mado left {new.name} as it is. Close it there, "
            "then try again."
        )
    if taken(error.error):
        return (
            f"A file named {error.target.name} is there now, so Mado left {new.name} as it is. "
            "Rename or move that one, then try again."
        )
    if denied(error.error):
        return f"Windows doesn't let Mado change names in {new.parent}, so {new.name} is as it was."
    said = error.error.strerror or str(error.error)
    if not error.back:
        return (
            f"Mado couldn't put {name}'s name back ({said}), and some of the files beside it "
            "kept their old names: Mado sees to them as it next starts."
        )
    return f"Mado couldn't put {name}'s name back: {said}. {new.name} is as it was."


def _stamp(now: datetime) -> str:
    return now.isoformat(timespec="seconds")


def redo(conn: sqlite3.Connection, quarantine: Quarantine, entry_id: int, now: datetime) -> Entry:
    """Undoes an undo: puts a new picture that was taken away back where it was, or replaces
    an original put back again (the original going into quarantine once more). Raises
    UndoError."""
    with MOVES:
        return _redo(conn, quarantine, entry_id, now)


def _redo(conn: sqlite3.Connection, quarantine: Quarantine, entry_id: int, now: datetime) -> Entry:
    found = entry(conn, entry_id)
    if found is None:
        raise UndoError("History has no such line any more.")
    if (
        found.kind in ("emptied", "aside", "renamed", "deleted", "shrunk")
        or found.undone_at is None
        or not found.aside
        or not found.result
        or not found.original
    ):
        raise UndoError("There's nothing to put back for that line.")
    if found.cleared_at is not None:
        raise UndoError(_gone(found))
    if found.kind == "made":
        try:
            quarantine.put_back(Path(found.aside), Path(found.result))
        except MoveError as error:
            raise UndoError(str(error)) from None
        _update(conn, entry_id, aside=None, aside_at=None, undone_at=None)
        return entry(conn, entry_id) or found
    _first_newer(conn, found, found.original)
    _swapped(conn, quarantine, found, Path(found.original), Path(found.result), None, now)
    return entry(conn, entry_id) or found


def of_batch(conn: sqlite3.Connection, batch_id: int, limit: int = -1) -> list[Entry]:
    """A batch's lines, newest first; the newest `limit` of them, when it's given."""
    return [
        _entry(row)
        for row in conn.execute(
            """SELECT h.*, j.batch_id FROM history AS h JOIN jobs AS j ON j.id = h.job_id
               WHERE j.batch_id = ? ORDER BY h.id DESC LIMIT ?""",
            (batch_id, limit),
        )
    ]


def undo_batch(
    conn: sqlite3.Connection, quarantine: Quarantine, batch_id: int, now: datetime
) -> tuple[int, list[str]]:
    """Undoes every line of a batch that can be, newest first: its new pictures taken away, or
    its originals put back. Says how many were, and why any couldn't be."""
    done, problems = 0, list[str]()
    for line in of_batch(conn, batch_id):
        if line.undone_at is not None or not _can_undo(line):
            continue
        try:
            undo(conn, quarantine, line.id, now)
        except UndoError as error:
            problems.append(f"{line.name}: {error}")
            continue
        done += 1
    return done, problems


def redo_batch(
    conn: sqlite3.Connection, quarantine: Quarantine, batch_id: int, now: datetime
) -> tuple[int, list[str]]:
    """Undoes a batch's undo, oldest first: its new pictures put back, or its originals replaced
    again. Says how many were, and why any couldn't be."""
    done, problems = 0, list[str]()
    for line in reversed(of_batch(conn, batch_id)):
        if line.undone_at is None or not line.aside or line.cleared_at is not None:
            continue
        try:
            redo(conn, quarantine, line.id, now)
        except UndoError as error:
            problems.append(f"{line.name}: {error}")
            continue
        done += 1
    return done, problems


def of_review(conn: sqlite3.Connection, review_id: int, limit: int = -1) -> list[Entry]:
    """A review's lines, newest first; the newest `limit` of them, when it's given."""
    return [
        _entry(row)
        for row in conn.execute(
            "SELECT * FROM history WHERE review_id = ? ORDER BY id DESC LIMIT ?",
            (review_id, limit),
        )
    ]


def undo_review(
    conn: sqlite3.Connection, quarantine: Quarantine, review_id: int, now: datetime
) -> tuple[int, list[str]]:
    """Puts back every picture a review set aside that can be, newest first. Says how many
    were, and why any couldn't be."""
    done, problems = 0, list[str]()
    for line in of_review(conn, review_id):
        if line.undone_at is not None or not _can_undo(line):
            continue
        try:
            undo(conn, quarantine, line.id, now)
        except UndoError as error:
            problems.append(f"{line.name}: {error}")
            continue
        done += 1
    return done, problems


def of_change(conn: sqlite3.Connection, change_id: int, limit: int = -1) -> list[Entry]:
    """A change's lines, newest first; the newest `limit` of them, when it's given."""
    return [
        _entry(row)
        for row in conn.execute(
            "SELECT * FROM history WHERE change_id = ? ORDER BY id DESC LIMIT ?",
            (change_id, limit),
        )
    ]


def undo_change(
    conn: sqlite3.Connection, quarantine: Quarantine, change_id: int, now: datetime
) -> tuple[int, list[str]]:
    """Puts back every picture of a change that can be, newest first (a renamed picture's name,
    with the pictures renamed with it). Says how many were, and why any couldn't be, by each
    picture's name now."""
    done, problems = 0, list[str]()
    tried: set[int] = set()  # lines put back (or not) with a picture renamed with them
    lines = of_change(conn, change_id)
    deleted: dict[int, list[Entry]] = {}  # the deleted lines of each unit, at once
    for each in lines:
        if each.kind == "deleted" and each.undone_at is None and each.unit_id is not None:
            deleted.setdefault(each.unit_id, []).append(each)
    for line in lines:
        if line.id in tried or line.undone_at is not None or not _can_undo(line):
            continue
        try:
            with MOVES:
                if line.kind == "renamed":
                    tried.update(each.id for each in _renamed_with(conn, line))
                    done += _put_names_back(conn, line, now)
                elif line.kind == "deleted":
                    unit = _together_from(line, deleted.get(line.unit_id or -1, []))
                    tried.update(each.id for each in unit)
                    done += _put_deleted_back(conn, line, now, unit)
                else:
                    _undo(conn, quarantine, line.id, now)
                    done += 1
        except UndoError as error:
            shown = PureWindowsPath(line.result).name if line.result else line.name
            problems.append(f"{shown}: {error}")
    return done, problems


def _can_undo(line: Entry) -> bool:
    if line.kind == "made":
        return line.result is not None
    if line.kind == "renamed":
        return line.moving is None and line.result is not None
    if line.kind in ("deleted", "shrunk") and line.moving is not None:
        return False
    return (
        line.kind in ("replaced", "aside", "deleted", "shrunk")
        and line.aside is not None
        and line.cleared_at is None
    )


def clear(conn: sqlite3.Connection, *, keep: timedelta | None, now: datetime) -> int:
    """Forgets the lines older than `keep` (None: all of them), except those whose picture still
    waits in quarantine, so it can be put back, and those whose files are moving now. Pictures
    never change. Returns how many went."""
    rows = conn.execute(
        """SELECT id, at FROM history
           WHERE (aside IS NULL OR cleared_at IS NOT NULL) AND moving IS NULL"""
    ).fetchall()
    cutoff = now - keep if keep is not None else None
    gone = [row["id"] for row in rows if cutoff is None or _before(row["at"], cutoff)]
    with conn:
        conn.executemany("DELETE FROM history WHERE id = ?", [(each,) for each in gone])
        conn.execute(  # a change with no line left goes with them
            """DELETE FROM changes WHERE state <> 'running'
               AND id NOT IN (SELECT change_id FROM history WHERE change_id IS NOT NULL)"""
        )
    return len(gone)


def settle(conn: sqlite3.Connection, now: datetime) -> int:
    """Lines whose files were moving when Mado stopped (a crash, a power cut, a drive pulled out
    halfway), each settled by what's on the disk now, so the library never takes a renamed
    picture for one gone and another found: a rename whose picture went is finished, the files
    beside it following where their names are free, its record following and its line keeping
    exactly the files that went; one whose picture didn't go is forgotten, any file beside it
    that went coming back; pictures renamed together (a RAW and its JPEG) finished together. A put
    back likewise. One on a drive that isn't connected waits for it, and one whose records can't
    follow now is left to try again, never stopping what comes after (a scan, the engine
    starting). Returns how many were settled."""
    settled = 0
    with MOVES, CHANGING:
        rows = conn.execute("SELECT * FROM history WHERE moving IS NOT NULL ORDER BY id").fetchall()
        lines = [_entry(row) for row in rows]
        _together(lines)
        _gone_together(lines)
        for found in lines:
            try:
                if found.kind == "renamed":
                    settled += _settle_renamed(conn, found, now)
                    continue
                if found.kind == "deleted":
                    settled += _settle_deleted(conn, found, now)
                    continue
                if found.kind == "shrunk":
                    settled += _settle_shrunk(conn, found, now)
                    continue
                with conn:  # no other line's files move yet: nothing to settle but the mark
                    conn.execute("UPDATE history SET moving = NULL WHERE id = ?", (found.id,))
                settled += 1
            except Exception:  # one line never stops the rest, a scan, or the engine starting
                log.exception("Mado couldn't settle line %d of History yet", found.id)
    return settled


def _together(lines: Sequence[Entry]) -> None:
    """Pictures renamed together (one change, one folder, one name before the extension) of which
    a stop let one go and not another: the rest go too, where their names are free, so a RAW and
    its JPEG keep one name."""
    units: dict[tuple[int | None, str, str], list[Entry]] = {}
    for each in lines:
        if each.kind == "renamed" and each.moving == "forth" and each.original and each.result:
            old = PureWindowsPath(each.original)
            key = (each.change_id, str(old.parent).casefold(), old.stem.casefold())
            units.setdefault(key, []).append(each)
    for unit in units.values():
        paths = [(Path(each.original or ""), Path(each.result or "")) for each in unit]
        if len(unit) < 2 or not any(new.exists() and not old.exists() for old, new in paths):
            continue
        for old, new in paths:
            if old.exists() and not new.exists():
                with suppress(OSError):  # it stays as it is, and its line is forgotten
                    old.rename(new)


def _gone_together(lines: Sequence[Entry]) -> None:
    """Pictures deleted together (one unit, as their lines say) of which a stop let one go and not
    another: the rest go too, where their places are free, so a RAW and its JPEG deleted together
    stay together."""
    units: dict[int, list[Entry]] = {}
    for each in lines:
        if (
            each.kind == "deleted"
            and each.moving == "forth"
            and each.original
            and each.aside
            and each.unit_id is not None
        ):
            units.setdefault(each.unit_id, []).append(each)
    for unit in units.values():
        paths = [(Path(each.original or ""), Path(each.aside or "")) for each in unit]
        if len(unit) < 2 or not any(aside.exists() and not old.exists() for old, aside in paths):
            continue
        for old, aside in paths:
            if old.exists() and not aside.exists():
                with suppress(MovesError):  # it stays where it is, and its line is forgotten
                    move_together([(old, aside)])


def _settle_deleted(conn: sqlite3.Connection, found: Entry, now: datetime) -> bool:
    """A deleted picture whose files were moving when Mado stopped, settled by where it is: gone
    into quarantine, the files beside it follow and the library forgets it; still where it was,
    what went comes back and its line is forgotten. A put back likewise, the other way."""
    original, aside = Path(found.original or ""), Path(found.aside or "")
    for path in (original, aside):
        if path.anchor and not Path(path.anchor).exists():
            return False  # its drive isn't connected: settled once it is
    _drop_copy(original, aside)
    for name, waits in found.sidecars:
        _drop_copy(original.parent / name, Path(waits))
    folder = original.parent
    went = aside.exists() and not original.exists()
    stamp = _stamp(now)
    if found.moving == "forth" and went:
        _follow(folder, found.sidecars, away=True)
        kept = [[name, waits] for name, waits in found.sidecars if Path(waits).exists()]
        with conn:
            if found.picture_id is not None:
                conn.execute(
                    "UPDATE pictures SET gone_at = ? WHERE id = ? AND path = ? COLLATE NOCASE",
                    (stamp, found.picture_id, str(original)),
                )
            conn.execute(
                "UPDATE history SET sidecars = ?, moving = NULL WHERE id = ?",
                (json.dumps(kept), found.id),
            )
    elif found.moving == "forth":
        _follow(folder, found.sidecars, away=False)
        with conn:
            conn.execute("DELETE FROM history WHERE id = ?", (found.id,))
    elif original.exists() and not aside.exists():
        _follow(folder, found.sidecars, away=False)
        with conn:
            _known_again(conn, found, stamp)
            conn.execute(
                """UPDATE history SET undone_at = ?, aside = NULL, aside_at = NULL, moving = NULL
                   WHERE id = ?""",
                (stamp, found.id),
            )
    else:
        _follow(folder, found.sidecars, away=True)
        with conn:
            conn.execute("UPDATE history SET moving = NULL WHERE id = ?", (found.id,))
    return True


def _settle_shrunk(conn: sqlite3.Connection, found: Entry, now: datetime) -> bool:
    """A shrunk picture whose files were moving when Mado stopped, settled by where they are,
    each file known by its size and time: the original in quarantine and its new file written and
    checked (in place, or on its way under its own name), the new file takes its place and the
    library follows; anything else, the original comes back and Mado's own new file on its way
    goes, its line forgotten. A put back likewise, finished: the new file into quarantine where
    its line says, while it's still Mado's. False when it waits (a drive away, a file in use)."""
    if not found.original or not found.result or not found.aside:
        with conn:  # nothing to settle by: the line goes, the files stay as they are
            conn.execute("DELETE FROM history WHERE id = ? AND undone_at IS NULL", (found.id,))
            conn.execute("UPDATE history SET moving = NULL WHERE id = ?", (found.id,))
        return True
    original, made, aside = Path(found.original), Path(found.result), Path(found.aside)
    for path in (original, aside):
        if path.anchor and not Path(path.anchor).exists():
            return False  # its drive isn't connected: settled once it is
    _drop_copy(original, aside)
    folder = original.parent
    partial = made.with_name(made.name + PARTIAL)

    def written(path: Path) -> bool:
        return path.is_file() and _file(path) == (found.result_size, found.result_modified)

    try:
        if found.moving == "forth":
            went = aside.exists() and not original.exists()
            if went and not made.exists() and found.result_size is not None and written(partial):
                partial.rename(made)  # written and checked: it takes its place
            if went and written(made):
                _match(folder, found.sidecars, forth=True)
                with conn:
                    _shrunk_record(conn, found, original, made, back=False)
                    conn.execute("UPDATE history SET moving = NULL WHERE id = ?", (found.id,))
                return True
            if went:  # its new file never came whole: the original goes back
                move_together([(aside, original)])
            partial.unlink(missing_ok=True)  # Mado's own new file on its way, never checked
            _match(folder, found.sidecars, forth=False)
            with conn:
                conn.execute("DELETE FROM history WHERE id = ?", (found.id,))
            return True
        planned = Path(found.result_aside) if found.result_aside else None
        if original.exists() and not aside.exists():  # put back: the original came back
            if planned is not None and written(made):
                planned.parent.mkdir(parents=True, exist_ok=True)
                move_together([(made, planned)])
            away = planned is not None and written(planned)
            note = None if away or not made.exists() else _stayed(made, found)
            if note is None:
                _match(folder, found.sidecars, forth=False)
            with conn:
                _shrunk_back(conn, found, now, away_to=planned if away else None, note=note)
            return True
        if planned is not None and written(planned) and not made.exists():
            move_together([(planned, made)])  # it went before its original came back: it returns
        with conn:  # put back, but nothing stayed moved: it stays shrunk
            conn.execute(
                "UPDATE history SET moving = NULL, result_aside = NULL WHERE id = ?", (found.id,)
            )
        return True
    except MovesError:
        log.warning("Mado couldn't settle %s yet: it tries again", found.name)
        return False


def _drop_copy(there: Path, waits: Path) -> None:
    """A file a stop caught in both places (copied onto another drive, its original not yet
    removed): the copy in quarantine goes, the same size as the file in its place, and only
    from a day's folder of a Mado quarantine."""
    try:
        if not there.is_file() or not waits.is_file():
            return
        if there.stat().st_size != waits.stat().st_size or there.samefile(waits):
            return
    except OSError:
        return
    if not in_quarantine(waits, waits.parent.parent) or waits.parent.parent.name != QUARANTINE:
        return
    with suppress(OSError):
        waits.unlink()


def _follow(folder: Path, sidecars: Sequence[tuple[str, str]], *, away: bool) -> None:
    """The files beside a deleted picture whose move was cut short, following it: into
    quarantine, or back beside it, each only where its place is free."""
    for name, waits in sidecars:
        source, target = (folder / name, Path(waits)) if away else (Path(waits), folder / name)
        if source.exists() and not target.exists():
            with suppress(MovesError):  # it stays as it is
                move_together([(source, target)])


def _settle_renamed(conn: sqlite3.Connection, found: Entry, now: datetime) -> bool:
    old, new = Path(found.original or ""), Path(found.result or "")
    if old.anchor and not Path(old.anchor).exists():
        return False  # its drive isn't connected: settled once it is
    if found.picture_id is not None:
        record = conn.execute(
            "SELECT size, modified FROM pictures WHERE id = ?", (found.picture_id,)
        ).fetchone()
    else:
        record = conn.execute(
            "SELECT size, modified FROM pictures WHERE path = ?",
            (str(old) if found.moving == "forth" else str(new),),
        ).fetchone()
    at_new, at_old = _ours(new, record), _ours(old, record)
    if not at_new and not at_old:  # changed since, or gone: by its names alone
        at_new = new.exists()
        at_old = not at_new and old.exists()
    folder = old.parent
    if found.moving == "forth" and at_new:
        _match(folder, found.sidecars, forth=True)
        went = [
            [before, after]
            for before, after in found.sidecars
            if (folder / after).exists() and not (folder / before).exists()
        ]
        with conn:
            follow_file(conn, old, new)
            follow_lines(conn, old, new)
            conn.execute(
                "UPDATE history SET sidecars = ?, moving = NULL WHERE id = ?",
                (json.dumps(went), found.id),
            )
    elif found.moving == "forth":
        _match(folder, found.sidecars, forth=False)
        with conn:
            conn.execute("DELETE FROM history WHERE id = ?", (found.id,))
    elif at_old:
        _match(folder, found.sidecars, forth=False)
        with conn:
            follow_file(conn, new, old)
            follow_lines(conn, new, old)
            conn.execute(
                "UPDATE history SET undone_at = ?, moving = NULL WHERE id = ?",
                (_stamp(now), found.id),
            )
    else:
        _match(folder, found.sidecars, forth=True)
        with conn:
            conn.execute("UPDATE history SET moving = NULL WHERE id = ?", (found.id,))
    return True


def _ours(path: Path, record: sqlite3.Row | None) -> bool:
    """Whether the file at `path` is the picture its record knows, by its size and time."""
    try:
        stat = path.stat()
    except OSError:
        return False
    if record is None:
        return True
    return (stat.st_size, stat.st_mtime_ns) == (record["size"], record["modified"])


def _match(folder: Path, pairs: Sequence[tuple[str, str]], *, forth: bool) -> None:
    """The files beside a picture whose move was cut short, named to match it: their new names,
    or their old ones, each only where the name is free."""
    for before, after in pairs:
        source, target = (before, after) if forth else (after, before)
        if (folder / source).exists() and not (folder / target).exists():
            with suppress(OSError):  # it stays as it is: its line says so
                (folder / source).rename(folder / target)


def _put_original_back(
    conn: sqlite3.Connection, quarantine: Quarantine, found: Entry, now: datetime
) -> None:
    original, result = Path(found.original or ""), Path(found.result or "")
    stamp = now.isoformat(timespec="seconds")
    _swapped(conn, quarantine, found, result, original, stamp, now)


def _swapped(
    conn: sqlite3.Connection,
    quarantine: Quarantine,
    found: Entry,
    there: Path,
    back_to: Path,
    undone_at: str | None,
    now: datetime,
) -> None:
    """A replaced line's two pictures swapped: the one at `there` into quarantine (when it's
    still there), the one waiting there for the line back at `back_to`."""
    set_aside: Path | None = None
    try:
        if there.exists():
            set_aside = quarantine.set_aside(there, now)
        quarantine.put_back(Path(found.aside or ""), back_to)
    except MoveError as error:
        if set_aside is not None:  # the picture set aside goes back where it was
            with suppress(MoveError):  # else it waits in quarantine, the line as it was
                quarantine.put_back(set_aside, there)
        raise UndoError(str(error)) from None
    stamp = now.isoformat(timespec="seconds")
    _update(
        conn,
        found.id,
        aside=str(set_aside) if set_aside else None,
        aside_at=stamp if set_aside else None,
        undone_at=undone_at,
    )


def _first_newer(conn: sqlite3.Connection, found: Entry, moving: str | None) -> None:
    """Raises UndoError when a newer line, not undone, replaced the picture at `moving`, which
    undoing (or redoing) `found` would move: that one is undone first."""
    if not moving:
        return
    key = moving.casefold()
    for row in conn.execute(
        "SELECT name, original FROM history"
        " WHERE id > ? AND kind = 'replaced' AND undone_at IS NULL ORDER BY id",
        (found.id,),
    ):
        if row["original"] and str(row["original"]).casefold() == key:
            raise UndoError(
                f"{row['name']} was replaced again since. Put that back first: History "
                "undoes a picture's changes newest first."
            )


_NOTHING_ASIDE = "Mado has nothing set aside for it any more, so it can't be put back."


def _gone(found: Entry) -> str:
    when = (found.cleared_at or "")[:10]
    on = f" on {when}" if when else ""
    if found.cleared_by == "owner":
        return f"You emptied it out of quarantine{on}, so it can't be put back."
    return f"It was cleared out of quarantine{on}, after its days were up, so it can't be put back."


def _insert(
    conn: sqlite3.Connection,
    now: datetime,
    kind: Kind,
    job_id: int | None,
    name: str,
    # its size's, its look's, its edits', its fixes', its depth tools' and restoring's words
    made: tuple[str | None, str | None, str | None, str | None, str | None, str | None],
    original: Path,
    result: Path,
    aside: Path | None,
) -> int:
    stamp = now.isoformat(timespec="seconds")
    with conn:
        row = conn.execute(
            """INSERT INTO history (at, kind, job_id, name, made_for, look, edit, fix, depth,
                                    restore, original, result, aside, aside_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id""",
            (
                stamp,
                kind,
                job_id,
                name,
                made[0],
                made[1],
                made[2],
                made[3],
                made[4],
                made[5],
                str(original),
                str(result),
                str(aside) if aside else None,
                stamp if aside else None,
            ),
        ).fetchone()
    entry_id: int = row["id"]
    return entry_id


def _update(
    conn: sqlite3.Connection,
    entry_id: int,
    *,
    aside: str | None,
    aside_at: str | None,
    undone_at: str | None,
) -> None:
    with conn:
        conn.execute(
            "UPDATE history SET aside = ?, aside_at = ?, cleared_at = NULL, cleared_by = NULL,"
            " undone_at = ?"
            " WHERE id = ?",
            (aside, aside_at, undone_at, entry_id),
        )


def _entry(row: sqlite3.Row) -> Entry:
    return Entry(
        id=row["id"],
        at=row["at"],
        kind=row["kind"],
        name=row["name"],
        made_for=row["made_for"],
        original=row["original"],
        result=row["result"],
        aside=row["aside"],
        aside_at=row["aside_at"],
        cleared_at=row["cleared_at"],
        cleared_by=row["cleared_by"],
        undone_at=row["undone_at"],
        bytes=row["bytes"],
        look=row["look"],
        batch_id=row["batch_id"] if "batch_id" in row.keys() else None,  # noqa: SIM118 - a Row's
        kept=row["kept"],
        review_id=row["review_id"],
        edit=row["edit"],
        fix=row["fix"],
        depth=row["depth"],
        restore=row["restore"],
        change_id=row["change_id"],
        sidecars=_pairs(row["sidecars"]),
        moving=row["moving"],
        picture_id=row["picture_id"],
        unit_id=row["unit_id"] if "unit_id" in row.keys() else None,  # noqa: SIM118 - a Row's
        size=row["size"],
        modified=row["modified"],
        result_size=row["result_size"] if "result_size" in row.keys() else None,  # noqa: SIM118
        result_modified=row["result_modified"] if "result_modified" in row.keys() else None,  # noqa: SIM118
        note=row["note"] if "note" in row.keys() else None,  # noqa: SIM118 - a Row's
        result_aside=row["result_aside"] if "result_aside" in row.keys() else None,  # noqa: SIM118
    )


def _pairs(kept: str | None) -> tuple[tuple[str, str], ...]:
    """A line's files beside it, as kept: their names before and after."""
    try:
        found: object = json.loads(kept or "[]")
    except ValueError:
        return ()
    pairs: list[tuple[str, str]] = []
    for each in cast("list[object]", found) if isinstance(found, list) else []:
        pair = cast("list[object]", each) if isinstance(each, list) else []
        if len(pair) == 2 and isinstance(pair[0], str) and isinstance(pair[1], str):
            pairs.append((pair[0], pair[1]))
    return tuple(pairs)


def _names(found: Entry, words: list[str]) -> bool:
    """Whether a line names every word: its picture, what it was made for or with, or a
    folder."""
    if not words:
        return True
    text = " ".join(
        part
        for part in (
            found.name,
            found.made_for,
            found.look,
            found.edit,
            found.restore,
            found.fix,
            found.depth,
            found.original,
            PureWindowsPath(found.result).name if found.result else None,
            PureWindowsPath(found.kept).name if found.kept else None,
        )
        if part
    ).casefold()
    return all(word in text for word in words)


def _before(stamp: str, cutoff: datetime) -> bool:
    try:
        moment = datetime.fromisoformat(stamp)
    except ValueError:
        return False
    return (moment if moment.tzinfo else moment.astimezone()) < cutoff
