"""People: the faces in the library's pictures, grouped on the PC once the owner says yes; naming,
joining, taking a face out and hiding; a picture's faces; and forgetting them all
(docs/stack/people.md)."""

import sqlite3
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import Field

from mado.api.common import ApiModel, Database, Searching, Toolbox
from mado.api.tools import Tool, tool_of
from mado.faces import MODELS
from mado.people import NameTakenError, People, PeopleError, Person, PictureFaces
from mado.pictures import NeedsFfmpegError, NeedsReaderError, PictureGoneError, UnreadableError
from mado.previews import version
from mado.search import Search
from mado.tools import Tools

router = APIRouter()

_GONE = "That person isn't there any more."
_KEEP = {"Cache-Control": "private, max-age=31536000, immutable"}
_SQUARE: dict[int | str, dict[str, Any]] = {200: {"content": {"image/webp": {}}}}


def _people(request: Request) -> People:
    found: People = request.app.state.people
    return found


Faces = Annotated[People, Depends(_people)]
_OFF = "People is off: turn it on in Settings › General to see the people Mado found."


def _switched_on(conn: Database, faces: Faces) -> None:
    """While people is off, the people and faces Mado keeps are out of sight: 409."""
    if not faces.on(conn):
        raise HTTPException(status.HTTP_409_CONFLICT, _OFF)


SwitchedOn = [Depends(_switched_on)]


class PeopleState(ApiModel):
    """Whether people is on, its models, how far reading for faces has got, and what's found."""

    on: bool
    answered: bool  # the owner answered the invitation (on, or off since)
    ready: bool  # its models are here
    models: list[Tool]  # YuNet's and SFace's downloads
    read: int  # pictures read for faces as they are now
    of: int  # the library's pictures that open, on drives connected (or read before)
    reading: bool
    paused: bool  # the background reader is paused (Settings › General › Search)
    failed: int  # pictures that couldn't be read now: tried again after the next scan
    problem: str | None  # a model that couldn't run, and what it said
    faces: int  # faces found in the library's pictures
    people: int  # people the People page shows
    hidden: int  # people hidden
    unshown: int  # faces the People page doesn't show: seen once or twice, and not named


class TurnPeople(ApiModel):
    on: bool


class PersonOut(ApiModel):
    id: int
    name: str | None
    hidden: bool
    pictures: int  # the library's pictures they're in now
    face: int | None  # the face shown for them
    face_version: str | None  # its square's address carries it


class PeopleList(ApiModel):
    people: list[PersonOut]  # most pictures first
    hidden: int  # people hidden (`hidden=true` lists them)
    unshown: int  # faces not shown: seen in fewer than three pictures, and not named


class PersonName(ApiModel):
    name: str | None  # None takes their name away


class PersonHidden(ApiModel):
    hidden: bool


class Join(ApiModel):
    other: int  # the person who joins this one


class TakeOut(ApiModel):
    faces: list[int] = Field(default_factory=list[int])  # their faces that aren't them
    pictures: list[int] = Field(default_factory=list[int])  # or their faces in these pictures


class TakenOut(ApiModel):
    faces: int  # faces that left them
    person: PersonOut | None  # them now; None once they have no face left


class FaceOut(ApiModel):
    id: int
    picture_id: int
    box: list[float]  # x, y, width and height, as shares of the picture as shown
    person: int | None  # None for a face on its own
    name: str | None
    hidden: bool  # its person is hidden
    shown: bool  # its person is on the People page
    version: str  # its square's address carries it


class PictureFacesOut(ApiModel):
    # "off": people is off; "never": a picture reading doesn't read (outside the library, won't
    # open); "waiting": not read yet, its models on their way; "read"
    state: Literal["off", "never", "waiting", "read"]
    faces: list[FaceOut]
    small: int  # faces too small to tell who they are
    edge: int  # cut off by the picture's edge
    turned: int  # turned well away


class FaceName(ApiModel):
    name: str


class Forgot(ApiModel):
    faces: int
    people: int
    named: int
    notes: list[str]  # what Mado couldn't forget, and why (a copy of its records that won't open)


