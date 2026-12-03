"""Captions: every library picture gets one, written after search has read the library (a picture
whose page is open first), again once its file changes, kept when it's set aside and put back;
never a picture from outside the library by itself (its page writes one when asked), nor one too
small to read; turned off, nothing more is written and what was written stays; the owner's own
words are never written over and say when the picture changed since; and a search finds a picture
whose caption says it. Florence-2 and SigLIP are stand-ins (tests/fake_captions.py,
tests/fake_search.py): a picture is its colour."""

import csv
import io
import os
import shutil
import sqlite3
import zipfile
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from mado import db
from mado.captions import Captions, follow
from mado.changes import Changes
from mado.config import DataPaths
from mado.export import export_data
from mado.florence import Written
from mado.jpegxl import Tools as JpegXLTools
from mado.library import remove_folder
from mado.quarantine import Quarantine
from mado.search import Search, Vector
from tests.conftest import TOKEN, add, made_app
from tests.drawn import scene
from tests.fake_captions import FakeFlorence
from tests.fake_search import FakeSiglip, FakeWords, colour_of, flat, nearest_name


@pytest.fixture
def florence() -> FakeFlorence:
    return FakeFlorence(shorts={"red": "A red kite flying in the sky."})


@pytest.fixture
def siglip() -> FakeSiglip:
    return FakeSiglip()


@pytest.fixture
def captioning(
    paths: DataPaths, quarantine: Quarantine, florence: FakeFlorence, siglip: FakeSiglip
) -> Iterator[TestClient]:
    """An engine that reads the library for search and writes its captions with the stand-ins."""
    app = made_app(paths, quarantine, describer=siglip, words=FakeWords({}), captioner=florence)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        yield client


def searcher(client: TestClient) -> Search:
    app: Any = client.app
    found: Search = app.state.search
    return found


def read_all(client: TestClient) -> None:
    assert searcher(client).wait(30), "reading for search and captions didn't finish in time"


def rescan(client: TestClient) -> None:
    app: Any = client.app
    app.state.scanner.request()
    app.state.scanner.wait(timeout=30)


