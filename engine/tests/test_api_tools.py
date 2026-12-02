"""GET /tools and POST /tools/{id}/download: ffmpeg on first run, through the API."""

import hashlib
import io
from collections.abc import Iterator
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from mado.api import create_app
from mado.config import DataPaths
from mado.tools import Tools, manifest
from tests.conftest import TOKEN
from tests.test_tools import BUILD


@pytest.fixture
def toolbox(paths: DataPaths) -> Tools:
    ffmpeg = next(item for item in manifest() if item.id == "ffmpeg")
    item = replace(ffmpeg, size=len(BUILD), sha256=hashlib.sha256(BUILD).hexdigest())
    return Tools(paths, items=(item,), fetch=lambda url: io.BytesIO(BUILD))


@pytest.fixture
def api(paths: DataPaths, toolbox: Tools) -> Iterator[TestClient]:
    app = create_app(TOKEN, paths, toolbox)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        yield client


def test_the_tools_say_what_they_are_and_that_ffmpeg_is_still_to_fetch(api: TestClient):
    response = api.get("/tools")

    assert response.status_code == 200
    [ffmpeg] = response.json()
    assert ffmpeg == {
        "id": "ffmpeg",
        "name": "ffmpeg",
        "version": "9.0.2",
        "purpose": (
            "Reads and writes the picture formats Windows can't show by itself, such as HEIC and "
            "AVIF, and makes short videos from pictures. Mado fetches it the first time it starts."
        ),
        "licence": "LGPL-2.1-or-later",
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
    assert api.get("/tools").json()[0]["state"] == "ready"


def test_an_unknown_tool_is_named_in_the_answer(api: TestClient):
    response = api.post("/tools/winamp/download")

    assert response.status_code == 404
    assert response.json() == {"detail": "Mado doesn't download anything called winamp."}


def test_the_engine_offers_what_it_fetches_itself_and_not_the_installers(paths: DataPaths):
    app = create_app(TOKEN, paths, Tools(paths))
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        listed = client.get("/tools").json()

    assert [(tool["id"], tool["when"]) for tool in listed] == [
        ("ffmpeg", "setup"),
        ("libraw", "asked"),  # the first time a camera RAW is read
        ("libjxl", "asked"),  # the first time pictures are shrunk exactly
        ("realesrgan-x4plus", "asked"),
        ("lama", "asked"),
        ("sam2.1-hiera-tiny", "asked"),
        ("mi-gan", "asked"),
        ("birefnet-lite", "asked"),
        ("depth-anything-v2-small", "asked"),  # the first time depth is asked for
        ("siglip-base-patch16-224", "asked"),  # the first time the library is searched
        ("pp-ocrv6-small", "asked"),
        ("florence-2-base-ft", "asked"),  # with search's, or when the owner asks for a caption
        ("scunet", "asked"),  # the first time a fix needs it
        ("fbcnn", "asked"),
        ("nafnet", "asked"),
        ("oldphoto-scratch-detector", "asked"),  # the first time scratches are asked for
        ("ddcolor-tiny", "asked"),  # the first time colouring is
        ("style-van-gogh-starry-night", "asked"),  # a style's first time
        ("style-hokusai-great-wave", "asked"),
        ("style-monet-water-lilies-1915", "asked"),
        ("style-seurat-gravelines", "asked"),
        ("microast", "asked"),
        ("yunet", "asked"),
        ("sface", "asked"),
    ]
