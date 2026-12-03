"""History: what Mado did, a week of days at a time, newest first, with its undo (taking a new
picture away, putting a replaced original back: a picture's changes newest first; putting back a
picture set aside from its duplicates, or all of a review's; a renamed picture's name, a deleted
picture, a shrunk picture's original, or all of a change's) and clearing it; and the quarantine,
what waits there on each drive, and emptying one."""

import sqlite3
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path, PureWindowsPath
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse

from mado import batches, history
from mado.api.changes import LeftOut
from mado.api.common import (
    ApiModel,
    Copies,
    Database,
    Finding,
    Paths,
    Renaming,
    Scans,
    Searching,
    SetAside,
)
from mado.api.jobs import PictureRef
from mado.changes import left_of
from mado.config import DataPaths
from mado.core.batch import at_night
from mado.core.files import kind_of
from mado.core.motion import MOTION_WORDS
from mado.history import Entry, UndoError
from mado.pictures import (
    NeedsFfmpegError,
    NeedsReaderError,
    PictureGoneError,
    UnreadableError,
    decode,
)
from mado.previews import THUMBNAIL, Previews, Source, save_copy, version
from mado.quarantine import DAYS, MoreSetAsideError, empty, waiting
from mado.search import Search

router = APIRouter()

Day = Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")]
KEEPS: dict[str, timedelta | None] = {
    "day": timedelta(days=1),
    "week": timedelta(days=7),
    "month": timedelta(days=30),
    "nothing": None,
}


class EntryOut(ApiModel):
    id: int
    at: str  # local time, with its offset
    kind: Literal["made", "replaced", "emptied", "aside", "renamed", "deleted", "shrunk"]
    name: str  # the original's file name; the drive, for a quarantine emptied; 'aside' and
    # 'deleted': its own; 'renamed': its name before
    made_for: str | None  # what its size made it for: "TV 8K"
    look: str | None  # what it was made with: "Warm film at 60%"
    edit: str | None  # what was edited first: "erased a part"
    restore: str | None  # what restoring did: "filled its scratches and dust"
    fix: str | None  # what the fixes did: "took out noise"
    depth: str | None  # the depth tools: "portrait blur at f/2.8"; a video: "into a 3D photo"
    original: str | None
    result: str | None
    result_name: str | None
    aside: str | None  # what waits in quarantine for it now
    aside_until: str | None  # the day the clear-out takes it: "2026-12-22"
    cleared_at: str | None
    cleared_by: Literal["days", "owner"] | None  # the clear-out after its days, or the owner
    undone_at: str | None
    bytes: int | None
    picture: PictureRef | None  # a picture to show beside it, while the library has one
    can_undo: bool  # "Take it away", "Put back"
    can_redo: bool  # "Put it back", for a picture taken away; "Replace it again"
    batch: int | None  # the batch it was made in, which History shows as one line
    kept_name: str | None  # 'aside': the picture of its group that was kept
    review: int | None  # 'aside': the review it was set aside in, which History shows as one line
    change: int | None  # the change it was part of, which History shows as one line
    sidecars: list[str]  # the files beside it renamed or deleted with it, by their names (before)
    note: str | None  # 'shrunk': what putting it back left as it was ("… stays beside it")
    # 'made': why the picture it made isn't where it was any more: moved or deleted outside Mado
    # ("outside"); or deleted in Mado, or set aside from its duplicates, waiting in quarantine with
    # a line of its own that puts it back ("deleted", "aside")
    result_gone: Literal["outside", "deleted", "aside"] | None = None


