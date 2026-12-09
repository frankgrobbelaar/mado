"""GET /tools, POST /tools/{id}/download and DELETE /tools/{id}: every AI model and tool Mado
uses, ffmpeg on first run, and a model taken off the PC, through the API."""

import hashlib
import io
import json
import re
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from third_party_notices import Part, assets

from mado import db
from mado.ai import ASSETS
from mado.api import create_app
from mado.config import DataPaths
from mado.tools import Tools, manifest
from tests.conftest import TOKEN
from tests.test_tools import BUILD, MODEL_FILES, Serving, downloaded, model_listing, offline


@pytest.fixture
def toolbox(paths: DataPaths) -> Tools:
    ffmpeg = next(item for item in manifest() if item.id == "ffmpeg")
    item = replace(ffmpeg, size=len(BUILD), sha256=hashlib.sha256(BUILD).hexdigest())
    return Tools(paths, items=(item,), fetch=lambda url: io.BytesIO(BUILD))


def client(paths: DataPaths, toolbox: Tools) -> TestClient:
    app = create_app(TOKEN, paths, toolbox)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    return TestClient(app, base_url="http://127.0.0.1", headers=headers)


@pytest.fixture
def api(paths: DataPaths, toolbox: Tools) -> Iterator[TestClient]:
    with client(paths, toolbox) as started:
        yield started


def models(paths: DataPaths, *ids: str) -> Tools:
    """Made-up models under the ids of real ones, each downloaded already."""
    items = tuple(replace(model_listing(), id=each, name=each.capitalize()) for each in ids)
    tools = Tools(paths, items=items, fetch=Serving(MODEL_FILES))
    for each in ids:
        downloaded(tools, each)
    return tools


def test_the_tools_say_what_they_are_and_that_ffmpeg_is_still_to_fetch(api: TestClient):
    response = api.get("/tools")

    assert response.status_code == 200
    ffmpeg = next(tool for tool in response.json() if tool["id"] == "ffmpeg")
    assert ffmpeg == {
        "id": "ffmpeg",
        "name": "ffmpeg",
        "version": "9.0.2",
        "purpose": (
            "Reads and writes the picture formats Windows can't show by itself, such as HEIC and "
            "AVIF, and makes short videos from pictures."
        ),
        "comes": "Comes down when Mado first starts.",
        "licence": "LGPL-2.1-or-later",
        "home": "https://ffmpeg.org",
        "group": "tools",
        "size": len(BUILD),
        "when": "setup",
        "state": "missing",
        "done": 0,
        "problem": None,
    }


def test_downloading_ffmpeg_makes_it_ready(api: TestClient, toolbox: Tools):
    started = api.post("/tools/ffmpeg/download")
    toolbox.wait("ffmpeg", timeout=10)

    assert started.status_code == 202
    assert started.json()["id"] == "ffmpeg"
    ffmpeg = next(tool for tool in api.get("/tools").json() if tool["id"] == "ffmpeg")
    assert ffmpeg["state"] == "ready"


def test_an_unknown_tool_is_named_in_the_answer(api: TestClient):
    response = api.post("/tools/winamp/download")

    assert response.status_code == 404
    assert response.json() == {"detail": "Mado doesn't download anything called winamp."}


