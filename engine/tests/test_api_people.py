"""People through the API: nothing read till the owner says yes; the library read for faces by
search's background reader, the same person's faces grouped and shown from three pictures; naming,
the same name offering to join, joining, "Not Ana" never undone, a face named on its picture's
page, hiding; a person's name in a search; off and on again; a picture changed, renamed, gone or
outside the library; the small square a face is shown in; the export; and Forget the faces. The
models are stand-ins (tests/fake_faces.py): a made-up person is a colour, never a real face."""

import hashlib
import json
import sqlite3
import threading
import time
import zipfile
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from mado import search as search_module
from mado.config import DataPaths
from mado.library import follow_shrunk
from mado.people import People
from mado.quarantine import Quarantine
from mado.search import Search
from tests.conftest import TOKEN, add, made_app
from tests.fake_captions import FakeFlorence
from tests.fake_faces import FakeFaces, drawn
from tests.fake_search import FakeSiglip, FakeWords

Box = tuple[int, int, int, int]
LEFT: Box = (60, 80, 120, 150)
RIGHT: Box = (380, 90, 110, 140)


@pytest.fixture
def faces() -> FakeFaces:
    return FakeFaces()


@pytest.fixture
def client(paths: DataPaths, quarantine: Quarantine, faces: FakeFaces) -> Iterator[TestClient]:
    """An engine whose face models are the stand-ins, there and ready."""
    app = made_app(paths, quarantine, faces=faces)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as test_client:
        yield test_client


def people_of(client: TestClient) -> People:
    app: Any = client.app
    found: People = app.state.people
    return found


def read_all(client: TestClient) -> None:
    app: Any = client.app
    reader: Search = app.state.search
    assert reader.wait(30), "reading didn't finish in time"


def rescan(client: TestClient) -> None:
    app: Any = client.app
    app.state.scanner.request()
    app.state.scanner.wait(timeout=30)
    read_all(client)


def waited(change: Any, wait: float = 10) -> None:
    """Deletes or renames a test's picture, waiting while the engine's background readers still
    have it open: Windows refuses to change an open file."""
    deadline = time.monotonic() + wait
    while True:
        try:
            change()
            return
        except PermissionError as error:
            if getattr(error, "winerror", None) != 32 or time.monotonic() > deadline:
                raise
            time.sleep(0.05)


def library(root: Path, pictures: dict[str, dict[str, Box]]) -> Path:
    """A folder of made-up pictures, each with its made-up people's faces where they are."""
    root.mkdir(parents=True, exist_ok=True)
    for name, who in pictures.items():
        drawn(who).save(root / name)
    return root


FAMILY: dict[str, dict[str, Box]] = {
    "beach 1.png": {"ana": LEFT, "bea": RIGHT},
    "beach 2.png": {"ana": LEFT},
    "park.png": {"ana": RIGHT, "bea": LEFT},
    "garden.png": {"bea": LEFT},
    "picnic.png": {"cai": LEFT},
    "empty field.png": {},
}


def turned_on(client: TestClient, root: Path, pictures: dict[str, dict[str, Box]] = FAMILY) -> None:
    add(client, library(root, pictures))
    response = client.put("/people/state", json={"on": True})
    assert response.status_code == 200, response.text
    read_all(client)


def ids_by_name(client: TestClient) -> dict[str, int]:
    return {each["name"]: each["id"] for each in client.get("/pictures").json()["pictures"]}


def person_with(client: TestClient, pictures: int) -> dict[str, Any]:
    listed = client.get("/people").json()["people"]
    return next(each for each in listed if each["pictures"] == pictures)


def test_nothing_reads_a_face_till_the_owner_says_yes(
    client: TestClient, faces: FakeFaces, tmp_path: Path
):
    add(client, library(tmp_path / "Family", FAMILY))
    read_all(client)
    assert faces.found == 0
    assert faces.fetched == 0
    assert faces.fetched_by_itself == 0
    state = client.get("/people/state").json()
    assert state["on"] is False
    assert state["answered"] is False
    assert state["faces"] == 0
    picture = ids_by_name(client)["beach 1.png"]
    assert client.get(f"/pictures/{picture}/faces").json()["state"] == "off"
    assert client.get("/people").json()["people"] == []
    assert faces.found == 0  # asking for a picture's faces doesn't read it either


def test_turning_people_on_fetches_its_models_and_reads_every_library_picture(
    client: TestClient, faces: FakeFaces, tmp_path: Path
):
    turned_on(client, tmp_path / "Family")
    assert faces.fetched == 1
    state = client.get("/people/state").json()
    assert state["on"] is True
    assert state["answered"] is True
    assert state["ready"] is True
    assert state["read"] == state["of"] == 6
    assert state["faces"] == 7
    assert [each["id"] for each in state["models"]] == ["yunet", "sface"]
    assert faces.found == 6  # each picture once


