"""Shrinking the library through the API: proposed first (a review naming what would shrink and
what wouldn't, with what it frees estimated from a sample), each new file written beside its
original and checked before the original moves into quarantine, the library following, and
History putting each original back. Every picture is made up by code."""

import os
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from mado import db, history
from mado import hdr as hdr_module
from mado import shrinking as shrinking_module
from mado.changes import Changes
from mado.config import DataPaths
from mado.core.jpegs import names_someone, segment, with_segments
from mado.jpegxl import Tools
from mado.moves import MovesError
from mado.quarantine import Quarantine
from tests import hdr_files
from tests.conftest import TOKEN, add, made, made_app
from tests.drawn import exif, photo_like, scene

TAKEN = "2026:11:14 18:42:07"


def _jpeg(
    path: Path,
    *,
    quality: int = 95,
    size: tuple[int, int] = (800, 600),
    where: bool = True,
    **more: Any,
) -> Path:
    """A made-up photo as a camera saves it: grain, EXIF with the date, the camera and a place
    (unless `where` is False: a camera without GPS)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    described = exif(taken=TAKEN, make="Lumen", model="X100", where=where, **more)
    scene(len(path.name), size, grain=1.5).save(path, "JPEG", quality=quality, exif=described)
    return path


def _png(path: Path, size: tuple[int, int] = (800, 600)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    scene(3, size, grain=1.5).save(path, "PNG")
    return path


@pytest.fixture
def jxl_client(paths: DataPaths, quarantine: Quarantine, jpegxl: Tools) -> Iterator[TestClient]:
    """The engine with Mado's JPEG XL library there, as it is once fetched."""
    headers = {"Authorization": f"Bearer {TOKEN}"}
    app_ = made_app(paths, quarantine, jpegxl=jpegxl)
    with TestClient(app_, base_url="http://127.0.0.1", headers=headers) as client:
        yield client


@pytest.fixture
def conn_(paths: DataPaths) -> Iterator[sqlite3.Connection]:
    with closing(db.connect(paths.database)) as connection:
        yield connection


def _shown(client: TestClient) -> dict[str, dict[str, Any]]:
    response = client.get("/pictures", params={"limit": 1000})
    assert response.status_code == 200, response.text
    return {each["name"]: each for each in response.json()["pictures"]}


def _review(client: TestClient, way: str = "exact", **pick: Any) -> dict[str, Any]:
    response = client.post("/shrinks", json={"pick": {"how": "library", **pick}, "way": way})
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()
    return found


def _settled(client: TestClient, review: dict[str, Any]) -> dict[str, Any]:
    """The review once its estimate is worked out, both ways."""
    for _ in range(300):
        found: dict[str, Any] = client.get(f"/shrinks/{review['id']}").json()
        if not found["exact"]["estimating"] and not found["smaller"]["estimating"]:
            return found
        time.sleep(0.1)
    raise AssertionError("the estimate didn't finish in time")


def _shrink(
    client: TestClient, review: dict[str, Any], way: str = "exact", **more: Any
) -> dict[str, Any]:
    response = client.post(f"/shrinks/{review['id']}/shrink", json={"way": way, **more})
    assert response.status_code == 202, response.text
    app: Any = client.app
    changes: Changes = app.state.changes
    assert changes.wait(60), "the shrinking didn't finish in time"
    done: dict[str, Any] = client.get(f"/changes/{response.json()['id']}").json()
    return done


def _aside(tmp_path: Path) -> list[str]:
    root = tmp_path / "Mado quarantine"
    return sorted(each.name for each in root.rglob("*") if each.is_file()) if root.exists() else []


def test_the_review_says_what_would_shrink_and_what_wouldnt_and_nothing_changes(
    jxl_client: TestClient, tmp_path: Path
) -> None:
    holiday = tmp_path / "Holiday"
    _jpeg(holiday / "IMG_4821.JPG")
    _jpeg(holiday / "IMG_4822.JPG")
    _png(holiday / "Screenshot 1.png")
    photo_like((320, 240)).save(holiday / "Already.webp", "WEBP")
    photo_like((320, 240)).save(holiday / "Little.gif", "GIF")
    before = sorted(each.name for each in holiday.iterdir())
    add(jxl_client, holiday)

    review = _settled(jxl_client, _review(jxl_client))

    exact, smaller = review["exact"], review["smaller"]
    assert (exact["pictures"], smaller["pictures"]) == (3, 3)
    [folder] = exact["folders"]
    assert (folder["path"], folder["jpegXl"], folder["webp"]) == (str(holiday), 2, 1)
    assert smaller["folders"][0]["avif"] == 2
    stays = {each["why"]: each for each in exact["stays"]}
    assert stays["compact"]["names"] == ["Already.webp"]
    assert stays["gif"]["names"] == ["Little.gif"]
    assert exact["freed"] is not None
    assert 0 < exact["freed"] < exact["bytes"]
    assert exact["sampled"] == 3
    assert smaller["freed"] is not None
    assert smaller["freed"] > exact["freed"]  # AVIF saves more, but isn't exact
    assert review["libraryReady"]
    assert sorted(each.name for each in holiday.iterdir()) == before  # nothing written there