@router.get("/people/state")
def people_state(conn: Database, faces: Faces, finding: Searching, toolbox: Toolbox) -> PeopleState:
    """Whether people is on, its models, how far reading has got and what's found."""
    return _state(conn, faces, finding, toolbox)


@router.put("/people/state")
def turn(
    body: TurnPeople, conn: Database, faces: Faces, finding: Searching, toolbox: Toolbox
) -> PeopleState:
    """Turns people on (its models fetched now, the library read for faces) or off (reading stops,
    and people are left out of every screen and search; what was found is kept)."""
    faces.turn(conn, body.on)
    return _state(conn, faces, finding, toolbox)


@router.post("/people/again")
def again(conn: Database, faces: Faces, finding: Searching, toolbox: Toolbox) -> PeopleState:
    """Tries again: a model that couldn't run, pictures that couldn't be read, and the models'
    downloads that failed."""
    if faces.on(conn):
        faces.models.fetch()
    faces.again()
    return _state(conn, faces, finding, toolbox)


@router.post("/people/forget")
def forget(conn: Database, faces: Faces) -> Forgot:
    """Every face, number, name and grouping forgotten, from the backups too, and people off; the
    pictures stay as they are."""
    gone = faces.forget(conn)
    return Forgot(faces=gone.faces, people=gone.people, named=gone.named, notes=gone.notes)


@router.get("/people")
def people(conn: Database, faces: Faces, hidden: bool = False) -> PeopleList:
    """The people the People page shows (named, or in three pictures or more), most pictures
    first; or, `hidden`, those the owner hid."""
    if not faces.on(conn):
        return PeopleList(people=[], hidden=0, unshown=0)
    everyone = faces.everyone(conn)
    counts = faces.counts(conn, everyone)
    return PeopleList(
        people=[_person(each) for each in faces.listed(conn, hidden=hidden, people=everyone)],
        hidden=counts.hidden,
        unshown=counts.unshown,
    )


@router.get("/people/{person_id}", dependencies=SwitchedOn)
def person(person_id: int, conn: Database, faces: Faces) -> PersonOut:
    return _person(_found(conn, faces, person_id))


@router.put("/people/{person_id}/name", dependencies=SwitchedOn)
def rename(person_id: int, body: PersonName, conn: Database, faces: Faces) -> PersonOut:
    """Gives a person a name, or takes it away. 409 when someone else has it: the window offers
    to join them."""
    try:
        faces.rename(conn, person_id, body.name)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _GONE) from None
    except NameTakenError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    except PeopleError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    return _person(_found(conn, faces, person_id))


@router.put("/people/{person_id}/hidden", dependencies=SwitchedOn)
def hide(person_id: int, body: PersonHidden, conn: Database, faces: Faces) -> PersonOut:
    """Hides a person (left out of People, search and their pictures' pages), or shows them."""
    try:
        faces.hide(conn, person_id, body.hidden)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _GONE) from None
    return _person(_found(conn, faces, person_id))


@router.post("/people/{person_id}/join", dependencies=SwitchedOn)
def join(person_id: int, body: Join, conn: Database, faces: Faces) -> PersonOut:
    """The same person: `other`'s faces join this one, who takes their name if they had none."""
    try:
        faces.join(conn, person_id, body.other)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _GONE) from None
    except PeopleError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    return _person(_found(conn, faces, person_id))


@router.post("/people/{person_id}/not", dependencies=SwitchedOn)
def take_out(person_id: int, body: TakeOut, conn: Database, faces: Faces) -> TakenOut:
    """Faces that aren't this person ("Not Ana"), given themselves or by their pictures: they
    leave them and never join them again."""
    try:
        chosen = [*body.faces, *faces.faces_in(conn, person_id, body.pictures)]
        left = faces.take_out(conn, person_id, chosen)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _GONE) from None
    after = faces.person(conn, person_id)
    return TakenOut(faces=left, person=_person(after) if after is not None else None)


