"""Renaming by date taken through the API: a proposal for the review (nothing renamed till the
owner says), renaming in the background with each picture checked first, the library following
each picture renamed, and History putting every name back."""

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mado import db, history
from mado import renaming as renaming_module
from mado.changes import Changes
from mado.config import DataPaths
from mado.duplicates import Finder
from mado.moves import MovesError
from mado.quarantine import Quarantine
from mado.scan import Scanner
from tests.conftest import TOKEN, add, made_app
from tests.drawn import draw, exif

TAKEN = "2026:11:14 18:42:07"
NAME = "2026-11-14 18.42.07"


def _shot(path: Path, taken: str | None = TAKEN, subsec: str | None = None) -> Path:
    described = exif(taken=taken, make="Lumen", model="X100", subsec=subsec) if taken else None
    return draw(path, described=described)


def _folder(client: TestClient, folder: Path) -> int:
    found: int = add(client, folder)["id"]
    return found


def _propose(
    client: TestClient, pick: dict[str, Any], pattern: str = "date", guesses: bool = False
) -> dict[str, Any]:
    response = client.post("/renames", json={"pick": pick, "pattern": pattern, "guesses": guesses})
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()
    return found


def _rows(client: TestClient, proposal: dict[str, Any]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    offset: int | None = 0
    while offset is not None:
        response = client.get(f"/renames/{proposal['id']}", params={"offset": offset})
        assert response.status_code == 200, response.text
        found += response.json()["rows"]
        offset = response.json()["next"]
    return found


def _rename(
    client: TestClient, proposal: dict[str, Any], leave_out: tuple[int, ...] = ()
) -> dict[str, Any]:
    response = client.post(f"/renames/{proposal['id']}/rename", json={"leaveOut": list(leave_out)})
    assert response.status_code == 202, response.text
    app: Any = client.app
    changes: Changes = app.state.changes
    assert changes.wait(30), "the renaming didn't finish in time"
    done: dict[str, Any] = client.get(f"/changes/{response.json()['id']}").json()
    return done


def _names(folder: Path) -> list[str]:
    return sorted(each.name for each in folder.iterdir())


@pytest.fixture
def conn_(paths: DataPaths) -> Iterator[sqlite3.Connection]:
    """The engine's database, looked at beside the API (the engine migrates it as it starts)."""
    with closing(db.connect(paths.database)) as connection:
        yield connection


def test_a_folder_gets_names_proposed_from_when_each_was_taken_and_nothing_changes_yet(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    _shot(holiday / "2026" / "IMG_4822.JPG", "2026:11:15 09:00:00")  # a folder inside it
    folder = _folder(client, holiday)

    proposal = _propose(client, {"how": "folder", "folder": folder})

    assert (proposal["pictures"], proposal["rows"], proposal["folders"]) == (2, 2, 2)
    rows = _rows(client, proposal)
    assert [
        (row["pictures"][0]["old"], row["pictures"][0]["new"], row["takenAt"]) for row in rows
    ] == [
        ("IMG_4821.JPG", f"{NAME}.jpg", "2026-11-14T18:42:07"),
        ("IMG_4822.JPG", "2026-11-15 09.00.00.jpg", "2026-11-15T09:00:00"),
    ]
    assert rows[1]["folder"] == str(holiday / "2026")
    assert proposal["examples"] == {
        "date": f"{NAME}.jpg",
        "date-name": f"{NAME} IMG_4821.jpg",
        "compact": "20261114_184207.jpg",
    }
    assert _names(holiday) == ["2026", "IMG_4821.JPG"]  # nothing renamed till the owner says
    only_inside = _propose(client, {"how": "folder", "folder": folder, "dir": "2026"})
    assert only_inside["pictures"] == 1


def test_renaming_renames_them_and_each_picture_keeps_all_thats_its_own(
    client: TestClient, conn_: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    folder = _folder(client, holiday)
    app: Any = client.app
    finder: Finder = app.state.finder
    finder.wait(30)  # what duplicates looked at, as the scan ended
    (picture,) = [row["id"] for row in conn_.execute("SELECT id FROM pictures")]
    assert client.put(f"/pictures/{picture}/favourite", json={"favourite": True}).status_code == 200
    with conn_:  # what search read of it, and its print should duplicates not have looked yet
        conn_.execute(
            """INSERT INTO words_read (picture_id, size, modified, reader, lines, at)
               SELECT id, size, modified, 'fast', 0, 'x' FROM pictures"""
        )
        conn_.execute(
            """INSERT OR IGNORE INTO prints (picture_id, size, modified, hash, at)
               SELECT id, size, modified, 7, 'x' FROM pictures"""
        )
    proposal = _propose(client, {"how": "folder", "folder": folder})

    run = _rename(client, proposal)

    assert (run["state"], run["asked"], run["done"], run["left"]) == ("done", 1, 1, [])
    assert _names(holiday) == [f"{NAME}.jpg"]
    rows = conn_.execute("SELECT id, name, gone_at FROM pictures").fetchall()
    assert [tuple(row) for row in rows] == [(picture, f"{NAME}.jpg", None)]
    for table in ("favourites", "words_read", "prints"):
        found = conn_.execute(f"SELECT picture_id FROM {table}").fetchone()  # noqa: S608 - fixed
        assert found[0] == picture, table
    scanner: Scanner = app.state.scanner
    scanner.start()
    scanner.wait(timeout=30)
    scan = client.get("/scan").json()
    assert (scan["added"], scan["gone"]) == (0, 0)  # never one picture gone and another found
    assert client.get(f"/renames/{proposal['id']}").status_code == 404  # the review was let go


def test_a_tick_leaves_a_picture_out(client: TestClient, tmp_path: Path):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    _shot(holiday / "IMG_4822.JPG", "2026:11:15 09:00:00")
    proposal = _propose(client, {"how": "folder", "folder": _folder(client, holiday)})
    rows = _rows(client, proposal)

    run = _rename(client, proposal, leave_out=(rows[1]["key"],))

    assert run["done"] == 1
    assert _names(holiday) == [f"{NAME}.jpg", "IMG_4822.JPG"]


def test_a_picture_without_a_date_taken_keeps_its_name_unless_asked_by_its_files_time(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    draw(holiday / "Screenshot.png", modified=datetime(2026, 11, 2, 7, 5, 9))
    folder = _folder(client, holiday)

    plain = _propose(client, {"how": "folder", "folder": folder})
    guessed = _propose(client, {"how": "folder", "folder": folder}, guesses=True)

    assert plain["pictures"] == 1
    assert plain["left"] == [{"why": "undated", "count": 1, "names": ["Screenshot.png"]}]
    assert (guessed["pictures"], guessed["guessed"], guessed["left"]) == (2, 1, [])
    shown = {row["pictures"][0]["old"]: row for row in _rows(client, guessed)}
    assert shown["Screenshot.png"]["guess"]
    assert shown["Screenshot.png"]["pictures"][0]["new"] == "2026-11-02 07.05.09.png"
    assert not shown["IMG_4821.JPG"]["guess"]


def test_shots_of_one_second_are_numbered_in_the_order_their_camera_took_them(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_0010.JPG", subsec="70")
    _shot(holiday / "IMG_0011.JPG", subsec="05")
    _shot(holiday / "IMG_0012.JPG", subsec="40")
    proposal = _propose(client, {"how": "folder", "folder": _folder(client, holiday)})

    rows = _rows(client, proposal)

    assert [
        (row["pictures"][0]["old"], row["pictures"][0]["new"], row["subsec"]) for row in rows
    ] == [
        ("IMG_0011.JPG", f"{NAME}.jpg", "05"),
        ("IMG_0012.JPG", f"{NAME}-2.jpg", "40"),
        ("IMG_0010.JPG", f"{NAME}-3.jpg", "70"),
    ]
    assert all(row["second"] == 3 for row in rows)


def test_a_raw_and_its_jpeg_keep_one_name_and_their_sidecars_go_with_them(
    client: TestClient, conn_: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    (holiday / "IMG_4821.CR3").write_bytes(b"a made-up raw")
    (holiday / "IMG_4821.xmp").write_text("edits", encoding="utf-8")
    (holiday / "IMG_4821.CR3.pp3").write_text("processing", encoding="utf-8")
    folder = _folder(client, holiday)
    with conn_:  # the RAW as Mado's RAW reader would have read it
        conn_.execute(
            """UPDATE pictures SET width = 64, height = 48, taken_at = '2026-11-14T18:42:07',
                                   taken_from = 'camera', problem = NULL
               WHERE name = 'IMG_4821.CR3'"""
        )
    proposal = _propose(client, {"how": "folder", "folder": folder})

    (row,) = _rows(client, proposal)
    run = _rename(client, proposal)

    assert [(each["new"], each["raw"]) for each in row["pictures"]] == [
        (f"{NAME}.cr3", True),
        (f"{NAME}.jpg", False),
    ]
    assert sorted(each["new"] for each in row["sidecars"]) == [f"{NAME}.cr3.pp3", f"{NAME}.xmp"]
    assert (run["done"], proposal["sidecars"]) == (2, 2)
    assert _names(holiday) == sorted(
        [f"{NAME}.cr3", f"{NAME}.cr3.pp3", f"{NAME}.jpg", f"{NAME}.xmp"]
    )
    raw = next(
        each for each in client.get("/history").json()["entries"] if each["name"] == "IMG_4821.CR3"
    )
    assert sorted(raw["sidecars"]) == ["IMG_4821.CR3.pp3", "IMG_4821.xmp"]  # with the RAW's line
    back = client.post(f"/history/changes/{raw['change']}/undo").json()
    assert back == {"done": 2, "problems": []}
    assert _names(holiday) == ["IMG_4821.CR3", "IMG_4821.CR3.pp3", "IMG_4821.JPG", "IMG_4821.xmp"]


def test_a_picture_ticked_takes_its_raw_with_it_so_a_pair_keeps_one_name(
    client: TestClient, conn_: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    (holiday / "IMG_4821.CR3").write_bytes(b"a made-up raw")
    _folder(client, holiday)
    with conn_:
        conn_.execute(
            """UPDATE pictures SET width = 64, height = 48, taken_at = '2026-11-14T18:42:07',
                                   taken_from = 'camera', problem = NULL
               WHERE name = 'IMG_4821.CR3'"""
        )
    jpeg = conn_.execute("SELECT id FROM pictures WHERE name = 'IMG_4821.JPG'").fetchone()[0]

    proposal = _propose(client, {"how": "ticked", "ids": [jpeg]})

    assert proposal["pictures"] == 2  # the JPEG ticked, and its RAW


def test_a_picture_open_in_another_app_is_left_with_a_sentence_and_the_rest_renamed(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    held = _shot(holiday / "IMG_4822.JPG", "2026:11:15 09:00:00")
    proposal = _propose(client, {"how": "folder", "folder": _folder(client, holiday)})

    with held.open("rb"):
        run = _rename(client, proposal)

    assert run["done"] == 1
    assert [each["name"] for each in run["left"]] == ["IMG_4822.JPG"]
    assert run["left"][0]["why"].startswith("IMG_4822.JPG is open in another app")
    assert _names(holiday) == [f"{NAME}.jpg", "IMG_4822.JPG"]


def test_a_name_taken_since_the_review_opened_is_never_written_over(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    proposal = _propose(client, {"how": "folder", "folder": _folder(client, holiday)})
    theirs = holiday / f"{NAME}.jpg"
    theirs.write_bytes(b"another app's file")

    run = _rename(client, proposal)

    assert run["done"] == 0
    assert run["left"][0]["why"].startswith(f"A file named {NAME}.jpg is there now")
    assert theirs.read_bytes() == b"another app's file"
    assert (holiday / "IMG_4821.JPG").is_file()


def test_a_picture_renamed_outside_mado_while_the_review_is_open_is_left_as_it_is(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    proposal = _propose(client, {"how": "folder", "folder": _folder(client, holiday)})
    (holiday / "IMG_4821.JPG").rename(holiday / "Beach.jpg")

    run = _rename(client, proposal)

    assert run["left"][0]["why"].startswith("IMG_4821.JPG isn't there any more")
    assert _names(holiday) == ["Beach.jpg"]


def test_a_picture_from_outside_the_library_isnt_renamed(client: TestClient, tmp_path: Path):
    outside = _shot(tmp_path / "Downloads" / "IMG_9000.JPG")
    opened = client.post("/open", json={"paths": [str(outside)], "how": "opened"})
    assert opened.status_code == 200, opened.text

    proposal = _propose(client, {"how": "ticked", "ids": [opened.json()["picture"]["id"]]})

    assert proposal["pictures"] == 0
    assert proposal["left"] == [{"why": "outside", "count": 1, "names": ["IMG_9000.JPG"]}]


def test_a_picture_the_queue_is_making_keeps_its_name(
    client: TestClient, conn_: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    picture = _shot(holiday / "IMG_4821.JPG")
    folder = _folder(client, holiday)
    with conn_:
        conn_.execute(
            """INSERT INTO jobs (kind, picture_id, source, recipe, state, queued_at)
               SELECT 'make', id, path, '{}', 'running', 'x' FROM pictures"""
        )

    proposal = _propose(client, {"how": "folder", "folder": folder})

    assert proposal["left"] == [{"why": "queued", "count": 1, "names": [picture.name]}]


def test_a_path_that_would_grow_too_long_for_windows_is_left_out(
    client: TestClient, tmp_path: Path
):
    room = (
        240 - len(str(tmp_path)) - 1
    )  # a folder 240 letters long: IMG_4821.JPG fits, the date not
    deep = tmp_path / ("d" * (room // 2)) / ("e" * (room - room // 2 - 1))
    assert len(str(deep)) == 240
    _shot(deep / "IMG_4821.JPG")

    proposal = _propose(client, {"how": "folder", "folder": _folder(client, deep.parent)})

    assert proposal["left"] == [{"why": "long", "count": 1, "names": ["IMG_4821.JPG"]}]


def test_history_puts_every_name_back_at_once_or_one_at_a_time(client: TestClient, tmp_path: Path):
    holiday = tmp_path / "Holiday"
    for second in (1, 2, 3):
        _shot(holiday / f"IMG_000{second}.JPG", f"2026:11:14 18:42:0{second}")
    _rename(client, _propose(client, {"how": "folder", "folder": _folder(client, holiday)}))
    shown = client.get("/history").json()
    (change,) = shown["changes"]
    lines = [each for each in shown["entries"] if each["kind"] == "renamed"]

    assert (change["kind"], change["state"], change["pictures"], change["folders"]) == (
        "rename",
        "done",
        3,
        1,
    )
    assert change["canUndo"]
    assert {each["change"] for each in lines} == {change["id"]}
    one = next(each for each in lines if each["name"] == "IMG_0001.JPG")
    assert one["resultName"] == "2026-11-14 18.42.01.jpg"
    assert client.post(f"/history/{one['id']}/undo").status_code == 200
    assert "IMG_0001.JPG" in _names(holiday)
    assert client.post(f"/history/changes/{change['id']}/undo").json() == {
        "done": 2,
        "problems": [],
    }
    assert _names(holiday) == ["IMG_0001.JPG", "IMG_0002.JPG", "IMG_0003.JPG"]
    (after,) = client.get("/history").json()["changes"]
    assert (after["back"], after["canUndo"]) == (3, False)


def test_a_name_isnt_put_back_over_a_file_that_took_it_since(client: TestClient, tmp_path: Path):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    _rename(client, _propose(client, {"how": "folder", "folder": _folder(client, holiday)}))
    (line,) = [
        each for each in client.get("/history").json()["entries"] if each["kind"] == "renamed"
    ]
    draw(holiday / "IMG_4821.JPG", size=(32, 24))  # the camera's next picture, by that name

    refused = client.post(f"/history/{line['id']}/undo")

    assert refused.status_code == 409
    assert refused.json()["detail"].startswith("A file named IMG_4821.JPG is there now")
    assert _names(holiday) == [f"{NAME}.jpg", "IMG_4821.JPG"]


def test_a_drive_unplugged_halfway_leaves_the_rest_on_it_as_they_are(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    _shot(holiday / "IMG_4822.JPG", "2026:11:15 09:00:00")
    _shot(holiday / "IMG_4823.JPG", "2026:11:16 09:00:00")
    proposal = _propose(client, {"how": "folder", "folder": _folder(client, holiday)})
    asked: list[Path] = []

    def there(path: Path) -> bool:  # the drive goes after the first picture
        asked.append(path)
        return len(asked) <= 1

    monkeypatch.setattr("mado.renaming.drive_there", there)
    run = _rename(client, proposal)

    assert run["done"] == 1
    assert [each["name"] for each in run["left"]] == ["IMG_4822.JPG", "IMG_4823.JPG"]
    assert all("which isn't connected" in each["why"] for each in run["left"])
    assert len(asked) == 2  # once the drive is away, the rest on it aren't tried
    assert _names(holiday) == [f"{NAME}.jpg", "IMG_4822.JPG", "IMG_4823.JPG"]


def test_a_folder_mado_may_not_change_says_so_once_and_leaves_the_rest_there(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    _shot(holiday / "IMG_4822.JPG", "2026:11:15 09:00:00")
    proposal = _propose(client, {"how": "folder", "folder": _folder(client, holiday)})
    tried: list[list[tuple[Path, Path]]] = []

    def refused(pairs: list[tuple[Path, Path]]) -> None:
        tried.append(pairs)
        source, target = pairs[0]
        denied = PermissionError(13, "Access is denied", str(source), 5)
        raise MovesError(source, target, denied, back=True)

    monkeypatch.setattr("mado.renaming.rename_together", refused)
    run = _rename(client, proposal)

    assert run["done"] == 0
    assert len(tried) == 1  # the folder said no once
    assert all(
        each["why"].startswith("Windows doesn't let Mado change names in") for each in run["left"]
    )
    assert client.get("/history").json()["entries"] == []  # no line for what never moved


def test_a_rename_mado_closed_halfway_through_is_settled_as_it_starts_again(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    old = _shot(holiday / "IMG_4821.JPG")
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(
        made_app(paths, quarantine), base_url="http://127.0.0.1", headers=headers
    ) as first:
        add(first, holiday)
    new = holiday / f"{NAME}.jpg"
    with closing(db.connect(paths.database)) as conn:
        (picture,) = [row["id"] for row in conn.execute("SELECT id FROM pictures")]
        (line,) = history.renaming(
            conn,
            now=datetime.now().astimezone(),
            change_id=None,
            pictures=[history.Moved(old, new)],
        )
    old.rename(new)  # then the power went

    again = made_app(paths, quarantine)
    with (
        TestClient(again, base_url="http://127.0.0.1", headers=headers),
        closing(db.connect(paths.database)) as conn,
    ):
        row = conn.execute("SELECT id, name FROM pictures").fetchone()
        assert tuple(row) == (picture, new.name)
        settled = history.entry(conn, line)
        assert settled is not None
        assert settled.moving is None


def test_stopping_a_change_mado_doesnt_know_says_so(client: TestClient):
    assert client.post("/changes/7/stop").status_code == 404
    assert client.get("/changes/7").status_code == 404
    assert client.get("/changes/running").json() is None


def test_a_review_mado_let_go_or_with_everything_ticked_off_renames_nothing(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    proposal = _propose(client, {"how": "folder", "folder": _folder(client, holiday)})
    (row,) = _rows(client, proposal)

    nothing = client.post(f"/renames/{proposal['id']}/rename", json={"leaveOut": [row["key"]]})
    gone = client.post("/renames/a1b2c3/rename", json={"leaveOut": []})

    assert nothing.status_code == 409
    assert "nothing to rename" in nothing.json()["detail"]
    assert gone.status_code == 409
    assert "let go" in gone.json()["detail"]
    assert _names(holiday) == ["IMG_4821.JPG"]


# What the review of renaming found.


def _gone_record(conn: sqlite3.Connection, path: Path) -> None:
    """Mado's record of a picture gone from `path` since (set aside, deleted): it keeps the path."""
    with conn:
        conn.execute(
            """INSERT INTO pictures (folder_id, path, dir, name, size, modified, found_at,
                                     seen_at, gone_at, taken_at, taken_from)
               VALUES (1, ?, '', ?, 1, 1, 'x', 'x', 'x', 'x', 'file')""",
            (str(path), path.name),
        )


def test_a_name_a_record_holds_is_never_proposed_though_its_file_is_gone(
    client: TestClient, conn_: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    folder = _folder(client, holiday)
    _gone_record(conn_, holiday / f"{NAME}.jpg")  # a picture set aside, to come back there

    (row,) = _rows(client, _propose(client, {"how": "folder", "folder": folder}))

    assert row["pictures"][0]["new"] == f"{NAME}-2.jpg"


def test_a_name_a_record_took_since_the_review_is_left_and_said(
    client: TestClient, conn_: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    proposal = _propose(client, {"how": "folder", "folder": _folder(client, holiday)})
    _gone_record(conn_, holiday / f"{NAME}.jpg")

    run = _rename(client, proposal)

    assert run["done"] == 0
    assert run["left"][0]["why"].startswith(f"Mado keeps the name {NAME}.jpg for a picture")
    assert _names(holiday) == ["IMG_4821.JPG"]


def test_a_record_that_cant_follow_after_the_rename_is_said_as_it_is(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    proposal = _propose(client, {"how": "folder", "folder": _folder(client, holiday)})

    def broken(_conn: sqlite3.Connection, _old: Path, _new: Path) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr("mado.renaming.follow_file", broken)
    run = _rename(client, proposal)

    assert run["done"] == 0
    why = run["left"][0]["why"]
    assert why.startswith(f"Mado renamed IMG_4821.JPG to {NAME}.jpg but couldn't note it")
    assert "as it was" not in why
    assert _names(holiday) == [f"{NAME}.jpg"]


def test_a_raw_and_its_jpeg_keep_their_names_together_while_one_isnt_read(
    client: TestClient, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    (holiday / "IMG_4821.CR3").write_bytes(b"a made-up raw")  # waits for Mado's RAW reader
    folder = _folder(client, holiday)

    proposal = _propose(client, {"how": "folder", "folder": folder})

    assert proposal["pictures"] == 0
    assert proposal["left"] == [  # the JPEG waits for its RAW, which waits to be read
        {"why": "unread", "count": 1, "names": ["IMG_4821.CR3"]},
        {"why": "paired", "count": 1, "names": ["IMG_4821.JPG"]},
    ]


def test_a_scans_end_lets_go_of_what_a_review_was_gathered_from(client: TestClient, tmp_path: Path):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    folder = _folder(client, holiday)
    first = _propose(client, {"how": "folder", "folder": folder})
    _shot(holiday / "IMG_4822.JPG", "2026:11:15 09:00:00")
    app: Any = client.app
    scanner: Scanner = app.state.scanner
    scanner.start()
    scanner.wait(timeout=30)

    again = _propose(client, {"how": "folder", "folder": folder}, pattern="compact")

    assert (first["pictures"], again["pictures"]) == (1, 2)


def test_a_review_says_each_rows_pictures_so_its_count_is_always_whole(
    client: TestClient, conn_: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    (holiday / "IMG_4821.CR3").write_bytes(b"a made-up raw")
    _shot(holiday / "IMG_4822.JPG", "2026:11:15 09:00:00")
    folder = _folder(client, holiday)
    with conn_:
        conn_.execute(
            """UPDATE pictures SET width = 64, height = 48, taken_at = '2026-11-14T18:42:07',
                                   taken_from = 'camera', problem = NULL
               WHERE name = 'IMG_4821.CR3'"""
        )

    proposal = _propose(client, {"how": "folder", "folder": folder})

    pair = min(row["key"] for row in _rows(client, proposal) if len(row["pictures"]) == 2)
    assert len(proposal["keys"]) == 2
    assert proposal["sizes"] == {str(pair): 2}


# What the second review of renaming found.


def test_a_raws_sidecar_goes_with_it_though_its_jpeg_was_deleted_since(
    client: TestClient, conn_: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    jpeg = _shot(holiday / "IMG_4821.JPG")
    (holiday / "IMG_4821.CR3").write_bytes(b"a made-up raw")
    folder = _folder(client, holiday)
    with conn_:
        conn_.execute(
            """UPDATE pictures SET width = 64, height = 48, taken_at = '2026-11-14T18:42:07',
                                   taken_from = 'camera', problem = NULL
               WHERE name = 'IMG_4821.CR3'"""
        )
    jpeg.unlink()  # deleted in File Explorer, and Mado saw it go
    with conn_:
        conn_.execute("UPDATE pictures SET gone_at = 'x' WHERE name = 'IMG_4821.JPG'")
    (holiday / "IMG_4821.xmp").write_text("edits", encoding="utf-8")  # then the RAW edited

    (row,) = _rows(client, _propose(client, {"how": "folder", "folder": folder}))

    assert [each["new"] for each in row["sidecars"]] == [f"{NAME}.xmp"]


def test_a_review_asked_for_while_a_scan_ends_is_kept_to_rename_from(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    folder = _folder(client, holiday)
    app: Any = client.app
    real = renaming_module.gather

    def gathering(conn: sqlite3.Connection, pick: Any) -> Any:
        found = real(conn, pick)
        app.state.renames.forget()  # a scan ended meanwhile
        return found

    monkeypatch.setattr(renaming_module, "gather", gathering)
    proposal = _propose(client, {"how": "folder", "folder": folder})

    assert client.get(f"/renames/{proposal['id']}").status_code == 200
    assert _rename(client, proposal)["done"] == 1


def test_what_kept_its_name_is_still_said_once_the_review_is_gone(
    paths: DataPaths, quarantine: Quarantine, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    _shot(holiday / "IMG_4821.JPG")
    held = _shot(holiday / "IMG_4822.JPG", "2026:11:15 09:00:00")
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(
        made_app(paths, quarantine), base_url="http://127.0.0.1", headers=headers
    ) as first:
        proposal = _propose(first, {"how": "folder", "folder": _folder(first, holiday)})
        with held.open("rb"):
            run = _rename(first, proposal)

    with TestClient(
        made_app(paths, quarantine), base_url="http://127.0.0.1", headers=headers
    ) as again:
        found = again.get(f"/changes/{run['id']}").json()
        (line,) = again.get("/history").json()["changes"]

    assert [each["name"] for each in found["left"]] == ["IMG_4822.JPG"]
    assert line["left"][0]["why"].startswith("IMG_4822.JPG is open in another app")


def test_a_renaming_asked_for_while_one_runs_leaves_that_ones_notes_as_they_are(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    holiday = tmp_path / "Holiday"
    for second in range(3):
        _shot(holiday / f"IMG_482{second}.JPG", f"2026:11:14 18:42:0{second}")
    proposal = _propose(client, {"how": "folder", "folder": _folder(client, holiday)})
    looked: list[Path] = []
    gate, told = threading.Event(), threading.Event()
    real_partners = renaming_module.with_partners

    def there(folder: Path) -> bool:
        looked.append(folder)
        return False  # its drive pulled out

    def partners(said: str, others: Any) -> str:
        if not told.is_set():
            told.set()
            gate.wait(10)  # the first picture said as away; the owner asks again meanwhile
        return real_partners(said, others)

    monkeypatch.setattr(renaming_module, "drive_there", there)
    monkeypatch.setattr(renaming_module, "with_partners", partners)
    started = client.post(f"/renames/{proposal['id']}/rename", json={"leaveOut": []})
    assert started.status_code == 202
    assert told.wait(10)
    again = client.post(f"/renames/{proposal['id']}/rename", json={"leaveOut": []})
    gate.set()
    app: Any = client.app
    assert app.state.changes.wait(30)

    assert again.status_code == 409
    assert len(looked) == 1  # the drive found away once, the rest there left at once


def test_a_change_mado_closed_on_is_said_cut_short_though_settling_failed(
    paths: DataPaths, quarantine: Quarantine, monkeypatch: pytest.MonkeyPatch
):
    with closing(db.connect(paths.database)) as conn:
        db.migrate(conn)
        with conn:
            conn.execute(
                """INSERT INTO changes (kind, at, how, asked, state)
                   VALUES ('rename', '2026-11-24T10:00:00+02:00', '{}', 3, 'running')"""
            )

    def broken(_conn: sqlite3.Connection, _now: datetime) -> int:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr("mado.api.settle", broken)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(made_app(paths, quarantine), base_url="http://127.0.0.1", headers=headers):
        pass

    with closing(db.connect(paths.database)) as conn:
        assert conn.execute("SELECT state FROM changes").fetchone()[0] == "cut"