class BatchLine(ApiModel):
    """A batch as History's one line for it: what it made, and what undoes all of it."""

    id: int
    name: str  # "Holiday prints"
    source: str  # where its pictures came from: "Holiday"
    watch: str | None  # the watch folder that made it: "To TV"
    how: Literal["new", "replace"]
    made_for: str | None
    look: str | None
    edit: str | None  # "cut out the subject"
    restore: str | None  # "coloured it"
    fix: str | None  # "took out noise"
    depth: str | None  # "portrait blur at f/2.8"
    purpose: str | None  # what its size made them for: "tv"
    saved_as: str | None  # just Save: the format each was saved in as it is ("JPEG")
    into: str  # where they went: "Holiday › Edited"
    made: int  # its pictures made, not taken away or put back
    undone: int  # those taken away, or put back
    failed: list[str]  # the pictures that didn't work
    overnight: bool  # made at night
    can_undo: bool  # "Take them away", "Put the originals back"
    can_redo: bool
    working: bool  # some of its pictures are still in the queue: undone as a whole once done
    drive: str | None  # where what it set aside waits: "D:"
    aside_until: str | None  # the day the clear-out takes it
    picture: PictureRef | None


class ReviewLine(ApiModel):
    """A review of duplicates and bursts as History's one line for it: what it set aside, and
    what puts all of it back."""

    id: int
    at: str
    duplicates: int  # groups of duplicates whose rest it set aside
    bursts: int  # and bursts
    pictures: int  # it set aside
    bytes: int  # what that freed
    back: int  # put back since
    cleared: int  # cleared out of quarantine since: after their days, or emptied
    can_undo: bool  # "Put them back"
    drives: list[str]  # where what it set aside waits: "D:"
    aside_until: str | None  # the day the clear-out takes them
    picture: PictureRef | None  # a picture it kept


class ChangeLine(ApiModel):
    """A change the owner approved (renaming by date taken) as History's one line for it: what
    it changed, and what puts all of it back."""

    id: int
    kind: Literal["rename", "delete", "shrink"]
    at: str
    state: Literal["running", "done", "stopped", "cut"]  # stopped by the owner; cut short by Mado
    asked: int  # pictures it was to change
    pictures: int  # pictures it changed
    back: int  # put back since
    folders: int  # the folders they're in
    can_undo: bool  # "Put back"
    picture: PictureRef | None
    left: list[LeftOut]  # pictures it left as they were, each with a sentence saying why
    bytes: int  # 'delete': what its pictures held, the files beside them with them
    cleared: int  # 'delete': cleared out of quarantine since, after their days or emptied
    drives: list[str]  # 'delete': where what it set aside waits: "D:"
    aside_until: str | None  # 'delete': the day the clear-out takes them


class HistoryOut(ApiModel):
    entries: list[EntryOut]  # newest first
    older: str | None  # the day the next page starts before; None: that's all
    batches: list[BatchLine]  # the batches its lines were made in
    reviews: list[ReviewLine]  # the reviews its lines were set aside in
    changes: list[ChangeLine]  # the changes its lines were part of


class BatchUndone(ApiModel):
    done: int  # lines undone (or done again)
    problems: list[str]  # why any couldn't be, picture by picture


class MadeToday(ApiModel):
    id: int  # its History line
    name: str  # the original's, without its extension
    made_for: str | None  # "TV 8K"
    look: str | None  # "Warm film at 60%"
    edit: str | None  # "erased a part"
    restore: str | None  # "filled its scratches and dust"
    fix: str | None  # "took out noise"
    depth: str | None  # "portrait blur at f/2.8", "into a 3D photo"


class ClearHistory(ApiModel):
    keep: Literal["day", "week", "month", "nothing"]


class Cleared(ApiModel):
    cleared: int


class DriveAside(ApiModel):
    drive: str  # "D:"
    folder: str  # its quarantine
    bytes: int
    pictures: int  # waiting there, of every kind
    deleted: int  # pictures the owner deleted
    duplicates: int  # set aside from duplicates and bursts
    originals: int  # originals a made picture replaced
    made: int  # pictures Mado made, taken away
    shrunk: int  # originals of pictures Mado shrank


class EmptyQuarantine(ApiModel):
    drive: str
    pictures: int | None = None  # what the owner was shown waiting there: 409 when more wait now


class Emptied(ApiModel):
    bytes: int  # how much went for good


