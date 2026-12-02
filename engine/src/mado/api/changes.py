"""Checked changes the owner approved (renaming by date taken, deleting pictures, shrinking the
library): how one is going, and pausing or stopping it after the picture it's on
(mado/changes.py)."""

from typing import Literal

from fastapi import APIRouter, HTTPException, status

from mado.api.common import ApiModel, Changing, Database
from mado.changes import Run

router = APIRouter()


class LeftOut(ApiModel):
    name: str
    why: str  # a sentence: what was wrong, and what Mado did


class ChangeOut(ApiModel):
    id: int
    kind: Literal["rename", "delete", "shrink"]
    state: Literal["running", "done", "stopped", "cut"]  # stopped by the owner; cut by Mado closing
    asked: int  # pictures it was to change
    done: int  # pictures changed so far
    left: list[LeftOut]  # left as they were, and why (while the engine that made it runs)
    current: str | None  # the picture it's on
    at: str  # when the owner approved it
    finished_at: str | None
    paused: bool  # waiting, after the picture it was on, till the owner goes on


@router.get("/changes/running")
def running(changes: Changing) -> ChangeOut | None:
    """The change running now, if one is."""
    found = changes.running()
    return change_out(found) if found is not None else None


@router.get("/changes/{change_id}")
def change(change_id: int, conn: Database, changes: Changing) -> ChangeOut:
    """How a change is going, or went."""
    found = changes.find(conn, change_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mado doesn't know that change.")
    return change_out(found)


@router.post("/changes/{change_id}/stop")
def stop(change_id: int, conn: Database, changes: Changing) -> ChangeOut:
    """Stops a change after the picture it's on: what's done stays done, and History has it."""
    found = changes.stop(change_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That change isn't running.")
    return change_out(changes.find(conn, change_id) or found)


@router.post("/changes/{change_id}/pause")
def pause(change_id: int, conn: Database, changes: Changing) -> ChangeOut:
    """Pauses a change after the picture it's on, till it's asked to go on."""
    found = changes.pause(change_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That change isn't running.")
    return change_out(found)


@router.post("/changes/{change_id}/resume")
def resume(change_id: int, conn: Database, changes: Changing) -> ChangeOut:
    """A paused change goes on from where it paused."""
    found = changes.resume(change_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That change isn't running.")
    return change_out(found)


def change_out(run: Run) -> ChangeOut:
    return ChangeOut(
        id=run.id,
        kind=run.kind,
        state=run.state,
        asked=run.asked,
        done=run.done,
        left=[LeftOut(name=each.name, why=each.why) for each in run.left],
        current=run.current,
        at=run.at,
        finished_at=run.finished_at,
        paused=run.paused,
    )
