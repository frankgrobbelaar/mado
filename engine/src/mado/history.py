"""History: what Mado did, newest first, a week of days at a time, and its undo.

Each picture made is a line: a new picture beside its original, which History can take away
(into quarantine, and put back from there till the clear-out), or an original replaced, which
History puts back (the made picture going into quarantine in its place). A picture set aside
from a group of duplicates or a burst is a line too, put back from there; a review's lines
are put back together. A picture renamed by date taken is a line, under its change (one line
for the change in the window), its name and the names of the files beside it put back, never
over a file that has taken one since. Emptying a drive's quarantine by hand is a line too; that
can't be undone. Clearing History forgets lines, never pictures: a line whose picture still
waits in quarantine stays, so it can be put back, as does one whose files are moving.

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

from mado.library import CHANGING, follow_file, holder
from mado.moves import MovesError, denied, in_use, rename_together, taken
from mado.quarantine import MoveError, Quarantine

log = logging.getLogger(__name__)

type Kind = Literal["made", "replaced", "emptied", "aside", "renamed"]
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
    change_id: int | None = None  # the change it was part of (renaming by date taken)
    sidecars: tuple[tuple[str, str], ...] = ()  # 'renamed': files beside it, names before, after
    moving: Moving | None = None  # its files are moving now: 'forth', or 'back' (put back)
    picture_id: int | None = None  # 'renamed': the picture, by its number
    size: int | None = None  # 'renamed': its file's size and last-written time (ns) as renamed:
    modified: int | None = None  # its name goes back to that file


@dataclass(frozen=True)
class Moved:
    """A picture Mado renames: where it was and where it goes, with the files beside it that go
    with it (their names before and after, in its folder)."""

    original: Path
    result: Path
    sidecars: tuple[tuple[str, str], ...] = ()
    picture: int | None = None  # its record's number: its name is put back only on it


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


def follow_lines(conn: sqlite3.Connection, old: Path, new: Path) -> None:
    """The lines naming a file Mado renamed follow it, within the caller's transaction, so they
    still find it: an original a picture was made from (its family, which duplicates never
    group); a made picture still there, or an original put back, to take away or replace again;
    a picture kept from its duplicates. A renamed line keeps its own: a picture's names are put
    back newest first."""
    was, now = str(old), str(new)
    conn.execute(
        "UPDATE history SET original = ? WHERE kind = 'made' AND original = ? COLLATE NOCASE",
        (now, was),
    )
    conn.execute(
        """UPDATE history SET result = ?
           WHERE kind IN ('made', 'replaced') AND undone_at IS NULL
             AND result = ? COLLATE NOCASE""",
        (now, was),
    )
    conn.execute(
        """UPDATE history SET original = ?
           WHERE kind IN ('replaced', 'aside') AND undone_at IS NOT NULL
             AND original = ? COLLATE NOCASE""",
        (now, was),
    )
    conn.execute(
        "UPDATE history SET kept = ? WHERE kind = 'aside' AND kept = ? COLLATE NOCASE", (now, was)
    )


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
    if found.kind != "emptied":
        _first_newer(conn, found, found.result)
    stamp = now.isoformat(timespec="seconds")
    match found.kind:
        case "made":
            result = Path(found.result or "")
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
    if stale is not None and (stale["gone_at"] is None or _comes_back(conn, old)):
        raise UndoError(
            f"Mado keeps the name {old.name} for a picture set aside from its duplicates, which "
            f"goes back to it, so it left {new.name} as it is. Put that one back first, or let "
            "it be cleared out of quarantine."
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


def _comes_back(conn: sqlite3.Connection, path: Path) -> bool:
    """Whether a picture set aside from its duplicates waits in quarantine to go back to `path`."""
    found = conn.execute(
        """SELECT 1 FROM history WHERE kind = 'aside' AND undone_at IS NULL
           AND cleared_at IS NULL AND aside IS NOT NULL AND original = ? COLLATE NOCASE LIMIT 1""",
        (str(path),),
    ).fetchone()
    return found is not None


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
        found.kind in ("emptied", "aside", "renamed")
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
    for line in of_change(conn, change_id):
        if line.id in tried or line.undone_at is not None or not _can_undo(line):
            continue
        try:
            with MOVES:
                if line.kind == "renamed":
                    tried.update(each.id for each in _renamed_with(conn, line))
                    done += _put_names_back(conn, line, now)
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
    return line.kind in ("replaced", "aside") and line.aside is not None and line.cleared_at is None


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
        for found in lines:
            try:
                if found.kind == "renamed":
                    settled += _settle_renamed(conn, found, now)
                    continue
                with conn:  # no other line's files move yet: nothing to settle but the mark
                    conn.execute("UPDATE history SET moving = NULL WHERE id = ?", (found.id,))
                settled += 1
            except sqlite3.Error, OSError:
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
        size=row["size"],
        modified=row["modified"],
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