def test_the_engine_lists_every_model_and_tool_mado_uses(paths: DataPaths):
    with client(paths, Tools(paths, fetch=offline)) as started:
        listed = started.get("/tools").json()

    assert [(tool["id"], tool["when"], tool["group"]) for tool in listed] == [
        ("realesr-general-x4v3", "shipped", "bigger"),  # come with Mado
        ("realesr-general-wdn-x4v3", "shipped", "bigger"),
        ("realesrgan-x4plus-anime-6b", "shipped", "bigger"),
        ("u2netp", "shipped", "editing"),
        ("ffmpeg", "setup", "tools"),
        ("libraw", "asked", "tools"),  # the first time a camera RAW is read
        ("libjxl", "asked", "tools"),  # the first time pictures are shrunk exactly
        ("realesrgan-x4plus", "asked", "bigger"),
        ("lama", "asked", "editing"),
        ("sam2.1-hiera-tiny", "asked", "editing"),
        ("mi-gan", "asked", "editing"),
        ("birefnet-lite", "asked", "editing"),
        ("depth-anything-v2-small", "asked", "styles"),  # the first time depth is asked for
        ("siglip-base-patch16-224", "asked", "search"),  # the first time the library is searched
        ("pp-ocrv6-small", "asked", "search"),
        ("florence-2-base-ft", "asked", "search"),  # with search's, or when asked for a caption
        ("scunet", "asked", "fixing"),  # the first time a fix needs it
        ("fbcnn", "asked", "fixing"),
        ("nafnet", "asked", "fixing"),
        ("oldphoto-scratch-detector", "asked", "fixing"),  # when scratches are first asked for
        ("ddcolor-tiny", "asked", "fixing"),  # when colouring is first asked for
        ("style-van-gogh-starry-night", "asked", "styles"),  # a style's first time
        ("style-hokusai-great-wave", "asked", "styles"),
        ("style-monet-water-lilies-1915", "asked", "styles"),
        ("style-seurat-gravelines", "asked", "styles"),
        ("microast", "asked", "styles"),
        ("yunet", "asked", "search"),  # when People is turned on
        ("sface", "asked", "search"),
        ("webview2", "windows", "tools"),  # the installer's, part of Windows 11
    ]


def test_what_comes_with_mado_is_on_the_pc_with_its_size_and_official_page(api: TestClient):
    shipped = [tool for tool in api.get("/tools").json() if tool["when"] == "shipped"]

    assert len(shipped) == 4
    for tool in shipped:
        size = (ASSETS / f"{tool['id']}.onnx").stat().st_size
        assert (tool["state"], tool["size"], tool["done"]) == ("ready", size, size)
        assert tool["comes"] == "Comes with Mado."
        assert tool["purpose"]
        assert tool["home"] in (
            "https://github.com/xinntao/Real-ESRGAN",
            "https://github.com/xuebinqin/U-2-Net",
        )


def test_what_comes_with_mado_is_listed_as_its_notices_name_it(api: TestClient):
    parts: dict[str, Part] = {}
    for part in assets():
        named = re.search(r"\(([\w.-]+)\)$", part.name)
        assert named is not None, part.name
        parts[named[1]] = part
    shipped = {tool["id"]: tool for tool in api.get("/tools").json() if tool["when"] == "shipped"}

    assert sorted(shipped) == sorted(parts)
    for tool_id, tool in shipped.items():
        part = parts[tool_id]
        assert (tool["version"], tool["licence"], tool["home"]) == (
            part.version,
            part.licence,
            part.source,
        )


def test_webview2_is_part_of_windows(paths: DataPaths):
    with client(paths, Tools(paths, fetch=offline)) as started:
        webview2 = next(tool for tool in started.get("/tools").json() if tool["id"] == "webview2")

    assert webview2 == {
        "id": "webview2",
        "name": "Microsoft Edge WebView2",
        "version": "",  # Windows keeps it current
        "purpose": "Draws Mado's window.",
        "comes": (
            "Part of Windows 11; on a PC without it, the installer fetches Microsoft's "
            "installer for it."
        ),
        "licence": "Microsoft's WebView2 Runtime terms",
        "home": "https://developer.microsoft.com/microsoft-edge/webview2/",
        "group": "tools",
        "size": 0,
        "when": "windows",
        "state": "ready",
        "done": 0,
        "problem": None,
    }


def test_a_downloaded_model_is_taken_off_the_pc(paths: DataPaths):
    with client(paths, models(paths, "mi-gan")) as started:
        response = started.delete("/tools/mi-gan")
        listed = started.get("/tools").json()

    assert response.status_code == 200
    assert response.json()["state"] == "missing"
    assert not (paths.tools / "mi-gan").exists()
    assert next(tool for tool in listed if tool["id"] == "mi-gan")["state"] == "missing"


