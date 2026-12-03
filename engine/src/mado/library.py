"""The library's folders, and the pictures in them, as the database keeps them.

A scan (mado/scan.py) fills this in: `walk` looks through a folder (a library folder, or one
inside it) and records each picture with its size and time, `settle` then sees to what the walks
didn't find (a picture moved or renamed in File Explorer keeps its record; the rest are gone), and
`save_facts` keeps what reading it found (mado/pictures.py); `find_pictures` is the two at once.
Pictures never change here: this only looks. When Mado renames a picture itself
(mado/renaming.py), its record follows it (`follow_file`) under `CHANGING`, which the walk holds a
folder at a time.
"""

import json
import os
import sqlite3
import stat as stat_module
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PureWindowsPath

from mado.core.files import Kind, kind_of, skipped_folder
from mado.core.library import Covered, Holds, Seen, fits, inner_folder, moves
from mado.moves import being_written
from mado.pictures import Facts

_COMMIT_EVERY = 200  # pictures recorded between commits while walking a folder

# Held while Mado renames a picture, from its file's move till its record follows it, and while
# the scan looks through a folder and records what's there (or marks what isn't gone): so a scan
# never finds a renamed file whose record hasn't followed it, which it would take for one picture
# gone and another found, the picture losing all that's its own. Taken after History's MOVES,
# never before it.
CHANGING = threading.RLock()


class FolderError(Exception):
    """A folder that can't go in the library, with a sentence saying why."""


@dataclass(frozen=True)
class Folder:
    id: int
    path: Path
    added_at: str
    walked_at: str | None  # when a scan last looked all through it


@dataclass(frozen=True)
class Scope:
    """Where a scan looks: a folder in the library (a library folder, or one inside it), with
    the folders inside it (`recursive`) or only the pictures in it."""

    path: Path
    recursive: bool = True


@dataclass(frozen=True)
class Walked:
    """What walking a folder found, before what it didn't find is settled."""

    folder: Folder
    pictures: int
    added: int  # new to the library, or back in it
    changed: tuple[int, ...]  # pictures whose file changed since, to read again
    new: tuple[int, ...]  # records made for files the library didn't know: maybe ones moved
    unseen: tuple[int, ...]  # records it looked for and didn't find: gone, or moved
    problems: tuple[str, ...]  # folders inside that couldn't be opened
    busy: tuple[Path, ...]  # files another app is still writing: looked at again in a moment
    whole: bool  # it looked all through its library folder


@dataclass(frozen=True)
class Found:
    """What walking one folder found."""

    pictures: int
    added: int  # new to the library
    changed: tuple[int, ...]  # pictures whose file changed since, to read again
    gone: int  # no longer there
    problems: tuple[str, ...]  # folders inside that couldn't be opened
    moved: int = 0  # moved or renamed in File Explorer: the same pictures, under new names
    busy: tuple[Path, ...] = ()  # still being written: left for a moment


@dataclass(frozen=True)
class Unread:
    id: int
    path: Path
    kind: Kind


@dataclass(frozen=True)
class Settled:
    """What settling a scan's walks did."""

    moved: int  # pictures moved or renamed, each record following its file
    gone: tuple[int, ...]  # the records it found gone


def folders(conn: sqlite3.Connection) -> list[Folder]:
    """The library's folders, in the order they were added."""
    rows = conn.execute("SELECT id, path, added_at, walked_at FROM folders ORDER BY id").fetchall()
    return [Folder(row["id"], Path(row["path"]), row["added_at"], row["walked_at"]) for row in rows]


def add_folder(conn: sqlite3.Connection, path: Path, *, now: datetime) -> Folder:
    """Adds a folder to the library. A folder that holds library folders takes them in, with
    their pictures."""
    path = Path(os.path.normpath(path.absolute()))
    if not path.is_dir():
        raise FolderError(
            f"{path} isn't there. Check its drive is connected and the folder exists."
        )
    existing = {PureWindowsPath(folder.path): folder for folder in folders(conn)}
    match fits(PureWindowsPath(path), existing):
        case Covered(by=by) if PureWindowsPath(path) == by:
            raise FolderError(f"{existing[by].path} is already in your library.")
        case Covered(by=by):
            raise FolderError(f"{path} is already in your library, as part of {existing[by].path}.")
        case Holds(folders=held):
            absorbed = [existing[inner].id for inner in held]
        case None:
            absorbed = []
    with conn:
        folder_id: int = conn.execute(
            "INSERT INTO folders (path, added_at) VALUES (?, ?) RETURNING id",
            (str(path), now.isoformat()),
        ).fetchone()[0]
        for inner in absorbed:
            moved = conn.execute("SELECT id, path FROM pictures WHERE folder_id = ?", (inner,))
            conn.executemany(
                "UPDATE pictures SET folder_id = ?, dir = ? WHERE id = ?",
                [
                    (
                        folder_id,
                        inner_folder(PureWindowsPath(path), PureWindowsPath(row["path"])),
                        row["id"],
                    )
                    for row in moved.fetchall()
                ],
            )
            conn.execute("DELETE FROM folders WHERE id = ?", (inner,))
    return Folder(folder_id, path, now.isoformat(), None)