@router.get(
    "/faces/{face_id}/square",
    response_class=FileResponse,
    responses=_SQUARE,
    dependencies=SwitchedOn,
)
def square(face_id: int, conn: Database, faces: Faces) -> FileResponse:
    """A face's small square (WebP), made again from its picture when the cache lost it."""
    try:
        path = faces.square(conn, face_id)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That face isn't there any more.") from None
    except PictureGoneError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from None
    except (NeedsFfmpegError, NeedsReaderError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from None
    except (UnreadableError, OSError) as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    return FileResponse(path, media_type="image/webp", headers=_KEEP)


@router.get("/pictures/{picture_id}/faces")
def picture_faces(picture_id: int, conn: Database, faces: Faces) -> PictureFacesOut:
    """Who's in a picture: its faces, each with its person (or none), read now when it isn't
    read as it is; and how many faces were too small, cut off or turned away to tell."""
    found = faces.picture_faces(conn, picture_id)
    return _picture_faces(conn, found)


@router.put("/faces/{face_id}/name", dependencies=SwitchedOn)
def name_face(face_id: int, body: FaceName, conn: Database, faces: Faces) -> PersonOut:
    """A face given a name: its person (none named yet) takes it, or it joins the person who has
    it, or a person starts with it."""
    try:
        person_id = faces.name_face(conn, face_id, body.name)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That face isn't there any more.") from None
    except PeopleError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    return _person(_found(conn, faces, person_id))


@router.post("/faces/{face_id}/not", dependencies=SwitchedOn)
def not_face(face_id: int, conn: Database, faces: Faces) -> TakenOut:
    """A face that isn't its person ("Not Ana" on its picture's page)."""
    row = conn.execute("SELECT person_id FROM faces WHERE id = ?", (face_id,)).fetchone()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That face isn't there any more.")
    if row["person_id"] is None:
        return TakenOut(faces=0, person=None)
    left = faces.take_out(conn, row["person_id"], [face_id])
    after = faces.person(conn, row["person_id"])
    return TakenOut(faces=left, person=_person(after) if after is not None else None)


def _found(conn: sqlite3.Connection, faces: People, person_id: int) -> Person:
    found = faces.person(conn, person_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _GONE)
    return found


def _person(person: Person) -> PersonOut:
    return PersonOut(
        id=person.id,
        name=person.name,
        hidden=person.hidden,
        pictures=person.pictures,
        face=person.face,
        face_version=person.face_version,
    )


def _picture_faces(conn: sqlite3.Connection, found: PictureFaces) -> PictureFacesOut:
    versions: dict[int, str] = {}
    if found.faces:
        row = conn.execute(
            "SELECT size, modified FROM pictures WHERE id = ?", (found.faces[0].picture_id,)
        ).fetchone()
        if row is not None:
            stamp = version(row["modified"], row["size"])
            versions = {face.id: f"{face.key:x}.{stamp}" for face in found.faces}
    return PictureFacesOut(
        state="read" if found.state == "read" else _state_word(found.state),
        faces=[
            FaceOut(
                id=face.id,
                picture_id=face.picture_id,
                box=list(face.box),
                person=face.person,
                name=face.name,
                hidden=face.hidden,
                shown=face.shown,
                version=versions.get(face.id, f"{face.key:x}"),
            )
            for face in found.faces
        ],
        small=found.small,
        edge=found.edge,
        turned=found.turned,
    )


def _state_word(state: str) -> Literal["off", "never", "waiting", "read"]:
    if state == "off":
        return "off"
    if state == "never":
        return "never"
    return "waiting"


def _state(conn: sqlite3.Connection, faces: People, finding: Search, toolbox: Tools) -> PeopleState:
    progress = faces.progress(conn)
    counts = faces.counts(conn)
    return PeopleState(
        on=faces.on(conn),
        answered=faces.answer(conn) is not None,
        ready=faces.models.ready(),
        models=[tool_of(item, state) for item, state in toolbox.status() if item.id in MODELS],
        read=progress.read,
        of=progress.of,
        reading=progress.reading,
        paused=finding.paused(conn),
        failed=progress.failed,
        problem=progress.problem,
        faces=counts.faces,
        people=counts.people,
        hidden=counts.hidden,
        unshown=counts.unshown,
    )
