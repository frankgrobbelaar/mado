"""Renaming by date taken: new names proposed for the library's pictures (a folder with the
folders in it, the pictures ticked, or all of it), a page of them at a time for the review, and
renaming those the owner leaves ticked, in the background (mado/renaming.py)."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import Field

from mado.api.changes import ChangeOut, change_out
from mado.api.common import ApiModel, Changing, Database, Renaming
from mado.api.jobs import PictureRef
from mado.changes import BusyError
from mado.core.renaming import Row, offset_words
from mado.previews import version
from mado.renaming import Pick, Placed, Proposal, RenamingError

router = APIRouter()

PAGE = 30  # rows a page, unless asked for fewer
NAMES = 20  # names said of each reason a picture is left out

type PatternIn = Literal["date", "date-name", "compact"]


class RenamePickIn(ApiModel):
    how: Literal["library", "folder", "ticked"]
    folder: int | None = None  # a library folder's number ('folder')
    dir: Annotated[str, Field(max_length=4000)] = ""  # a folder inside it: "2026/Trip"
    ids: Annotated[list[int], Field(default_factory=list[int], max_length=100_000)]  # 'ticked'


class ProposeIn(ApiModel):
    pick: RenamePickIn
    pattern: PatternIn = "date"
    guesses: bool = False  # a picture without a date taken named by its file's time


class LeftGroup(ApiModel):
    """Pictures the review leaves as they are, for one reason."""

    why: Literal[
        "undated", "unread", "broken", "queued", "paired", "away", "outside", "long", "unlisted"
    ]
    count: int
    names: list[str]  # the first few


class ProposalOut(ApiModel):
    id: str
    pattern: PatternIn
    guesses: bool
    pictures: int  # pictures renaming renames, sidecars apart
    rows: int  # rows of the review: a picture, or a camera's RAW and its JPEG
    sidecars: int  # files beside them renamed with them
    folders: int  # the folders they're in
    named: int  # pictures named so already, left as they are
    guessed: int  # pictures named by their file's time
    left: list[LeftGroup]
    examples: dict[str, str]  # what each pattern names the first picture
    keys: list[int]  # every row's key, in the review's order: ticks are counted by them
    sizes: dict[str, int]  # the pictures of each row with more than one (a RAW and its JPEG)
    running: ChangeOut | None  # a change Mado is making now: renaming waits for it


class RenameFile(ApiModel):
    id: int | None  # the picture; None for a file beside it
    old: str
    new: str
    raw: bool


class RenameRow(ApiModel):
    key: int  # its first picture's number: a tick leaves it out by this
    folder: str
    pictures: list[RenameFile]
    sidecars: list[RenameFile]
    taken_at: str  # the moment its name comes from: "2026-11-14T18:42:07"
    guess: bool  # its file's time, as it has no date taken
    subsec: str | None  # its sub-seconds as the camera wrote them, when its second is shared
    offset: str | None  # its clock's offset from UTC as written ("+02:00"), likewise
    second: int  # the rows of its folder taken in its second
    cameras: list[str]  # the cameras of its second, when there's more than one
    held: str | None  # a file in its folder with its name, so it's numbered
    picture: PictureRef  # a picture to show beside it


class RenamePage(ApiModel):
    rows: list[RenameRow]
    next: int | None  # where the next page starts; None on the last


class RenameAsk(ApiModel):
    # the rows ticked off, by their keys
    leave_out: Annotated[list[int], Field(default_factory=list[int], max_length=100_000)]


@router.post("/renames")
def propose(body: ProposeIn, conn: Database, renames: Renaming, changes: Changing) -> ProposalOut:
    """New names for the pictures picked, from the moment each was taken, for the review: nothing
    is renamed till the owner says. A picture from outside the library is left out, as is one
    without a date taken (unless `guesses`), named so already, still to read, that won't open,
    waiting in the queue, on a drive that isn't connected, or whose path would grow too long."""
    pick = Pick(body.pick.how, body.pick.folder, body.pick.dir, tuple(body.pick.ids))
    if pick.how == "folder" and pick.folder is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Say which folder to rename.")
    found = renames.propose(conn, pick, body.pattern, body.guesses)
    running = changes.running()
    return _proposal_out(found, change_out(running) if running is not None else None)


@router.get("/renames/{proposal_id}")
def page(
    proposal_id: str,
    renames: Renaming,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = PAGE,
) -> RenamePage:
    """A page of a review's rows: folders by their paths, each folder's oldest first."""
    found = renames.proposal(proposal_id)
    if found is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "That review was let go: Mado restarted, or renamed pictures since. Ask for it again "
            "from the Library.",
        )
    rows = found.rows[offset : offset + limit]
    more = offset + limit < len(found.rows)
    return RenamePage(rows=[_row_out(each) for each in rows], next=offset + limit if more else None)


@router.post("/renames/{proposal_id}/rename", status_code=status.HTTP_202_ACCEPTED)
def rename(proposal_id: str, body: RenameAsk, renames: Renaming) -> ChangeOut:
    """Renames what the review proposed but the rows ticked off, in the background, a picture at
    a time, each checked first: `/changes/{id}` says how it goes. 409 while another change runs."""
    try:
        started = renames.rename(proposal_id, body.leave_out)
    except RenamingError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    except BusyError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    return change_out(started)


def _proposal_out(found: Proposal, running: ChangeOut | None) -> ProposalOut:
    return ProposalOut(
        id=found.id,
        pattern=found.pattern,
        guesses=found.guesses,
        pictures=found.pictures,
        rows=len(found.rows),
        sidecars=sum(len(placed.row.sidecars) for placed in found.rows),
        folders=len({str(placed.folder).casefold() for placed in found.rows}),
        named=found.named,
        guessed=found.guessed,
        left=[
            LeftGroup(why=why, count=len(names), names=list(names[:NAMES]))
            for why, names in found.left.items()
            if names
        ],
        examples={str(pattern): name for pattern, name in found.examples.items()},
        keys=[placed.row.unit.key for placed in found.rows],
        sizes={
            str(placed.row.unit.key): len(placed.row.unit.shots)
            for placed in found.rows
            if len(placed.row.unit.shots) > 1
        },
        running=running,
    )


def _row_out(placed: Placed) -> RenameRow:
    row: Row = placed.row
    shots = {shot.name: shot for shot in row.unit.shots}
    shown = next((shot for shot in row.unit.shots if not shot.raw), row.unit.shots[0])
    return RenameRow(
        key=row.unit.key,
        folder=str(placed.folder),
        pictures=[
            RenameFile(id=shots[each.old].id, old=each.old, new=each.new, raw=shots[each.old].raw)
            for each in row.pictures
        ],
        sidecars=[
            RenameFile(id=None, old=each.old, new=each.new, raw=False) for each in row.sidecars
        ],
        taken_at=row.taken.isoformat(timespec="seconds"),
        guess=row.guess,
        subsec=row.moment.subsec,
        offset=offset_words(row.moment.offset) if row.moment.offset is not None else None,
        second=row.second,
        cameras=list(row.cameras),
        held=row.held,
        picture=PictureRef(id=shown.id, version=version(shown.modified, shown.size)),
    )