def remove_folder(conn: sqlite3.Connection, folder_id: int) -> list[int] | None:
    """Forgets a folder and what Mado knew of its pictures, and says which pictures those were
    (None: no such folder). The pictures themselves stay exactly where they are."""
    with conn:
        ids = [
            row["id"]
            for row in conn.execute("SELECT id FROM pictures WHERE folder_id = ?", (folder_id,))
        ]
        removed = conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,)).rowcount
    return ids if removed else None


def find_pictures(
    conn: sqlite3.Connection,
    folder: Folder,
    *,
    stamp: str,
    on_file: Callable[[Path], None] = lambda _: None,
    stop: Callable[[], bool] = lambda: False,
    away: Path | None = None,
    within: Scope | None = None,
) -> Found | None:
    """Walks a library folder (or `within` it) and records every picture there, then settles
    what it didn't find: a picture moved or renamed keeps its record, the rest are gone (`walk`
    and `settle`, which a scan of several folders does a walk at a time and settles once)."""
    walked = walk(conn, folder, stamp=stamp, on_file=on_file, stop=stop, away=away, within=within)
    if walked is None:
        return None
    settled = settle(conn, stamp, [walked])
    moved = settled.moved
    return Found(
        walked.pictures,
        walked.added - moved,  # a picture moved within it isn't new to the library
        walked.changed,
        len(settled.gone),
        walked.problems,
        moved,
        walked.busy,
    )


# Only a file made or changed in the last hour, or one empty so far, can be one another app is
# still writing: asking about any other would cost an open each (160 µs on an SSD, a round trip
# on a network drive), the slowest part of a scan that finds a library new.
WRITING_WITHIN = 3_600 * 10**9  # nanoseconds