@router.get("/history")
def what_mado_did(
    conn: Database, before: Day = None, q: Annotated[str, Query(max_length=200)] = ""
) -> HistoryOut:
    """What Mado did on its latest days with anything on them (a week's worth), newest first.
    `before` ("2026-11-15", the page's `older`) asks for the days before that one, and `q` for
    what names a picture or folder."""
    found = history.page(conn, before=before, query=q)
    batch_ids = list(dict.fromkeys(each.batch_id for each in found.entries if each.batch_id))
    lines = [_batch_line(conn, each) for each in batch_ids]
    review_ids = list(dict.fromkeys(each.review_id for each in found.entries if each.review_id))
    reviews = [_review_line(conn, each) for each in review_ids]
    change_ids = list(dict.fromkeys(each.change_id for each in found.entries if each.change_id))
    changes = [_change_line(conn, each) for each in change_ids]
    return HistoryOut(
        entries=[_out(conn, each) for each in found.entries],
        older=found.older,
        batches=[line for line in lines if line is not None],
        reviews=[line for line in reviews if line is not None],
        changes=[line for line in changes if line is not None],
    )


@router.post("/history/batches/{batch_id}/undo")
def undo_batch(batch_id: int, conn: Database, quarantine: SetAside) -> BatchUndone:
    """Undoes a whole batch: its new pictures taken away (into quarantine), or its originals put
    back. Each picture's own line says why one couldn't be. Not while some of its pictures are
    still in the queue: what's made after would be left as it is."""
    _done_with(conn, batch_id)
    done, problems = history.undo_batch(conn, quarantine, batch_id, _now())
    return BatchUndone(done=done, problems=problems)


@router.post("/history/batches/{batch_id}/redo")
def redo_batch(batch_id: int, conn: Database, quarantine: SetAside) -> BatchUndone:
    """Undoes a batch's undo: its new pictures put back, or its originals replaced again."""
    _done_with(conn, batch_id)
    done, problems = history.redo_batch(conn, quarantine, batch_id, _now())
    return BatchUndone(done=done, problems=problems)


@router.post("/history/reviews/{review_id}/undo")
def undo_review(
    review_id: int, conn: Database, quarantine: SetAside, scanner: Scans, finder: Finding
) -> BatchUndone:
    """Puts back every picture a review set aside, newest first, each where it was; the library
    reads them again. Each picture's own line says why one couldn't be."""
    done, problems = history.undo_review(conn, quarantine, review_id, _now())
    if done:
        scanner.request()
        finder.wake()
    return BatchUndone(done=done, problems=problems)


@router.post("/history/changes/{change_id}/undo")
def undo_change(
    change_id: int,
    conn: Database,
    quarantine: SetAside,
    finder: Finding,
    renames: Renaming,
    scanner: Scans,
    searching: Searching,
) -> BatchUndone:
    """Puts back every picture of a change, newest first: a renamed picture's name and the names
    of the files beside it, or a deleted picture with the files beside it, each checked first and
    never over a file that has taken one since. Each picture's own line says why one couldn't
    be."""
    done, problems = history.undo_change(conn, quarantine, change_id, _now())
    if done:
        finder.regroup(conn)  # duplicates find their pictures by their names again
        renames.forget()  # and a review asked for next proposes from the names as they are
        lines = history.of_change(conn, change_id)
        if history.unknown_again(conn, [each.id for each in lines]):
            scanner.request()  # a picture put back the library had let go of: a scan finds it
        shrunk = [each for each in lines if each.kind == "shrunk" and each.undone_at]
        if shrunk:
            scanner.request()  # a new file changed since stays beside its original: a scan finds it
            _search_follows_back(searching, shrunk)
    return BatchUndone(done=done, problems=problems)


