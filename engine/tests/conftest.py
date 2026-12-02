"""Shared test setup: every test gets its own empty data folder, its own quarantine (never a
drive's), and AI models on the processor (no graphics card in CI)."""

import os
import sqlite3
import sys
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mado import db
from mado.api import create_app
from mado.captions import Writer
from mado.config import DataPaths
from mado.faces import FaceModels
from mado.hardware import Here
from mado.jobs import Jobs
from mado.jpegxl import DLL as JXL_DLL
from mado.jpegxl import Tools as JpegXLTools
from mado.libraw import DLL, Reader
from mado.pc_check import Probe
from mado.quarantine import Quarantine
from mado.scan import Scanner
from mado.search import BestWords, Describer, FastWords
from mado.tools import Tools
from tests.fake_captions import FakeFlorence
from tests.fake_faces import FakeFaces
from tests.fake_search import FakeSiglip, FakeWords

TOKEN = "test-token"
# ffmpeg as the tests have it: a stand-in that draws a made-up picture (tests/fake_ffmpeg.py).
FFMPEG = [sys.executable, str(Path(__file__).parent / "fake_ffmpeg.py")]


@pytest.fixture
def paths(tmp_path: Path) -> DataPaths:
    return DataPaths(tmp_path / "Mado")


@pytest.fixture(scope="session")
def libraw_folder(pytestconfig: pytest.Config, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """LibRaw as Mado gets it: its own Windows build, fetched from the listed address and checked
    against the listed size and SHA-256, once, into pytest's cache (a folder of the run's own when
    the cache is off; MADO_LIBRAW_DIR stands in with a copy on the PC). The RAW tests read made-up
    DNGs with the real reader."""
    stand_in = os.environ.get("MADO_LIBRAW_DIR")
    if stand_in and (Path(stand_in) / DLL).is_file():
        return Path(stand_in)
    cache: pytest.Cache | None = getattr(pytestconfig, "cache", None)
    kept = cache.mkdir("libraw") if cache else tmp_path_factory.mktemp("libraw")
    tools = Tools(DataPaths(kept))
    folder = tools.folder("libraw")
    if folder is None:
        tools.start("libraw")
        tools.wait("libraw", timeout=300)
        folder = tools.folder("libraw")
    if folder is None:
        said = next((p.problem for item, p in tools.status() if item.id == "libraw"), None)
        if os.environ.get("CI"):
            pytest.fail(f"The tests couldn't fetch LibRaw: {said}")
        pytest.skip(f"The tests couldn't fetch LibRaw (offline?): {said}")
    return folder


@pytest.fixture(scope="session")
def libjxl_folder(pytestconfig: pytest.Config, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """libjxl as Mado gets it: JPEG XL's own Windows build, fetched from the listed address and
    checked against the listed size and SHA-256, once, into pytest's cache (a folder of the run's
    own when the cache is off; MADO_LIBJXL_DIR stands in with a copy on the PC)."""
    stand_in = os.environ.get("MADO_LIBJXL_DIR")
    if stand_in and (Path(stand_in) / JXL_DLL).is_file():
        return Path(stand_in)
    cache: pytest.Cache | None = getattr(pytestconfig, "cache", None)
    kept = cache.mkdir("libjxl") if cache else tmp_path_factory.mktemp("libjxl")
    tools = Tools(DataPaths(kept))
    folder = tools.folder("libjxl")
    if folder is None:
        tools.start("libjxl")
        tools.wait("libjxl", timeout=300)
        folder = tools.folder("libjxl")
    if folder is None:
        said = next((p.problem for item, p in tools.status() if item.id == "libjxl"), None)
        if os.environ.get("CI"):
            pytest.fail(f"The tests couldn't fetch libjxl: {said}")
        pytest.skip(f"The tests couldn't fetch libjxl (offline?): {said}")
    return folder


@pytest.fixture
def jpegxl(libjxl_folder: Path) -> JpegXLTools:
    """Mado's JPEG XL library, there."""
    return JpegXLTools(lambda: libjxl_folder)


@pytest.fixture
def reader(libraw_folder: Path) -> Reader:
    """Mado's RAW reader with LibRaw there."""
    return Reader(lambda: libraw_folder)


@pytest.fixture
def quarantine(tmp_path: Path) -> Quarantine:
    """A quarantine of the test's own: one folder for every drive's, in its temporary folder."""
    return Quarantine(lambda _picture: tmp_path / "Mado quarantine")


ON_PROCESSOR = Here("processor", None, {})


def fake_check(_timing: bool, _heavy_tile: int, _best: Path | None) -> Probe:
    """The PC check, standing in for the graphics card: the models run, quickly."""
    return Probe(True, None, {"realesr-general-x4v3@card": 0.5})


def made_app(
    paths: DataPaths,
    quarantine: Quarantine,
    reader: Reader | None = None,
    *,
    describer: Describer | None = None,
    words: FastWords | None = None,
    best_words: BestWords | None = None,
    jpegxl: JpegXLTools | None = None,
    captioner: Writer | None = None,
    faces: FaceModels | None = None,
) -> FastAPI:
    """The API as the tests have it. Without LibRaw, a camera RAW waits for its reader, which
    is never fetched, as libjxl isn't unless a test passes it: no test reaches the internet
    unasked. Nor is the library read for search, unless a test hands it readers
    (tests/fake_search.py): they stand in as SigLIP and PP-OCRv6 not downloaded (and never
    fetched) and Windows' own reader with no language; Florence-2 too, unless a test hands it a
    caption writer (tests/fake_captions.py). Nor for faces, unless a test hands it face models
    (tests/fake_faces.py): they stand in as not downloaded."""
    return create_app(
        TOKEN,
        paths,
        ffmpeg=lambda: FFMPEG,
        quarantine=quarantine,
        here=lambda: ON_PROCESSOR,
        check=fake_check,
        reader=reader or Reader(lambda: None),
        describer=describer or FakeSiglip(ready=False),
        words=words or FakeWords({}, languages=(), ready=False),
        best_words=best_words or FakeWords({}, ready=False),
        jpegxl_tools=jpegxl or JpegXLTools(lambda: None),
        captioner=captioner or FakeFlorence(ready=False),
        faces=faces or FakeFaces(ready=False),
    )


@pytest.fixture
def app(paths: DataPaths, quarantine: Quarantine) -> FastAPI:
    return made_app(paths, quarantine)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """A client that talks to the API the way the app does: on 127.0.0.1, with the token."""
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as test_client:
        yield test_client


@pytest.fixture
def raw_client(paths: DataPaths, quarantine: Quarantine, reader: Reader) -> Iterator[TestClient]:
    """A client whose engine reads camera RAW with LibRaw."""
    headers = {"Authorization": f"Bearer {TOKEN}"}
    app_ = made_app(paths, quarantine, reader)
    with TestClient(app_, base_url="http://127.0.0.1", headers=headers) as test_client:
        yield test_client


@pytest.fixture
def conn(paths: DataPaths) -> Iterator[sqlite3.Connection]:
    """The data folder's database, migrated to the latest schema."""
    with closing(db.connect(paths.database)) as connection:
        db.migrate(connection)
        yield connection


def made(client: TestClient, job: dict[str, Any], timeout: float = 120) -> dict[str, Any]:
    """Waits for a job to be over, and says how it went."""
    app: Any = client.app
    jobs: Jobs = app.state.jobs
    assert jobs.wait(timeout), "the job didn't finish in time"
    response = client.get(f"/jobs/{job['id']}")
    assert response.status_code == 200, response.text
    return response.json()


def add(client: TestClient, folder: Path) -> dict[str, Any]:
    """Adds a folder to the library through the API, and waits for the scan that reads it."""
    response = client.post("/folders", json={"path": str(folder)})
    assert response.status_code == 201, response.text
    app: Any = client.app
    scanner: Scanner = app.state.scanner
    scanner.wait(timeout=30)
    return response.json()