def walk(
    conn: sqlite3.Connection,
    folder: Folder,
    *,
    stamp: str,
    on_file: Callable[[Path], None] = lambda _: None,
    stop: Callable[[], bool] = lambda: False,
    away: Path | None = None,
    within: Scope | None = None,
    writing: Callable[[Path], bool] = being_written,
) -> Walked | None:
    """Walks a library folder, or a folder `within` it (with the folders inside it, or only the
    pictures in it), and records every picture there, never inside `away` (Mado's own data
    folder, whose cache and pasted pictures aren't the library's). A picture new or changed that
    another app is still writing (`writing`: copied in, saved; asked only of one made or changed
    lately, WRITING_WITHIN) is left as it was, seen, for a look a moment later, so a picture is
    never read half copied.

    `stamp` names the scan. What the walk looked for and didn't see is said (`unseen`, for
    `settle`), except inside folders it couldn't open and pictures whose rename Mado is still
    settling. Returns None when the library folder isn't there (its drive unplugged, say), when
    it leaves the library during the walk, or when `stop` asks to stop. Links and junctions
    aren't followed: they can go round in circles, or off to another drive.
    """
    if not folder.path.is_dir():
        return None
    root = PureWindowsPath(folder.path)
    start = within.path if within is not None else folder.path
    recursive = within.recursive if within is not None else True
    pictures = added = 0
    changed: list[int] = []
    new: list[int] = []
    busy: list[Path] = []
    problems: list[str] = []
    unopened: list[PureWindowsPath] = []
    names_here: set[str] | None = None  # what's in `start` itself, walked alone
    lately = time.time_ns() - WRITING_WITHIN
    waiting = [start]
    if within is not None and _through_link(folder.path, start):
        waiting = []  # a link or junction: never walked, as a whole walk never follows one
    elif within is not None:
        try:
            if not stat_module.S_ISDIR(start.stat().st_mode):
                waiting = []  # a file now: what was in the folder went with it
        except FileNotFoundError, NotADirectoryError:
            waiting = []  # a folder inside that went (deleted, moved away): its pictures unseen
        except OSError as error:  # Mado can't look: its pictures are as they were
            problems.append(f"Mado couldn't look in {start}: {error.strerror or error}.")
            unopened.append(PureWindowsPath(start))
            waiting = []
    while waiting:
        current = waiting.pop()
        with CHANGING:  # what's listed is what's recorded: no rename comes between
            try:
                with os.scandir(current) as entries:
                    listed = sorted(entries, key=lambda entry: entry.name.casefold())
            except OSError as error:
                problems.append(f"Mado couldn't look in {current}: {error.strerror or error}.")
                unopened.append(PureWindowsPath(current))
                continue
            if not recursive:
                names_here = {entry.name.casefold() for entry in listed}
            if recursive:
                inside = [
                    Path(entry.path)
                    for entry in listed
                    if _walks_into(entry) and not _is(entry, away)
                ]
                waiting.extend(reversed(inside))  # so folders come off the stack in name order
            moving = _moving(conn)
            for entry in listed:
                kind = kind_of(entry.name)
                if kind is None or not entry.is_file(follow_symlinks=False):
                    continue
                if entry.path.casefold() in moving:  # a rename to settle first: never a new one
                    continue
                if stop():
                    conn.commit()
                    return None
                path = Path(entry.path)
                on_file(path)
                stat = entry.stat(follow_symlinks=False)
                place = inner_folder(root, PureWindowsPath(path))
                fresh = stat.st_size == 0 or max(stat.st_mtime_ns, stat.st_birthtime_ns) >= lately
                try:
                    outcome, picture_id = record(
                        conn,
                        folder.id,
                        path,
                        place,
                        kind,
                        stat.st_size,
                        stat.st_mtime_ns,
                        stamp,
                        settled=lambda path=path, fresh=fresh: not (fresh and writing(path)),
                    )
                except sqlite3.IntegrityError:  # the folder left the library during the walk
                    conn.rollback()
                    return None
                if outcome == "busy":
                    busy.append(path)
                    continue
                pictures += 1
                added += outcome in ("added", "new")
                if outcome == "new":
                    new.append(picture_id)
                if outcome == "changed":
                    changed.append(picture_id)
                if pictures % _COMMIT_EVERY == 0:
                    conn.commit()
            conn.commit()  # after each folder, so the database is never held up for long
    unseen = _unseen(conn, folder, start, recursive, stamp)
    if names_here is not None:  # a folder inside that went, though told of only as a file gone
        for name in _vanished(conn, folder, start, names_here):
            unseen += _unseen(conn, folder, start / name, True, stamp)
    return Walked(
        folder,
        pictures,
        added,
        tuple(changed),
        tuple(new),
        tuple(
            row["id"]
            for row in unseen
            if not any(PureWindowsPath(row["path"]).is_relative_to(away) for away in unopened)
        ),
        tuple(problems),
        tuple(busy),
        whole=within is None or (start == folder.path and recursive),
    )


def _through_link(root: Path, start: Path) -> bool:
    """Whether a folder inside a library folder is, or is inside, a link or a junction."""
    place = Path(start)
    while PureWindowsPath(place) != PureWindowsPath(root) and place != place.parent:
        if place.is_symlink() or place.is_junction():
            return True
        place = place.parent
    return False


def _vanished(conn: sqlite3.Connection, folder: Folder, start: Path, here: set[str]) -> list[str]:
    """The folders right inside `start` the library has pictures in that aren't there now (`here`:
    the names in it, folded)."""
    place = "/".join(PureWindowsPath(start).relative_to(PureWindowsPath(folder.path)).parts)
    prefix = f"{place}/" if place else ""
    rows = conn.execute(
        """SELECT DISTINCT dir FROM pictures
           WHERE folder_id = ? AND gone_at IS NULL AND dir <> ? COLLATE NOCASE
             AND substr(dir, 1, ?) = ? COLLATE NOCASE""",
        (folder.id, place, len(prefix), prefix),
    ).fetchall()
    inside = {str(row["dir"])[len(prefix) :].split("/")[0] for row in rows}
    return sorted(name for name in inside if name and name.casefold() not in here)


def _unseen(
    conn: sqlite3.Connection, folder: Folder, start: Path, recursive: bool, stamp: str
) -> list[sqlite3.Row]:
    """The library's pictures in what was walked (`start`, with the folders inside it or not)
    that this scan hasn't seen."""
    place = "/".join(PureWindowsPath(start).relative_to(PureWindowsPath(folder.path)).parts)
    clause: str = ""
    values: list[object] = [folder.id, stamp]
    if not recursive:
        clause = " AND dir = ? COLLATE NOCASE"
        values.append(place)
    elif place:
        clause = " AND (dir = ? COLLATE NOCASE OR substr(dir, 1, ?) = ? COLLATE NOCASE)"
        values += [place, len(place) + 1, f"{place}/"]
    rows: list[sqlite3.Row] = conn.execute(
        f"""SELECT id, path FROM pictures
            WHERE folder_id = ? AND gone_at IS NULL AND seen_at <> ?{clause}""",  # noqa: S608
        values,
    ).fetchall()
    return rows