def test_shrinking_exactly_keeps_every_bit_and_the_library_follows(
    jxl_client: TestClient, tmp_path: Path, conn_: sqlite3.Connection, jpegxl: Tools
) -> None:
    holiday = tmp_path / "Holiday"
    original = _jpeg(holiday / "IMG_4821.JPG", orientation=6)
    jpeg = original.read_bytes()
    stat = original.stat()
    (holiday / "IMG_4821.JPG.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")
    (holiday / "IMG_4821.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")
    add(jxl_client, holiday)
    picture = _shown(jxl_client)["IMG_4821.JPG"]
    assert jxl_client.put(
        f"/pictures/{picture['id']}/favourite", json={"favourite": True}
    ).is_success

    done = _shrink(jxl_client, _review(jxl_client))

    assert (done["state"], done["done"], done["left"]) == ("done", 1, []), done["left"]
    made = holiday / "IMG_4821.jxl"
    assert sorted(each.name for each in holiday.iterdir()) == [
        "IMG_4821.jxl",
        "IMG_4821.jxl.xmp",
        "IMG_4821.xmp",
    ]
    assert jpegxl.library().to_jpeg(made.read_bytes()) == jpeg  # byte for byte
    assert made.stat().st_mtime_ns == stat.st_mtime_ns  # the library's order stays
    assert _aside(tmp_path) == ["IMG_4821.JPG"]
    again = _shown(jxl_client)["IMG_4821.jxl"]
    assert (again["id"], again["favourite"]) == (picture["id"], True)  # its own record, kept
    row = conn_.execute(
        "SELECT format, size, taken_at, camera, located FROM pictures WHERE id = ?",
        (picture["id"],),
    ).fetchone()
    assert tuple(row) == ("JPEG XL", made.stat().st_size, "2026-11-14T18:42:07", "Lumen X100", 1)
    page = jxl_client.get("/history").json()
    [line] = page["changes"]
    assert (line["kind"], line["pictures"]) == ("shrink", 1)
    assert line["bytes"] == len(jpeg) - made.stat().st_size
    [entry] = [each for each in page["entries"] if each["kind"] == "shrunk"]
    assert (entry["name"], entry["resultName"], entry["canUndo"]) == (
        "IMG_4821.JPG",
        "IMG_4821.jxl",
        True,
    )
    full = jxl_client.get(f"/pictures/{picture['id']}/full")
    assert full.status_code == 200
    assert full.headers["content-type"] == "image/jpeg"
    assert full.content == jpeg  # the window shows the very JPEG

    back = jxl_client.post(f"/history/{entry['id']}/undo")

    assert back.status_code == 200, back.text
    assert original.read_bytes() == jpeg
    assert sorted(each.name for each in holiday.iterdir()) == [
        "IMG_4821.JPG",
        "IMG_4821.JPG.xmp",
        "IMG_4821.xmp",
    ]
    assert "IMG_4821.jxl" in _aside(tmp_path)  # Mado's own new file, set aside
    kept = _shown(jxl_client)["IMG_4821.JPG"]
    assert (kept["id"], kept["favourite"]) == (picture["id"], True)


def test_shrinking_smaller_makes_avif_and_lossless_webp_that_keep_the_facts(
    jxl_client: TestClient, tmp_path: Path, conn_: sqlite3.Connection
) -> None:
    holiday = tmp_path / "Holiday"
    _jpeg(holiday / "IMG_1.JPG", orientation=6)
    png = _png(holiday / "Screenshot 1.png")
    pixels = Image.open(png).convert("RGB").tobytes()
    add(jxl_client, holiday)

    done = _shrink(jxl_client, _review(jxl_client, "smaller"), "smaller")

    assert (done["done"], done["left"]) == (2, [])
    assert sorted(each.name for each in holiday.iterdir()) == ["IMG_1.avif", "Screenshot 1.webp"]
    with Image.open(holiday / "Screenshot 1.webp") as webp:
        assert webp.convert("RGB").tobytes() == pixels  # exactly its pixels
    row = conn_.execute(
        "SELECT format, width, height, taken_at, camera, located FROM pictures WHERE name = ?",
        ("IMG_1.avif",),
    ).fetchone()
    assert tuple(row) == ("AVIF", 600, 800, "2026-11-14T18:42:07", "Lumen X100", 1)  # turned


def test_an_hdr_photo_is_kept_bit_for_bit_exactly_and_left_as_it_is_smaller(
    jxl_client: TestClient, tmp_path: Path, conn_: sqlite3.Connection
) -> None:
    holiday = tmp_path / "Holiday"
    holiday.mkdir()
    hdr = holiday / "Lamp.jpg"
    hdr.write_bytes(hdr_files.hdr_jpeg_of(photo_like((800, 600)), quality=95))
    add(jxl_client, holiday)

    smaller = _settled(jxl_client, _review(jxl_client, "smaller"))["smaller"]
    assert smaller["pictures"] == 0
    assert [each["why"] for each in smaller["stays"]] == ["hdr"]

    done = _shrink(jxl_client, _review(jxl_client))

    assert done["done"] == 1
    row = conn_.execute("SELECT format, hdr FROM pictures WHERE name = 'Lamp.jxl'").fetchone()
    assert tuple(row) == ("JPEG XL", 1)  # a gain map Mado reads, kept bit for bit


def _saved_as_it_is(client: TestClient, picture: int, **saving: Any) -> Path:
    """A picture saved with nothing made, as Save's dialog starts (the plan's format and quality,
    the choices of what to keep as the engine takes them unsaid) unless the test says otherwise."""
    plan = client.post(f"/pictures/{picture}/plan", json={}).json()
    assert plan["asIs"]
    asked = {"format": plan["format"], "quality": plan["formatQuality"], **saving}
    job = client.post(f"/pictures/{picture}/make", json={"recipe": {}, "saving": asked})
    assert job.status_code == 202, job.text
    done = made(client, job.json())
    assert done["state"] == "done", done["problem"]
    return Path(done["result"])


