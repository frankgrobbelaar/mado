"""Deleting pictures: what deleting the pictures picked takes, for the dialog that asks first
(nothing is deleted till the owner says), and deleting them into quarantine in the background, a
picture at a time, each checked first (mado/deleting.py). `/changes/{id}` says how it goes, and
History puts them back."""

from pathlib import PureWindowsPath
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import Field

from mado.api.changes import ChangeOut, change_out
from mado.api.common import ApiModel, Changing, Database, Deleting
from mado.api.jobs import PictureRef
from mado.changes import BusyError
from mado.deleting import Asked, DeletingError, Plan, Why
from mado.previews import version
from mado.wallpaper import Studio

router = APIRouter()

NAMES = 20  # names said of each kind
SHOWN = 6  # pictures the dialog shows


class DeletingPicture(ApiModel):
    id: int
    version: str  # as it was shown: one that changed since is left out


class DeletingIn(ApiModel):
    pictures: Annotated[list[DeletingPicture], Field(max_length=100_000)]


class DeletingLeft(ApiModel):
    """Pictures that can't go now, for one reason."""

    # 'gone': not in the library any more; 'changed' since it was shown; 'pasted': Mado's own
    # copy; 'aside': waiting in a quarantine already; 'queued': waiting in the queue; 'away': its
    # drive isn't connected; 'unlisted': Mado couldn't look in its folder
    why: Literal["gone", "changed", "pasted", "aside", "queued", "away", "unlisted"]
    count: int
    names: list[str]  # the first few


class DeletingPlan(ApiModel):
    id: str
    pictures: int  # the pictures that go, as asked
    bytes: int  # what they hold, the files beside them with them
    names: list[str]  # the first few of them
    shown: list[PictureRef]  # the first few, to show
    sidecars: int  # the files beside them that go with them
    sidecar_names: list[str]
    sidecars_with: int  # and with the pictures of the same moment too (what they share with them)
    sidecar_names_with: list[str]
    drives: list[str]  # where they'd wait in quarantine: "D:"
    outside: int  # of them, from outside the library
    partners: int  # a camera's RAW or JPEG of the same moment beside them, not asked for
    partner_raws: int  # how many of those are RAWs (the rest JPEGs and the like)
    partner_names: list[str]
    partner_bytes: int  # what deleting those too adds, with the files they share
    favourites: int  # of the pictures that go, the owner's favourites
    favourites_with: int  # with the pictures of the same moment too
    favourite_names: list[str]
    wallpaper: list[str]  # of the pictures that go, those Mado's wallpaper on the desktop shows
    wallpaper_with: list[str]  # and with the pictures of the same moment too
    daily: bool  # the daily wallpaper could choose one of them
    daily_with: bool  # or one of them with the pictures of the same moment
    left: list[DeletingLeft]
    running: ChangeOut | None  # a change Mado is making now: deleting waits for it


class DeleteAsk(ApiModel):
    partners: bool = False  # the RAWs and JPEGs of the same moment go too


@router.post("/deleting")
def plan(
    body: DeletingIn, conn: Database, deletes: Deleting, changes: Changing, request: Request
) -> DeletingPlan:
    """What deleting the pictures picked takes, for the dialog that asks first: nothing is
    deleted till the owner says. A picture changed since it was shown, waiting in the queue, on a
    drive that isn't connected, pasted, or in a quarantine already is left out, saying why."""
    found = deletes.plan(conn, [Asked(each.id, each.version) for each in body.pictures])
    running = changes.running()
    studio: Studio = request.app.state.wallpaper
    return _plan_out(conn, found, studio, change_out(running) if running is not None else None)


@router.post("/deleting/{plan_id}", status_code=status.HTTP_202_ACCEPTED)
def delete(plan_id: str, body: DeleteAsk, deletes: Deleting) -> ChangeOut:
    """Deletes what the dialog showed (with the pictures of the same moment, when asked), into
    quarantine in the background, a picture at a time, each checked first: `/changes/{id}` says
    how it goes, and History puts them back. 409 while another change runs."""
    try:
        started = deletes.delete(plan_id, body.partners)
    except DeletingError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    except BusyError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    return change_out(started)


def _plan_out(
    conn: Database, found: Plan, studio: Studio, running: ChangeOut | None
) -> DeletingPlan:
    alone = [shot for unit in found.alone for shot in unit.going.shots]
    with_them = [shot for unit in found.together for shot in unit.going.shots]
    sidecars = [side.name for unit in found.alone for side in unit.going.sidecars]
    sidecars_with = [side.name for unit in found.together for side in unit.going.sidecars]
    going = {shot.id for shot in alone}
    going_with = {shot.id for shot in with_them}
    showing = studio.showing(conn) if alone else set[int]()
    left: dict[Why, list[str]] = {}
    for why, name in found.left:
        left.setdefault(why, []).append(name)
    shown: list[PictureRef] = []
    for shot in alone[:SHOWN]:
        shown.append(PictureRef(id=shot.id, version=version(shot.modified, shot.size)))
    drives = sorted({PureWindowsPath(unit.folder).drive.upper() for unit in found.alone} - {""})
    return DeletingPlan(
        id=found.id,
        pictures=len(alone),
        bytes=found.bytes(partners=False),
        names=[shot.name for shot in alone[:NAMES]],
        shown=shown,
        sidecars=len(sidecars),
        sidecar_names=sidecars[:NAMES],
        sidecars_with=len(sidecars_with),
        sidecar_names_with=sidecars_with[:NAMES],
        drives=drives,
        outside=sum(unit.pictures for unit in found.alone if unit.outside),
        partners=len(found.partners),
        partner_raws=sum(1 for shot in found.partners if shot.raw),
        partner_names=[shot.name for shot in found.partners[:NAMES]],
        partner_bytes=found.bytes(partners=True) - found.bytes(partners=False),
        favourites=len(found.favourites & going),
        favourites_with=len(found.favourites & going_with),
        favourite_names=[shot.name for shot in alone if shot.id in found.favourites][:NAMES],
        wallpaper=[shot.name for shot in alone if shot.id in showing][:NAMES],
        wallpaper_with=[shot.name for shot in with_them if shot.id in showing][:NAMES],
        daily=_daily(conn, studio, found, going),
        daily_with=_daily(conn, studio, found, going_with),
        left=[
            DeletingLeft(why=why, count=len(names), names=names[:NAMES])
            for why, names in left.items()
        ],
        running=running,
    )


def _daily(conn: Database, studio: Studio, found: Plan, ids: set[int]) -> bool:
    """Whether the daily wallpaper, turned on, could choose one of these pictures: a favourite,
    when it chooses from them, else one in the library folder it chooses from."""
    daily = studio.chosen(conn).daily
    if not ids or not daily.on:
        return False
    if daily.folder is None:
        return bool(found.favourites & ids)
    wanted = list(ids)
    for start in range(0, len(wanted), 900):
        some = wanted[start : start + 900]
        marks = ", ".join("?" for _ in some)
        sql = f"SELECT 1 FROM pictures WHERE folder_id = ? AND id IN ({marks}) LIMIT 1"  # noqa: S608 - ?s
        if conn.execute(sql, [daily.folder, *some]).fetchone() is not None:
            return True
    return False