def settle(
    conn: sqlite3.Connection,
    stamp: str,
    walks: Sequence[Walked],
    *,
    gone_lately: Sequence[int] = (),
    new_lately: Sequence[int] = (),
) -> Settled:
    """Sees to what this scan's walks didn't find: a picture moved or renamed in File Explorer
    (one of them found new, with the same size and time to the nanosecond: `core.library.moves`)
    keeps its record, which follows its file to where it went, so all that's its own stays its
    own and nothing about it is made again; the rest are gone. A move whose halves the scans just
    before saw (the second of two quick moves while the first's scan ran) is matched too: the
    records those scans found gone (`gone_lately`) and made for files new to the library
    (`new_lately`, never one the owner has given anything since). Never a picture still there, or
    one Mado can't tell is gone (its folder refusing to be looked in), nor one whose rename Mado
    is still settling. Only files a pair could be made of are looked at on the disk."""
    with CHANGING:
        unseen = sorted({each for walked in walks for each in walked.unseen})
        found = sorted({each for walked in walks for each in walked.new})
        moving = _moving(conn)

        def away(row: sqlite3.Row) -> bool:
            return absent(Path(row["path"])) and str(row["path"]).casefold() not in moving

        new = _rows_of(conn, found, "gone_at IS NULL AND seen_at = ?", stamp)
        # A file renamed only in letters SQLite doesn't fold (an Ä to an ä) is found as new,
        # while its record's path still reaches it: the same file, the same picture.
        by_fold = {str(row["path"]).casefold(): row for row in new}
        pairs: list[tuple[int, int]] = []
        gone: list[sqlite3.Row] = []
        for row in _rows_of(conn, unseen, "gone_at IS NULL AND seen_at <> ?", stamp):
            same = by_fold.pop(str(row["path"]).casefold(), None)
            if same is not None and same["id"] != row["id"]:
                pairs.append((row["id"], same["id"]))
            elif away(row):
                gone.append(row)
        paired = {came for _went, came in pairs}
        new = [row for row in new if row["id"] not in paired]
        keys_new = {(row["size"], row["modified"]) for row in new}
        keys_gone = {(row["size"], row["modified"]) for row in gone}
        went_lately = [
            row
            for row in _rows_of(conn, sorted(set(gone_lately) - set(unseen)), "gone_at IS NOT NULL")
            if (row["size"], row["modified"]) in keys_new and away(row)
        ]
        came_lately = [
            row
            for row in _rows_of(conn, sorted(set(new_lately) - set(found)), "gone_at IS NULL")
            if (row["size"], row["modified"]) in keys_gone
            and not _owned(conn, row["id"])
            and not absent(Path(row["path"]))
        ]
        pairs += moves(
            [_seen(row, "seen_at") for row in (*gone, *went_lately)],
            [_seen(row, "found_at") for row in (*new, *came_lately)],
        )
        followed = {went for went, _came in pairs}
        went_now = tuple(row["id"] for row in gone if row["id"] not in followed)
        with conn:
            for went, came in pairs:
                follow_moved(conn, went, came, stamp)
            conn.executemany(
                "UPDATE pictures SET gone_at = ? WHERE id = ?", [(stamp, each) for each in went_now]
            )
            conn.executemany(
                "UPDATE folders SET walked_at = ? WHERE id = ?",
                [(stamp, walked.folder.id) for walked in walks if walked.whole],
            )
    return Settled(len(pairs), went_now)


def absent(path: Path) -> bool:
    """Whether a file isn't there: not when Mado can't tell (its folder refusing to be looked
    in, a network drive slow to answer), which mustn't make a picture gone."""
    try:
        path.stat()
    except FileNotFoundError, NotADirectoryError:
        return True
    except OSError:
        return False
    return False


def _owned(conn: sqlite3.Connection, picture_id: int) -> bool:
    """Whether the owner has given a picture something of their own (a heart, their own words,
    a choice among duplicates, a "not the same", the studio's place, a name for a face in it) or
    the queue waits to make it: such a record is never let go as another's new place."""
    row = conn.execute(
        """SELECT EXISTS (SELECT 1 FROM favourites WHERE picture_id = :id)
               OR EXISTS (SELECT 1 FROM captions WHERE picture_id = :id AND own IS NOT NULL)
               OR EXISTS (SELECT 1 FROM choices WHERE picture_id = :id)
               OR EXISTS (SELECT 1 FROM not_same WHERE first = :id OR second = :id)
               OR EXISTS (SELECT 1 FROM studio_pictures WHERE picture_id = :id)
               OR EXISTS (SELECT 1 FROM jobs WHERE picture_id = :id
                          AND state IN ('queued', 'running'))
               OR EXISTS (SELECT 1 FROM faces AS f JOIN people AS p ON p.id = f.person_id
                          WHERE f.picture_id = :id AND p.name IS NOT NULL)""",
        {"id": picture_id},
    ).fetchone()
    return bool(row[0])


