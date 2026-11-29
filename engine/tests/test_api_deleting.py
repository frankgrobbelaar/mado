"""Deleting pictures through the API: asked first (a plan naming what goes, nothing deleted till
the owner says), each picture checked before it moves, set aside into its drive's quarantine with
the files beside it, the library forgetting it, and History putting it back as it was."""

import errno
import io
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from mado import db, history
from mado import deleting as deleting_module
from mado.changes import Changes
from mado.config import DataPaths
from mado.moves import MovesError
from mado.quarantine import Quarantine, clear_out
from tests.conftest import add
from tests.drawn import draw, exif
from tests.fake_search import vector_of

TAKEN = "2026:11:14 18:42:07"


def _shot(path: Path, taken: str | None = TAKEN) -> Path:
    described = exif(taken=taken, make="Lumen", model="X100") if taken else None
    return draw(path, described=described)


def _shown(client: TestClient) -> dict[str, dict[str, Any]]:
    """The library's pictures as the grid shows them, by name."""
    response = client.get("/pictures", params={"limit": 1000})
    assert response.status_code == 200, response.text
    return {each["name"]: each for each in response.json()["pictures"]}


def _plan(client: TestClient, *names: str) -> dict[str, Any]:
    shown = _shown(client)
    asked = [{"id": shown[name]["id"], "version": shown[name]["version"]} for name in names]
    response = client.post("/deleting", json={"pictures": asked})
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()
    return found


def _delete(client: TestClient, plan: dict[str, Any], partners: bool = False) -> dict[str, Any]:
    response = client.post(f"/deleting/{plan['id']}", json={"partners": partners})
    assert response.status_code == 202, response.text
    app: Any = client.app
    changes: Changes = app.state.changes
    assert changes.wait(30), "the deleting didn't finish in time"
    done: dict[str, Any] = client.get(f"/changes/{response.json()['id']}").json()
    return done


def _names(folder: Path) -> list[str]:
    return sorted(each.name for each in folder.iterdir()) if folder.exists() else []


def _aside(tmp_path: Path) -> list[str]:
    """What waits in the test's quarantine, by name, across its days."""
    root = tmp_path / "Mado quarantine"
    return sorted(each.name for each in root.rglob("*") if each.is_file()) if root.exists() else []


@pytest.fixture
def conn_(paths: DataPaths) -> Iterator[sqlite3.Connection]:
    """The engine's database, looked at beside the API (the engine migrates it as it starts)."""
    with closing(db.connect(paths.database)) as connection:
        yield connection


