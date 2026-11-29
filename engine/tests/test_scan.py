"""The scan: finding every picture in the library's folders, reading each, saying how it goes."""

import errno
import itertools
import sqlite3
import threading
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from mado import db
from mado.config import DataPaths
from mado.core.files import Kind
from mado.library import CHANGING, add_folder, find_pictures, follow_file
from mado.libraw import SESSION, Reader
from mado.outside import open_picture
from mado.pictures import Facts, InUseError, read_facts
from mado.previews import Previews
from mado.scan import RAW_NOTES, STOPPED_ON, Scanner, stopped_on
from tests.dng_files import dng
from tests.drawn import draw, exif, scene
from tests.hdr_files import ultra_hdr_jpeg
from tests.heif_files import exif_item, heif

NOW = datetime(2026, 11, 22, 9, 14, tzinfo=UTC)


@pytest.fixture
def scanner(paths: DataPaths, conn: sqlite3.Connection) -> Scanner:
    return Scanner(paths, Previews(paths, ffmpeg=lambda: None), now=lambda: NOW)


def scanned(scanner: Scanner) -> None:
    scanner.start()
    scanner.wait(timeout=30)


def pictures(conn: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {row["name"]: row for row in conn.execute("SELECT * FROM pictures")}


def test_before_any_scan_there_is_nothing_to_say(scanner: Scanner):
    status = scanner.status()

    assert (status.state, status.stage, status.found, status.read) == ("idle", None, 0, 0)


def test_a_scan_finds_and_reads_every_picture_and_makes_its_thumbnail(
    scanner: Scanner, conn: sqlite3.Connection, paths: DataPaths, tmp_path: Path
):
    phone = tmp_path / "Phone"
    draw(phone / "IMG_2041.JPG", described=exif(taken="2026:11:12 18:42:07", make="Pixelworks"))
    draw(phone / "2026" / "beach.png")
    add_folder(conn, phone, now=NOW)

    scanned(scanner)

    status = scanner.status()
    assert (status.state, status.stage) == ("done", "done")
    assert (status.found, status.to_read, status.read) == (2, 2, 2)
    assert (status.added, status.gone, status.problem) == (2, 0, None)
    jpeg = pictures(conn)["IMG_2041.JPG"]
    assert (jpeg["taken_at"], jpeg["taken_from"], jpeg["camera"]) == (
        "2026-11-12T18:42:07",
        "camera",
        "Pixelworks",
    )
    assert len(list(paths.cache.rglob("*-thumbnail.webp"))) == 2


def test_a_picture_that_wont_open_is_listed_with_why_and_the_rest_carry_on(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    whole = draw(phone / "good.jpg", size=(400, 300))
    (phone / "Old pier.jpg").write_bytes(whole.read_bytes()[:900])
    (phone / "notes.jpg").write_text("not a picture", encoding="utf-8")
    add_folder(conn, phone, now=NOW)

    scanned(scanner)

    found = pictures(conn)
    assert found["good.jpg"]["problem"] is None
    assert "half copied" in found["Old pier.jpg"]["problem"]
    assert "not a picture" in found["notes.jpg"]["problem"]
    assert scanner.status().state == "done"


def test_a_full_data_drive_leaves_pictures_readable_their_thumbnails_made_later(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    draw(tmp_path / "Phone" / "IMG.jpg")
    add_folder(conn, tmp_path / "Phone", now=NOW)

    def full(*_: object, **__: object) -> None:
        raise OSError(errno.ENOSPC, "There is not enough space on the disk")

    monkeypatch.setattr("mado.previews.save_copy", full)
    scanned(scanner)

    row = pictures(conn)["IMG.jpg"]
    assert row["problem"] is None
    assert row["read_at"] is not None
    assert scanner.status().state == "done"


def test_pictures_in_a_folder_that_isnt_there_dont_count_as_still_to_read(
    paths: DataPaths, conn: sqlite3.Connection, tmp_path: Path
):
    away, here = tmp_path / "Camera", tmp_path / "Phone"
    draw(away / "a.jpg")
    draw(away / "b.jpg")
    draw(here / "c.jpg")
    for folder in (away, here):
        find_pictures(conn, add_folder(conn, folder, now=NOW), stamp=NOW.isoformat())
    away.rename(tmp_path / "Unplugged")  # found, then its drive went before it was read
    reading, go_on = threading.Event(), threading.Event()

    def slow(path: Path, kind: Kind) -> Facts:
        reading.set()
        go_on.wait(timeout=10)
        return read_facts(path, kind)

    scanner = Scanner(paths, Previews(paths, ffmpeg=lambda: None), now=lambda: NOW, read=slow)
    scanner.request()
    assert reading.wait(timeout=10)
    status = scanner.status()
    go_on.set()
    scanner.wait(timeout=30)

    assert (status.read, status.to_read) == (0, 1)


def test_a_picture_gone_before_it_was_read_counts_as_gone_in_that_scan(
    paths: DataPaths, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    draw(phone / "newer.jpg", modified=datetime(2026, 11, 2, 12, 0))
    older = draw(phone / "older.jpg", modified=datetime(2026, 11, 1, 12, 0))
    add_folder(conn, phone, now=NOW)
    times = (NOW + timedelta(seconds=second) for second in itertools.count())

    def deleting(path: Path, kind: Kind) -> Facts:
        if path.name == "newer.jpg":  # read first, being newer: the other goes meanwhile
            older.unlink()
        return read_facts(path, kind)

    previews = Previews(paths, ffmpeg=lambda: None)
    scanner = Scanner(paths, previews, now=lambda: next(times), read=deleting)
    scanned(scanner)

    assert scanner.status().gone == 1


def test_camera_raw_waits_listed_for_its_reader_which_it_asks_for(
    conn: sqlite3.Connection, paths: DataPaths, tmp_path: Path
):
    asked: list[int] = []
    reader = Reader(lambda: None, lambda: asked.append(1))
    scanner = Scanner(paths, Previews(paths, ffmpeg=lambda: None, reader=reader), now=lambda: NOW)
    (tmp_path / "Camera").mkdir()
    (tmp_path / "Camera" / "_MG_0042.CR3").write_bytes(b"raw")
    (tmp_path / "Camera" / "_MG_0043.CR3").write_bytes(b"raw")
    add_folder(conn, tmp_path / "Camera", now=NOW)

    scanned(scanner)

    raw = pictures(conn)["_MG_0042.CR3"]
    assert (raw["raw"], raw["problem"], raw["format"], raw["width"]) == (1, None, "CR3", None)
    assert raw["read_at"] is not None  # listed, as it is
    assert asked == [1]  # the first RAW read asks for the reader, once
    assert list(paths.cache.rglob("*.webp")) == []
    scanned(scanner)  # waiting RAWs aren't tried again while the reader is away
    assert asked == [1]


def test_camera_raw_an_earlier_mado_listed_waits_and_a_scan_asks_for_the_reader_for_it(
    conn: sqlite3.Connection, paths: DataPaths, tmp_path: Path
):
    # Mado 0.7.0 listed camera RAW as it found it (read, nothing read of it): with no reader
    # yet, a scan asks for it for them as for a RAW it finds.
    (tmp_path / "Camera").mkdir()
    (tmp_path / "Camera" / "_MG_0042.CR3").write_bytes(b"raw")
    library = add_folder(conn, tmp_path / "Camera", now=NOW)
    find_pictures(conn, library, stamp=NOW.isoformat())
    with conn:
        conn.execute("UPDATE pictures SET read_at = ?, format = 'CR3'", (NOW.isoformat(),))
    asked: list[int] = []
    reader = Reader(lambda: None, lambda: asked.append(1))
    scanner = Scanner(paths, Previews(paths, ffmpeg=lambda: None, reader=reader), now=lambda: NOW)

    scanned(scanner)

    assert asked == [1]
    assert pictures(conn)["_MG_0042.CR3"]["problem"] is None  # still waiting, as it is


def test_camera_raw_is_read_by_its_reader_its_thumbnail_from_its_cameras_preview(
    conn: sqlite3.Connection, paths: DataPaths, tmp_path: Path, reader: Reader
):
    scanner = Scanner(paths, Previews(paths, ffmpeg=lambda: None, reader=reader), now=lambda: NOW)
    dng(tmp_path / "Camera" / "_MG_0042.dng", scene(4, (900, 600)), orientation=8)
    add_folder(conn, tmp_path / "Camera", now=NOW)

    scanned(scanner)

    raw = pictures(conn)["_MG_0042.dng"]
    assert (raw["raw"], raw["problem"], raw["format"]) == (1, None, "DNG")
    assert (raw["width"], raw["height"], raw["orientation"]) == (900, 600, 8)
    assert (raw["camera"], raw["taken_at"], raw["taken_from"]) == (
        "Lumen X100",
        "2026-11-12T18:42:07",
        "camera",
    )
    [thumbnail] = paths.cache.rglob("*-thumbnail.webp")
    with Image.open(thumbnail) as small:
        assert small.size == (512, 341)  # upright


def test_a_camera_raw_an_earlier_engine_stopped_on_is_left_as_one_that_wont_open(
    conn: sqlite3.Connection, paths: DataPaths, tmp_path: Path, libraw_folder: Path
):
    camera = tmp_path / "Camera"
    stopped = dng(camera / "_MG_0042.dng", scene(4, (600, 400)))
    reading = dng(camera / "_MG_0043.dng", scene(5, (600, 400)))
    find_pictures(conn, add_folder(conn, camera, now=NOW), stamp=NOW.isoformat())
    notes = paths.root / RAW_NOTES
    reader = Reader(lambda: libraw_folder, notes=notes)
    notes.mkdir(parents=True)
    # As a crash leaves it: an earlier engine's note of the RAW it was reading; and one of this
    # engine's own, a RAW being read on another thread now.
    (notes / "0123456789ab-7.txt").write_text(str(stopped), encoding="utf-8")
    (notes / f"{SESSION}-1.txt").write_text(str(reading), encoding="utf-8")

    stopped_on(conn, reader, now=NOW)

    found = pictures(conn)
    assert found["_MG_0042.dng"]["problem"] == STOPPED_ON
    assert found["_MG_0043.dng"]["problem"] is None
    assert sorted(note.name for note in notes.iterdir()) == [f"{SESSION}-1.txt"]


def test_a_heic_is_read_without_ffmpeg_and_its_thumbnail_waits_for_it(
    scanner: Scanner, conn: sqlite3.Connection, paths: DataPaths, tmp_path: Path
):
    phone = tmp_path / "Phone"
    phone.mkdir()
    item = exif_item(exif(taken="2026:11:12 18:42:07"))
    (phone / "IMG_2041.HEIC").write_bytes(heif(width=4032, height=3024, exif=item))
    add_folder(conn, phone, now=NOW)

    scanned(scanner)

    heic = pictures(conn)["IMG_2041.HEIC"]
    assert (heic["format"], heic["width"], heic["problem"]) == ("HEIC", 4032, None)
    assert heic["taken_at"] == "2026-11-12T18:42:07"
    assert list(paths.cache.rglob("*.webp")) == []  # made once ffmpeg is there


def test_a_later_scan_reads_only_whats_new_or_changed_and_says_what_came_and_went(
    paths: DataPaths, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    draw(phone / "kept.jpg")
    gone = draw(phone / "gone.jpg")
    add_folder(conn, phone, now=NOW)
    first = Scanner(paths, Previews(paths, ffmpeg=lambda: None), now=lambda: NOW)
    scanned(first)
    read: list[str] = []

    def counting(path: Path, kind: Kind) -> Facts:
        read.append(path.name)
        return read_facts(path, kind)

    gone.unlink()
    draw(phone / "new.jpg")
    later = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)
    second = Scanner(paths, Previews(paths, ffmpeg=lambda: None), now=lambda: later, read=counting)
    scanned(second)

    status = second.status()
    assert read == ["new.jpg"]
    assert (status.found, status.to_read, status.added, status.gone) == (2, 1, 1, 1)


def test_a_scan_asked_for_while_one_runs_follows_it(
    paths: DataPaths, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    draw(phone / "first.jpg")
    add_folder(conn, phone, now=NOW)
    reading = threading.Event()
    go_on = threading.Event()
    starts: list[int] = []

    def slow(path: Path, kind: Kind) -> Facts:
        reading.set()
        go_on.wait(timeout=10)
        return read_facts(path, kind)

    scanner = Scanner(paths, Previews(paths, ffmpeg=lambda: None), now=lambda: NOW, read=slow)
    scanner.request()
    assert reading.wait(timeout=10)
    starts.append(conn.execute("SELECT COUNT(*) FROM scans").fetchone()[0])
    draw(phone / "second.jpg")
    scanner.request()  # while the first reads

    go_on.set()
    scanner.wait(timeout=30)
    scanner.wait(timeout=30)  # and the one after it

    assert starts == [1]
    assert conn.execute("SELECT COUNT(*) FROM scans").fetchone()[0] == 2
    assert set(pictures(conn)) == {"first.jpg", "second.jpg"}
    assert all(row["read_at"] for row in pictures(conn).values())


def test_a_folder_whose_drive_isnt_connected_waits_and_says_so(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    draw(phone / "IMG.jpg")
    add_folder(conn, phone, now=NOW)
    scanned(scanner)
    phone.rename(tmp_path / "Unplugged")

    scanned(scanner)

    status = scanner.status()
    assert status.unavailable == (str(phone),)
    assert status.gone == 0
    assert pictures(conn)["IMG.jpg"]["gone_at"] is None


def test_a_scan_that_stopped_with_mado_says_so_rather_than_running(
    scanner: Scanner, conn: sqlite3.Connection
):
    with conn:
        conn.execute(
            "INSERT INTO scans (started_at, state, stage) VALUES (?, 'running', 'reading')",
            (NOW.isoformat(),),
        )

    assert scanner.status().state == "stopped"


def test_a_picture_open_in_another_app_is_read_by_a_later_scan_not_marked_as_damaged(
    paths: DataPaths, conn: sqlite3.Connection, tmp_path: Path
):
    draw(tmp_path / "Phone" / "Pier.jpg")
    draw(tmp_path / "Phone" / "Sail.jpg")
    add_folder(conn, tmp_path / "Phone", now=NOW)
    held = {"Pier.jpg"}

    def read(path: Path, kind: Kind) -> Facts:
        if path.name in held:
            raise InUseError(f"{path.name} is open in another app, so Mado can't read it.")
        return read_facts(path, kind)

    scanner = Scanner(paths, Previews(paths, ffmpeg=lambda: None), now=lambda: NOW, read=read)
    scanned(scanner)

    found = pictures(conn)
    assert found["Pier.jpg"]["read_at"] is None  # still to read
    assert found["Pier.jpg"]["problem"] is None
    assert found["Sail.jpg"]["read_at"] is not None

    held.clear()
    scanned(scanner)

    assert pictures(conn)["Pier.jpg"]["read_at"] is not None


def test_a_scan_that_left_a_picture_open_in_another_app_looks_again_by_itself(
    paths: DataPaths, conn: sqlite3.Connection, tmp_path: Path
):
    draw(tmp_path / "Phone" / "Pier.jpg")
    add_folder(conn, tmp_path / "Phone", now=NOW)
    held = {"Pier.jpg"}

    def read(path: Path, kind: Kind) -> Facts:
        if path.name in held:
            held.clear()  # closed in the other app soon after
            raise InUseError(f"{path.name} is open in another app, so Mado can't read it.")
        return read_facts(path, kind)

    scanner = Scanner(
        paths, Previews(paths, ffmpeg=lambda: None), now=lambda: NOW, read=read, again_after=0.05
    )
    scanned(scanner)

    for _ in range(100):
        if pictures(conn)["Pier.jpg"]["read_at"] is not None:
            break
        threading.Event().wait(0.05)
    assert pictures(conn)["Pier.jpg"]["read_at"] is not None
    scanner.stop()


def test_an_hdr_photo_is_read_with_its_gain_map_and_an_ordinary_one_without(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    phone.mkdir()
    (phone / "PXL_1203.jpg").write_bytes(ultra_hdr_jpeg())
    (phone / "PXL_1204.jpg").write_bytes(ultra_hdr_jpeg(version="2.0", pieces=("xmp",)))
    draw(phone / "Still lake.jpg")
    add_folder(conn, phone, now=NOW)

    scanned(scanner)

    found = pictures(conn)
    assert found["PXL_1203.jpg"]["hdr"] == 1
    assert found["PXL_1204.jpg"]["hdr"] == 2  # a gain map of a version Mado doesn't know
    assert found["Still lake.jpg"]["hdr"] == 0


def test_pictures_read_before_mado_looked_for_gain_maps_are_looked_at_once(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    phone.mkdir()
    (phone / "PXL_1203.jpg").write_bytes(ultra_hdr_jpeg())
    draw(phone / "beach.png")
    add_folder(conn, phone, now=NOW)
    scanned(scanner)
    with conn:  # as Mado 0.12 left them: read, not looked at for a gain map
        conn.execute("UPDATE pictures SET hdr = NULL")

    scanned(scanner)

    found = pictures(conn)
    assert found["PXL_1203.jpg"]["hdr"] == 1
    assert found["beach.png"]["hdr"] == 0


def test_the_scan_looks_for_gain_maps_in_the_librarys_pictures_alone(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    # A picture opened from outside the library is looked at as its page opens, not by a scan.
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "PXL_1300.jpg").write_bytes(ultra_hdr_jpeg())
    phone = tmp_path / "Phone"
    phone.mkdir()
    draw(phone / "beach.png")
    add_folder(conn, phone, now=NOW)
    open_picture(conn, downloads / "PXL_1300.jpg", now=NOW)
    with conn:  # as Mado 0.12 left them: read, not looked at for a gain map
        conn.execute("UPDATE pictures SET hdr = NULL")

    scanned(scanner)

    rows = {row["name"]: row["hdr"] for row in conn.execute("SELECT name, hdr FROM pictures")}
    assert rows == {"beach.png": 0, "PXL_1300.jpg": None}


# A picture Mado renames is followed by its record: never one picture gone and another found.


def test_a_scan_waits_for_a_rename_so_it_never_sees_one_picture_gone_and_another_found(
    scanner: Scanner, conn: sqlite3.Connection, paths: DataPaths, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    old = draw(holiday / "IMG_4821.JPG")
    add_folder(conn, holiday, now=NOW)
    scanned(scanner)
    (picture,) = [row["id"] for row in conn.execute("SELECT id FROM pictures")]
    new = holiday / "2026-11-14 18.42.07.jpg"
    later = Scanner(paths, Previews(paths, ffmpeg=lambda: None), now=lambda: NOW + timedelta(1))

    with CHANGING:  # as a rename holds it, from its file's move till its record follows
        old.rename(new)
        later.start()
        time.sleep(0.3)  # the scan has begun, and waits at the folder
        with conn:
            follow_file(conn, old, new)
    later.wait(timeout=30)

    status = later.status()
    assert (status.added, status.gone) == (0, 0)
    rows = conn.execute("SELECT id, name, gone_at FROM pictures").fetchall()
    assert [tuple(row) for row in rows] == [(picture, new.name, None)]


def test_a_picture_renamed_while_the_scan_reads_is_read_where_it_went_never_marked_gone(
    paths: DataPaths, conn: sqlite3.Connection, tmp_path: Path
):
    holiday = tmp_path / "Holiday"
    first = draw(holiday / "a.jpg", modified=datetime(2026, 11, 2))  # read first: newest first
    second = draw(holiday / "b.jpg", modified=datetime(2026, 11, 1))
    add_folder(conn, holiday, now=NOW)
    moved = holiday / "2026-11-01 00.00.00.jpg"

    def read(path: Path, kind: Kind) -> Facts:
        if path == first and second.exists():  # Mado renames b.jpg as a.jpg is read
            with CHANGING, closing(db.connect(paths.database)) as other, other:
                second.rename(moved)
                follow_file(other, second, moved)
        return read_facts(path, kind)

    scanned(Scanner(paths, Previews(paths, ffmpeg=lambda: None), now=lambda: NOW, read=read))

    rows = pictures(conn)
    assert set(rows) == {"a.jpg", moved.name}
    assert (rows[moved.name]["gone_at"], rows[moved.name]["read_at"] is not None) == (None, True)