def _rows_of(
    conn: sqlite3.Connection, ids: Sequence[int], where: str, *values: object
) -> list[sqlite3.Row]:
    rows: list[sqlite3.Row] = conn.execute(
        f"""SELECT id, path, size, modified, seen_at, found_at FROM pictures
            WHERE id IN (SELECT value FROM json_each(?)) AND {where}""",  # noqa: S608 - fixed
        (json.dumps(list(ids)), *values),
    ).fetchall()
    return rows


def _seen(row: sqlite3.Row, when: str) -> Seen:
    """A record as `moves` takes it, seen `when`: one gone, when a scan last saw it (`seen_at`);
    one found new, when a scan found it (`found_at`); and when a scan first found it."""
    path = PureWindowsPath(row["path"])
    at, since = _time(row[when]), _time(row["found_at"])
    return Seen(row["id"], path, row["size"], row["modified"], at, since)


def _time(stamp: str | None) -> datetime | None:
    """A scan's stamp as a time (one without a zone taken as here), or None when it isn't one: a
    scan's stamp names it, and a test may name one in words."""
    try:
        return datetime.fromisoformat(stamp).astimezone() if stamp else None
    except ValueError:
        return None


def follow_moved(conn: sqlite3.Connection, went: int, came: int, stamp: str) -> None:
    """A picture moved or renamed in File Explorer, within the caller's transaction (under
    CHANGING): the record the scan made for its file at its new name (`came`) gives way, as
    nothing is its own yet, and its own record (`went`) follows the file there as Mado's own
    renames make it follow (`follow_file`, `follow_lines`), into the folder it went to, with a
    picture waiting in the queue to be made from it."""
    old = conn.execute("SELECT path FROM pictures WHERE id = ?", (went,)).fetchone()
    new = conn.execute("SELECT path, folder_id, dir FROM pictures WHERE id = ?", (came,)).fetchone()
    if old is None or new is None:
        return
    conn.execute("DELETE FROM pictures WHERE id = ?", (came,))
    was, now = Path(old["path"]), Path(new["path"])
    follow_file(conn, was, now)
    conn.execute(
        "UPDATE pictures SET folder_id = ?, dir = ?, seen_at = ?, gone_at = NULL WHERE id = ?",
        (new["folder_id"], new["dir"], stamp, went),
    )
    follow_lines(conn, was, now)
    conn.execute(
        "UPDATE jobs SET source = ? WHERE source = ? COLLATE NOCASE AND state = 'queued'",
        (str(now), str(was)),
    )


def unread(conn: sqlite3.Connection, *, raws: bool = True) -> list[Unread]:
    """Pictures still to read, the newest file first: the days the owner looks at first fill in
    first. With `raws`, the camera RAWs listed while they waited for Mado's RAW reader too (it's
    there now)."""
    rows = conn.execute(
        f"""SELECT id, path, name FROM pictures
            WHERE gone_at IS NULL AND folder_id IS NOT NULL
              AND (read_at IS NULL OR ({int(raws)} AND {WAITING}))
            ORDER BY modified DESC, id"""  # noqa: S608 - fixed fragments
    ).fetchall()
    return [Unread(row["id"], Path(row["path"]), kind_of(row["name"]) or "picture") for row in rows]


# A camera RAW listed while it waits for Mado's RAW reader: found, nothing read of it yet.
WAITING = "(raw = 1 AND read_at IS NOT NULL AND width IS NULL AND problem IS NULL)"


def any_waiting(conn: sqlite3.Connection) -> bool:
    """Whether any camera RAW in the library waits for Mado's RAW reader."""
    found = conn.execute(
        f"""SELECT 1 FROM pictures
            WHERE gone_at IS NULL AND folder_id IS NOT NULL AND {WAITING} LIMIT 1"""  # noqa: S608 - fixed fragments
    ).fetchone()
    return found is not None


def save_waiting(conn: sqlite3.Connection, picture_id: int, *, now: datetime) -> None:
    """Lists a camera RAW while Mado's RAW reader is on its way: in the grid as it is, by its
    file's time, read once the reader is there."""
    row = conn.execute("SELECT name FROM pictures WHERE id = ?", (picture_id,)).fetchone()
    if row is None:
        return  # its folder left the library meanwhile
    extension = PureWindowsPath(row["name"]).suffix[1:].upper() or None
    with conn:
        conn.execute(
            """UPDATE pictures SET read_at = ?, problem = NULL, format = ?, width = NULL,
                                   height = NULL
               WHERE id = ?""",
            (now.isoformat(), extension, picture_id),
        )


