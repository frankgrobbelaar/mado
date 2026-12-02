"""A picture's caption, for its page: what Mado wrote of it, or the owner's own words, which Mado
never writes over; and writing one there and then for a picture from outside the library, which
no reading reads by itself (docs/stack/captions.md)."""

import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import Field

from mado.api.common import ApiModel, Captioning, Database, Searching, Toolbox
from mado.api.tools import Tool, tool_of
from mado.captions import OWN_MOST, CaptionError, Captions, in_a_quarantine
from mado.directml import ModelError
from mado.florence import FLORENCE
from mado.search import LISTED, Search
from mado.tools import Tools

router = APIRouter()

type State = Literal[
    "shown",  # there's a caption: the owner's words or Mado's
    "writing",  # Mado writes it next (one from outside the library: as the owner asked)
    "paused",  # it waits while reading the library is paused
    "model",  # it waits for Florence-2 (`model` says where its download has got)
    "problem",  # Florence-2 couldn't run (`said` says why): Try again
    "off",  # the owner turned captions off
    "small",  # too small for Mado to say what it shows
    "empty",  # Mado read it and found nothing to say
    "unreadable",  # it couldn't be read for one now: tried again after the next scan
    "outside",  # from outside the library: written when asked (Describe it)
    "none",  # it won't be: a picture that won't open, or one waiting in a quarantine
]


class CaptionOut(ApiModel):
    """A picture's caption, as its page shows it."""

    text: str | None  # what's shown: the owner's own words, else Mado's; None while there's none
    by: Literal["you", "mado"] | None  # whose words they are
    mado: str | None  # Mado's caption for the picture as it is now, for the editor's "Mado's"
    changed: bool  # the owner's words were written before the picture changed
    state: State
    said: str | None = None  # what stopped Florence-2, in words
    model: Tool | None = None  # Florence-2's download


class OwnCaption(ApiModel):
    """The owner's own words for a picture: empty, or Mado's caption as it is, gives Mado's
    back."""

    text: Annotated[str, Field(max_length=OWN_MOST * 4)]


@router.get("/pictures/{picture_id}/caption")
def caption(
    picture_id: int, conn: Database, captions: Captioning, finding: Searching, toolbox: Toolbox
) -> CaptionOut:
    """A picture's caption. One of the library's not written yet is written next, as its page
    waits for it (once reading goes on, or Florence-2 can run again)."""
    found = _caption(conn, picture_id, captions, finding, toolbox)
    row = _row(conn, picture_id)
    if row["folder_id"] is not None and found.state in ("writing", "paused", "problem"):
        captions.want(picture_id)
        finding.nudge()
    return found


@router.put("/pictures/{picture_id}/caption")
def keep_caption(
    picture_id: int,
    body: OwnCaption,
    conn: Database,
    captions: Captioning,
    finding: Searching,
    toolbox: Toolbox,
) -> CaptionOut:
    """Keeps the owner's own words for a picture (never a file: Mado's records only)."""
    _row(conn, picture_id)
    try:
        captions.keep_own(conn, picture_id, body.text)
    except CaptionError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    return _caption(conn, picture_id, captions, finding, toolbox)


@router.post("/pictures/{picture_id}/caption/still-right")
def still_right(
    picture_id: int, conn: Database, captions: Captioning, finding: Searching, toolbox: Toolbox
) -> CaptionOut:
    """The owner's words still say what the picture shows, now that it changed."""
    _row(conn, picture_id)
    captions.still_right(conn, picture_id)
    return _caption(conn, picture_id, captions, finding, toolbox)


@router.post("/pictures/{picture_id}/caption/write")
def write_caption(
    picture_id: int, conn: Database, captions: Captioning, finding: Searching, toolbox: Toolbox
) -> CaptionOut:
    """Writes a picture's caption now, as the owner asks: one from outside the library there
    and then (no reading reads one by itself); one of the library's next. While Florence-2 isn't
    here it's fetched as the owner asks (even after a download refused before), and the caption
    is written the moment it comes."""
    row = _row(conn, picture_id)
    outside = row["folder_id"] is None
    if not captions.writer.ready():
        if outside:
            captions.ask(picture_id)
        else:
            captions.want(picture_id)
        captions.writer.get()
        finding.nudge()  # it may have come just now
    elif outside:
        try:
            captions.write_now(conn, picture_id)
        except (ModelError, CaptionError) as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    else:
        captions.again()
        captions.want(picture_id)
        finding.nudge()
    return _caption(conn, picture_id, captions, finding, toolbox)


def _row(conn: sqlite3.Connection, picture_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM pictures WHERE id = ?", (picture_id,)).fetchone()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That picture isn't there any more.")
    return row


def _caption(
    conn: sqlite3.Connection, picture_id: int, captions: Captions, finding: Search, toolbox: Tools
) -> CaptionOut:
    row = _row(conn, picture_id)
    mine = captions.caption_of(conn, picture_id)
    own = mine.own if mine else None
    mado = mine.mado if mine else None
    changed = mine.changed if mine else False
    model = _model(toolbox)
    if own or mado:
        return CaptionOut(
            text=own or mado,
            by="you" if own else "mado",
            mado=mado,
            changed=changed,
            state="shown",
            model=model,
        )
    state: State
    said: str | None = None
    if mine is not None and mine.small:
        state = "small"
    elif mado == "":
        state = "empty"
    elif row["problem"] is not None or row["damaged"] or in_a_quarantine(row["path"]):
        state = "none"
    elif row["folder_id"] is None:  # described when asked, whether captions are on or not
        if not captions.writer.ready():
            state = "model"
        elif (said := captions.problem()) is not None:
            state = "problem"
        elif captions.asked(picture_id):
            state = "writing"
        else:
            state = "outside"
    elif not captions.on(conn):
        state = "off"
    elif not captions.writer.ready():
        state = "model"
    elif (said := captions.problem()) is not None:
        state = "problem"
    elif not _listed(conn, picture_id):
        state = "none"  # not read yet, or a camera RAW waiting for its reader
    elif captions.skipped(row):
        state = "unreadable"
    elif finding.paused(conn):
        state = "paused"
    else:
        state = "writing"
    return CaptionOut(
        text=None, by=None, mado=mado, changed=False, state=state, said=said, model=model
    )


def _listed(conn: sqlite3.Connection, picture_id: int) -> bool:
    return (
        conn.execute(
            f"SELECT 1 FROM pictures AS p WHERE p.id = ? AND {LISTED}",  # noqa: S608 - fixed
            (picture_id,),
        ).fetchone()
        is not None
    )


def _model(toolbox: Tools) -> Tool | None:
    for item, progress in toolbox.status():
        if item.id == FLORENCE:
            return tool_of(item, progress)
    return None