def _search_follows_back(searching: Search, lines: Sequence[Entry]) -> None:
    """What search read of shrunk pictures holds for their originals, put back (Mado's own new
    file taken away), so they aren't read again."""
    for line in lines:
        if line.note is not None or line.picture_id is None:
            continue  # the new file stayed, changed: the record stays with it
        if None in (line.size, line.modified, line.result_size, line.result_modified):
            continue
        searching.follow(
            line.picture_id,
            (line.result_size or 0, line.result_modified or 0),
            (line.size or 0, line.modified or 0),
        )


@router.get("/history/today")
def made_today(conn: Database) -> list[MadeToday]:
    """The pictures made today, newest first, for Home."""
    today = _now().date().isoformat()
    rows = conn.execute(
        """SELECT id, name, made_for, look, edit, restore, fix, depth FROM history
           WHERE kind IN ('made', 'replaced') AND undone_at IS NULL AND substr(at, 1, 10) = ?
           ORDER BY at DESC, id DESC LIMIT 12""",
        (today,),
    ).fetchall()
    return [
        MadeToday(
            id=row["id"],
            name=PureWindowsPath(row["name"]).stem,
            made_for=row["made_for"],
            look=row["look"],
            edit=row["edit"],
            restore=row["restore"],
            fix=row["fix"],
            depth=row["depth"],
        )
        for row in rows
    ]


_THUMBNAIL: dict[int | str, dict[str, Any]] = {200: {"content": {"image/webp": {}}}}


@router.get("/history/{entry_id}/thumbnail", response_class=FileResponse, responses=_THUMBNAIL)
def made_thumbnail(entry_id: int, conn: Database, paths: Paths, copies: Copies) -> FileResponse:
    """A thumbnail of the picture a line made (WebP): the library's, or made now from the picture
    itself when it's outside the library; for a 3D photo, its picture's. Only a picture Mado
    made."""
    found = history.entry(conn, entry_id)
    if found is not None and found.kind == "deleted":
        return _deleted_thumbnail(conn, paths, copies, found)
    if found is None or not found.result or found.undone_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That picture isn't there any more.")
    video = bool(found.depth and found.depth.startswith(MOTION_WORDS))
    result = Path(found.original) if video and found.original else Path(found.result)
    row = conn.execute(
        "SELECT * FROM pictures WHERE path = ? AND gone_at IS NULL AND read_at IS NOT NULL",
        (str(result),),
    ).fetchone()
    try:
        if row is not None:
            made = copies.thumbnail(Source.of(row))
        else:
            stat = result.stat()
            made = (
                paths.cache / "made" / f"{entry_id}-{version(stat.st_mtime_ns, stat.st_size)}.webp"
            )
            if not made.is_file():
                image = decode(result, kind_of(result.name) or "picture", longest=THUMBNAIL)
                save_copy(image, made, "WEBP", quality=80, method=4)
    except OSError, PictureGoneError, UnreadableError, NeedsFfmpegError, NeedsReaderError:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "That picture isn't there any more."
        ) from None
    return FileResponse(
        made, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"}
    )


def _deleted_thumbnail(
    conn: sqlite3.Connection, paths: DataPaths, copies: Previews, found: Entry
) -> FileResponse:
    """A deleted picture's thumbnail while it waits in quarantine: the one the library kept of
    it, else made from the picture in quarantine."""
    gone = HTTPException(status.HTTP_404_NOT_FOUND, "That picture isn't there any more.")
    if found.undone_at is not None or found.cleared_at is not None or not found.aside:
        raise gone
    row = conn.execute("SELECT * FROM pictures WHERE id = ?", (found.picture_id,)).fetchone()
    # The thumbnail kept of the picture as it was deleted: by its own version, never that of a
    # file found at its name since.
    deleted = version(found.modified or 0, found.size or 0)
    kept = (
        copies.kept_thumbnail(replace(Source.of(row), version=deleted))
        if row is not None and found.size is not None
        else None
    )
    if kept is None:
        aside = Path(found.aside)
        try:
            stat = aside.stat()
            shelf = paths.cache / "made"
            kept = shelf / f"{found.id}-{version(stat.st_mtime_ns, stat.st_size)}.webp"
            if not kept.is_file():
                image = decode(aside, kind_of(aside.name) or "picture", longest=THUMBNAIL)
                save_copy(image, kept, "WEBP", quality=80, method=4)
        except OSError, PictureGoneError, UnreadableError, NeedsFfmpegError, NeedsReaderError:
            raise gone from None
    return FileResponse(
        kept, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"}
    )