def save_facts(conn: sqlite3.Connection, picture_id: int, found: Facts, *, now: datetime) -> None:
    """Keeps what reading a picture found. When the camera's clock says when it was taken, that
    wins over the file's time."""
    taken = found.taken.isoformat(timespec="seconds") if found.taken else None
    with conn:
        conn.execute(
            """UPDATE pictures
               SET read_at = ?, problem = NULL, damaged = 0, format = ?, width = ?, height = ?,
                   taken_at = COALESCE(?, taken_at),
                   taken_from = CASE WHEN ? IS NULL THEN taken_from ELSE 'camera' END,
                   camera = ?, orientation = ?, located = ?, hdr = ?
               WHERE id = ?""",
            (
                now.isoformat(),
                found.format,
                found.width,
                found.height,
                taken,
                taken,
                found.camera,
                found.orientation,
                int(found.located),
                HDR_STATES[found.hdr],
                picture_id,
            ),
        )


HDR_STATES = {"none": 0, "hdr": 1, "unreadable": 2}  # an HDR photo's gain map, as kept
_HDR_FORMATS = ("JPEG", "HEIC", "HEIF", "AVIF")  # what carries a gain map


def hdr_unlooked(conn: sqlite3.Connection) -> list[Unread]:
    """The library's pictures read before Mado looked for gain maps, in formats that carry one:
    the rest are marked as none at once. A picture from outside the library is looked at as its
    page opens, not here."""
    with conn:
        conn.execute(
            f"""UPDATE pictures SET hdr = 0
                WHERE hdr IS NULL AND read_at IS NOT NULL AND folder_id IS NOT NULL
                  AND (raw = 1 OR problem IS NOT NULL OR format IS NULL
                       OR format NOT IN {_HDR_FORMATS})"""  # noqa: S608 - fixed fragments
        )
    rows = conn.execute(
        """SELECT id, path, name FROM pictures
           WHERE hdr IS NULL AND read_at IS NOT NULL AND gone_at IS NULL
             AND folder_id IS NOT NULL
           ORDER BY modified DESC, id"""
    ).fetchall()
    return [Unread(row["id"], Path(row["path"]), kind_of(row["name"]) or "picture") for row in rows]


def save_hdr(conn: sqlite3.Connection, picture_id: int, state: str) -> None:
    """Keeps whether a picture carries a gain map, looked at on its own."""
    save_hdrs(conn, [(picture_id, state)])


def save_hdrs(conn: sqlite3.Connection, found: Sequence[tuple[int, str]]) -> None:
    """Keeps whether each picture carries a gain map, in one go."""
    with conn:
        conn.executemany(
            "UPDATE pictures SET hdr = ? WHERE id = ?",
            [(HDR_STATES.get(state, 0), picture_id) for picture_id, state in found],
        )


def save_problem(conn: sqlite3.Connection, picture_id: int, problem: str, *, now: datetime) -> None:
    """Keeps why a picture won't open. It's listed as it is, and read again once it changes."""
    row = conn.execute("SELECT name FROM pictures WHERE id = ?", (picture_id,)).fetchone()
    if row is None:
        return  # its folder left the library meanwhile
    extension = PureWindowsPath(row["name"]).suffix[1:].upper() or None
    with conn:
        conn.execute(
            """UPDATE pictures SET read_at = ?, problem = ?, format = COALESCE(format, ?)
               WHERE id = ?""",
            (now.isoformat(), problem, extension, picture_id),
        )


def _moving(conn: sqlite3.Connection) -> set[str]:
    """The paths of files History says are moving (renamed, or a name put back; shrunk, or its
    original put back; its records not yet following): a walk leaves them to be settled, so a
    picture never goes from its record."""
    rows = conn.execute(
        """SELECT original, result FROM history
           WHERE moving IS NOT NULL AND kind IN ('renamed', 'shrunk')"""
    ).fetchall()
    return {str(path).casefold() for row in rows for path in row if path}