def test_a_jpeg_xl_saved_as_it_is_in_jpeg_is_the_very_jpeg_it_keeps(
    jxl_client: TestClient, tmp_path: Path
) -> None:
    holiday = tmp_path / "Holiday"
    jpeg = _jpeg(holiday / "IMG_4821.JPG", orientation=6, where=False).read_bytes()
    shot = _jpeg(holiday / "Screenshot 1.JPG", quality=90, size=(1600, 1200), where=False)
    shot_bytes = shot.read_bytes()
    add(jxl_client, holiday)
    assert _shrink(jxl_client, _review(jxl_client))["done"] == 2
    shown = _shown(jxl_client)
    picture, screenshot = shown["IMG_4821.jxl"]["id"], shown["Screenshot 1.jxl"]["id"]

    plan = jxl_client.post(f"/pictures/{picture}/plan", json={}).json()
    saved = _saved_as_it_is(jxl_client, picture)

    assert (plan["format"], plan["formatQuality"]) == ("JPEG", 95)  # its JPEG's own quality
    assert saved == holiday / "IMG_4821.jpg"
    assert saved.read_bytes() == jpeg  # the very JPEG, byte for byte: not made again
    # Asked for more than it was saved at, it can't come back better: the very JPEG again.
    assert _saved_as_it_is(jxl_client, picture, quality=100).read_bytes() == jpeg
    # Asked for less, it's made smaller, at that quality; and another format is made, as before.
    smaller = _saved_as_it_is(jxl_client, picture, quality=70)
    assert smaller.read_bytes() != jpeg
    assert smaller.stat().st_size < len(jpeg)
    png = _saved_as_it_is(jxl_client, picture, format="PNG", quality=None)
    with Image.open(png) as kept, Image.open(holiday / "IMG_4821.jpg") as very:
        assert kept.format == "PNG"
        assert kept.size == (600, 800)  # turned upright, as everything made is
        assert very.size == (800, 600)  # the very JPEG, its turn in its EXIF as it was
    # A JPEG XL is a JPEG inside, whatever it shows: Save starts at JPEG, the very JPEG again.
    shot_plan = jxl_client.post(f"/pictures/{screenshot}/plan", json={}).json()
    assert (shot_plan["format"], shot_plan["formatQuality"]) == ("JPEG", 90)
    assert _saved_as_it_is(jxl_client, screenshot).read_bytes() == shot_bytes


def test_an_hdr_photos_jpeg_xl_saved_as_it_is_is_its_very_jpeg_gain_map_and_all(
    jxl_client: TestClient, tmp_path: Path
) -> None:
    holiday = tmp_path / "Holiday"
    holiday.mkdir()
    lamp = holiday / "Lamp.jpg"
    lamp.write_bytes(hdr_files.hdr_jpeg_of(photo_like((800, 600)), quality=95))
    jpeg = lamp.read_bytes()
    add(jxl_client, holiday)
    _shrink(jxl_client, _review(jxl_client))
    picture = _shown(jxl_client)["Lamp.jxl"]["id"]

    whole = _saved_as_it_is(jxl_client, picture)
    flat = _saved_as_it_is(jxl_client, picture, keepHdr=False)

    assert whole.read_bytes() == jpeg  # its gain map in it, bit for bit
    assert flat.read_bytes() != jpeg  # its HDR left out: made again, as before, without it
    assert hdr_module.facts(flat).state == "none"


def test_a_gain_map_mado_cant_read_goes_only_where_its_hdr_is_kept(
    jxl_client: TestClient, tmp_path: Path
) -> None:
    # Save can't keep a gain map it can't read, and its dialog says it's saved as an ordinary
    # picture (keeping no HDR): so it's made again; a batch keeping HDR gives back the very JPEG.
    holiday = tmp_path / "Holiday"
    holiday.mkdir()
    lamp = holiday / "PXL_1204.jpg"
    lamp.write_bytes(hdr_files.ultra_hdr_jpeg((1600, 1200), version="2.0", pieces=("xmp",)))
    jpeg = lamp.read_bytes()
    add(jxl_client, holiday)
    assert _shrink(jxl_client, _review(jxl_client))["done"] == 1
    picture = _shown(jxl_client)["PXL_1204.jxl"]["id"]

    as_the_dialog_asks = _saved_as_it_is(jxl_client, picture, keepHdr=False)
    kept = _saved_as_it_is(jxl_client, picture, keepHdr=True)

    assert as_the_dialog_asks.read_bytes() != jpeg
    assert hdr_module.facts(as_the_dialog_asks).state == "none"
    assert kept.read_bytes() == jpeg


def test_a_jpeg_xl_naming_the_people_in_it_is_made_again(
    jxl_client: TestClient, tmp_path: Path
) -> None:
    # Face tags another app wrote into its XMP, with names: Save never writes who's in a picture
    # into the copy it makes, which is what gets shared, so it isn't the very JPEG.
    holiday = tmp_path / "Holiday"
    plain = _jpeg(holiday / "IMG_4823.JPG", where=False)
    tagged = with_segments(
        plain.read_bytes(),
        segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00" + _FACES),
    )
    plain.write_bytes(tagged)
    add(jxl_client, holiday)
    _shrink(jxl_client, _review(jxl_client))
    picture = _shown(jxl_client)["IMG_4823.jxl"]["id"]

    saved = _saved_as_it_is(jxl_client, picture)

    assert saved.read_bytes() != tagged
    assert not names_someone(saved.read_bytes())