@router.post("/history/{entry_id}/undo")
def undo(
    entry_id: int,
    conn: Database,
    quarantine: SetAside,
    scanner: Scans,
    finder: Finding,
    renames: Renaming,
    searching: Searching,
) -> EntryOut:
    """Takes a new picture away (into quarantine, put back from here), puts a replaced original
    back (the made picture going into quarantine in its place), puts a picture set aside from
    its duplicates back where it was (the library reads it again), or a deleted one, with the
    files beside it and the pictures deleted with it (the library knows it again as it was)."""
    try:
        done = history.undo(conn, quarantine, entry_id, _now())
    except UndoError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    if done.kind == "aside":
        _keep_put_back(conn, done)
        scanner.request()
        finder.wake()
    if done.kind == "renamed":
        finder.regroup(conn)  # duplicates find it by its name again
        renames.forget()  # and a review asked for next proposes from its name as it is
    if done.kind == "shrunk":
        finder.regroup(conn)  # duplicates find it by its file again
        renames.forget()
        scanner.request()  # a new file changed since stays: a scan finds it as a picture
        _search_follows_back(searching, [done])
    if done.kind == "deleted":
        finder.regroup(conn)  # it joins its duplicates again
        renames.forget()
        unit = [done.id, *(each.id for each in history.of_change(conn, done.change_id or -1))]
        if history.unknown_again(conn, unit):
            scanner.request()  # one the library had let go of: a scan finds it
    return _out(conn, done)


def _keep_put_back(conn: sqlite3.Connection, line: Entry) -> None:
    """A picture put back on its own is one the owner keeps: setting its group aside again
    leaves it. (A whole review put back is the review as it was, Mado's picks and all.)"""
    row = conn.execute(
        "SELECT id, size, modified FROM pictures WHERE path = ?", (line.original,)
    ).fetchone()
    if row is None:
        return
    with conn:
        conn.execute(
            """INSERT INTO choices (picture_id, keep, size, modified, at) VALUES (?, 1, ?, ?, ?)
               ON CONFLICT (picture_id) DO UPDATE SET keep = 1, size = excluded.size,
                   modified = excluded.modified, at = excluded.at""",
            (row["id"], row["size"], row["modified"], _now().isoformat(timespec="seconds")),
        )


@router.post("/history/{entry_id}/redo")
def redo(entry_id: int, conn: Database, quarantine: SetAside) -> EntryOut:
    """Puts a new picture that was taken away back where it was, or replaces an original put
    back again (the original going into quarantine once more)."""
    try:
        done = history.redo(conn, quarantine, entry_id, _now())
    except UndoError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    return _out(conn, done)


@router.post("/history/clear")
def clear_history(body: ClearHistory, conn: Database) -> Cleared:
    """Forgets what Mado did before the last day, week or month, or all of it. What still waits
    in quarantine stays, so it can be put back, and no picture changes."""
    return Cleared(cleared=history.clear(conn, keep=KEEPS[body.keep], now=_now()))


@router.get("/quarantine")
def set_aside(conn: Database, quarantine: SetAside) -> list[DriveAside]:
    """What waits in quarantine on each drive."""
    found: list[DriveAside] = []
    for drive, there in sorted(waiting(conn).items()):
        if not there.bytes:
            continue
        folder = quarantine.root(Path(f"{drive}/"))
        found.append(
            DriveAside(
                drive=drive,
                folder=str(folder),
                bytes=there.bytes,
                pictures=there.pictures,
                deleted=there.deleted,
                duplicates=there.duplicates,
                originals=there.originals,
                made=there.made,
                shrunk=there.shrunk,
            )
        )
    return found


