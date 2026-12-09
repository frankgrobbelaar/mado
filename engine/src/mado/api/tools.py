"""Every AI model and tool Mado uses (Settings › AI and tools): those that come with it, those
it downloads (downloads.json), each with where it stands, fetching it and taking it off the PC
again, and the one Windows keeps. ffmpeg comes on first run; an AI model the first time the
owner asks for what needs it."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Literal, cast

from fastapi import APIRouter, HTTPException, status

from mado.ai import ASSETS, U2NETP_FILE
from mado.api.common import ApiModel, Captioning, Database, Faces, Toolbox
from mado.captions import Captions
from mado.core.models import BEST_DRAWING, FAST, FAST_GRAIN
from mado.faces import MODELS as FACE_MODELS
from mado.florence import FLORENCE
from mado.making import may_use
from mado.people import People
from mado.tools import Download, Group, Progress, RemoveError, State, Tools

router = APIRouter()


class Tool(ApiModel):
    id: str
    name: str
    version: str  # "" for one Windows keeps current itself (WebView2)
    purpose: str  # what it does in Mado
    comes: str  # when it comes to the PC, in a sentence: "Comes down when Mado first starts."
    licence: str
    home: str  # its official page
    group: Group  # where Settings › AI and tools lists it
    size: int  # in bytes; 0 for one Windows keeps (WebView2)
    # Fetched on the setup's Tools step, or the first time the owner asks for what needs it;
    # or never fetched: inside Mado, or part of Windows.
    when: Literal["setup", "asked", "shipped", "windows"]
    state: State
    done: int  # bytes downloaded so far
    problem: str | None


@dataclass(frozen=True)
class Shipped:
    """An AI model that comes inside Mado (mado/assets, its README): listed with the downloads,
    never fetched or taken off. Its version, licence and page are its notices' too."""

    id: str
    name: str
    version: str
    purpose: str
    licence: str
    home: str
    group: Group
    file: str  # in mado/assets


_REAL_ESRGAN = "https://github.com/xinntao/Real-ESRGAN"
SHIPPED = (
    Shipped(
        FAST.id,
        FAST.name,
        "0.2.5.0",
        "The Fast model for photos and drawings: makes a picture four times bigger in moments, "
        "taking out noise and JPEG blocks as it goes.",
        "BSD-3-Clause",
        _REAL_ESRGAN,
        "bigger",
        FAST.file,
    ),
    Shipped(
        FAST_GRAIN.id,
        FAST_GRAIN.name,
        "0.2.5.0",
        "The Fast model when Clean noise and blocks first is off: makes a picture four times "
        "bigger and keeps its grain.",
        "BSD-3-Clause",
        _REAL_ESRGAN,
        "bigger",
        FAST_GRAIN.file,
    ),
    Shipped(
        BEST_DRAWING.id,
        BEST_DRAWING.name,
        "0.2.2.4",
        "The Best model for drawings, comics and flat-colour art: keeps flat colours flat and "
        "lines clean as they grow.",
        "BSD-3-Clause AND Apache-2.0",
        _REAL_ESRGAN,
        "bigger",
        BEST_DRAWING.file,
    ),
    Shipped(
        "u2netp",
        "U²-Net small",
        "ac7e1c8",
        "Finds a picture's subject with no click needed: to cut it out at Fast, and to keep it "
        "sharp for portrait blur.",
        "Apache-2.0 AND MIT",
        "https://github.com/xuebinqin/U-2-Net",
        "editing",
        U2NETP_FILE,
    ),
)
_SHIPPED = {model.id: model for model in SHIPPED}


def tool_of(item: Download, progress: Progress) -> Tool:
    """One of Mado's downloads, as it stands now."""
    return Tool(
        id=item.id,
        name=item.name,
        version=item.version,
        purpose=item.purpose,
        comes=item.comes,
        licence=item.licence,
        home=item.home,
        group=item.group,
        size=item.size or 0,
        when=item.when,
        state=progress.state,
        done=progress.done,
        problem=progress.problem,
    )