def library(root: Path, *colours: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for colour in colours:
        flat(colour).save(root / f"{colour.title()} wall.png")
    return root


def aged(root: Path, *colours: str) -> Path:
    """A library's pictures from oldest to newest, as the colours are given."""
    library(root, *colours)
    for age, colour in enumerate(colours):
        moment = 1_700_000_000_000_000_000 + age * 1_000_000_000
        os.utime(root / f"{colour.title()} wall.png", ns=(moment, moment))
    return root


class Meanwhile(FakeFlorence):
    """A caption writer during whose first caption something happens: a page opened, a folder
    taken out."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.during: Callable[[], None] | None = None

    def write(self, picture: Image.Image) -> Written:
        written = super().write(picture)
        if self.during is not None:
            happens, self.during = self.during, None
            happens()
        return written


def ids_by_name(client: TestClient) -> dict[str, int]:
    return {each["name"]: each["id"] for each in client.get("/pictures").json()["pictures"]}


def _now() -> datetime:
    return datetime.now().astimezone()


def caption_of(client: TestClient, picture_id: int) -> dict[str, Any]:
    response = client.get(f"/pictures/{picture_id}/caption")
    assert response.status_code == 200, response.text
    return response.json()


def found(client: TestClient, words: str) -> dict[str, list[str]]:
    response = client.get("/search", params={"q": words})
    assert response.status_code == 200, response.text
    return {
        group["kind"]: [each["name"] for each in group["pictures"]]
        for group in response.json()["groups"]
    }


# Writing.


def test_every_library_picture_gets_a_caption_kept_as_mados(
    captioning: TestClient, tmp_path: Path, florence: FakeFlorence, paths: DataPaths
):
    add(captioning, library(tmp_path / "Phone", "red", "green"))
    read_all(captioning)

    ids = ids_by_name(captioning)
    red = caption_of(captioning, ids["Red wall.png"])
    assert (red["text"], red["by"], red["state"]) == (
        "A red kite flying in the sky.",
        "mado",
        "shown",
    )
    assert caption_of(captioning, ids["Green wall.png"])["text"] == "A green wall."
    assert sorted(florence.written) == ["green", "red"]
    state = captioning.get("/search/state").json()["captions"]
    assert (state["written"], state["of"], state["on"]) == (2, 2, True)

    searcher(captioning).wake()  # nothing new: nothing's written again
    read_all(captioning)
    assert len(florence.written) == 2


def test_captions_come_after_search_has_read_the_library(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    order: list[str] = []

    class Siglip(FakeSiglip):
        def picture(self, image: Image.Image, *, threads: int | None = 2) -> Vector:
            order.append("search")
            return super().picture(image, threads=threads)

    class Writing(FakeFlorence):
        def write(self, picture: Image.Image) -> Written:
            order.append("caption")
            return super().write(picture)

    app = made_app(paths, quarantine, describer=Siglip(), captioner=Writing())
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        client.post("/search/pause")
        add(client, library(tmp_path / "Phone", "red", "green", "blue", "yellow", "grey"))
        client.post("/search/resume")
        read_all(client)

    assert order == ["search"] * 5 + ["caption"] * 5


def test_a_picture_whose_page_is_open_is_written_first(
    captioning: TestClient, tmp_path: Path, florence: FakeFlorence
):
    captioning.post("/search/pause")
    add(captioning, library(tmp_path / "Phone", "red", "green", "blue"))
    ids = ids_by_name(captioning)

    waiting = caption_of(captioning, ids["Green wall.png"])
    assert waiting["state"] == "paused"  # it waits while reading is paused
    captioning.post("/search/resume")
    assert caption_of(captioning, ids["Green wall.png"])["state"] in ("writing", "shown")
    read_all(captioning)

    assert florence.written[0] == "green"


def test_a_picture_is_written_again_once_its_file_changes(
    captioning: TestClient, tmp_path: Path, florence: FakeFlorence
):
    folder = library(tmp_path / "Phone", "red")
    add(captioning, folder)
    read_all(captioning)

    flat("blue").save(folder / "Red wall.png")  # the same name, another picture
    rescan(captioning)
    read_all(captioning)

    picture = ids_by_name(captioning)["Red wall.png"]
    assert caption_of(captioning, picture)["text"] == "A blue wall."
    assert florence.written == ["red", "blue"]


def test_a_picture_deleted_and_put_back_keeps_its_caption_and_the_owners_words(
    captioning: TestClient, tmp_path: Path, florence: FakeFlorence
):
    folder = library(tmp_path / "Phone", "red", "green")
    add(captioning, folder)
    read_all(captioning)
    shown = {each["name"]: each for each in captioning.get("/pictures").json()["pictures"]}
    red = shown["Red wall.png"]
    captioning.put(f"/pictures/{red['id']}/caption", json={"text": "The kite we flew"})

    asked = {"pictures": [{"id": red["id"], "version": red["version"]}]}
    plan = captioning.post("/deleting", json=asked).json()
    started = captioning.post(f"/deleting/{plan['id']}", json={"partners": False})
    assert started.status_code == 202, started.text
    app: Any = captioning.app
    assert app.state.changes.wait(30)
    assert not (folder / "Red wall.png").exists()  # in Mado's quarantine
    [entry] = captioning.get("/history").json()["entries"]
    back = captioning.post(f"/history/{entry['id']}/undo")
    assert back.status_code == 200, back.text
    rescan(captioning)
    read_all(captioning)

    assert ids_by_name(captioning)["Red wall.png"] == red["id"]
    said = caption_of(captioning, red["id"])
    assert (said["text"], said["by"]) == ("The kite we flew", "you")
    assert said["mado"] == "A red kite flying in the sky."
    assert sorted(florence.written) == ["green", "red"]  # not written again


def test_never_a_picture_from_outside_the_library_by_itself_but_its_page_asks(
    captioning: TestClient, tmp_path: Path, florence: FakeFlorence
):
    add(captioning, library(tmp_path / "Phone", "red"))
    outside = library(tmp_path / "Elsewhere", "blue") / "Blue wall.png"
    opened = captioning.post("/open", json={"paths": [str(outside)]}).json()
    read_all(captioning)
    picture = opened["picture"]["id"]

    assert florence.written == ["red"]
    assert caption_of(captioning, picture)["state"] == "outside"
    written = captioning.post(f"/pictures/{picture}/caption/write")
    assert written.status_code == 200, written.text
    assert (written.json()["text"], written.json()["by"]) == ("A blue wall.", "mado")
    assert florence.written == ["red", "blue"]
    assert "described" not in found(captioning, "blue wall")  # outside: never searched


def test_describing_a_picture_from_outside_before_the_model_is_here_writes_it_once_it_comes(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    writer = FakeFlorence(ready=False)
    app = made_app(paths, quarantine, captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        outside = library(tmp_path / "Elsewhere", "blue") / "Blue wall.png"
        picture = client.post("/open", json={"paths": [str(outside)]}).json()["picture"]["id"]
        before = caption_of(client, picture)
        assert before["state"] == "model"  # it says the model comes first, never Describe it
        assert (writer.fetched, writer.got) == (0, 0)  # a page shown fetches nothing

        asked = client.post(f"/pictures/{picture}/caption/write").json()
        assert asked["state"] == "model"
        assert writer.got == 1  # fetched as the owner asks, even after a refused download
        assert writer.written == []

        writer.is_ready = True  # the download came
        searcher(client).wake()
        read_all(client)

        said = caption_of(client, picture)
        assert (said["text"], said["by"]) == ("A blue wall.", "mado")
        assert writer.written == ["blue"]


def test_a_picture_from_outside_asked_about_is_described_even_while_reading_is_paused(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    writer = FakeFlorence(ready=False)
    app = made_app(paths, quarantine, captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        client.post("/search/pause")
        add(client, library(tmp_path / "Phone", "red"))
        outside = library(tmp_path / "Elsewhere", "blue") / "Blue wall.png"
        picture = client.post("/open", json={"paths": [str(outside)]}).json()["picture"]["id"]
        client.post(f"/pictures/{picture}/caption/write")

        writer.is_ready = True
        searcher(client).wake()
        read_all(client)

        assert writer.written == ["blue"]  # the library's own waits for reading to go on
        assert caption_of(client, picture)["text"] == "A blue wall."


def test_a_picture_from_outside_keeps_its_caption_when_its_folder_joins_the_library(
    captioning: TestClient, tmp_path: Path, florence: FakeFlorence
):
    folder = library(tmp_path / "Elsewhere", "blue")
    picture = captioning.post("/open", json={"paths": [str(folder / "Blue wall.png")]}).json()
    picture_id = picture["picture"]["id"]
    captioning.post(f"/pictures/{picture_id}/caption/write")

    add(captioning, folder)  # its folder joins the library: the same picture, the same file
    read_all(captioning)

    assert ids_by_name(captioning)["Blue wall.png"] == picture_id
    assert caption_of(captioning, picture_id)["text"] == "A blue wall."
    assert florence.written == ["blue"]  # not written again
    assert found(captioning, "blue wall") == {"described": ["Blue wall.png"]}


def test_a_picture_too_small_to_read_is_never_given_to_the_model(
    captioning: TestClient, tmp_path: Path, florence: FakeFlorence
):
    folder = tmp_path / "Icons"
    folder.mkdir()
    Image.new("RGB", (20, 20), (220, 30, 30)).save(folder / "Tiny.png")
    add(captioning, folder)
    read_all(captioning)

    assert florence.written == []
    tiny = caption_of(captioning, ids_by_name(captioning)["Tiny.png"])
    assert (tiny["text"], tiny["state"]) == (None, "small")
    state = captioning.get("/search/state").json()["captions"]
    assert (state["written"], state["of"]) == (1, 1)  # it counts as read


def test_mado_found_nothing_to_say(paths: DataPaths, quarantine: Quarantine, tmp_path: Path):
    writer = FakeFlorence(shorts={"grey": ""})
    app = made_app(paths, quarantine, captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        add(client, library(tmp_path / "Scans", "grey"))
        read_all(client)
        said = caption_of(client, ids_by_name(client)["Grey wall.png"])
    assert (said["text"], said["state"]) == (None, "empty")


def test_turned_off_nothing_more_is_written_and_what_was_written_stays(
    captioning: TestClient, tmp_path: Path, florence: FakeFlorence
):
    folder = library(tmp_path / "Phone", "red")
    add(captioning, folder)
    read_all(captioning)
    settings = captioning.get("/settings").json()
    assert settings["captions"] is True
    captioning.put("/settings", json={**settings, "captions": False})

    flat("green").save(folder / "Green wall.png")
    rescan(captioning)
    read_all(captioning)

    ids = ids_by_name(captioning)
    assert florence.written == ["red"]
    assert caption_of(captioning, ids["Red wall.png"])["text"] == "A red kite flying in the sky."
    assert caption_of(captioning, ids["Green wall.png"])["state"] == "off"
    assert captioning.get("/search/state").json()["captions"]["on"] is False

    captioning.put("/settings", json={**settings, "captions": True})
    read_all(captioning)
    assert florence.written == ["red", "green"]


def test_turned_off_while_writing_not_one_more_is_written(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    class Off(FakeFlorence):
        def write(self, picture: Image.Image) -> Written:
            with closing(db.connect(paths.database)) as conn, conn:
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES ('captions', 'false')"
                    " ON CONFLICT (key) DO UPDATE SET value = excluded.value"
                )
            return super().write(picture)

    writer = Off()
    app = made_app(paths, quarantine, captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        add(client, library(tmp_path / "Phone", "red", "green", "blue", "yellow"))
        read_all(client)
    assert len(writer.written) == 1  # the one it was on, then none


def test_the_model_comes_with_the_first_search_while_captions_are_on(
    paths: DataPaths, quarantine: Quarantine
):
    writer = FakeFlorence(ready=False)
    app = made_app(paths, quarantine, captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        settings = client.get("/settings").json()
        client.put("/settings", json={**settings, "captions": False})
        client.get("/search", params={"q": "harbour"})
        assert writer.fetched == 0  # off: never fetched

        client.put("/settings", json={**settings, "captions": True})
        assert (writer.fetched, writer.got) == (0, 1)  # turned on: it comes, as the owner asks
        client.get("/search", params={"q": "harbour"})
        assert writer.fetched == 1  # asked by itself while it isn't here (Tools starts it once)


def test_a_page_says_while_the_model_isnt_here_and_asks_for_it(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    writer = FakeFlorence(ready=False)
    app = made_app(paths, quarantine, describer=FakeSiglip(), captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        add(client, library(tmp_path / "Phone", "red"))
        read_all(client)
        picture = ids_by_name(client)["Red wall.png"]
        assert caption_of(client, picture)["state"] == "model"
        assert writer.fetched == 0  # a page shown never fetches it by itself

        asked = client.post(f"/pictures/{picture}/caption/write").json()
        assert asked["state"] == "model"
        assert (writer.fetched, writer.got) == (0, 1)  # Get it: as the owner asks

        writer.is_ready = True  # it came: the picture asked for goes first
        flat("green").save(tmp_path / "Phone" / "Green wall.png")
        rescan(client)
        read_all(client)
        assert writer.written[0] == "red"


def test_a_model_that_cant_run_says_so_and_rests_till_try_again(
    captioning: TestClient, tmp_path: Path, florence: FakeFlorence
):
    florence.broken = "The graphics card couldn't run the AI model."
    add(captioning, library(tmp_path / "Phone", "red", "green"))
    read_all(captioning)

    state = captioning.get("/search/state").json()["captions"]
    assert state["problem"] == "The graphics card couldn't run the AI model."
    picture = ids_by_name(captioning)["Red wall.png"]
    assert caption_of(captioning, picture)["state"] == "problem"

    florence.broken = None
    captioning.post("/search/resume")  # Try again
    read_all(captioning)
    assert sorted(florence.written) == ["green", "red"]
    assert captioning.get("/search/state").json()["captions"]["problem"] is None


def test_the_picture_whose_page_is_open_keeps_its_place_through_try_again(
    captioning: TestClient, tmp_path: Path, florence: FakeFlorence
):
    florence.broken = "The graphics card couldn't run the AI model."
    add(captioning, library(tmp_path / "Phone", "red", "green", "blue", "yellow"))
    read_all(captioning)
    green = ids_by_name(captioning)["Green wall.png"]
    assert caption_of(captioning, green)["state"] == "problem"  # its page is open
    read_all(captioning)

    florence.broken = None
    captioning.post("/search/resume")  # Try again
    read_all(captioning)

    assert florence.written[0] == "green"
    assert sorted(florence.written) == ["blue", "green", "red", "yellow"]


def test_writing_captions_doesnt_ask_for_searchs_work_every_few_pictures(
    captioning: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    captioning.post("/search/pause")
    add(captioning, library(tmp_path / "Phone", "red", "green", "blue", "yellow", "grey"))
    flat("red", (120, 90)).save(tmp_path / "Phone" / "Red again.png")
    flat("blue", (120, 90)).save(tmp_path / "Phone" / "Blue again.png")
    flat("green", (120, 90)).save(tmp_path / "Phone" / "Green again.png")
    flat("yellow", (120, 90)).save(tmp_path / "Phone" / "Yellow again.png")
    rescan(captioning)
    reading = searcher(captioning)
    asked: list[int] = []
    real = reading._waiting  # pyright: ignore[reportPrivateUsage]

    def counted(*args: Any, **kwargs: Any) -> Any:
        asked.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(reading, "_waiting", counted)
    captioning.post("/search/resume")
    read_all(captioning)

    state = captioning.get("/search/state").json()
    assert state["captions"]["written"] == 9  # three turns of captions
    assert len(asked) <= 3  # search's work asked for once it ran out, not every turn


def test_writing_rests_while_the_queue_has_the_card(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    writer = FakeFlorence(place="card", card=0.2)
    app = made_app(paths, quarantine, captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        client.post("/search/pause")  # nothing written in the background
        add(client, library(tmp_path / "Phone", "red"))
        busy = Captions(app.state.previews, writer, busy=lambda: True, now=_now)
        rests: list[float] = []
        with closing(db.connect(paths.database)) as conn:
            assert busy.read_some(conn, lambda: False, rests.append)

    assert rests == [pytest.approx(1.8)]  # nine times its turn on the card


def test_a_picture_asked_about_that_hits_an_unforeseen_problem_is_let_go(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    class Stumbling(FakeFlorence):
        def write(self, picture: Image.Image) -> Written:
            if nearest_name(colour_of(picture)) == "blue":
                raise RuntimeError("something no one foresaw")
            return super().write(picture)

    writer = Stumbling(ready=False)
    app = made_app(paths, quarantine, describer=FakeSiglip(), captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        add(client, library(tmp_path / "Phone", "red"))
        outside = library(tmp_path / "Elsewhere", "blue") / "Blue wall.png"
        picture = client.post("/open", json={"paths": [str(outside)]}).json()["picture"]["id"]
        client.post(f"/pictures/{picture}/caption/write")  # asked before the model is here

        writer.is_ready = True
        searcher(client).wake()
        read_all(client)

        assert writer.written == ["red"]  # the library's written all the same
        assert caption_of(client, picture)["state"] == "outside"  # let go: Describe it again


def test_a_picture_whose_record_goes_while_its_caption_is_written_is_let_go(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    writer = Meanwhile()
    app = made_app(paths, quarantine, describer=FakeSiglip(), captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        client.post("/search/pause")
        add(client, aged(tmp_path / "Phone", "red"))
        old = library(tmp_path / "Old phone", "grey")
        newest = 2_000_000_000_000_000_000
        os.utime(old / "Grey wall.png", ns=(newest, newest))  # written first
        going = add(client, old)

        def taken_out() -> None:  # its folder taken out of the library while it's written
            with closing(db.connect(paths.database)) as conn:
                remove_folder(conn, going["id"])

        writer.during = taken_out
        client.post("/search/resume")
        read_all(client)

        assert writer.written == ["grey", "red"]  # on to the next, not stuck on the one gone
        assert caption_of(client, ids_by_name(client)["Red wall.png"])["text"] == "A red wall."
        with closing(db.connect(paths.database)) as conn:
            assert conn.execute("SELECT COUNT(*) FROM captions").fetchone()[0] == 1


def test_a_page_opened_while_a_few_are_written_waits_for_one_caption_at_most(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    writer = Meanwhile()
    app = made_app(paths, quarantine, describer=FakeSiglip(), captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        client.post("/search/pause")
        add(client, aged(tmp_path / "Phone", "red", "green", "blue", "yellow", "grey"))
        red = ids_by_name(client)["Red wall.png"]  # the oldest: written last of all by itself
        captions: Captions = app.state.captions
        writer.during = lambda: captions.want(red)  # its page opens while the first is written
        client.post("/search/resume")
        read_all(client)

    assert writer.written == ["grey", "red", "yellow", "blue", "green"]


def test_a_page_waiting_for_its_caption_doesnt_ask_for_searchs_work_again(
    captioning: TestClient, tmp_path: Path, florence: FakeFlorence, monkeypatch: pytest.MonkeyPatch
):
    florence.broken = "The graphics card couldn't run the AI model."
    add(captioning, library(tmp_path / "Phone", "red", "green"))
    read_all(captioning)
    reading = searcher(captioning)
    asked: list[int] = []
    real = reading._waiting  # pyright: ignore[reportPrivateUsage]

    def counted(*args: Any, **kwargs: Any) -> Any:
        asked.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(reading, "_waiting", counted)
    red = ids_by_name(captioning)["Red wall.png"]
    for _ in range(3):  # its page asks for it again and again, as a page does while it waits
        assert caption_of(captioning, red)["state"] == "problem"
        read_all(captioning)

    assert asked == []  # the reader looks at the page's picture, not the whole library again


def test_asking_as_the_model_comes_writes_the_caption_at_once(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    class Coming(FakeFlorence):
        def get(self) -> None:
            super().get()
            self.is_ready = True  # its download was finishing: here before the reader looks

    writer = Coming(ready=False)
    app = made_app(paths, quarantine, captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        outside = library(tmp_path / "Elsewhere", "blue") / "Blue wall.png"
        picture = client.post("/open", json={"paths": [str(outside)]}).json()["picture"]["id"]
        read_all(client)  # the reader rests

        client.post(f"/pictures/{picture}/caption/write")
        read_all(client)

        assert caption_of(client, picture)["text"] == "A blue wall."


# The owner's own words.


def test_the_owners_words_are_kept_and_never_written_over(
    captioning: TestClient, tmp_path: Path, florence: FakeFlorence
):
    folder = library(tmp_path / "Phone", "red")
    add(captioning, folder)
    read_all(captioning)
    picture = ids_by_name(captioning)["Red wall.png"]

    kept = captioning.put(f"/pictures/{picture}/caption", json={"text": "  Grandma's   kite "})
    assert kept.status_code == 200, kept.text
    assert (kept.json()["text"], kept.json()["by"]) == ("Grandma's kite", "you")
    assert kept.json()["mado"] == "A red kite flying in the sky."

    flat("blue").save(folder / "Red wall.png")  # the picture changes: Mado reads it again
    rescan(captioning)
    read_all(captioning)
    after = caption_of(captioning, picture)
    assert (after["text"], after["by"], after["changed"]) == ("Grandma's kite", "you", True)
    assert after["mado"] == "A blue wall."

    right = captioning.post(f"/pictures/{picture}/caption/still-right").json()
    assert (right["text"], right["changed"]) == ("Grandma's kite", False)


def test_empty_or_mados_own_words_give_mados_back(captioning: TestClient, tmp_path: Path):
    add(captioning, library(tmp_path / "Phone", "red"))
    read_all(captioning)
    picture = ids_by_name(captioning)["Red wall.png"]

    captioning.put(f"/pictures/{picture}/caption", json={"text": "A kite"})
    back = captioning.put(f"/pictures/{picture}/caption", json={"text": "   "}).json()
    assert (back["text"], back["by"]) == ("A red kite flying in the sky.", "mado")

    captioning.put(f"/pictures/{picture}/caption", json={"text": "A kite"})
    same = captioning.put(
        f"/pictures/{picture}/caption", json={"text": "A red kite flying in the sky."}
    ).json()
    assert same["by"] == "mado"


def test_a_caption_too_long_is_refused_with_why(captioning: TestClient, tmp_path: Path):
    add(captioning, library(tmp_path / "Phone", "red"))
    picture = ids_by_name(captioning)["Red wall.png"]
    response = captioning.put(f"/pictures/{picture}/caption", json={"text": "kite " * 120})
    assert response.status_code == 422
    assert "500 letters" in response.json()["detail"]


def test_the_owner_can_write_one_where_mado_hasnt(captioning: TestClient, tmp_path: Path):
    captioning.post("/search/pause")
    add(captioning, library(tmp_path / "Phone", "red"))
    picture = ids_by_name(captioning)["Red wall.png"]

    mine = captioning.put(f"/pictures/{picture}/caption", json={"text": "The old kite"}).json()
    assert (mine["text"], mine["by"], mine["mado"]) == ("The old kite", "you", None)


def test_a_caption_for_a_picture_not_there_is_404(captioning: TestClient):
    assert captioning.get("/pictures/999/caption").status_code == 404
    assert captioning.put("/pictures/999/caption", json={"text": "x"}).status_code == 404


# Search.


def test_a_search_finds_a_picture_whose_caption_says_it(captioning: TestClient, tmp_path: Path):
    add(captioning, library(tmp_path / "Phone", "red", "green"))
    read_all(captioning)

    assert found(captioning, "red kite") == {"described": ["Red wall.png"]}
    assert found(captioning, "a red kite in the sky") == {"described": ["Red wall.png"]}
    assert found(captioning, "a red balloon") == {}  # SigLIP alone nearly: the caption doesn't say
    assert found(captioning, "a kite") == {}  # SigLIP is sure it isn't: the caption doesn't outvote
    assert found(captioning, "a giraffe") == {}


def test_a_hit_found_by_description_carries_its_caption(captioning: TestClient, tmp_path: Path):
    add(captioning, library(tmp_path / "Phone", "red"))
    read_all(captioning)

    response = captioning.get("/search", params={"q": "red kite"}).json()
    [hit] = response["groups"][0]["pictures"]
    assert hit["caption"] == "A red kite flying in the sky."


def test_a_caption_that_invents_doesnt_find_what_siglip_is_sure_isnt_there(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    writer = FakeFlorence(shorts={"green": "A person standing in a green field."})
    app = made_app(paths, quarantine, describer=FakeSiglip(), captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        add(client, library(tmp_path / "Phone", "green"))
        read_all(client)
        assert found(client, "a person") == {}  # SigLIP sees no one: the caption's guess stays out
        assert found(client, "green") == {"described": ["Green wall.png"]}


def test_the_owners_words_find_a_picture_and_mados_old_caption_doesnt(
    captioning: TestClient, tmp_path: Path
):
    root = library(tmp_path / "Phone", "red")
    add(captioning, root)
    read_all(captioning)
    picture = ids_by_name(captioning)["Red wall.png"]
    captioning.put(f"/pictures/{picture}/caption", json={"text": "Grandma's lantern"})
    assert found(captioning, "red kite") == {"described": ["Red wall.png"]}  # Mado's counts too

    captioning.post("/search/pause")  # nothing read again: Mado's caption is of the file before
    flat("red", (120, 90)).save(root / "Red wall.png")
    rescan(captioning)

    assert found(captioning, "lantern") == {"described": ["Red wall.png"]}
    assert found(captioning, "red kite") == {}


def test_mados_caption_alone_never_finds_a_picture_without_siglip(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    writer = FakeFlorence(shorts={"red": "A person flying a red kite."})
    app = made_app(paths, quarantine, describer=FakeSiglip(ready=False), captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        add(client, library(tmp_path / "Phone", "red"))
        read_all(client)
        picture = ids_by_name(client)["Red wall.png"]
        assert caption_of(client, picture)["text"] == "A person flying a red kite."

        assert found(client, "a person") == {}  # its guesses need SigLIP beside them
        client.put(f"/pictures/{picture}/caption", json={"text": "Grandma's lantern"})
        assert found(client, "lantern") == {"described": ["Red wall.png"]}


def test_mados_captions_dont_find_in_another_language(captioning: TestClient, tmp_path: Path):
    add(captioning, library(tmp_path / "Phone", "red"))
    read_all(captioning)
    assert found(captioning, "der Drachen im Himmel") == {}


def test_the_owners_words_are_found_in_any_language(captioning: TestClient, tmp_path: Path):
    add(captioning, library(tmp_path / "Phone", "red", "green"))
    read_all(captioning)
    ids = ids_by_name(captioning)
    captioning.put(f"/pictures/{ids['Red wall.png']}/caption", json={"text": "海辺の夕日、祖母と"})
    captioning.put(f"/pictures/{ids['Green wall.png']}/caption", json={"text": "Le jardin de mémé"})

    assert found(captioning, "夕日") == {"described": ["Red wall.png"]}  # inside a line of them
    assert found(captioning, "祖母") == {"described": ["Red wall.png"]}
    assert found(captioning, "le jardin de mémé") == {"described": ["Green wall.png"]}
    assert found(captioning, "朝日") == {}


# Safety.


def test_writing_captions_never_changes_a_picture(captioning: TestClient, tmp_path: Path):
    folder = library(tmp_path / "Phone", "red")
    before = (folder / "Red wall.png").read_bytes()
    stat = (folder / "Red wall.png").stat()
    add(captioning, folder)
    read_all(captioning)
    picture = ids_by_name(captioning)["Red wall.png"]
    captioning.put(f"/pictures/{picture}/caption", json={"text": "Mine"})

    assert (folder / "Red wall.png").read_bytes() == before
    assert (folder / "Red wall.png").stat().st_mtime_ns == stat.st_mtime_ns
    assert sorted(each.name for each in folder.iterdir()) == ["Red wall.png"]


def test_the_export_has_the_captions(captioning: TestClient, tmp_path: Path, paths: DataPaths):
    add(captioning, library(tmp_path / "Phone", "red", "green"))
    read_all(captioning)
    picture = ids_by_name(captioning)["Green wall.png"]
    captioning.put(f"/pictures/{picture}/caption", json={"text": "The garden wall"})

    target = export_data(paths, tmp_path / "Exports")
    assert target is not None
    with zipfile.ZipFile(target) as archive:
        rows = list(csv.DictReader(io.StringIO(archive.read("captions.csv").decode("utf-8"))))
    by_name = {Path(row["path"]).name: row for row in rows}
    assert by_name["Red wall.png"]["mados"] == "A red kite flying in the sky."
    assert by_name["Green wall.png"]["yours"] == "The garden wall"
    assert by_name["Green wall.png"]["inLibrary"] == "yes"


def test_the_export_keeps_the_owners_words_for_a_folder_taken_out(
    captioning: TestClient, tmp_path: Path, paths: DataPaths
):
    folder = add(captioning, library(tmp_path / "Phone", "red"))
    read_all(captioning)
    red = ids_by_name(captioning)["Red wall.png"]
    captioning.put(f"/pictures/{red}/caption", json={"text": "The kite we flew"})
    captioning.delete(f"/folders/{folder['id']}")

    target = export_data(paths, tmp_path / "Exports")
    assert target is not None
    with zipfile.ZipFile(target) as archive:
        rows = list(csv.DictReader(io.StringIO(archive.read("captions.csv").decode("utf-8"))))
    [row] = rows
    assert (Path(row["path"]).name, row["yours"], row["inLibrary"]) == (
        "Red wall.png",
        "The kite we flew",
        "no",
    )


def test_a_folder_taken_out_keeps_the_owners_words_for_when_its_added_again(
    captioning: TestClient, tmp_path: Path, paths: DataPaths, florence: FakeFlorence
):
    root = library(tmp_path / "Phone", "red", "green")
    folder = add(captioning, root)
    read_all(captioning)
    red = ids_by_name(captioning)["Red wall.png"]
    captioning.put(f"/pictures/{red}/caption", json={"text": "The kite we flew"})
    captioning.delete(f"/folders/{folder['id']}")

    with closing(db.connect(paths.database)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM captions").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM caption_words").fetchone()[0] == 0
        [kept] = conn.execute("SELECT name, own FROM kept_captions").fetchall()
    assert (kept["name"], kept["own"]) == ("Red wall.png", "The kite we flew")

    add(captioning, root)  # added again: the same files take their words back
    read_all(captioning)
    again = ids_by_name(captioning)["Red wall.png"]
    said = caption_of(captioning, again)
    assert (said["text"], said["by"], said["changed"]) == ("The kite we flew", "you", False)
    assert found(captioning, "flew") == {"described": ["Red wall.png"]}
    with closing(db.connect(paths.database)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM kept_captions").fetchone()[0] == 0


def test_the_owners_words_follow_a_picture_moved_in_file_explorer(
    captioning: TestClient, tmp_path: Path, florence: FakeFlorence
):
    root = library(tmp_path / "Phone", "red", "green")
    add(captioning, root)
    read_all(captioning)
    red = ids_by_name(captioning)["Red wall.png"]
    captioning.put(f"/pictures/{red}/caption", json={"text": "The kite we flew"})

    (root / "Kites").mkdir()
    (root / "Red wall.png").rename(root / "Kites" / "Red wall.png")  # moved, File Explorer's way
    rescan(captioning)
    read_all(captioning)

    moved = ids_by_name(captioning)["Red wall.png"]
    assert moved == red  # the same picture: its record followed its file
    said = caption_of(captioning, moved)
    assert (said["text"], said["by"]) == ("The kite we flew", "you")
    assert said["mado"] == "A red kite flying in the sky."  # Mado's stays: the same file
    assert sorted(florence.written) == ["green", "red"]  # so it isn't written again


def test_the_owners_words_follow_copies_moved_alike_after_mado_wrote_their_captions_first(
    captioning: TestClient, tmp_path: Path, paths: DataPaths, monkeypatch: pytest.MonkeyPatch
):
    # Copies alike to the byte and the nanosecond, moved and renamed at once: the scan can't tell
    # which is which, so each comes back as a new record (mado/core/library.py, `moves`), and the
    # owner's words follow to one of them, even after reading wrote it a caption first.
    root = library(tmp_path / "Phone", "red", "green")
    shutil.copy2(root / "Red wall.png", root / "Red copy.png")
    add(captioning, root)
    read_all(captioning)
    red = ids_by_name(captioning)["Red wall.png"]
    captioning.put(f"/pictures/{red}/caption", json={"text": "The kite we flew"})

    def late(conn: sqlite3.Connection) -> int:  # the scan ends after reading wrote its caption
        return 0

    monkeypatch.setattr("mado.api.follow_captions", late)
    (root / "Kites").mkdir()
    (root / "Red wall.png").rename(root / "Kites" / "Kite A.png")
    (root / "Red copy.png").rename(root / "Kites" / "Kite B.png")
    rescan(captioning)
    read_all(captioning)
    moved = ids_by_name(captioning)["Kite A.png"]
    assert moved != red
    assert caption_of(captioning, moved)["by"] == "mado"  # written for its new record first

    with closing(db.connect(paths.database)) as conn:
        assert follow(conn) == 1
        left = conn.execute("SELECT COUNT(*) FROM captions WHERE picture_id = ?", (red,))
        assert left.fetchone()[0] == 0  # nothing left on the record that's gone
    said = caption_of(captioning, moved)
    assert (said["text"], said["by"]) == ("The kite we flew", "you")
    assert said["mado"] == "A red kite flying in the sky."
    assert found(captioning, "flew") == {"described": ["Kite A.png"]}


def test_captions_follow_a_move_a_scan_finds_after_the_clocks_went_back(
    captioning: TestClient, tmp_path: Path
):
    root = library(tmp_path / "Phone", "red", "green")
    add(captioning, root)
    read_all(captioning)
    ids = ids_by_name(captioning)
    captioning.put(f"/pictures/{ids['Red wall.png']}/caption", json={"text": "The kite we flew"})
    captioning.put(f"/pictures/{ids['Green wall.png']}/caption", json={"text": "The garden wall"})
    (root / "Kites").mkdir()
    (root / "Red wall.png").rename(root / "Kites" / "Red wall.png")
    rescan(captioning)

    app: Any = captioning.app
    hour_ago = datetime.now().astimezone() - timedelta(hours=1)
    app.state.scanner._now = lambda: hour_ago  # the clocks went back an hour
    (root / "Green wall.png").rename(root / "Kites" / "Green wall.png")
    rescan(captioning)
    read_all(captioning)

    moved = ids_by_name(captioning)
    assert caption_of(captioning, moved["Red wall.png"])["text"] == "The kite we flew"
    assert caption_of(captioning, moved["Green wall.png"])["text"] == "The garden wall"


# Pictures of every kind, and shrinking.


def test_a_jpeg_xl_picture_gets_a_caption_like_any_other(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path, jpegxl: JpegXLTools
):
    writer = FakeFlorence(shorts={"red": "A red kite flying in the sky."})
    app = made_app(paths, quarantine, describer=FakeSiglip(), captioner=writer, jpegxl=jpegxl)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        folder = tmp_path / "Phone"
        folder.mkdir()
        jpeg = io.BytesIO()
        flat("red", (320, 240)).save(jpeg, "JPEG", quality=95)
        (folder / "Red kite.jxl").write_bytes(jpegxl.library().from_jpeg(jpeg.getvalue()))
        add(client, folder)
        read_all(client)

        said = caption_of(client, ids_by_name(client)["Red kite.jxl"])
        assert (said["text"], said["by"]) == ("A red kite flying in the sky.", "mado")
        assert found(client, "red kite") == {"described": ["Red kite.jxl"]}


def test_captions_hold_for_a_picture_shrunk_and_put_back(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    writer = FakeFlorence()
    app = made_app(paths, quarantine, describer=FakeSiglip(), captioner=writer)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        holiday = tmp_path / "Holiday"
        holiday.mkdir()
        scene(3, (800, 600), grain=1.5).save(holiday / "Screenshot 1.png", "PNG")
        add(client, holiday)
        read_all(client)
        picture = ids_by_name(client)["Screenshot 1.png"]
        mados = caption_of(client, picture)["text"]
        client.put(f"/pictures/{picture}/caption", json={"text": "The view from the hut"})
        written = list(writer.written)
        changes: Changes = app.state.changes

        review = client.post("/shrinks", json={"pick": {"how": "library"}, "way": "smaller"})
        started = client.post(f"/shrinks/{review.json()['id']}/shrink", json={"way": "smaller"})
        assert started.status_code == 202, started.text
        assert changes.wait(60), "the shrinking didn't finish in time"
        read_all(client)

        assert ids_by_name(client) == {"Screenshot 1.webp": picture}  # a lossless WebP now
        said = caption_of(client, picture)  # it looks the same: its captions still say it
        assert (said["text"], said["changed"], said["mado"]) == (
            "The view from the hut",
            False,
            mados,
        )

        [line] = [
            each for each in client.get("/history").json()["entries"] if each["kind"] == "shrunk"
        ]
        back = client.post(f"/history/{line['id']}/undo")
        assert back.status_code == 200, back.text
        read_all(client)

        assert ids_by_name(client) == {"Screenshot 1.png": picture}
        said = caption_of(client, picture)
        assert (said["text"], said["changed"], said["mado"]) == (
            "The view from the hut",
            False,
            mados,
        )
    assert writer.written == written  # never written again