@router.post("/quarantine/empty")
def empty_quarantine(body: EmptyQuarantine, conn: Database, quarantine: SetAside) -> Emptied:
    """Deletes everything set aside on a drive now, before its days are up: it can't be put
    back. History says so."""
    with history.MOVES:  # nothing set aside or put back meanwhile
        try:
            freed = empty(conn, quarantine, body.drive, now=_now(), shown=body.pictures)
        except MoreSetAsideError as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    return Emptied(bytes=freed)


def _out(conn: sqlite3.Connection, found: Entry) -> EntryOut:
    gone = found.cleared_at is not None
    result_gone: Literal["outside", "deleted", "aside"] | None = None
    if found.kind == "made" and found.undone_at is None and history.result_gone(found):
        result_gone = history.result_aside(conn, found) or "outside"
    can_undo = found.undone_at is None and (
        (found.kind == "made" and found.result is not None and result_gone is None)
        or (found.kind in ("replaced", "aside") and found.aside is not None and not gone)
        or (found.kind == "renamed" and found.moving is None and found.result is not None)
        or (
            found.kind in ("deleted", "shrunk")
            and found.moving is None
            and found.aside is not None
            and not gone
        )
    )
    can_redo = (
        found.kind not in ("emptied", "aside", "deleted", "shrunk")
        and found.undone_at is not None
        and found.aside is not None
        and not gone
    )
    return EntryOut(
        id=found.id,
        at=found.at,
        kind=found.kind,
        name=found.name,
        made_for=found.made_for,
        look=found.look,
        edit=found.edit,
        restore=found.restore,
        fix=found.fix,
        depth=found.depth,
        original=found.original,
        result=found.result,
        result_name=PureWindowsPath(found.result).name if found.result else None,
        aside=found.aside if not gone else None,
        aside_until=_until(found.aside_at) if found.aside and not gone else None,
        cleared_at=found.cleared_at,
        cleared_by=found.cleared_by,
        undone_at=found.undone_at,
        bytes=found.bytes,
        picture=_picture(conn, found),
        can_undo=can_undo,
        can_redo=can_redo,
        batch=found.batch_id,
        kept_name=PureWindowsPath(found.kept).name if found.kept else None,
        review=found.review_id,
        change=found.change_id,
        sidecars=[before for before, _after in found.sidecars],
        note=found.note,
        result_gone=result_gone,
    )


def _working(conn: sqlite3.Connection, batch_id: int) -> bool:
    """Whether some of a batch's pictures are still in the queue."""
    found = conn.execute(
        "SELECT 1 FROM jobs WHERE batch_id = ? AND state IN ('queued', 'running') LIMIT 1",
        (batch_id,),
    ).fetchone()
    return found is not None


def _done_with(conn: sqlite3.Connection, batch_id: int) -> None:
    if _working(conn, batch_id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Some of its pictures are still in the queue. Once they're made, or taken out of "
            "the queue, this undoes all of it.",
        )


