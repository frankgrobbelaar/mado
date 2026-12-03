"""Shrinking the library: what shrinking the pictures picked takes, for the review that asks first
(nothing changes till the owner says), with what it frees estimated from a sample; and shrinking
them in the background, a picture at a time, each new file checked before its original moves
into quarantine (mado/shrinking.py). `/changes/{id}` says how it goes, and History puts each
original back."""

from collections.abc import Sequence
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import Field

from mado.api.changes import ChangeOut, change_out
from mado.api.common import ApiModel, Changing, Database, Shrinking
from mado.api.jobs import PictureRef
from mado.changes import BusyError
from mado.core.shrinking import WHY, Into, Way, Why
from mado.previews import version
from mado.renaming import Pick
from mado.shrinking import Candidate, Estimate, Review, ShrinkingError, folders_of, freed_by

router = APIRouter()

NAMES = 20  # names said of each reason a picture stays as it is
SHOWN = 4  # pictures shown of each folder
FOLDERS = 500  # folders listed at most


class ShrinkPick(ApiModel):
    how: Literal["library", "folder", "ticked"]
    folder: int | None = None
    dir: str = ""
    ids: Annotated[list[int], Field(default_factory=list[int], max_length=100_000)]


class ShrinkIn(ApiModel):
    pick: ShrinkPick
    way: Literal["exact", "smaller"] = "exact"  # the estimate works this way out first


class ShrinkFolder(ApiModel):
    path: str
    pictures: int  # it'd shrink
    bytes: int  # they hold now
    freed: int | None  # about what they'd free, once their kinds are sampled
    jpeg_xl: int  # becoming JPEG XL
    avif: int  # becoming AVIF
    webp: int  # becoming WebP
    shown: list[PictureRef]


class ShrinkStays(ApiModel):
    """Pictures that stay as they are, for one reason."""

    why: Literal[
        "raw", "heif", "compact", "gif", "hdr", "huge", "other", "unread", "damaged", "queued",
        "away", "taken",
    ]  # fmt: skip
    label: str  # in words: "Camera RAW: the camera's own data, kept as it is"
    count: int
    names: list[str]  # the first few


class ShrinkWay(ApiModel):
    """What one way shrinks: Exact (JPEGs as JPEG XL) or Smaller (JPEGs as AVIF)."""

    way: Literal["exact", "smaller"]
    pictures: int
    bytes: int
    freed: int | None  # about what it frees, once every kind among them is sampled
    sampled: int  # pictures the estimate came from
    estimating: bool  # still working it out
    folders: list[ShrinkFolder]
    more_folders: int  # past those listed
    stays: list[ShrinkStays]


class ShrinkReview(ApiModel):
    id: str
    exact: ShrinkWay
    smaller: ShrinkWay
    outside: int  # ticked pictures from outside the library, which shrinking leaves
    library_ready: bool  # Mado's JPEG XL library is here: Exact can start
    waiting_for_library: bool  # the estimate of Exact waits for it
    running: ChangeOut | None  # a change Mado is making now: shrinking waits for it


class ShrinkAsk(ApiModel):
    way: Literal["exact", "smaller"] = "exact"
    # folders left out, by their paths
    leave_out: Annotated[list[str], Field(default_factory=list[str], max_length=10_000)]


@router.post("/shrinks")
def review(body: ShrinkIn, conn: Database, shrinks: Shrinking, changes: Changing) -> ShrinkReview:
    """What shrinking the pictures picked takes, both ways, its estimate worked out in the
    background: nothing changes till the owner says."""
    pick = Pick(body.pick.how, body.pick.folder, body.pick.dir, tuple(body.pick.ids))
    if pick.how == "folder" and pick.folder is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Which folder?")
    found = shrinks.review(conn, pick, body.way)
    return _out(found, shrinks.estimate_of(found.id), shrinks.library_ready(), changes)


@router.get("/shrinks/{review_id}")
def review_again(review_id: str, shrinks: Shrinking, changes: Changing) -> ShrinkReview:
    """A review as its estimate has got: asked again while it's being worked out."""
    found = shrinks.review_of(review_id)
    if found is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "Mado let go of that review: ask for it again."
        )
    return _out(found, shrinks.estimate_of(found.id), shrinks.library_ready(), changes)


@router.post("/shrinks/{review_id}/shrink", status_code=status.HTTP_202_ACCEPTED)
def shrink(review_id: str, body: ShrinkAsk, shrinks: Shrinking) -> ChangeOut:
    """Shrinks what the review chose, the way chosen, but the folders left out, a picture at a
    time: `/changes/{id}` says how it goes."""
    way: Way = body.way
    try:
        return change_out(shrinks.shrink(review_id, way, body.leave_out))
    except (ShrinkingError, BusyError) as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None


def _out(found: Review, estimate: Estimate, ready: bool, changes: Changing) -> ShrinkReview:
    running = changes.running()
    return ShrinkReview(
        id=found.id,
        exact=_way(found, "exact", estimate),
        smaller=_way(found, "smaller", estimate),
        outside=sum(1 for why, _name in found.left if why == "outside"),
        library_ready=ready,
        waiting_for_library=estimate.waiting,
        running=change_out(running) if running is not None else None,
    )


def _way(found: Review, way: Way, estimate: Estimate) -> ShrinkWay:
    chosen = found.chosen(way)
    folders: list[ShrinkFolder] = []
    listed = list(folders_of(found, way))
    for path, pictures in listed[:FOLDERS]:
        folders.append(_folder(str(path), pictures, estimate))
    freed, sampled = freed_by(chosen, estimate)
    stays: dict[Why, list[Candidate]] = {}
    for why, each in found.staying(way):
        stays.setdefault(why, []).append(each)
    return ShrinkWay(
        way=way,
        pictures=len(chosen),
        bytes=sum(each.seen.size for each, _made in chosen),
        freed=freed,
        sampled=sampled,
        estimating=way in estimate.working,
        folders=folders,
        more_folders=max(0, len(listed) - FOLDERS),
        stays=[
            ShrinkStays(
                why=why,
                label=WHY[why],
                count=len(some),
                names=[each.seen.name for each in some[:NAMES]],
            )
            for why, some in stays.items()
        ],
    )


def _folder(
    path: str, pictures: Sequence[tuple[Candidate, Into]], estimate: Estimate
) -> ShrinkFolder:
    freed, _sampled = freed_by(pictures, estimate)
    count = {"JPEG XL": 0, "AVIF": 0, "WebP": 0}
    for _each, made in pictures:
        count[made] += 1
    return ShrinkFolder(
        path=path,
        pictures=len(pictures),
        bytes=sum(each.seen.size for each, _made in pictures),
        freed=freed,
        jpeg_xl=count["JPEG XL"],
        avif=count["AVIF"],
        webp=count["WebP"],
        shown=[
            PictureRef(id=each.seen.id, version=version(each.modified, each.seen.size))
            for each, _made in pictures[:SHOWN]
        ],
    )