def test_the_same_persons_faces_group_and_the_page_shows_those_in_three_pictures(
    client: TestClient, tmp_path: Path
):
    turned_on(client, tmp_path / "Family")
    listed = client.get("/people").json()
    assert sorted(each["pictures"] for each in listed["people"]) == [3, 3]  # ana and bea
    assert all(each["name"] is None for each in listed["people"])
    assert listed["unshown"] == 1  # cai, in one picture
    ana = person_with(client, 3)
    pictures = client.get("/pictures", params={"person": ana["id"]}).json()
    assert pictures["total"] == 3


def test_a_person_is_named_and_the_same_name_for_someone_else_is_refused(
    client: TestClient, tmp_path: Path
):
    turned_on(client, tmp_path / "Family")
    first, second = client.get("/people").json()["people"]
    named = client.put(f"/people/{first['id']}/name", json={"name": "  Ana  "})
    assert named.status_code == 200
    assert named.json()["name"] == "Ana"
    taken = client.put(f"/people/{second['id']}/name", json={"name": "ana"})
    assert taken.status_code == 409
    assert "Ana" in taken.json()["detail"]
    # However it's written: a search couldn't tell "Zoe" from "Zoë", so they're one name.
    client.put(f"/people/{first['id']}/name", json={"name": "Zoë"})
    assert client.put(f"/people/{second['id']}/name", json={"name": "zoe"}).status_code == 409
    too_long = client.put(f"/people/{second['id']}/name", json={"name": "x" * 61})
    assert too_long.status_code == 422
    cleared = client.put(f"/people/{first['id']}/name", json={"name": None})
    assert cleared.json()["name"] is None


def test_two_people_joined_are_one_with_the_name_either_had(client: TestClient, tmp_path: Path):
    turned_on(client, tmp_path / "Family")
    first, second = client.get("/people").json()["people"]
    client.put(f"/people/{second['id']}/name", json={"name": "Bea"})
    joined = client.post(f"/people/{first['id']}/join", json={"other": second["id"]})
    assert joined.status_code == 200
    assert joined.json()["name"] == "Bea"
    assert joined.json()["pictures"] == 4  # beach 1, beach 2, park and garden
    assert client.get(f"/people/{second['id']}").status_code == 404
    assert (
        client.post(f"/people/{first['id']}/join", json={"other": first["id"]}).status_code == 422
    )


def test_not_ana_takes_faces_out_and_grouping_never_puts_them_back(
    client: TestClient, tmp_path: Path
):
    turned_on(client, tmp_path / "Family")
    ids = ids_by_name(client)
    ana = next(
        each
        for each in client.get("/people").json()["people"]
        if ids["beach 2.png"]
        in [
            p["id"]
            for p in client.get("/pictures", params={"person": each["id"]}).json()["pictures"]
        ]
    )
    client.put(f"/people/{ana['id']}/name", json={"name": "Ana"})
    out = client.post(f"/people/{ana['id']}/not", json={"pictures": [ids["beach 2.png"]]})
    assert out.status_code == 200
    assert out.json()["faces"] == 1
    assert out.json()["person"]["pictures"] == 2
    # Read again from the start, and grouped again: the face stays out.
    rescan(client)
    assert client.get(f"/people/{ana['id']}").json()["pictures"] == 2
    faces = client.get(f"/pictures/{ids['beach 2.png']}/faces").json()["faces"]
    assert faces[0]["person"] is None
    # Named on its page as Ana, the owner's latest word wins: it's Ana's again.
    client.put(f"/faces/{faces[0]['id']}/name", json={"name": "Ana"})
    assert client.get(f"/people/{ana['id']}").json()["pictures"] == 3


def test_a_face_named_on_its_pictures_page_is_a_person_with_one_picture(
    client: TestClient, tmp_path: Path
):
    turned_on(client, tmp_path / "Family")
    picnic = ids_by_name(client)["picnic.png"]
    found = client.get(f"/pictures/{picnic}/faces").json()
    assert found["state"] == "read"
    (face,) = found["faces"]
    assert face["person"] is None
    assert face["shown"] is False
    assert face["box"] == pytest.approx([60 / 640, 80 / 480, 120 / 640, 150 / 480])
    named = client.put(f"/faces/{face['id']}/name", json={"name": "Cai"})
    assert named.status_code == 200
    assert named.json()["pictures"] == 1
    assert "Cai" in [each["name"] for each in client.get("/people").json()["people"]]
    again = client.get(f"/pictures/{picnic}/faces").json()["faces"][0]
    assert again["name"] == "Cai"
    assert again["shown"] is True