def follow_file(conn: sqlite3.Connection, old: Path, new: Path) -> None:
    """Mado's records of a file it renamed follow it to its new name, within the caller's
    transaction (under CHANGING): its picture, by its number, so all that's its own stays its own;
    what a watch folder took of it, so it isn't taken again as newly arrived; and the owner's own
    wallpaper, should that be it. History's lines follow by mado/history.py."""
    conn.execute(
        "UPDATE pictures SET path = ?, name = ? WHERE path = ?", (str(new), new.name, str(old))
    )
    # What a watch folder took of a file once at the new name is of no file now: it gives way.
    conn.execute("UPDATE OR REPLACE watched SET path = ? WHERE path = ?", (str(new), str(old)))
    conn.execute(
        "UPDATE desktop_yours SET path = ? WHERE path = ? COLLATE NOCASE", (str(new), str(old))
    )


def follow_lines(conn: sqlite3.Connection, old: Path, new: Path) -> None:
    """History's lines naming a file Mado renamed (or one moved or renamed in File Explorer)
    follow it, within the caller's transaction, so they still find it: an original a picture
    was made from (its family, which duplicates never group); a made picture still there, or an
    original put back, to take away or replace again; a picture kept from its duplicates. A
    renamed line keeps its own: a picture's names are put back newest first."""
    was, now = str(old), str(new)
    conn.execute(
        "UPDATE history SET original = ? WHERE kind = 'made' AND original = ? COLLATE NOCASE",
        (now, was),
    )
    conn.execute(
        """UPDATE history SET result = ?
           WHERE kind IN ('made', 'replaced', 'shrunk') AND undone_at IS NULL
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


def follow_shrunk(
    conn: sqlite3.Connection,
    picture_id: int,
    *,
    old: Path,
    new: Path,
    size: int,
    modified: int,
    format_: str,
) -> None:
    """Mado's records of a picture it shrank (or put back) follow it to its new file, within the
    caller's transaction (under CHANGING): its record by its number, so all that's its own stays
    its own; and what was read or chosen of it by its file (search's words, duplicates' prints,
    the owner's choice to keep it, a "not the same", its captions, the faces read of it), which
    still holds for a file that looks the same (its bytes' digest goes: they changed)."""
    before = conn.execute(
        "SELECT size, modified FROM pictures WHERE id = ?", (picture_id,)
    ).fetchone()
    follow_file(conn, old, new)
    conn.execute(
        "UPDATE pictures SET size = ?, modified = ?, format = ? WHERE id = ?",
        (size, modified, format_, picture_id),
    )
    if before is None:
        return
    was = (before["size"], before["modified"])
    for table in ("words_read", "prints", "choices", "faces_read"):
        conn.execute(
            f"UPDATE {table} SET size = ?, modified = ? "  # noqa: S608 - four known tables
            "WHERE picture_id = ? AND size = ? AND modified = ?",
            (size, modified, picture_id, *was),
        )
    # Its captions still say what it shows: Mado's isn't written again, and the owner's words
    # aren't said to be from before it changed.
    conn.execute(
        "UPDATE captions SET size = ?, modified = ? "
        "WHERE picture_id = ? AND size = ? AND modified = ?",
        (size, modified, picture_id, *was),
    )
    conn.execute(
        "UPDATE captions SET own_size = ?, own_modified = ? "
        "WHERE picture_id = ? AND own_size = ? AND own_modified = ?",
        (size, modified, picture_id, *was),
    )
    conn.execute("UPDATE prints SET digest = NULL WHERE picture_id = ?", (picture_id,))
    old_version, new_version = f"{was[0]}-{was[1]}", f"{size}-{modified}"
    for row in conn.execute(
        "SELECT first, second, versions FROM not_same WHERE first = ? OR second = ?",
        (picture_id, picture_id),
    ).fetchall():
        halves = str(row["versions"]).split(" ")
        side = 0 if row["first"] == picture_id else 1
        if len(halves) == 2 and halves[side] == old_version:
            halves[side] = new_version
            conn.execute(
                "UPDATE not_same SET versions = ? WHERE first = ? AND second = ?",
                (" ".join(halves), row["first"], row["second"]),
            )


def holder(conn: sqlite3.Connection, path: Path, but: int | None = None) -> sqlite3.Row | None:
    """Mado's record of another picture than `but` at `path`, should one hold it: its number and
    whether it's gone (a picture set aside or deleted keeps its record, and its path, till then)."""
    row: sqlite3.Row | None = conn.execute(
        "SELECT id, gone_at FROM pictures WHERE path = ? AND id IS NOT ?", (str(path), but)
    ).fetchone()
    return row


def file_time(modified: int) -> str:
    """A file's time (nanoseconds since 1970) in local time, to the second, as
    "2026-11-12T18:42:07"."""
    try:
        moment = datetime.fromtimestamp(modified / 1e9)
    except OverflowError, OSError, ValueError:  # a time Windows can't put in local time
        moment = datetime(1970, 1, 1)
    return moment.isoformat(timespec="seconds")


def _is(entry: os.DirEntry[str], folder: Path | None) -> bool:
    """Whether a folder found is this one, however its name is written."""
    return folder is not None and os.path.normcase(entry.path) == os.path.normcase(folder)


def _walks_into(entry: os.DirEntry[str]) -> bool:
    """A folder the walk goes into: a real folder, not a link or junction, nor one it skips."""
    return (
        entry.is_dir(follow_symlinks=False)
        and not entry.is_symlink()
        and not entry.is_junction()
        and not skipped_folder(entry.name)
    )


def record(
    conn: sqlite3.Connection,
    folder_id: int | None,
    path: Path,
    place: str,
    kind: Kind,
    size: int,
    modified: int,
    stamp: str,
    *,
    settled: Callable[[], bool] | None = None,
) -> tuple[str, int]:
    """Saves one found picture (`folder_id` None: outside the library, opened from elsewhere).
    Returns "new" (a record made for it now), "added", "changed" or "same", and its number. A
    picture found gone before and here again counts as found now (`found_at`): it's new to the
    library once more; so does one that was outside the library till its folder was added,
    keeping its number, so its jobs stay its own. A camera RAW is read as any picture is, by
    Mado's RAW reader. A picture new or changed whose file isn't `settled` (another app still
    writing it) is "busy": left as it was, but seen. Under CHANGING, so a picture Mado renames
    meanwhile is never recorded again by its old name."""
    with CHANGING:
        return _record(conn, folder_id, path, place, kind, size, modified, stamp, settled)


def _record(
    conn: sqlite3.Connection,
    folder_id: int | None,
    path: Path,
    place: str,
    kind: Kind,
    size: int,
    modified: int,
    stamp: str,
    settled: Callable[[], bool] | None,
) -> tuple[str, int]:
    raw = kind == "raw"
    format_ = path.suffix[1:].upper() if raw else None
    read = None
    taken = file_time(modified)
    before = conn.execute(
        "SELECT id, size, modified, gone_at, folder_id FROM pictures WHERE path = ?", (str(path),)
    ).fetchone()
    if before is None and settled is not None and not settled():
        return "busy", 0
    if before is None:
        picture_id: int = conn.execute(
            """INSERT INTO pictures (folder_id, path, dir, name, size, modified, found_at, seen_at,
                                     read_at, raw, format, taken_at, taken_from, opened_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'file', ?) RETURNING id""",
            (
                folder_id,
                str(path),
                place,
                path.name,
                size,
                modified,
                stamp,
                stamp,
                read,
                int(raw),
                format_,
                taken,
                stamp if folder_id is None else None,
            ),
        ).fetchone()[0]
        return "new", picture_id
    joins = folder_id is not None and before["folder_id"] is None
    back = stamp if before["gone_at"] is not None or joins else None
    # Outside the library, when it was opened stays; in it, it's the library's (never pasted).
    opened = "opened_at" if folder_id is None else "NULL"
    same = (before["size"], before["modified"]) == (size, modified)
    if not same and settled is not None and not settled():
        # Still being written: as it was till another look, but there, so not gone.
        conn.execute("UPDATE pictures SET seen_at = ? WHERE id = ?", (stamp, before["id"]))
        return "busy", before["id"]
    if same:
        conn.execute(
            f"""UPDATE pictures SET path = ?, folder_id = ?, dir = ?, name = ?, seen_at = ?,
                                    gone_at = NULL, found_at = COALESCE(?, found_at),
                                    opened_at = {opened}, pasted = pasted * (? IS NULL)
               WHERE id = ?""",  # noqa: S608 - `opened` is one of two fixed words
            (str(path), folder_id, place, path.name, stamp, back, folder_id, before["id"]),
        )
        return ("added" if back else "same"), before["id"]
    conn.execute(
        f"""UPDATE pictures
           SET path = ?, folder_id = ?, dir = ?, name = ?, size = ?, modified = ?, seen_at = ?,
               gone_at = NULL, found_at = COALESCE(?, found_at), read_at = ?, problem = NULL,
               damaged = 0, raw = ?, format = ?, width = NULL, height = NULL, taken_at = ?,
               taken_from = 'file', camera = NULL, orientation = NULL, located = 0,
               opened_at = {opened}, pasted = pasted * (? IS NULL)
           WHERE id = ?""",  # noqa: S608 - `opened` is one of two fixed words
        (
            str(path),
            folder_id,
            place,
            path.name,
            size,
            modified,
            stamp,
            back,
            read,
            int(raw),
            format_,
            taken,
            folder_id,
            before["id"],
        ),
    )
    return ("added" if back else "changed"), before["id"]