def test_deleting_asks_first_naming_what_goes_and_nothing_moves_till_the_owner_says(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    _shot(holiday / "IMG_4822.JPG")
    (holiday / "IMG_4821.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")
    add(client, holiday)

    plan = _plan(client, "IMG_4821.JPG")

    picture = (holiday / "IMG_4821.JPG").stat().st_size
    assert (plan["pictures"], plan["sidecars"], plan["sidecarNames"]) == (1, 1, ["IMG_4821.xmp"])
    assert plan["bytes"] == picture + (holiday / "IMG_4821.xmp").stat().st_size
    assert plan["names"] == ["IMG_4821.JPG"]
    assert len(plan["shown"]) == 1
    assert plan["drives"] == [str(tmp_path.drive).upper()]
    assert (plan["partners"], plan["favourites"], plan["wallpaper"], plan["left"]) == (0, 0, [], [])
    assert _names(holiday) == ["IMG_4821.JPG", "IMG_4821.xmp", "IMG_4822.JPG"]  # nothing yet


def test_deleting_sets_a_picture_aside_with_the_files_beside_it_and_history_puts_it_back_as_it_was(
    client: TestClient, conn_: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    _shot(holiday / "IMG_4822.JPG")
    (holiday / "IMG_4821.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")
    add(client, holiday)
    picture = _shown(client)["IMG_4821.JPG"]
    assert client.put(f"/pictures/{picture['id']}/favourite", json={"favourite": True}).is_success
    with conn_:
        conn_.execute(
            "INSERT INTO words (rowid, text, terms) VALUES (?, 'Harbour', 'harbour')",
            (picture["id"],),
        )

    done = _delete(client, _plan(client, "IMG_4821.JPG"))

    assert (done["kind"], done["state"], done["asked"], done["done"], done["left"]) == (
        "delete", "done", 1, 1, [],
    )  # fmt: skip
    assert _names(holiday) == ["IMG_4822.JPG"]
    assert _aside(tmp_path) == ["IMG_4821.JPG", "IMG_4821.xmp"]
    assert list(_shown(client)) == ["IMG_4822.JPG"]  # the library forgets it
    its_page = client.get(f"/pictures/{picture['id']}")
    assert its_page.status_code == 404
    assert its_page.json()["detail"].startswith("You deleted that picture")
    page = client.get("/history").json()
    [line] = page["changes"]
    assert (line["kind"], line["pictures"], line["canUndo"], line["drives"]) == (
        "delete", 1, True, [str(tmp_path.drive).upper()],
    )  # fmt: skip
    [entry] = page["entries"]
    assert (entry["kind"], entry["name"], entry["sidecars"], entry["canUndo"]) == (
        "deleted", "IMG_4821.JPG", ["IMG_4821.xmp"], True,
    )  # fmt: skip
    assert client.get(f"/history/{entry['id']}/thumbnail").status_code == 200

    back = client.post(f"/history/{entry['id']}/undo")

    assert back.status_code == 200, back.text
    assert back.json()["undoneAt"] is not None
    assert back.json()["canUndo"] is False
    assert _names(holiday) == ["IMG_4821.JPG", "IMG_4821.xmp", "IMG_4822.JPG"]
    assert _aside(tmp_path) == []
    again = _shown(client)["IMG_4821.JPG"]
    assert (again["id"], again["version"], again["favourite"]) == (
        picture["id"], picture["version"], True,
    )  # fmt: skip
    words = conn_.execute("SELECT text FROM words WHERE rowid = ?", (picture["id"],)).fetchone()
    assert words["text"] == "Harbour"


def test_history_puts_back_every_picture_a_deleting_set_aside(client: TestClient, tmp_path: Path):
    holiday = tmp_path / "Holiday"
    for name in ("IMG_1.JPG", "IMG_2.JPG", "IMG_3.JPG"):
        _shot(holiday / name)
    add(client, holiday)
    done = _delete(client, _plan(client, "IMG_1.JPG", "IMG_3.JPG"))
    assert done["done"] == 2

    back = client.post(f"/history/changes/{done['id']}/undo")

    assert back.status_code == 200, back.text
    assert back.json() == {"done": 2, "problems": []}
    assert _names(holiday) == ["IMG_1.JPG", "IMG_2.JPG", "IMG_3.JPG"]
    assert sorted(_shown(client)) == ["IMG_1.JPG", "IMG_2.JPG", "IMG_3.JPG"]
    [line] = client.get("/history").json()["changes"]
    assert (line["back"], line["canUndo"]) == (2, False)


def test_one_of_a_raw_and_its_jpeg_asks_about_the_other_and_only_what_was_asked_goes_at_first(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    (holiday / "IMG_4821.CR3").write_bytes(b"a camera's RAW, waiting for its reader" * 50)
    (holiday / "IMG_4821.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")
    add(client, holiday)

    plan = _plan(client, "IMG_4821.JPG")

    assert (plan["partners"], plan["partnerRaws"], plan["partnerNames"]) == (1, 1, ["IMG_4821.CR3"])
    raw = (holiday / "IMG_4821.CR3").stat().st_size
    assert plan["partnerBytes"] == raw + (holiday / "IMG_4821.xmp").stat().st_size
    assert plan["sidecars"] == 0  # what they share stays with the one that stays
    assert (plan["sidecarsWith"], plan["sidecarNamesWith"]) == (1, ["IMG_4821.xmp"])  # ticked
    done = _delete(client, plan)
    assert done["done"] == 1
    assert _names(holiday) == ["IMG_4821.CR3", "IMG_4821.xmp"]


def test_a_raw_and_its_jpeg_deleted_together_go_and_come_back_together(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    (holiday / "IMG_4821.CR3").write_bytes(b"a camera's RAW, waiting for its reader" * 50)
    (holiday / "IMG_4821.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")
    add(client, holiday)

    done = _delete(client, _plan(client, "IMG_4821.JPG"), partners=True)

    assert done["done"] == 2
    assert _names(holiday) == []
    assert _aside(tmp_path) == ["IMG_4821.CR3", "IMG_4821.JPG", "IMG_4821.xmp"]
    entries = client.get("/history").json()["entries"]
    jpeg = next(each for each in entries if each["name"] == "IMG_4821.JPG")
    back = client.post(f"/history/{jpeg['id']}/undo")
    assert back.status_code == 200, back.text
    assert _names(holiday) == ["IMG_4821.CR3", "IMG_4821.JPG", "IMG_4821.xmp"]


def test_a_picture_open_in_another_app_stays_with_a_sentence_and_the_rest_go(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    _shot(holiday / "IMG_2.JPG")
    add(client, holiday)
    plan = _plan(client, "IMG_1.JPG", "IMG_2.JPG")

    with (holiday / "IMG_1.JPG").open("rb"):  # as Windows sees it, open in another app
        done = _delete(client, plan)

    assert done["done"] == 1
    [left] = done["left"]
    assert left["name"] == "IMG_1.JPG"
    assert "open in another app" in left["why"]
    assert _names(holiday) == ["IMG_1.JPG"]
    entries = client.get("/history").json()["entries"]
    assert [each["name"] for each in entries] == ["IMG_2.JPG"]  # no line for the one that stayed


def test_a_picture_changed_since_it_was_shown_is_left_out_and_one_changed_since_it_was_asked_stays(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    _shot(holiday / "IMG_2.JPG")
    add(client, holiday)
    shown = _shown(client)
    asked = [
        {"id": shown["IMG_1.JPG"]["id"], "version": "an older version"},
        {"id": shown["IMG_2.JPG"]["id"], "version": shown["IMG_2.JPG"]["version"]},
    ]
    plan = client.post("/deleting", json={"pictures": asked}).json()
    assert plan["left"] == [{"why": "changed", "count": 1, "names": ["IMG_1.JPG"]}]
    assert plan["pictures"] == 1

    _shot(holiday / "IMG_2.JPG", "2026:11:15 09:00:00")  # saved again in another app meanwhile
    done = _delete(client, plan)

    assert done["done"] == 0
    assert "changed since you chose to delete it" in done["left"][0]["why"]
    assert _names(holiday) == ["IMG_1.JPG", "IMG_2.JPG"]


def test_a_picture_waiting_in_the_queue_is_left_out_saying_why(
    client: TestClient, conn_: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    add(client, holiday)
    picture = _shown(client)["IMG_1.JPG"]
    with conn_:
        conn_.execute(
            """INSERT INTO jobs (kind, picture_id, source, recipe, state, queued_at)
               VALUES ('make', ?, ?, '{}', 'queued', 'x')""",
            (picture["id"], str(holiday / "IMG_1.JPG")),
        )

    plan = _plan(client, "IMG_1.JPG")

    assert plan["left"] == [{"why": "queued", "count": 1, "names": ["IMG_1.JPG"]}]
    assert plan["pictures"] == 0
    response = client.post(f"/deleting/{plan['id']}", json={"partners": False})
    assert response.status_code == 409
    assert "nothing was deleted" in response.json()["detail"]


def test_a_drive_unplugged_while_deleting_leaves_its_pictures_saying_so(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    add(client, holiday)
    plan = _plan(client, "IMG_1.JPG")

    def away(_path: Path) -> bool:
        return False

    monkeypatch.setattr(deleting_module, "drive_there", away)

    done = _delete(client, plan)

    assert done["done"] == 0
    assert "isn't connected" in done["left"][0]["why"]
    assert _names(holiday) == ["IMG_1.JPG"]
    assert client.get("/history").json()["entries"] == []


def test_a_folder_mado_cant_move_pictures_out_of_leaves_them_all_saying_so(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    holiday = tmp_path / "Holiday"
    for name in ("IMG_1.JPG", "IMG_2.JPG"):
        _shot(holiday / name)
    add(client, holiday)
    plan = _plan(client, "IMG_1.JPG", "IMG_2.JPG")
    tries: list[list[tuple[Path, Path]]] = []

    def refused(pairs: list[tuple[Path, Path]]) -> None:
        tries.append(pairs)
        source, target = pairs[0]
        raise MovesError(
            source, target, PermissionError(errno.EACCES, "Access is denied"), back=True
        )

    monkeypatch.setattr(deleting_module, "move_together", refused)

    done = _delete(client, plan)

    assert done["done"] == 0
    assert len(tries) == 1  # the rest there weren't tried again
    assert all("doesn't let Mado move pictures out of" in each["why"] for each in done["left"])
    assert _names(holiday) == ["IMG_1.JPG", "IMG_2.JPG"]
    assert client.get("/history").json()["entries"] == []


def test_putting_back_never_writes_over_a_file_that_took_its_place(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    (holiday / "IMG_1.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")
    add(client, holiday)
    done = _delete(client, _plan(client, "IMG_1.JPG"))
    (holiday / "IMG_1.xmp").write_text("another app's notes", encoding="utf-8")
    [entry] = client.get("/history").json()["entries"]

    response = client.post(f"/history/{entry['id']}/undo")

    assert response.status_code == 409
    assert response.json()["detail"].startswith(
        "A file named IMG_1.xmp is where a file beside IMG_1.JPG goes back"
    )
    assert _names(holiday) == ["IMG_1.xmp"]  # nothing moved: all or none
    assert (holiday / "IMG_1.xmp").read_text(encoding="utf-8") == "another app's notes"
    assert _aside(tmp_path) == ["IMG_1.JPG", "IMG_1.xmp"]
    assert client.post(f"/history/changes/{done['id']}/undo").json()["done"] == 0


def test_a_picture_from_outside_the_library_is_deleted_the_same_way_and_a_pasted_one_isnt(
    client: TestClient, tmp_path: Path
):
    elsewhere = _shot(tmp_path / "Downloads" / "Sunset.jpg")
    opened = client.post("/open", json={"paths": [str(elsewhere)], "how": "dropped"})
    assert opened.status_code == 200, opened.text
    picture = opened.json()["picture"]
    asked = [{"id": picture["id"], "version": picture["version"]}]

    plan = client.post("/deleting", json={"pictures": asked}).json()
    assert (plan["pictures"], plan["outside"]) == (1, 1)
    done = _delete(client, plan)

    assert done["done"] == 1
    assert _names(tmp_path / "Downloads") == []
    assert client.get(f"/pictures/{picture['id']}").status_code == 404
    [entry] = client.get("/history").json()["entries"]
    assert client.post(f"/history/{entry['id']}/undo").status_code == 200
    assert _names(tmp_path / "Downloads") == ["Sunset.jpg"]
    assert client.get(f"/pictures/{picture['id']}").status_code == 200

    written = io.BytesIO()
    Image.new("RGB", (80, 60), (40, 90, 160)).save(written, format="PNG")
    pasted = client.post(
        "/pasted", content=written.getvalue(), headers={"Content-Type": "image/png"}
    ).json()
    asked = [{"id": pasted["id"], "version": pasted["version"]}]
    plan = client.post("/deleting", json={"pictures": asked}).json()
    assert (plan["pictures"], plan["left"]) == (
        0,
        [{"why": "pasted", "count": 1, "names": [pasted["name"]]}],
    )


def test_the_clear_out_deletes_a_deleted_picture_and_the_files_beside_it_after_30_days(
    client: TestClient, conn_: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    (holiday / "IMG_1.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")
    add(client, holiday)
    _delete(client, _plan(client, "IMG_1.JPG"))
    [drive] = client.get("/quarantine").json()
    assert (drive["pictures"], drive["deleted"], drive["duplicates"]) == (1, 1, 0)
    assert drive["bytes"] == sum(
        each.stat().st_size for each in (tmp_path / "Mado quarantine").rglob("*") if each.is_file()
    )

    assert clear_out(conn_, quarantine, now=datetime.now().astimezone()) == 0  # not yet
    later = datetime.now().astimezone() + timedelta(days=31)
    assert clear_out(conn_, quarantine, now=later) == 1

    assert _aside(tmp_path) == []
    assert client.get("/quarantine").json() == []
    page = client.get("/history").json()
    [entry] = page["entries"]
    assert (entry["clearedBy"], entry["canUndo"]) == ("days", False)
    [line] = page["changes"]
    assert (line["cleared"], line["canUndo"], line["drives"]) == (1, False, [])


def test_emptying_a_drives_quarantine_takes_a_deleted_pictures_files_beside_it_too(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    (holiday / "IMG_1.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")
    add(client, holiday)
    _delete(client, _plan(client, "IMG_1.JPG"))
    drive = str(tmp_path.drive).upper()

    emptied = client.post("/quarantine/empty", json={"drive": drive})

    assert emptied.status_code == 200, emptied.text
    assert emptied.json()["bytes"] > 0
    assert _aside(tmp_path) == []


def test_a_stop_between_a_pictures_move_and_its_record_is_settled_by_whats_on_the_disk(
    conn_: sqlite3.Connection, client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    _shot(holiday / "IMG_2.JPG")
    (holiday / "IMG_1.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")
    (holiday / "IMG_2.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")
    add(client, holiday)
    shown = _shown(client)
    day = tmp_path / "Mado quarantine" / "2026-11-29"
    day.mkdir(parents=True)
    now = datetime.now().astimezone()
    lines = [  # two units, each going on its own
        *history.deleting(
            conn_,
            now=now,
            change_id=None,
            pictures=[
                history.Gone(
                    holiday / "IMG_1.JPG",
                    day / "IMG_1.JPG",
                    (("IMG_1.xmp", day / "IMG_1.xmp"),),
                    shown["IMG_1.JPG"]["id"],
                )
            ],
        ),
        *history.deleting(
            conn_,
            now=now,
            change_id=None,
            pictures=[
                history.Gone(
                    holiday / "IMG_2.JPG",
                    day / "IMG_2.JPG",
                    (("IMG_2.xmp", day / "IMG_2.xmp"),),
                    shown["IMG_2.JPG"]["id"],
                )
            ],
        ),
    ]
    (holiday / "IMG_1.JPG").rename(day / "IMG_1.JPG")  # it went, its XMP not yet
    (holiday / "IMG_2.xmp").rename(day / "IMG_2.xmp")  # its XMP went, it not yet

    assert history.settle(conn_, now) == 2

    assert _names(holiday) == ["IMG_2.JPG", "IMG_2.xmp"]
    assert _names(day) == ["IMG_1.JPG", "IMG_1.xmp"]
    first = history.entry(conn_, lines[0])
    assert first is not None
    assert first.moving is None
    assert history.entry(conn_, lines[1]) is None  # it never went: its line is forgotten
    gone = conn_.execute(
        "SELECT gone_at FROM pictures WHERE id = ?", (shown["IMG_1.JPG"]["id"],)
    ).fetchone()
    assert gone["gone_at"] is not None


def test_the_vectors_of_a_deleted_picture_are_kept_while_it_waits_in_quarantine(
    client: TestClient, conn_: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    _shot(holiday / "IMG_2.JPG")
    add(client, holiday)
    shown = _shown(client)
    app: Any = client.app
    search = app.state.search
    with closing(search.vectors.connect()) as side:
        search.vectors.keep(
            side,
            [
                (shown[name]["id"], 1, 1, vector_of((200, 30, 30)))
                for name in ("IMG_1.JPG", "IMG_2.JPG")
            ],
        )
    _delete(client, _plan(client, "IMG_1.JPG"))
    with conn_:  # IMG_2 gone some other way: its vectors go
        conn_.execute("UPDATE pictures SET gone_at = 'x' WHERE id = ?", (shown["IMG_2.JPG"]["id"],))

    search._tidy(conn_)

    with closing(search.vectors.connect()) as side:
        kept = [row[0] for row in side.execute("SELECT picture_id FROM vectors")]
    assert kept == [shown["IMG_1.JPG"]["id"]]


def test_emptying_a_quarantine_takes_only_what_the_owner_was_shown_and_never_a_picture_on_its_way(
    client: TestClient, conn_: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    for name in ("IMG_1.JPG", "IMG_2.JPG"):
        _shot(holiday / name)
    add(client, holiday)
    _delete(client, _plan(client, "IMG_1.JPG"))
    drive = str(tmp_path.drive).upper()
    [shown] = client.get("/quarantine").json()
    _delete(client, _plan(client, "IMG_2.JPG"))  # set aside since the owner looked

    refused = client.post("/quarantine/empty", json={"drive": drive, "pictures": shown["pictures"]})

    assert refused.status_code == 409
    assert "since you looked" in refused.json()["detail"]
    assert _aside(tmp_path) == ["IMG_1.JPG", "IMG_2.JPG"]  # nothing went

    day = tmp_path / "Mado quarantine" / "2026-11-29"
    day.mkdir(parents=True, exist_ok=True)
    (day / "On its way.jpg").write_bytes(b"a picture a deleting is moving now")
    history.deleting(
        conn_,
        now=datetime.now().astimezone(),
        change_id=None,
        pictures=[history.Gone(holiday / "On its way.jpg", day / "On its way.jpg")],
    )
    emptied = client.post("/quarantine/empty", json={"drive": drive, "pictures": 2})

    assert emptied.status_code == 200, emptied.text
    assert _aside(tmp_path) == ["On its way.jpg"]  # its line still says it's moving: left alone


def test_putting_back_never_takes_another_file_in_its_place_for_the_picture_deleted(
    client: TestClient, conn_: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    add(client, holiday)
    picture = _shown(client)["IMG_1.JPG"]
    _delete(client, _plan(client, "IMG_1.JPG"))
    for each in (tmp_path / "Mado quarantine").rglob("IMG_1.JPG"):
        each.unlink()  # gone from quarantine by hand
    draw(holiday / "IMG_1.JPG", size=(80, 50))  # and another picture of that name in its place
    [entry] = client.get("/history").json()["entries"]

    response = client.post(f"/history/{entry['id']}/undo")

    assert response.status_code == 409
    assert "isn't in quarantine any more" in response.json()["detail"]
    row = conn_.execute("SELECT gone_at FROM pictures WHERE id = ?", (picture["id"],)).fetchone()
    assert row["gone_at"] is not None  # the other file isn't taken for it


def test_pictures_of_one_name_deleted_apart_go_back_apart(client: TestClient, tmp_path: Path):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG", "2026:11:14 18:42:07")
    _shot(holiday / "IMG_1.jpeg", "2027:03:02 10:00:00")  # the camera's counter went round
    add(client, holiday)
    done = _delete(client, _plan(client, "IMG_1.JPG", "IMG_1.jpeg"))
    assert done["done"] == 2
    draw(holiday / "IMG_1.JPG", size=(80, 50))  # another file has one's place
    entries = client.get("/history").json()["entries"]
    other = next(each for each in entries if each["name"] == "IMG_1.jpeg")

    back = client.post(f"/history/{other['id']}/undo")

    assert back.status_code == 200, back.text
    assert sorted(each.name for each in holiday.iterdir()) == ["IMG_1.JPG", "IMG_1.jpeg"]
    assert client.post(f"/history/changes/{done['id']}/undo").json()["done"] == 0


def test_a_stop_while_a_copy_onto_another_drive_was_finishing_leaves_no_copy_behind(
    conn_: sqlite3.Connection, client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    add(client, holiday)
    shown = _shown(client)
    day = tmp_path / "Mado quarantine" / "2026-11-29"
    day.mkdir(parents=True)
    [line] = history.deleting(
        conn_,
        now=datetime.now().astimezone(),
        change_id=None,
        pictures=[
            history.Gone(holiday / "IMG_1.JPG", day / "IMG_1.JPG", (), shown["IMG_1.JPG"]["id"])
        ],
    )
    (day / "IMG_1.JPG").write_bytes((holiday / "IMG_1.JPG").read_bytes())  # copied, not removed

    history.settle(conn_, datetime.now().astimezone())

    assert _names(holiday) == ["IMG_1.JPG"]
    assert _aside(tmp_path) == []  # the finished copy goes: the picture never left
    assert history.entry(conn_, line) is None


def test_a_file_beside_a_picture_that_couldnt_be_cleared_out_is_tried_again(
    client: TestClient, conn_: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    (holiday / "IMG_1.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")
    add(client, holiday)
    _delete(client, _plan(client, "IMG_1.JPG"))
    [xmp] = list((tmp_path / "Mado quarantine").rglob("IMG_1.xmp"))
    later = datetime.now().astimezone() + timedelta(days=31)

    with xmp.open("rb"):  # held open: Windows won't delete it
        assert clear_out(conn_, quarantine, now=later) == 0

    assert _aside(tmp_path) == ["IMG_1.xmp"]
    assert clear_out(conn_, quarantine, now=later) == 1
    assert _aside(tmp_path) == []


def test_a_folder_that_wont_let_files_go_back_says_some_stayed_in_quarantine(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    add(client, holiday)
    plan = _plan(client, "IMG_1.JPG")

    def half(pairs: list[tuple[Path, Path]]) -> None:
        source, target = pairs[0]
        raise MovesError(
            source, target, PermissionError(errno.EACCES, "Access is denied"), back=False
        )

    monkeypatch.setattr(deleting_module, "move_together", half)

    done = _delete(client, plan)

    assert "stayed in quarantine" in done["left"][0]["why"]


def test_a_deleted_lines_thumbnail_is_the_picture_deleted_not_one_found_at_its_name_since(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    add(client, holiday)
    _delete(client, _plan(client, "IMG_1.JPG"))
    draw(holiday / "IMG_1.JPG", size=(80, 50))
    app: Any = client.app
    app.state.scanner.request()
    app.state.scanner.wait(timeout=30)

    [entry] = client.get("/history").json()["entries"]

    assert entry["picture"] is None  # its own thumbnail comes from /history/{id}/thumbnail
    assert client.get(f"/history/{entry['id']}/thumbnail").status_code == 200


def test_putting_a_name_back_says_when_a_picture_you_deleted_keeps_it(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_1.JPG")
    add(client, holiday)
    proposal = client.post(
        "/renames", json={"pick": {"how": "library"}, "pattern": "date", "guesses": False}
    ).json()
    started = client.post(f"/renames/{proposal['id']}/rename", json={"leaveOut": []}).json()
    app: Any = client.app
    assert app.state.changes.wait(30)
    _shot(holiday / "IMG_1.JPG", "2026:11:20 09:00:00")  # another picture takes the old name
    app.state.scanner.request()
    app.state.scanner.wait(timeout=30)
    _delete(client, _plan(client, "IMG_1.JPG"))  # and is deleted

    back = client.post(f"/history/changes/{started['id']}/undo").json()

    assert back["done"] == 0
    assert "a picture you deleted" in back["problems"][0]