def test_a_face_named_as_someone_known_joins_them(client: TestClient, tmp_path: Path):
    pictures = {**FAMILY, "dunes.png": {"dev": LEFT}, "hill.png": {"dev": RIGHT}}
    turned_on(client, tmp_path / "Family", pictures)
    ids = ids_by_name(client)
    first = client.get(f"/pictures/{ids['dunes.png']}/faces").json()["faces"][0]
    client.put(f"/faces/{first['id']}/name", json={"name": "Dev"})
    second = client.get(f"/pictures/{ids['hill.png']}/faces").json()["faces"][0]
    # A face like Dev's waiting on its own joined Dev as Dev was named.
    assert second["name"] == "Dev"


def test_a_face_on_its_own_named_as_someone_known_is_grouped_at_once(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # As everything else the owner says: the faces waiting are compared with that person at
    # once, not at the background reader's next turn, which waits for a wake once it's all read.
    pictures = {**FAMILY, "dunes.png": {"dev": LEFT}, "hill.png": {"dev": RIGHT}}
    turned_on(client, tmp_path / "Family", pictures)
    ids = ids_by_name(client)
    first = client.get(f"/pictures/{ids['dunes.png']}/faces").json()["faces"][0]
    dev = client.put(f"/faces/{first['id']}/name", json={"name": "Dev"}).json()
    second = client.get(f"/pictures/{ids['hill.png']}/faces").json()["faces"][0]
    assert client.post(f"/faces/{second['id']}/not").status_code == 200  # on its own now
    people = people_of(client)
    grouping = people.group
    grouped: list[bool] = []

    def group(conn: sqlite3.Connection) -> bool:
        grouped.append(True)
        return grouping(conn)

    monkeypatch.setattr(people, "group", group)

    again = client.put(f"/faces/{second['id']}/name", json={"name": "Dev"})

    assert again.status_code == 200, again.text
    assert again.json()["id"] == dev["id"]
    assert grouped


def test_hidden_people_are_left_out_of_the_page_and_search(client: TestClient, tmp_path: Path):
    turned_on(client, tmp_path / "Family")
    first = client.get("/people").json()["people"][0]
    client.put(f"/people/{first['id']}/name", json={"name": "Ana"})
    hidden = client.put(f"/people/{first['id']}/hidden", json={"hidden": True})
    assert hidden.json()["hidden"] is True
    listed = client.get("/people").json()
    assert first["id"] not in [each["id"] for each in listed["people"]]
    assert listed["hidden"] == 1
    assert [each["id"] for each in client.get("/people?hidden=true").json()["people"]] == [
        first["id"]
    ]
    assert client.get("/search", params={"q": "Ana"}).json()["people"] == []
    client.put(f"/people/{first['id']}/hidden", json={"hidden": False})
    assert first["id"] in [each["id"] for each in client.get("/people").json()["people"]]


def test_a_persons_name_finds_their_pictures_joined_with_the_other_words(
    client: TestClient, tmp_path: Path
):
    turned_on(client, tmp_path / "Family")
    ids = ids_by_name(client)
    ana = next(
        each
        for each in client.get("/people").json()["people"]
        if ids["beach 2.png"]
        in [
            p["id"]
            for p in client.get("/pictures", params={"person": each["id"]}).json()["pictures"]
        ]
    )
    client.put(f"/people/{ana['id']}/name", json={"name": "Ana"})
    alone = client.get("/search", params={"q": "ana"}).json()
    assert alone["people"] == [{"id": ana["id"], "name": "Ana"}]
    assert [group["kind"] for group in alone["groups"]] == ["people"]
    assert alone["total"] == 3
    joined = client.get("/search", params={"q": "Ana's beach"}).json()
    names = sorted(p["name"] for group in joined["groups"] for p in group["pictures"])
    assert names == ["beach 1.png", "beach 2.png"]
    assert joined["search"] == "beach"
    # Its neighbours and Many at once go by the same.
    neighbours = client.get(
        f"/pictures/{ids['beach 1.png']}/neighbours", params={"q": "Ana beach"}
    ).json()
    assert len(neighbours["before"]) + len(neighbours["after"]) == 1
    picked = client.post("/batches/pictures", json={"how": "search", "q": "Ana beach"}).json()
    assert sorted(p["name"] for p in picked["pictures"]) == ["beach 1.png", "beach 2.png"]


def test_turning_people_off_leaves_them_out_and_on_again_brings_them_back(
    client: TestClient, faces: FakeFaces, tmp_path: Path
):
    root = tmp_path / "Family"
    turned_on(client, root)
    first = client.get("/people").json()["people"][0]
    client.put(f"/people/{first['id']}/name", json={"name": "Ana"})
    client.put("/people/state", json={"on": False})
    assert client.get("/people").json()["people"] == []
    assert client.get("/search", params={"q": "Ana"}).json()["people"] == []
    picture = ids_by_name(client)["beach 1.png"]
    assert client.get(f"/pictures/{picture}/faces").json()["state"] == "off"
    looked = faces.found
    drawn({"ana": LEFT}).save(root / "new.png")
    rescan(client)
    assert faces.found == looked  # off: nothing read
    client.put("/people/state", json={"on": True})
    read_all(client)
    assert faces.found == looked + 1  # on again: only the new picture
    assert any(each["name"] == "Ana" for each in client.get("/people").json()["people"])
    assert client.get("/people/state").json()["read"] == 7


def test_a_changed_picture_is_read_again_and_keeps_what_the_owner_said(
    client: TestClient, tmp_path: Path
):
    root = tmp_path / "Family"
    turned_on(client, root)
    ids = ids_by_name(client)
    before = client.get(f"/pictures/{ids['beach 1.png']}/faces").json()["faces"]
    ana = next(face for face in before if face["box"][0] < 0.5)
    client.put(f"/faces/{ana['id']}/name", json={"name": "Ana"})
    # Changed in another app: the faces a few pixels over, and a new face.
    drawn({"ana": (62, 81, 120, 150), "bea": RIGHT, "cai": (250, 300, 90, 110)}).save(
        root / "beach 1.png"
    )
    rescan(client)
    after = client.get(f"/pictures/{ids['beach 1.png']}/faces").json()["faces"]
    assert len(after) == 3
    kept = next(face for face in after if face["id"] == ana["id"])
    assert kept["name"] == "Ana"
    assert kept["version"] != ana["version"]  # its square made again


def test_a_picture_renamed_in_file_explorer_keeps_its_faces(client: TestClient, tmp_path: Path):
    root = tmp_path / "Family"
    turned_on(client, root)
    old = ids_by_name(client)["beach 2.png"]
    face = client.get(f"/pictures/{old}/faces").json()["faces"][0]
    client.put(f"/faces/{face['id']}/name", json={"name": "Ana"})
    waited(lambda: (root / "beach 2.png").rename(root / "seaside.png"))
    rescan(client)
    new = ids_by_name(client)["seaside.png"]
    assert new == old  # the same picture, its record following its file
    moved = client.get(f"/pictures/{new}/faces").json()["faces"]
    assert [each["id"] for each in moved] == [face["id"]]
    assert moved[0]["name"] == "Ana"


def test_a_picture_mado_shrank_keeps_its_faces_without_reading_them_again(
    client: TestClient, faces: FakeFaces, paths: DataPaths, tmp_path: Path
):
    root = tmp_path / "Family"
    turned_on(client, root)
    picnic = ids_by_name(client)["picnic.png"]
    before = client.get(f"/pictures/{picnic}/faces").json()["faces"]
    looked = faces.found
    # Shrinking writes a file that looks the same (here a lossless WebP of the very pixels) and
    # the library follows it within its change, as putting it back does (library.follow_shrunk).
    old, new = root / "picnic.png", root / "picnic.webp"
    with Image.open(old) as picture:
        picture.save(new, "WEBP", lossless=True)
    waited(old.unlink)
    made = new.stat()
    with closing(conn_of(paths)) as conn, conn:
        follow_shrunk(
            conn,
            picnic,
            old=old,
            new=new,
            size=made.st_size,
            modified=made.st_mtime_ns,
            format_="WEBP",
        )
    rescan(client)
    assert faces.found == looked
    after = client.get(f"/pictures/{picnic}/faces").json()["faces"]
    # The same faces; only their squares' version moves on with the picture's file.
    assert [{**each, "version": None} for each in after] == [
        {**each, "version": None} for each in before
    ]


def test_a_picture_gone_leaves_its_person_out_of_sight_till_it_comes_back(
    client: TestClient, tmp_path: Path
):
    root = tmp_path / "Family"
    turned_on(client, root)
    picnic = ids_by_name(client)["picnic.png"]
    face = client.get(f"/pictures/{picnic}/faces").json()["faces"][0]
    cai = client.put(f"/faces/{face['id']}/name", json={"name": "Cai"}).json()
    (tmp_path / "picnic.png").write_bytes((root / "picnic.png").read_bytes())
    waited((root / "picnic.png").unlink)
    rescan(client)
    # Gone (set aside, say): Cai is in no picture now and off the People page, kept to come back.
    assert client.get(f"/people/{cai['id']}").json()["pictures"] == 0
    assert "Cai" not in [each["name"] for each in client.get("/people").json()["people"]]
    (root / "picnic.png").write_bytes((tmp_path / "picnic.png").read_bytes())
    rescan(client)
    assert client.get(f"/people/{cai['id']}").json()["pictures"] == 1


def test_a_picture_from_outside_the_library_is_never_read_for_faces(
    client: TestClient, faces: FakeFaces, tmp_path: Path
):
    turned_on(client, tmp_path / "Family")
    outside = tmp_path / "Elsewhere"
    outside.mkdir()
    drawn({"ana": LEFT}).save(outside / "visitor.png")
    opened = client.post("/open", json={"paths": [str(outside / "visitor.png")]}).json()
    looked = faces.found
    found = client.get(f"/pictures/{opened['picture']['id']}/faces").json()
    assert found["state"] == "never"
    assert faces.found == looked


def test_a_faces_square_is_a_small_webp_made_again_when_the_cache_lost_it(
    client: TestClient, paths: DataPaths, tmp_path: Path
):
    turned_on(client, tmp_path / "Family")
    picnic = ids_by_name(client)["picnic.png"]
    face = client.get(f"/pictures/{picnic}/faces").json()["faces"][0]
    first = client.get(f"/faces/{face['id']}/square")
    assert first.status_code == 200
    assert first.headers["content-type"] == "image/webp"
    for each in (paths.cache / "faces").glob("*.webp"):
        each.unlink()
    again = client.get(f"/faces/{face['id']}/square")
    assert again.status_code == 200
    assert client.get("/faces/999999/square").status_code == 404


def test_a_model_that_cant_run_says_so_and_try_again_reads_on(
    client: TestClient, faces: FakeFaces, tmp_path: Path
):
    faces.failing = "The processor couldn't run the AI model (made up)."
    turned_on(client, tmp_path / "Family")
    state = client.get("/people/state").json()
    assert state["problem"] == "The processor couldn't run the AI model (made up)."
    assert state["read"] == 0
    faces.failing = None
    client.post("/people/again")
    read_all(client)
    state = client.get("/people/state").json()
    assert state["problem"] is None
    assert state["read"] == 6


def test_reading_for_faces_pauses_with_the_background_reader(
    client: TestClient, faces: FakeFaces, tmp_path: Path
):
    add(client, library(tmp_path / "Family", FAMILY))
    client.post("/search/pause")
    client.put("/people/state", json={"on": True})
    read_all(client)
    assert faces.found == 0
    assert client.get("/people/state").json()["paused"] is True
    client.post("/search/resume")
    read_all(client)
    assert faces.found == 6


def test_reading_for_faces_once_done_isnt_looked_for_again_at_each_captions_turn(
    paths: DataPaths,
    quarantine: Quarantine,
    faces: FakeFaces,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    # Every picture read for faces, captions written four a turn after it: people looks for
    # pictures to read once each wake gives it reason to (people turned on, a scan ended), not
    # again at each of captions' turns. A wake can come while captions go, where a slow PC's
    # reader caught up with its scan before the scan ended, so the looks are counted against the
    # wakes: a look a turn would look at least eight times, one for each of captions' turns.
    monkeypatch.setattr(search_module, "SETTLED", 3600.0)  # no looks for time gone by, however slow
    captioner = FakeFlorence()
    app = made_app(
        paths,
        quarantine,
        faces=faces,
        describer=FakeSiglip(),
        words=FakeWords({}),
        captioner=captioner,
    )
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        people = people_of(client)
        engine: Any = client.app
        reader: Search = engine.state.search
        looked = people._waiting  # pyright: ignore[reportPrivateUsage]
        found_none: list[int] = []

        def waiting(conn: sqlite3.Connection) -> list[sqlite3.Row]:
            rows = looked(conn)
            if not rows:
                found_none.append(len(captioner.written))
            return rows

        monkeypatch.setattr(people, "_waiting", waiting)
        before = reader._asked  # pyright: ignore[reportPrivateUsage]
        assert client.put("/people/state", json={"on": True}).status_code == 200
        pictures = {f"picnic {number}.png": {"ana": LEFT} for number in range(32)}
        add(client, library(tmp_path / "Family", pictures))
        read_all(client)
        woken = reader._asked - before  # pyright: ignore[reportPrivateUsage]

        assert len(captioner.written) == 32  # eight turns of captions
        # A look finding nothing for each wake at most, and one more for people turned on
        # between the reader's taking its wake count and looking.
        assert found_none
        assert len(found_none) <= woken + 1, (found_none, woken)


def test_a_new_picture_is_read_for_faces_after_the_others_were(client: TestClient, tmp_path: Path):
    root = tmp_path / "Family"
    turned_on(client, root)
    drawn({"cai": LEFT}).save(root / "picnic 2.png")  # a picture new since

    rescan(client)

    new = ids_by_name(client)["picnic 2.png"]
    assert len(client.get(f"/pictures/{new}/faces").json()["faces"]) == 1


def test_the_export_has_names_and_groupings_never_a_faces_numbers(
    client: TestClient, tmp_path: Path
):
    turned_on(client, tmp_path / "Family")
    first = client.get("/people").json()["people"][0]
    client.put(f"/people/{first['id']}/name", json={"name": "Ana"})
    response = client.post("/export", json={"folder": str(tmp_path / "Out")})
    assert response.status_code in (200, 201), response.text
    (archive,) = (tmp_path / "Out").glob("*.zip")
    with zipfile.ZipFile(archive) as zipped:
        names = zipped.namelist()
        people = json.loads(zipped.read("people.json"))
        zipped.extract("mado.db", tmp_path / "Unzipped")
    assert "faces.db" not in names
    ana = next(each for each in people if each["name"] == "Ana")
    assert len(ana["pictures"]) == 3
    assert set(ana["pictures"][0]) == {"path", "box"}
    with closing(sqlite3.connect(tmp_path / "Unzipped" / "mado.db")) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}
        columns = {row[1] for row in conn.execute("PRAGMA table_info(faces)")}
    assert "numbers" not in tables
    assert "numbers" not in columns


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_forget_the_faces_forgets_every_face_number_name_and_grouping_backups_too(
    client: TestClient, paths: DataPaths, tmp_path: Path
):
    root = tmp_path / "Family"
    turned_on(client, root)
    first = client.get("/people").json()["people"][0]
    client.put(f"/people/{first['id']}/name", json={"name": "Ana"})
    before = {each.name: _digest(each) for each in root.iterdir()}
    assert client.post("/backups").status_code in (200, 201)
    forgot = client.post("/people/forget")
    assert forgot.status_code == 200
    assert forgot.json() == {"faces": 7, "people": 2, "named": 1, "notes": []}
    state = client.get("/people/state").json()
    assert state["on"] is False
    assert state["answered"] is False
    assert state["faces"] == 0
    assert not paths.faces.exists()
    assert (
        list((paths.cache / "faces").glob("*")) == [] if (paths.cache / "faces").exists() else True
    )
    with closing(sqlite3.connect(paths.database)) as conn:
        for table in ("faces", "people", "refused", "faces_read"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0  # noqa: S608
    (backup,) = paths.backups.glob("*.db")
    with closing(sqlite3.connect(backup)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM people").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM faces").fetchone()[0] == 0
    assert {each.name: _digest(each) for each in root.iterdir()} == before  # untouched


def test_a_picture_read_while_the_faces_are_forgotten_never_brings_them_back(
    client: TestClient, faces: FakeFaces, paths: DataPaths, tmp_path: Path
):
    turned_on(client, tmp_path / "Family")
    people = people_of(client)
    # A picture's read caught in the middle by Forget the faces: what it found is let go.
    with closing(sqlite3.connect(paths.database)) as plain:
        plain.row_factory = sqlite3.Row
        row = plain.execute("SELECT * FROM pictures WHERE name = 'picnic.png'").fetchone()
    original = faces.find

    def find_then_forget(picture: Any) -> Any:
        found = original(picture)
        client.post("/people/forget")
        return found

    faces.find = find_then_forget
    client.put("/people/state", json={"on": True})
    from mado import db

    with closing(db.connect(paths.database)) as conn, closing(people.numbers.connect()) as side:
        people._read_one(conn, side, row)  # pyright: ignore[reportPrivateUsage]
    with closing(sqlite3.connect(paths.database)) as plain:
        assert plain.execute("SELECT COUNT(*) FROM faces").fetchone()[0] == 0
        assert plain.execute("SELECT COUNT(*) FROM faces_read").fetchone()[0] == 0
    assert not list((paths.cache / "faces").glob("*.webp"))


def test_faces_of_a_picture_gone_a_month_are_forgotten(
    client: TestClient, paths: DataPaths, tmp_path: Path
):
    root = tmp_path / "Family"
    turned_on(client, root)
    picnic = ids_by_name(client)["picnic.png"]
    waited((root / "picnic.png").unlink)
    rescan(client)
    with closing(sqlite3.connect(paths.database)) as plain:
        assert (
            plain.execute("SELECT COUNT(*) FROM faces WHERE picture_id = ?", (picnic,)).fetchone()[
                0
            ]
            == 1
        )  # set aside, say: kept to come back with it
        plain.execute(
            "UPDATE pictures SET gone_at = '2020-01-01T00:00:00+00:00' WHERE id = ?", (picnic,)
        )
        plain.commit()
    drawn({"ana": LEFT}).save(root / "new.png")
    rescan(client)
    with closing(sqlite3.connect(paths.database)) as plain:
        assert (
            plain.execute("SELECT COUNT(*) FROM faces WHERE picture_id = ?", (picnic,)).fetchone()[
                0
            ]
            == 0
        )


def test_a_changed_picture_keeps_grouping_right_without_starting_it_again(
    client: TestClient, paths: DataPaths, tmp_path: Path
):
    root = tmp_path / "Family"
    turned_on(client, root)
    people = people_of(client)
    before = people._state  # pyright: ignore[reportPrivateUsage]
    assert before is not None
    drawn({"ana": (62, 81, 120, 150), "bea": RIGHT}).save(root / "beach 1.png")
    rescan(client)
    after = people._state  # pyright: ignore[reportPrivateUsage]
    assert after is before  # kept up to date, not made again from the records
    # Each person's numbers still add up to their faces'.
    from mado import db

    with closing(db.connect(paths.database)) as conn:
        rows = conn.execute(
            "SELECT key, person_id FROM faces WHERE person_id IS NOT NULL"
        ).fetchall()
    with closing(people.numbers.connect()) as side:
        numbers = people.numbers.every(side)
    for person, total in before.sums.items():
        expected = sum(numbers[row["key"]] for row in rows if row["person_id"] == person)
        assert np.allclose(total, expected, atol=1e-5)


def test_a_picture_that_couldnt_be_read_isnt_tried_again_each_time_its_page_asks(
    client: TestClient, tmp_path: Path
):
    root = tmp_path / "Family"
    add(client, library(root, {"one.png": {"ana": LEFT}, "two.png": {"bea": LEFT}}))
    one = ids_by_name(client)["one.png"]
    waited((root / "one.png").unlink)  # gone since the scan: it can't be read now
    client.put("/people/state", json={"on": True})
    read_all(client)
    people = people_of(client)
    tries: list[int] = []
    original = people._read_one  # pyright: ignore[reportPrivateUsage]

    def counted(conn: Any, side: Any, row: Any) -> bool:
        tries.append(row["id"])
        return original(conn, side, row)

    people._read_one = counted  # pyright: ignore[reportPrivateUsage]
    for _ in range(3):
        assert client.get(f"/pictures/{one}/faces").json()["state"] == "waiting"
    assert tries == []


def conn_of(paths: DataPaths) -> sqlite3.Connection:
    from mado import db

    return db.connect(paths.database)


def test_forget_waits_for_a_read_in_flight_and_takes_faces_db_with_it(
    client: TestClient, paths: DataPaths, tmp_path: Path
):
    turned_on(client, tmp_path / "Family")
    people = people_of(client)
    holding = threading.Event()

    def reading() -> None:
        # As the background reader holds faces.db between pictures: it lets go once it sees the
        # faces were forgotten, after the picture it's on.
        with people.numbers.opened():
            before = people._generation  # pyright: ignore[reportPrivateUsage]
            holding.set()
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if people._generation != before:  # pyright: ignore[reportPrivateUsage]
                    break
                time.sleep(0.02)
            time.sleep(0.3)

    reader = threading.Thread(target=reading)
    reader.start()
    assert holding.wait(5)
    forgot = client.post("/people/forget").json()
    reader.join(10)
    assert forgot["notes"] == []
    assert not paths.faces.exists()


def test_forget_empties_faces_db_where_it_is_when_windows_wont_let_it_go_and_says_so(
    client: TestClient, paths: DataPaths, tmp_path: Path
):
    turned_on(client, tmp_path / "Family")
    with closing(sqlite3.connect(paths.faces)) as elsewhere:  # held open by something else
        elsewhere.execute("SELECT COUNT(*) FROM numbers").fetchone()
        forgot = client.post("/people/forget").json()
        assert elsewhere.execute("SELECT COUNT(*) FROM numbers").fetchone()[0] == 0
    assert len(forgot["notes"]) == 1
    assert "emptied" in forgot["notes"][0]


def test_forget_takes_people_out_of_the_backups_and_damaged_records_set_aside_too(
    client: TestClient, paths: DataPaths, tmp_path: Path
):
    turned_on(client, tmp_path / "Family")
    assert client.post("/backups").status_code in (200, 201)
    set_aside = paths.root / "mado (damaged 2026-11-01 0930).db"
    with (
        closing(sqlite3.connect(paths.database)) as live,
        closing(sqlite3.connect(set_aside)) as copy,
    ):
        live.backup(copy)
    broken = paths.root / "mado (damaged 2026-11-02 1015).db"
    broken.write_bytes(b"not a database at all " * 100)
    forgot = client.post("/people/forget").json()
    for kept in (*paths.backups.glob("*.db"), set_aside):
        with closing(sqlite3.connect(kept)) as conn:
            assert conn.execute("SELECT COUNT(*) FROM faces").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM people").fetchone()[0] == 0
            # Restoring it doesn't turn people on again without asking.
            setting = conn.execute("SELECT value FROM settings WHERE key = 'people'").fetchone()
            assert setting is None
    assert broken.read_bytes().startswith(b"not a database")  # never deleted, nor changed
    assert any("2 November" in note for note in forgot["notes"])


def test_a_square_asked_for_as_the_faces_are_forgotten_isnt_kept(
    client: TestClient, paths: DataPaths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    turned_on(client, tmp_path / "Family")
    picnic = ids_by_name(client)["picnic.png"]
    face = client.get(f"/pictures/{picnic}/faces").json()["faces"][0]
    for each in (paths.cache / "faces").glob("*.webp"):
        each.unlink()
    import mado.people

    original = mado.people.decode

    def decode_then_forget(*args: Any, **kwargs: Any) -> Any:
        picture = original(*args, **kwargs)
        with closing(conn_of(paths)) as conn:
            people_of(client).forget(conn)
        return picture

    monkeypatch.setattr(mado.people, "decode", decode_then_forget)
    answer = client.get(f"/faces/{face['id']}/square")
    assert answer.status_code in (404, 409)
    assert not list((paths.cache / "faces").glob("*.webp"))


def test_a_folder_taken_out_of_the_library_never_stops_grouping(
    client: TestClient, paths: DataPaths, tmp_path: Path
):
    first = add(client, library(tmp_path / "A", FAMILY))
    client.put("/people/state", json={"on": True})
    read_all(client)
    assert client.delete(f"/folders/{first['id']}").status_code == 204
    add(client, library(tmp_path / "C", {"x.png": {"dev": LEFT}}))
    read_all(client)
    add(client, library(tmp_path / "B", {"a.png": {"ana": LEFT}, "b.png": {"ana": RIGHT}}))
    read_all(client)
    with closing(sqlite3.connect(paths.database)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM faces WHERE placed = 0").fetchone()[0] == 0
        orphans = conn.execute(
            "SELECT COUNT(*) FROM faces WHERE person_id IS NOT NULL"
            " AND person_id NOT IN (SELECT id FROM people)"
        ).fetchone()[0]
        assert orphans == 0
        # The folder's people went with it, and their squares once reading was done.
        assert conn.execute("SELECT COUNT(*) FROM people").fetchone()[0] == 0
        keys = {row[0] for row in conn.execute("SELECT key FROM faces")}
    squares = {int(each.stem) for each in (paths.cache / "faces").glob("*.webp")}
    assert squares <= keys


def test_faces_whose_numbers_were_lost_are_read_again_and_grouped_whole(
    client: TestClient, paths: DataPaths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import mado.people

    turned_on(client, tmp_path / "Family")
    people = people_of(client)
    monkeypatch.setattr(mado.people, "_CHUNK", 2)  # a big library's chunks, in small
    with people.numbers.opened() as side, side:
        side.execute("DELETE FROM numbers")  # faces.db lost, as after damage
    people._state = None  # pyright: ignore[reportPrivateUsage]  # as after a restart
    app: Any = client.app
    app.state.search.wake()
    read_all(client)
    state = people._state  # pyright: ignore[reportPrivateUsage]
    assert state is not None
    with closing(conn_of(paths)) as conn:
        rows = conn.execute(
            "SELECT key, person_id, picture_id FROM faces WHERE person_id IS NOT NULL"
        ).fetchall()
    with people.numbers.opened() as side:
        numbers = people.numbers.every(side)
    for person in {row["person_id"] for row in rows}:
        theirs = [row for row in rows if row["person_id"] == person]
        assert np.allclose(state.sums[person], sum(numbers[row["key"]] for row in theirs))
        assert state.pictures[person] == {row["picture_id"] for row in theirs}


def test_people_stay_out_of_sight_while_people_is_off(client: TestClient, tmp_path: Path):
    turned_on(client, tmp_path / "Family")
    first = client.get("/people").json()["people"][0]
    face = first["face"]
    client.put("/people/state", json={"on": False})
    assert client.get(f"/people/{first['id']}").status_code == 409
    assert client.get(f"/faces/{face}/square").status_code == 409
    assert client.put(f"/people/{first['id']}/name", json={"name": "Ana"}).status_code == 409
    assert client.get("/pictures", params={"person": first["id"]}).json()["total"] == 0
    searched = client.get("/search", params={"q": "beach", "person": first["id"]}).json()
    assert searched["total"] == 0


def test_a_picture_in_a_quarantine_is_never_read_nor_counted_as_one_that_couldnt_be(
    client: TestClient, faces: FakeFaces, paths: DataPaths, tmp_path: Path
):
    turned_on(client, tmp_path / "Family", {"one.png": {"ana": LEFT}})
    aside = tmp_path / "Family" / "Mado quarantine" / "2026-11-29"
    aside.mkdir(parents=True)
    drawn({"ana": LEFT}).save(aside / "set aside.png")
    with closing(sqlite3.connect(paths.database)) as conn:
        conn.execute(
            """INSERT INTO pictures (folder_id, path, dir, name, size, modified, found_at, seen_at,
               read_at, format, width, height, taken_at, taken_from)
               SELECT folder_id, ?, dir, 'set aside.png', size, modified, found_at, seen_at,
                      read_at, format, width, height, taken_at, taken_from
               FROM pictures LIMIT 1""",
            (str(aside / "set aside.png"),),
        )
        conn.commit()
    looked = faces.found
    app: Any = client.app
    app.state.search.wake()
    read_all(client)
    assert faces.found == looked
    assert client.get("/people/state").json()["failed"] == 0