def test_ffmpeg_and_what_comes_with_mado_or_windows_stay(paths: DataPaths):
    with client(paths, Tools(paths, fetch=offline)) as started:
        answers = {
            each: started.delete(f"/tools/{each}") for each in ("ffmpeg", "u2netp", "webview2")
        }

    assert {each: answer.status_code for each, answer in answers.items()} == {
        "ffmpeg": 409,
        "u2netp": 409,
        "webview2": 409,
    }
    assert answers["ffmpeg"].json()["detail"] == (
        "Mado needs ffmpeg from the moment it starts, so it stays."
    )
    assert answers["u2netp"].json()["detail"] == "U²-Net small comes with Mado, so it stays."
    assert answers["webview2"].json()["detail"] == (
        "Microsoft Edge WebView2 is part of Windows and draws Mado's window, so it stays."
    )


def test_an_unknown_tool_is_named_when_asked_to_take_it_off(api: TestClient):
    response = api.delete("/tools/winamp")

    assert response.status_code == 404
    assert response.json() == {"detail": "Mado doesn't download anything called winamp."}


def test_a_model_pictures_in_the_queue_use_stays_till_theyre_made(paths: DataPaths):
    extending = json.dumps({"recipe": {"size": {"size": "tv-4k", "shape": "extend"}}})
    with (
        client(paths, models(paths, "lama", "mi-gan")) as started,
        closing(db.connect(paths.database)) as conn,
    ):
        with conn:  # being made: each extends its edges, neither erases
            conn.executemany(
                """INSERT INTO jobs (kind, source, recipe, state, queued_at)
                   VALUES ('make', ?, ?, 'running', '2026-12-09T10:00')""",
                [("C:\\Holiday\\IMG_1.JPG", extending), ("C:\\Holiday\\IMG_2.JPG", extending)],
            )
        kept = started.delete("/tools/lama")
        still = (paths.tools / "lama").exists()
        taken = started.delete("/tools/mi-gan")
        with conn:
            conn.execute("UPDATE jobs SET state = 'done'")
        later = started.delete("/tools/lama")

    assert kept.status_code == 409
    assert kept.json()["detail"] == "2 pictures in the queue use Lama: remove it once they're made."
    assert still
    assert taken.status_code == 200
    assert later.status_code == 200
    assert not (paths.tools / "lama").exists()


def test_peoples_models_stay_while_people_is_on(paths: DataPaths):
    with (
        client(paths, models(paths, "yunet")) as started,
        closing(db.connect(paths.database)) as conn,
    ):
        with conn:
            conn.execute("INSERT INTO settings (key, value) VALUES ('people', 'true')")
        kept = started.delete("/tools/yunet")
        with conn:
            conn.execute("UPDATE settings SET value = 'false' WHERE key = 'people'")
        taken = started.delete("/tools/yunet")

    assert kept.status_code == 409
    assert kept.json()["detail"] == (
        "People is on, and finds faces with Yunet: turn it off in Settings › General first."
    )
    assert taken.status_code == 200


def test_florence_stays_while_captions_are_on(paths: DataPaths):
    with (
        client(paths, models(paths, "florence-2-base-ft")) as started,
        closing(db.connect(paths.database)) as conn,
    ):
        kept = started.delete("/tools/florence-2-base-ft")  # captions are on till turned off
        with conn:
            conn.execute("INSERT INTO settings (key, value) VALUES ('captions', 'false')")
        taken = started.delete("/tools/florence-2-base-ft")

    assert kept.status_code == 409
    assert kept.json()["detail"] == (
        "Captions are on, and Florence-2-base-ft writes them: turn them off in Settings › "
        "General first."
    )
    assert taken.status_code == 200


def test_what_was_taken_off_but_held_goes_as_the_engine_starts(paths: DataPaths, toolbox: Tools):
    left = paths.tools / "libraw.removing-a1b2" / "libraw"
    left.mkdir(parents=True)
    (left / "libraw.dll").write_bytes(b"loaded when it was taken off")

    with client(paths, toolbox):
        pass

    assert not (paths.tools / "libraw.removing-a1b2").exists()
