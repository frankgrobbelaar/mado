"""People's real models on faces drawn by code (tests/drawn_faces.py), never a real face: YuNet
2026may and SFace 2021dec, fetched as Mado fetches them, once, into pytest's cache (MADO_YUNET_DIR
and MADO_SFACE_DIR stand in with copies on the PC; offline, the tests are skipped). YuNet finds
drawn faces, with their five points; SFace calls every drawn face alike, so grouping is tested with
made-up numbers instead (test_people.py, tests/core/test_people.py)."""

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from mado.config import DataPaths
from mado.core.faces import CROP, aligned
from mado.directml import Sessions
from mado.faces import MODELS, Faces
from mado.quarantine import Quarantine
from mado.search import Search
from mado.tools import Tools
from tests.conftest import TOKEN, add, made_app
from tests.drawn_faces import face, scene


@pytest.fixture(scope="session")
def face_tools(pytestconfig: pytest.Config, tmp_path_factory: pytest.TempPathFactory) -> Tools:
    """YuNet and SFace as Mado gets them, checked against the list's sizes and SHA-256s, once."""
    cache: pytest.Cache | None = getattr(pytestconfig, "cache", None)
    kept = cache.mkdir("faces") if cache else tmp_path_factory.mktemp("faces")
    tools = Tools(DataPaths(kept))
    for each in MODELS:
        if tools.folder(each) is None:
            tools.start(each)
    for each in MODELS:
        tools.wait(each, timeout=600)
    missing = [each for each in MODELS if tools.folder(each) is None]
    if missing:
        said = [p.problem for item, p in tools.status() if item.id in missing]
        if os.environ.get("CI"):
            pytest.fail(f"The tests couldn't fetch {missing}: {said}")
        pytest.skip(f"The tests couldn't fetch {missing} (offline?): {said}")
    return tools


@pytest.fixture(scope="session")
def models(face_tools: Tools) -> Faces:
    return Faces(Sessions(), face_tools)


def test_yunet_finds_each_drawn_face_with_its_five_points(models: Faces):
    picture, truth = scene([(0, 300, (150, 250)), (1, 200, (1100, 300)), (2, 140, (1800, 500))])
    found = models.find(picture)
    assert len(found) == 3
    for points in truth:
        nearest = min(found, key=lambda f: abs(f.points[2][0] - points[2][0]))
        height = abs(points[3][1] - points[0][1]) * 2.6  # about the face's height
        for (fx, fy), (tx, ty) in zip(nearest.points, points, strict=True):
            assert abs(fx - tx) < 0.12 * height
            assert abs(fy - ty) < 0.12 * height
        assert nearest.score >= 0.9


def test_yunet_finds_no_face_where_there_is_none(models: Faces):
    picture, _ = scene([])
    assert models.find(picture) == []


def test_sface_reads_a_face_into_128_numbers_made_one_long_alike_at_any_size(models: Faces):
    small, small_points = face(3, 120)
    big, big_points = face(3, 420)
    first = models.numbers(aligned(small, small_points))
    second = models.numbers(aligned(big, big_points))
    assert first.shape == (128,)
    assert float(np.linalg.norm(first)) == pytest.approx(1.0, abs=1e-5)
    assert aligned(big, big_points).size == (CROP, CROP)
    assert float(first @ second) > 0.9


@pytest.fixture
def real_client(paths: DataPaths, quarantine: Quarantine, models: Faces) -> Iterator[TestClient]:
    app = made_app(paths, quarantine, faces=models)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        yield client


def test_the_library_is_read_for_faces_with_the_real_models(
    real_client: TestClient, tmp_path: Path
):
    root = tmp_path / "Party"
    root.mkdir()
    # Made-up people YuNet finds at its 0.9 (it passes over 3, 4, 8 and 9 of the first ten, as it
    # does some drawn faces).
    scene([(0, 260, (200, 300)), (1, 240, (1200, 280))])[0].save(root / "two.jpg", quality=92)
    scene([(2, 300, (900, 300))])[0].save(root / "one.jpg", quality=92)
    scene([])[0].save(root / "none.jpg", quality=92)
    add(real_client, root)
    real_client.put("/people/state", json={"on": True})
    app: Any = real_client.app
    reader: Search = app.state.search
    assert reader.wait(60)
    state = real_client.get("/people/state").json()
    assert state["read"] == 3
    assert state["faces"] == 3
    assert state["problem"] is None
    ids = {each["name"]: each["id"] for each in real_client.get("/pictures").json()["pictures"]}
    two = real_client.get(f"/pictures/{ids['two.jpg']}/faces").json()
    assert two["state"] == "read"
    assert len(two["faces"]) == 2
    assert real_client.get(f"/faces/{two['faces'][0]['id']}/square").status_code == 200