def _batch_line(conn: sqlite3.Connection, batch_id: int) -> BatchLine | None:
    """A batch's one line in History."""
    row = conn.execute(
        """SELECT b.*, w.path AS watch_path FROM batches AS b
           LEFT JOIN watch_folders AS w ON w.id = b.watch_id WHERE b.id = ?""",
        (batch_id,),
    ).fetchone()
    if row is None:
        return None
    # Counted by SQLite: a batch can hold thousands of lines.
    counts = conn.execute(
        """SELECT COUNT(*) FILTER (WHERE h.undone_at IS NULL) AS made,
                  COUNT(*) FILTER (WHERE h.undone_at IS NOT NULL) AS undone,
                  COUNT(*) FILTER (WHERE h.undone_at IS NULL AND (
                      (h.kind = 'made' AND h.result IS NOT NULL)
                      OR (h.kind = 'replaced' AND h.aside IS NOT NULL AND h.cleared_at IS NULL)
                  )) AS undoable,
                  COUNT(*) FILTER (WHERE h.undone_at IS NOT NULL AND h.aside IS NOT NULL
                                   AND h.cleared_at IS NULL) AS redoable
           FROM history AS h JOIN jobs AS j ON j.id = h.job_id WHERE j.batch_id = ?""",
        (batch_id,),
    ).fetchone()
    aside = conn.execute(
        """SELECT h.aside, h.aside_at FROM history AS h JOIN jobs AS j ON j.id = h.job_id
           WHERE j.batch_id = ? AND h.aside IS NOT NULL AND h.cleared_at IS NULL
           ORDER BY h.id DESC LIMIT 1""",
        (batch_id,),
    ).fetchone()
    newest = history.of_batch(conn, batch_id, limit=10)
    steps, saving = batches.kept_steps(row["steps"])
    failed = [
        Path(each["source"]).name
        for each in conn.execute(
            "SELECT source FROM jobs WHERE batch_id = ? AND state = 'failed' ORDER BY position",
            (batch_id,),
        )
    ]
    order = batches.first_order(conn, batch_id)
    made_for, look, edit = order.get("label"), order.get("look"), order.get("edit")
    fix, depth, restore = order.get("fix"), order.get("depth"), order.get("restore")
    started = row["started_at"]
    try:
        overnight = started is not None and at_night(datetime.fromisoformat(started))
    except ValueError:
        overnight = False
    watch = row["watch_path"]
    return BatchLine(
        id=batch_id,
        name=row["name"],
        source=row["source"],
        watch=PureWindowsPath(watch).name if watch else None,
        how="replace" if saving.get("how") == "replace" else "new",
        made_for=made_for if isinstance(made_for, str) else None,
        look=look if isinstance(look, str) else None,
        edit=edit if isinstance(edit, str) else None,
        restore=restore if isinstance(restore, str) else None,
        fix=fix if isinstance(fix, str) else None,
        depth=depth if isinstance(depth, str) else None,
        purpose=batches.purpose_of(conn, steps),
        saved_as=str(saving.get("format", "JPEG")) if not steps else None,
        into=batches.into_words(saving, row["shared"]),
        made=counts["made"],
        undone=counts["undone"],
        failed=failed,
        overnight=overnight,
        can_undo=counts["undoable"] > 0,
        can_redo=counts["redoable"] > 0,
        working=_working(conn, batch_id),
        drive=str(aside["aside"])[:2] if aside else None,
        aside_until=_until(aside["aside_at"]) if aside else None,
        picture=next(
            (found for each in newest if (found := _picture(conn, each)) is not None), None
        ),
    )


def _review_line(conn: sqlite3.Connection, review_id: int) -> ReviewLine | None:
    """A review's one line in History."""
    row = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
    if row is None:
        return None
    lines = history.of_review(conn, review_id)
    waiting = [
        each for each in lines if each.undone_at is None and each.aside and not each.cleared_at
    ]
    drives = sorted({PureWindowsPath(each.aside or "").drive.upper() for each in waiting} - {""})
    until = [day for each in waiting if (day := _until(each.aside_at)) is not None]
    return ReviewLine(
        id=review_id,
        at=row["at"],
        duplicates=row["duplicates"],
        bursts=row["bursts"],
        pictures=len(lines),
        bytes=sum(each.bytes or 0 for each in lines),
        back=sum(1 for each in lines if each.undone_at is not None),
        cleared=sum(1 for each in lines if each.cleared_at is not None),
        can_undo=bool(waiting),
        drives=drives,
        aside_until=max(until) if until else None,
        picture=next(
            (found for each in lines[:10] if (found := _picture(conn, each)) is not None), None
        ),
    )