def _shipped(model: Shipped) -> Tool:
    try:
        size = (ASSETS / model.file).stat().st_size
    except OSError:  # never in an installed Mado: its bundle carries every one
        size = 0
    return Tool(
        id=model.id,
        name=model.name,
        version=model.version,
        purpose=model.purpose,
        comes="Comes with Mado.",
        licence=model.licence,
        home=model.home,
        group=model.group,
        size=size,
        when="shipped",
        state="ready",
        done=size,
        problem=None,
    )


def _windows(item: Download) -> Tool:
    """One the installer fetches when Windows lacks it (WebView2): Windows keeps it current."""
    return Tool(
        id=item.id,
        name=item.name,
        version="" if item.version == "current" else item.version,
        purpose=item.purpose,
        comes=item.comes,
        licence=item.licence,
        home=item.home,
        group=item.group,
        size=0,
        when="windows",
        state="ready",
        done=0,
        problem=None,
    )


def _listed(toolbox: Tools, tool_id: str) -> Tool:
    return next(
        tool_of(item, progress) for item, progress in toolbox.status() if item.id == tool_id
    )


@router.get("/tools")
def tools(toolbox: Toolbox) -> list[Tool]:
    """Every AI model and tool Mado uses: those that come with it, those it downloads (each
    with whether it's here) and what Windows keeps."""
    return [
        *(_shipped(model) for model in SHIPPED),
        *(tool_of(item, progress) for item, progress in toolbox.status()),
        *(_windows(item) for item in toolbox.others()),
    ]


@router.post("/tools/{tool_id}/download", status_code=status.HTTP_202_ACCEPTED)
def download(tool_id: str, toolbox: Toolbox) -> Tool:
    """Starts downloading a tool, unless it's ready or already on its way."""
    try:
        toolbox.start(tool_id)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _unknown(tool_id)) from None
    return _listed(toolbox, tool_id)


@router.delete("/tools/{tool_id}")
def remove(
    tool_id: str, toolbox: Toolbox, conn: Database, captions: Captioning, people: Faces
) -> Tool:
    """Takes a model or tool Mado fetched when asked off the PC, to come down again the next
    time what needs it is asked for. 409, saying why, for one Mado keeps: ffmpeg, what comes
    with Mado or Windows, one on its way or being read, one a picture in the queue may use, and
    one People or captions use while they're on."""
    if tool_id in _SHIPPED:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"{_SHIPPED[tool_id].name} comes with Mado, so it stays."
        )
    windows = next((item for item in toolbox.others() if item.id == tool_id), None)
    if windows is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{windows.name} is part of Windows and draws Mado's window, so it stays.",
        )
    item = next((item for item, _ in toolbox.status() if item.id == tool_id), None)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _unknown(tool_id))
    if (kept := _kept(conn, item, captions, people)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, kept)
    try:
        toolbox.remove(tool_id)
    except RemoveError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    return _listed(toolbox, tool_id)


def _kept(
    conn: sqlite3.Connection, item: Download, captions: Captions, people: People
) -> str | None:
    """Why a download stays for now, or None: pictures in the queue that may use it (being made
    or waiting), or People or captions on, which would only fetch it again."""
    using = sum(
        item.id in may_use(recipe)
        for row in conn.execute("SELECT recipe FROM jobs WHERE state IN ('queued', 'running')")
        if (recipe := _recipe(row["recipe"])) is not None
    )
    if using == 1:
        return f"A picture in the queue uses {item.name}: remove it once it's made."
    if using:
        return f"{using} pictures in the queue use {item.name}: remove it once they're made."
    if item.id in FACE_MODELS and people.on(conn):
        return (
            f"People is on, and finds faces with {item.name}: turn it off in Settings › General "
            "first."
        )
    if item.id == FLORENCE and captions.on(conn):
        return (
            f"Captions are on, and {item.name} writes them: turn them off in Settings › General "
            "first."
        )
    return None


def _recipe(order: str) -> dict[str, object] | None:
    """A job's recipe, from its order as the jobs table keeps it; None when it can't be read."""
    try:
        found: object = json.loads(order)
    except ValueError:
        return None
    recipe = cast("dict[str, object]", found).get("recipe") if isinstance(found, dict) else None
    return cast("dict[str, object]", recipe) if isinstance(recipe, dict) else None


def _unknown(tool_id: str) -> str:
    return f"Mado doesn't download anything called {tool_id}."
