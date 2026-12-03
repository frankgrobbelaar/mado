"""How the window hears that pictures changed on disk: a count it asks for every second."""

from pathlib import Path

from fastapi.testclient import TestClient

from mado.feed import Feed
from tests.conftest import add
from tests.drawn import draw


def test_a_count_goes_up_with_each_change_seen_on_disk():
    feed = Feed()
    assert feed.count == 0
    feed.bump()
    feed.bump()
    assert feed.count == 2


def test_the_window_hears_of_a_scan_that_changed_the_library(client: TestClient, tmp_path: Path):
    before = client.get("/changed")
    assert before.status_code == 200, before.text

    draw(tmp_path / "Phone" / "IMG_2041.jpg")
    add(client, tmp_path / "Phone")

    assert client.get("/changed").json()["count"] > before.json()["count"]
    unasked = TestClient(client.app, base_url="http://127.0.0.1")
    assert unasked.get("/changed").status_code == 401  # only the window, with its token