_FACES = (
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description'
    b' xmlns:mwg-rs="http://www.metadataworkinggroup.com/schemas/regions/"'
    b' xmlns:stArea="http://ns.adobe.com/xmp/sType/Area#"><mwg-rs:Regions'
    b' rdf:parseType="Resource"><mwg-rs:RegionList><rdf:Bag><rdf:li><rdf:Description'
    b' mwg-rs:Name="Ana" mwg-rs:Type="Face"/></rdf:li></rdf:Bag></mwg-rs:RegionList>'
    b"</mwg-rs:Regions></rdf:Description></rdf:RDF></x:xmpmeta>"
)


def test_a_jpeg_xls_location_goes_with_its_jpeg_only_when_kept(
    jxl_client: TestClient, tmp_path: Path
) -> None:
    holiday = tmp_path / "Holiday"
    jpeg = _jpeg(holiday / "IMG_4822.JPG").read_bytes()  # where it was taken, in its EXIF
    add(jxl_client, holiday)
    _shrink(jxl_client, _review(jxl_client))
    picture = _shown(jxl_client)["IMG_4822.jxl"]["id"]

    unkept = _saved_as_it_is(jxl_client, picture)  # where it was taken isn't kept unless asked
    kept = _saved_as_it_is(jxl_client, picture, keepLocation=True)
    unticked = _saved_as_it_is(jxl_client, picture, keepLocation=True, keepCamera=False)

    assert unkept.read_bytes() != jpeg  # made again, as before, so its location stays behind
    with Image.open(unkept) as made_again:
        described = made_again.getexif()
        assert described[0x010F] == "Lumen"  # the camera kept, as Save keeps it
        assert not described.get_ifd(0x8825)  # but no GPS
    assert kept.read_bytes() == jpeg  # kept, it's the very JPEG
    with Image.open(unticked) as bare:
        assert not bare.getexif()  # the camera's details left out: made again without them


def test_two_pictures_heading_for_one_new_name_are_counted_once(
    jxl_client: TestClient, tmp_path: Path
) -> None:
    holiday = tmp_path / "Holiday"
    _jpeg(holiday / "IMG_1.JPEG")
    _jpeg(holiday / "IMG_1.JPG")  # both would be IMG_1.jxl, and IMG_1.avif
    add(jxl_client, holiday)

    review = _review(jxl_client)

    for way in ("exact", "smaller"):
        found = review[way]
        assert found["pictures"] == 1, way  # what Shrink says it shrinks, exactly
        assert found["folders"][0]["pictures"] == 1
        [taken] = found["stays"]
        assert (taken["why"], taken["count"], taken["names"]) == ("taken", 1, ["IMG_1.JPG"])
        assert taken["label"].startswith("Another picture has the same new name")

    done = _shrink(jxl_client, review)

    assert (done["done"], done["left"]) == (1, [])  # nothing left over that the review didn't say
    assert sorted(each.name for each in holiday.iterdir()) == ["IMG_1.JPG", "IMG_1.jxl"]
    # Ticked alone next, its new name is another picture's still, though that one isn't picked.
    alone = _review(jxl_client, how="ticked", ids=[_shown(jxl_client)["IMG_1.JPG"]["id"]])
    assert alone["exact"]["pictures"] == 0
    assert [each["why"] for each in alone["exact"]["stays"]] == ["taken"]


def test_a_new_name_a_record_keeps_is_seen_by_the_review_and_a_files_as_it_shrinks(
    jxl_client: TestClient, tmp_path: Path, conn_: sqlite3.Connection
) -> None:
    holiday = tmp_path / "Holiday"
    for number in range(1, 4):
        _jpeg(holiday / f"IMG_{number}.JPG")
    (holiday / "IMG_3.JPG.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")
    lone = holiday / "IMG_2.jxl"  # a JPEG XL deleted, its record kept while it waits to come back
    lone.write_bytes(b"made before")
    add(jxl_client, holiday)
    with conn_:
        conn_.execute(
            "UPDATE pictures SET gone_at = '2026-12-02T09:00:00' WHERE path = ?", (str(lone),)
        )
    lone.unlink()
    # A sidecar left behind with the name IMG_3's own sidecar would take: no picture's record.
    (holiday / "IMG_3.jxl.xmp").write_text("<x:xmpmeta/>", encoding="utf-8")

    review = _review(jxl_client)

    assert review["exact"]["pictures"] == 2  # IMG_1.JPG and IMG_3.JPG
    [taken] = [each for each in review["exact"]["stays"] if each["why"] == "taken"]
    assert taken["names"] == ["IMG_2.JPG"]

    done = _shrink(jxl_client, review)

    assert done["done"] == 1
    [left] = done["left"]
    assert left["name"] == "IMG_3.JPG"
    assert "A file named IMG_3.jxl.xmp is there already" in left["why"]


def test_a_raw_and_its_jpeg_keep_sharing_a_name(jxl_client: TestClient, tmp_path: Path) -> None:
    holiday = tmp_path / "Holiday"
    _jpeg(holiday / "IMG_4821.JPG")
    (holiday / "IMG_4821.DNG").write_bytes(b"a camera's own data, kept as it is")
    add(jxl_client, holiday)

    review = _settled(jxl_client, _review(jxl_client))
    assert [each["why"] for each in review["exact"]["stays"]] == ["raw"]
    done = _shrink(jxl_client, review)

    assert done["done"] == 1
    assert sorted(each.name for each in holiday.iterdir()) == ["IMG_4821.DNG", "IMG_4821.jxl"]