def _change_line(conn: sqlite3.Connection, change_id: int) -> ChangeLine | None:
    """A change's one line in History, counted by SQLite: one can rename many thousands."""
    row = conn.execute(
        """SELECT c.*, COUNT(h.id) AS pictures,
                  COUNT(h.id) FILTER (WHERE h.undone_at IS NOT NULL) AS back,
                  COUNT(h.id) FILTER (WHERE h.undone_at IS NULL AND h.cleared_at IS NULL)
                      AS standing
           FROM changes AS c
           LEFT JOIN history AS h ON h.change_id = c.id AND h.moving IS NULL
           WHERE c.id = ? GROUP BY c.id""",
        (change_id,),
    ).fetchone()
    if row is None:
        return None
    folders = {
        str(PureWindowsPath(each["original"]).parent).casefold()
        for each in conn.execute(
            "SELECT original FROM history WHERE change_id = ? AND moving IS NULL", (change_id,)
        )
        if each["original"]
    }
    newest = history.of_change(conn, change_id, limit=10)
    held = conn.execute(  # a shrunk picture put back frees nothing; one cleared, it's gone
        """SELECT COALESCE(SUM(bytes) FILTER (WHERE kind <> 'shrunk' OR undone_at IS NULL), 0)
                      AS bytes,
                  COUNT(*) FILTER (WHERE cleared_at IS NOT NULL AND undone_at IS NULL) AS cleared
           FROM history WHERE change_id = ? AND moving IS NULL""",
        (change_id,),
    ).fetchone()
    waiting_ = conn.execute(
        """SELECT aside, aside_at FROM history
           WHERE change_id = ? AND aside IS NOT NULL AND cleared_at IS NULL
             AND undone_at IS NULL AND moving IS NULL""",
        (change_id,),
    ).fetchall()
    drives = sorted({PureWindowsPath(each["aside"]).drive.upper() for each in waiting_} - {""})
    until = [day for each in waiting_ if (day := _until(each["aside_at"])) is not None]
    return ChangeLine(
        id=change_id,
        kind=row["kind"],
        at=row["at"],
        state=row["state"],
        asked=row["asked"],
        pictures=row["pictures"],
        back=row["back"],
        folders=len(folders),
        can_undo=row["standing"] > 0 and row["state"] != "running",
        picture=next(
            (found for each in newest if (found := _picture(conn, each)) is not None), None
        ),
        left=[LeftOut(name=each.name, why=each.why) for each in left_of(row["left"])],
        bytes=held["bytes"],
        cleared=held["cleared"],
        drives=drives,
        aside_until=max(until) if until else None,
    )


def _picture(conn: sqlite3.Connection, found: Entry) -> PictureRef | None:
    """The picture to show beside a line: the one made, while it's in the library, else its
    original; for a picture set aside, itself once it's back, else the one its group kept; for a
    picture deleted, itself once it's back, by its number (while it waits, its thumbnail comes
    from the line: `/history/{id}/thumbnail`)."""
    if found.kind == "deleted":
        row = conn.execute(
            """SELECT id, modified, size FROM pictures WHERE id = ? AND gone_at IS NULL
               AND read_at IS NOT NULL AND problem IS NULL""",
            (found.picture_id,),
        ).fetchone()
        if found.undone_at is None or row is None:
            return None
        return PictureRef(id=row["id"], version=version(row["modified"], row["size"]))
    paths = (
        (found.original, found.kept) if found.kind == "aside" else (found.result, found.original)
    )
    for path in paths:
        if not path:
            continue
        row = conn.execute(
            """SELECT id, modified, size FROM pictures
               WHERE path = ? AND gone_at IS NULL AND read_at IS NOT NULL AND problem IS NULL""",
            (path,),
        ).fetchone()
        if row is not None:
            return PictureRef(id=row["id"], version=version(row["modified"], row["size"]))
    return None


def _until(aside_at: str | None) -> str | None:
    if not aside_at:
        return None
    try:
        return (datetime.fromisoformat(aside_at) + timedelta(days=DAYS)).date().isoformat()
    except ValueError:
        return None


def _now() -> datetime:
    return datetime.now().astimezone()