def test_the_small_things_each_leave_the_original_as_it_is_saying_why(
    jxl_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    holiday = tmp_path / "Holiday"
    changed = _jpeg(holiday / "IMG_1.JPG")
    held = _jpeg(holiday / "IMG_2.JPG")
    taken = _jpeg(holiday / "IMG_3.JPG")
    small = holiday / "IMG_4.JPG"
    photo_like((64, 48)).save(small, "JPEG", quality=60)
    failing = _png(holiday / "Drawing.png")
    add(jxl_client, holiday)
    review = _review(jxl_client)
    assert review["exact"]["pictures"] == 5
    (holiday / "IMG_3.jxl").write_bytes(b"another file with the name, since the review")
    review_smaller = review
    os.utime(changed, ns=(changed.stat().st_atime_ns, changed.stat().st_mtime_ns + 10**9))
    real_check = shrinking_module.check

    def failing_check(original: Path, made: Path, data: bytes, into: Any, tools: Any) -> str | None:
        if original == failing:
            return "its pixels aren't exactly the original's"
        return real_check(original, made, data, into, tools)

    monkeypatch.setattr(shrinking_module, "check", failing_check)
    with held.open("rb"):  # as Windows sees it, open in another app
        done = _shrink(jxl_client, review_smaller)

    said = {each["name"]: each["why"] for each in done["left"]}
    assert "changed since you chose" in said["IMG_1.JPG"]
    assert "open in another app" in said["IMG_2.JPG"]
    assert "IMG_3.jxl is there already" in said["IMG_3.JPG"]
    assert "not enough smaller" in said["IMG_4.JPG"]
    assert "didn't pass Mado's check" in said["Drawing.png"]
    assert done["done"] == 0
    assert _aside(tmp_path) == []
    assert sorted(each.name for each in holiday.iterdir()) == [
        "Drawing.png",
        "IMG_1.JPG",
        "IMG_2.JPG",
        "IMG_3.JPG",
        "IMG_3.jxl",
        "IMG_4.JPG",
    ]  # Mado's own new files gone, nothing else touched
    assert taken.exists()


def test_a_drive_without_room_or_away_leaves_the_rest_there(
    jxl_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    holiday = tmp_path / "Holiday"
    _jpeg(holiday / "IMG_1.JPG")
    _jpeg(holiday / "IMG_2.JPG")
    add(jxl_client, holiday)

    def no_room(_folder: Path) -> int:
        return 1000

    monkeypatch.setattr(shrinking_module, "_free", no_room)

    done = _shrink(jxl_client, _review(jxl_client))

    assert done["done"] == 0
    assert all("There isn't room on" in each["why"] for each in done["left"])
    assert "quarantine" in done["left"][0]["why"]
    monkeypatch.undo()
    review = _review(jxl_client)

    def unplugged(_path: Path) -> bool:
        return False

    monkeypatch.setattr(shrinking_module, "drive_there", unplugged)  # unplugged now

    done = _shrink(jxl_client, review)

    assert all("isn't connected" in each["why"] for each in done["left"])
    assert sorted(each.name for each in holiday.iterdir()) == ["IMG_1.JPG", "IMG_2.JPG"]


def test_putting_back_after_the_new_file_was_edited_elsewhere_keeps_both(
    jxl_client: TestClient, tmp_path: Path
) -> None:
    holiday = tmp_path / "Holiday"
    original = _jpeg(holiday / "IMG_1.JPG")
    jpeg = original.read_bytes()
    add(jxl_client, holiday)
    _shrink(jxl_client, _review(jxl_client))
    made = holiday / "IMG_1.jxl"
    with made.open("ab") as out:  # another app wrote to it
        out.write(b"\0" * 64)
    [entry] = [e for e in jxl_client.get("/history").json()["entries"] if e["kind"] == "shrunk"]

    back = jxl_client.post(f"/history/{entry['id']}/undo")

    assert back.status_code == 200, back.text
    assert "changed since Mado made it" in back.json()["note"]
    assert original.read_bytes() == jpeg
    assert made.exists()  # it stays, beside the original
    assert sorted(_shown_names(jxl_client)) == ["IMG_1.JPG", "IMG_1.jxl"]


def _shown_names(client: TestClient) -> list[str]:
    app: Any = client.app
    app.state.scanner.request()
    app.state.scanner.wait(timeout=30)
    return list(_shown(client))


def test_a_stop_partway_is_settled_by_whats_on_the_disk(
    jxl_client: TestClient, tmp_path: Path, conn_: sqlite3.Connection
) -> None:
    holiday = tmp_path / "Holiday"
    first = _jpeg(holiday / "IMG_1.JPG")
    second = _jpeg(holiday / "IMG_2.JPG")
    add(jxl_client, holiday)
    picture = _shown(jxl_client)["IMG_2.JPG"]
    now = datetime.now().astimezone()
    quarantine = tmp_path / "Mado quarantine" / now.date().isoformat()
    quarantine.mkdir(parents=True)
    # Stopped as the first's new file was being written: its line, and a partial file.
    line_1 = history.shrinking(
        conn_,
        now=now,
        change_id=None,
        picture=history.Shrunk(first, holiday / "IMG_1.jxl", quarantine / "IMG_1.JPG"),
    )
    (holiday / "IMG_1.jxl.mado-shrinking").write_bytes(b"half written")
    # Stopped after the second's original went into quarantine, before its new file took its
    # place: its new file was written and checked.
    line_2 = history.shrinking(
        conn_,
        now=now,
        change_id=None,
        picture=history.Shrunk(
            second, holiday / "IMG_2.jxl", quarantine / "IMG_2.JPG", picture=picture["id"]
        ),
    )
    partial = holiday / "IMG_2.jxl.mado-shrinking"
    partial.write_bytes(b"checked")
    history.written(conn_, line_2, partial)
    second.rename(quarantine / "IMG_2.JPG")

    assert history.settle(conn_, now) == 2

    assert sorted(each.name for each in holiday.iterdir()) == ["IMG_1.JPG", "IMG_2.jxl"]
    assert history.entry(conn_, line_1) is None
    settled = history.entry(conn_, line_2)
    assert settled is not None
    assert settled.moving is None
    row = conn_.execute("SELECT path FROM pictures WHERE id = ?", (picture["id"],)).fetchone()
    assert row["path"] == str(holiday / "IMG_2.jxl")


def test_a_change_pauses_and_goes_on_and_mado_closing_cuts_it_short(
    jxl_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    holiday = tmp_path / "Holiday"
    for number in range(3):
        _jpeg(holiday / f"IMG_{number}.JPG")
    add(jxl_client, holiday)
    app: Any = jxl_client.app
    changes: Changes = app.state.changes
    real = shrinking_module.make
    first = True

    def slow(data: bytes, made: Any, tools: Any) -> bytes:
        nonlocal first
        if first:
            first = False
            time.sleep(0.5)
        return real(data, made, tools)

    monkeypatch.setattr(shrinking_module, "make", slow)
    started = jxl_client.post(f"/shrinks/{_review(jxl_client)['id']}/shrink", json={"way": "exact"})
    change = started.json()["id"]
    paused = jxl_client.post(f"/changes/{change}/pause").json()
    assert paused["paused"]
    time.sleep(1)
    assert jxl_client.get(f"/changes/{change}").json()["done"] == 1  # after the one it was on
    jxl_client.post(f"/changes/{change}/resume")
    assert changes.wait(30)
    assert jxl_client.get(f"/changes/{change}").json()["done"] == 3


def test_putting_back_a_whole_shrinking_from_history(
    jxl_client: TestClient, tmp_path: Path
) -> None:
    holiday = tmp_path / "Holiday"
    jpegs = {number: _jpeg(holiday / f"IMG_{number}.JPG").read_bytes() for number in range(3)}
    add(jxl_client, holiday)
    done = _shrink(jxl_client, _review(jxl_client))

    back = jxl_client.post(f"/history/changes/{done['id']}/undo")

    assert back.status_code == 200, back.text
    for number, data in jpegs.items():
        assert (holiday / f"IMG_{number}.JPG").read_bytes() == data
    assert sorted(each.name for each in holiday.iterdir()) == [f"IMG_{n}.JPG" for n in range(3)]


def test_the_quarantine_says_what_waits_of_shrinking(
    jxl_client: TestClient, tmp_path: Path
) -> None:
    holiday = tmp_path / "Holiday"
    _jpeg(holiday / "IMG_1.JPG")
    add(jxl_client, holiday)
    _shrink(jxl_client, _review(jxl_client))

    [drive] = jxl_client.get("/quarantine").json()
    assert (drive["shrunk"], drive["pictures"]) == (1, 1)


def _tiff16(path: Path) -> Path:
    """A made-up 16-bit RGB TIFF, written tag by tag (Pillow reads it as 8 bits a colour)."""
    width, height = 64, 48
    rows = np.zeros((height, width, 3), np.uint16)
    rows[..., 0] = np.linspace(0, 65535, width, dtype=np.uint16)[None, :]
    rows[..., 1] = 4097  # differs from 4096 only below the top 8 bits
    pixels = rows.astype("<u2").tobytes()
    entries = [
        (256, 3, 1, width), (257, 3, 1, height), (258, 3, 3, 0), (259, 3, 1, 1),
        (262, 3, 1, 2), (273, 4, 1, 0), (277, 3, 1, 3), (278, 3, 1, height),
        (279, 4, 1, len(pixels)), (284, 3, 1, 1),
    ]  # fmt: skip
    header = 8
    directory = 2 + 12 * len(entries) + 4
    bits_at = header + directory
    pixels_at = bits_at + 6
    out = bytearray(b"II*\0" + header.to_bytes(4, "little"))
    out += len(entries).to_bytes(2, "little")
    for tag, kind, count, value in entries:
        if tag == 258:
            value = bits_at
        elif tag == 273:
            value = pixels_at
        out += tag.to_bytes(2, "little") + kind.to_bytes(2, "little")
        out += count.to_bytes(4, "little")
        out += value.to_bytes(2, "little") + b"\0\0" if kind == 3 and count == 1 else b""
        if not (kind == 3 and count == 1):
            out += value.to_bytes(4, "little")
    out += b"\0\0\0\0"
    out += (16).to_bytes(2, "little") * 3
    out += pixels
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(out))
    return path


def test_a_16_bit_tiff_and_a_motion_photo_stay_whole(
    jxl_client: TestClient, tmp_path: Path, jpegxl: Tools
) -> None:
    holiday = tmp_path / "Holiday"
    scan = _tiff16(holiday / "Scan 1.tif")
    with Image.open(scan) as opened:
        assert opened.size == (64, 48)  # it's a picture Pillow reads, at 8 bits
    motion = _jpeg(holiday / "PXL_0412.MP.jpg")
    with motion.open("ab") as out:
        out.write(b"\0\0\0\x18ftypmp42" + b"a phone's short video" * 2000)
    whole = motion.read_bytes()
    add(jxl_client, holiday)

    smaller = _shrink(jxl_client, _review(jxl_client, "smaller"), "smaller")

    said = {each["name"]: each["why"] for each in smaller["left"]}
    assert "16 bits a colour" in said["Scan 1.tif"]
    assert "data after its picture ends" in said["PXL_0412.MP.jpg"]
    assert sorted(each.name for each in holiday.iterdir()) == ["PXL_0412.MP.jpg", "Scan 1.tif"]

    exact = _shrink(jxl_client, _review(jxl_client), "exact")

    assert exact["done"] == 1  # Exact keeps every bit of the motion photo, its video too
    assert jpegxl.library().to_jpeg((holiday / "PXL_0412.MP.jxl").read_bytes()) == whole


def test_a_webp_check_wants_every_pixel_exactly(tmp_path: Path, jpegxl: Tools) -> None:
    original = _png(tmp_path / "Plan.png", (200, 150))
    data = original.read_bytes()
    made = tmp_path / "Plan.webp.mado-shrinking"
    with Image.open(original) as image:
        pixels = np.asarray(image.convert("RGB")).copy()
    pixels[10, 10, 0] ^= 1  # one value, one step off
    Image.fromarray(pixels).save(made, "WEBP", lossless=True, exact=True)

    why = shrinking_module.check(original, made, data, "WebP", jpegxl)

    assert why == "its pixels aren't exactly the original's"


def test_a_png_with_a_see_through_colour_keeps_it(jxl_client: TestClient, tmp_path: Path) -> None:
    holiday = tmp_path / "Holiday"
    holiday.mkdir()
    keyed = holiday / "Sticker.png"
    image = scene(5, (400, 300), grain=1.5)
    image.paste((0, 0, 0), (40, 40, 160, 120))  # the colour that's see-through
    image.save(keyed, "PNG", transparency=(0, 0, 0))
    add(jxl_client, holiday)

    done = _shrink(jxl_client, _review(jxl_client))

    assert (done["done"], done["left"]) == (1, []), done["left"]
    with Image.open(holiday / "Sticker.webp") as made:
        assert made.mode == "RGBA"
        alpha = np.asarray(made.getchannel("A"))
    assert (alpha[40:120, 40:160] == 0).all()
    assert (alpha[200:, 200:] == 255).all()


def _shrunk_line(client: TestClient) -> dict[str, Any]:
    [found] = [
        each for each in client.get("/history").json()["entries"] if each["kind"] == "shrunk"
    ]
    return found


def test_putting_back_keeps_the_line_naming_the_new_file(
    jxl_client: TestClient, tmp_path: Path
) -> None:
    holiday = tmp_path / "Holiday"
    _jpeg(holiday / "IMG_1.JPG")
    add(jxl_client, holiday)
    _shrink(jxl_client, _review(jxl_client))

    back = jxl_client.post(f"/history/{_shrunk_line(jxl_client)['id']}/undo").json()

    assert (back["resultName"], back["name"]) == ("IMG_1.jxl", "IMG_1.JPG")
    assert back["aside"].endswith("IMG_1.jxl")  # the new file waits in quarantine, by its name


def test_the_owners_choices_on_duplicates_follow_a_picture_shrunk_and_back(
    jxl_client: TestClient, tmp_path: Path, conn_: sqlite3.Connection
) -> None:
    holiday = tmp_path / "Holiday"
    _jpeg(holiday / "IMG_1.JPG")
    _jpeg(holiday / "IMG_2.JPG", quality=60)
    add(jxl_client, holiday)
    shown = _shown(jxl_client)
    one, two = shown["IMG_1.JPG"]["id"], shown["IMG_2.JPG"]["id"]
    rows = {row["id"]: row for row in conn_.execute("SELECT id, size, modified FROM pictures")}
    with conn_:
        conn_.execute(
            "INSERT INTO choices (picture_id, keep, size, modified, at) VALUES (?, 1, ?, ?, 'x')",
            (one, rows[one]["size"], rows[one]["modified"]),
        )
        pair = sorted((one, two))
        versions = " ".join(f"{rows[each]['size']}-{rows[each]['modified']}" for each in pair)
        conn_.execute(
            "INSERT INTO not_same (first, second, versions, at) VALUES (?, ?, ?, 'x')",
            (*pair, versions),
        )
    review = _settled(jxl_client, _review(jxl_client))

    _shrink(jxl_client, review, leaveOut=[])

    now = {row["id"]: row for row in conn_.execute("SELECT id, size, modified FROM pictures")}
    choice = conn_.execute("SELECT size, modified FROM choices WHERE picture_id = ?", (one,))
    assert tuple(choice.fetchone()) == (now[one]["size"], now[one]["modified"])
    [kept] = conn_.execute("SELECT versions FROM not_same").fetchall()
    assert kept["versions"] == " ".join(
        f"{now[each]['size']}-{now[each]['modified']}" for each in sorted((one, two))
    )


def test_putting_back_waits_while_the_new_file_is_in_the_queue_and_frees_a_name_kept(
    jxl_client: TestClient, tmp_path: Path, conn_: sqlite3.Connection
) -> None:
    holiday = tmp_path / "Holiday"
    original = _jpeg(holiday / "IMG_1.JPG")
    add(jxl_client, holiday)
    _shrink(jxl_client, _review(jxl_client))
    line = _shrunk_line(jxl_client)
    picture = _shown(jxl_client)["IMG_1.jxl"]["id"]
    with conn_:
        job = conn_.execute(
            """INSERT INTO jobs (kind, picture_id, source, recipe, state, queued_at)
               VALUES ('make', ?, ?, '{}', 'queued', 'x') RETURNING id""",
            (picture, str(holiday / "IMG_1.jxl")),
        ).fetchone()["id"]

    waiting = jxl_client.post(f"/history/{line['id']}/undo")

    assert waiting.status_code == 409
    assert "waiting in the queue" in waiting.json()["detail"]
    with conn_:
        conn_.execute("DELETE FROM jobs WHERE id = ?", (job,))
        conn_.execute(  # a record of a picture gone from the original's name meanwhile
            """INSERT INTO pictures (folder_id, path, dir, name, size, modified, found_at,
                                     seen_at, gone_at, taken_at, taken_from)
               SELECT folder_id, ?, dir, 'IMG_1.JPG', 1, 1, 'x', 'x', 'x', taken_at, taken_from
               FROM pictures WHERE id = ?""",
            (str(original), picture),
        )

    back = jxl_client.post(f"/history/{line['id']}/undo")

    assert back.status_code == 200, back.text
    assert original.exists()
    row = conn_.execute("SELECT id FROM pictures WHERE path = ?", (str(original),)).fetchone()
    assert row["id"] == picture  # its own record, the one gone from the name forgotten


def test_a_put_back_cut_short_is_finished_by_whats_on_the_disk(
    jxl_client: TestClient, tmp_path: Path, conn_: sqlite3.Connection
) -> None:
    holiday = tmp_path / "Holiday"
    original = _jpeg(holiday / "IMG_1.JPG")
    jpeg = original.read_bytes()
    add(jxl_client, holiday)
    _shrink(jxl_client, _review(jxl_client))
    line = history.entry(conn_, _shrunk_line(jxl_client)["id"])
    assert line is not None
    picture = line.picture_id
    made = holiday / "IMG_1.jxl"
    planned = tmp_path / "Mado quarantine" / "settled" / "IMG_1.jxl"
    # Stopped as it was put back: the original back in its place, the new file not yet away.
    with conn_:
        conn_.execute(
            "UPDATE history SET moving = 'back', result_aside = ? WHERE id = ?",
            (str(planned), line.id),
        )
    Path(line.aside or "").rename(original)

    assert history.settle(conn_, datetime.now().astimezone()) == 1

    assert original.read_bytes() == jpeg
    assert not made.exists()
    assert planned.exists()  # where the line said it goes: in quarantine, never deleted
    finished = history.entry(conn_, line.id)
    assert finished is not None
    assert (finished.moving, finished.aside) == (None, str(planned))
    assert finished.undone_at is not None
    row = conn_.execute("SELECT path FROM pictures WHERE id = ?", (picture,)).fetchone()
    assert row["path"] == str(original)


def test_settle_takes_no_new_file_but_the_one_written_and_never_stops(
    jxl_client: TestClient,
    tmp_path: Path,
    conn_: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    holiday = tmp_path / "Holiday"
    first = _jpeg(holiday / "IMG_1.JPG")
    second = _jpeg(holiday / "IMG_2.JPG")
    add(jxl_client, holiday)
    now = datetime.now().astimezone()
    quarantine = tmp_path / "Mado quarantine" / now.date().isoformat()
    quarantine.mkdir(parents=True)
    # The first's original went, but its new file on the disk isn't the one written and checked
    # (a power cut lost what was in memory): the original comes back.
    line_1 = history.shrinking(
        conn_,
        now=now,
        change_id=None,
        picture=history.Shrunk(first, holiday / "IMG_1.jxl", quarantine / "IMG_1.JPG"),
    )
    partial = holiday / "IMG_1.jxl.mado-shrinking"
    partial.write_bytes(b"as checked")
    history.written(conn_, line_1, partial)
    partial.write_bytes(b"\0" * 10)  # not what was checked
    first.rename(quarantine / "IMG_1.JPG")
    # The second's original went too, but moving it back fails for now: settle waits, never
    # stopping (the engine starts, and the scan goes on).
    line_2 = history.shrinking(
        conn_,
        now=now,
        change_id=None,
        picture=history.Shrunk(second, holiday / "IMG_2.jxl", quarantine / "IMG_2.JPG"),
    )
    second.rename(quarantine / "IMG_2.JPG")
    real = history.move_together

    def stuck(pairs: list[tuple[Path, Path]]) -> None:
        if any(source.name == "IMG_2.JPG" for source, _target in pairs):
            raise MovesError(pairs[0][0], pairs[0][1], PermissionError(13, "in use"), back=True)
        real(pairs)

    monkeypatch.setattr(history, "move_together", stuck)

    settled = history.settle(conn_, now)

    assert settled == 1
    assert first.exists()
    assert not partial.exists()
    assert history.entry(conn_, line_1) is None
    waiting = history.entry(conn_, line_2)
    assert waiting is not None
    assert waiting.moving == "forth"  # tried again later


def test_historys_line_counts_only_what_stays_shrunk(
    jxl_client: TestClient, tmp_path: Path
) -> None:
    holiday = tmp_path / "Holiday"
    _jpeg(holiday / "IMG_1.JPG")
    _jpeg(holiday / "IMG_2.JPG")
    add(jxl_client, holiday)
    done = _shrink(jxl_client, _review(jxl_client))
    entries = [e for e in jxl_client.get("/history").json()["entries"] if e["kind"] == "shrunk"]
    first, second = entries

    jxl_client.post(f"/history/{first['id']}/undo")

    [line] = jxl_client.get("/history").json()["changes"]
    assert line["id"] == done["id"]
    assert (line["back"], line["cleared"]) == (1, 0)
    assert line["bytes"] == second["bytes"]
    [drive] = jxl_client.get("/quarantine").json()
    assert (drive["shrunk"], drive["made"]) == (1, 1)  # an original waits; the file put back away
