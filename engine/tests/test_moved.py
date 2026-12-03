"""A picture moved or renamed in File Explorer stays the same picture: in the scan that sees it,
what's new is matched to what went by what a move or a rename keeps (the size, the time to the
nanosecond, and the name when only the folder changed), one to one, and the record follows its
file with all that's its own, nothing about it made again. A copy leaves its original where it
is, so a copy is never taken for it."""

import itertools
import os
import shutil
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

if sys.platform == "win32":
    import _winapi

from mado import favourites, history
from mado.config import DataPaths
from mado.library import Scope, add_folder
from mado.previews import Previews
from mado.scan import Scanner
from tests.drawn import draw

NOW = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)


@pytest.fixture
def scanner(paths: DataPaths, conn: sqlite3.Connection) -> Scanner:
    moments = (NOW + timedelta(minutes=each) for each in itertools.count())
    return Scanner(paths, Previews(paths, ffmpeg=lambda: None), now=lambda: next(moments))


def scan(scanner: Scanner, where: list[Scope] | None = None) -> None:
    scanner.request(where)
    scanner.wait(timeout=30)


def record(conn: sqlite3.Connection, path: Path) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM pictures WHERE path = ?", (str(path),)).fetchone()
    assert row is not None, f"no record of {path}"
    return row


def hang_on(conn: sqlite3.Connection, picture: int, path: Path) -> None:
    """All that can be a picture's own, as the owner and Mado's readers give it: a heart, a
    caption and the owner's own words, a face of someone named, what search read, its print
    among duplicates, a choice to keep it and a "not the same", a line of History naming it, what
    a watch folder took of it, the owner's wallpaper, the studio's choice, a job waiting."""
    row = record(conn, path)
    size, modified = row["size"], row["modified"]
    other = conn.execute("SELECT id FROM pictures WHERE id <> ? LIMIT 1", (picture,)).fetchone()
    favourites.set_favourite(conn, picture, True, NOW)
    with conn:
        conn.execute(
            """INSERT INTO captions (picture_id, size, modified, short, read_at, own, own_size,
                                     own_modified, own_at)
               VALUES (?, ?, ?, 'a harbour at dusk', 'x', 'Our harbour', ?, ?, 'x')""",
            (picture, size, modified, size, modified),
        )
        person = conn.execute(
            "INSERT INTO people (name, made_at) VALUES ('Ana', 'x') RETURNING id"
        ).fetchone()["id"]
        conn.execute(
            """INSERT INTO faces (key, picture_id, x, y, w, h, points, score, person_id, placed)
               VALUES (7, ?, 0.4, 0.3, 0.1, 0.1, '[]', 0.97, ?, 1)""",
            (picture, person),
        )
        conn.execute(
            """INSERT INTO faces_read (picture_id, size, modified, small, edge, turned, at)
               VALUES (?, ?, ?, 0, 0, 0, 'x')""",
            (picture, size, modified),
        )
        conn.execute(
            """INSERT INTO words_read (picture_id, size, modified, reader, lines, at)
               VALUES (?, ?, ?, 'best', 1, 'x')""",
            (picture, size, modified),
        )
        conn.execute(
            "INSERT INTO prints (picture_id, size, modified, hash, at) VALUES (?, ?, ?, 5, 'x')",
            (picture, size, modified),
        )
        conn.execute(
            "INSERT INTO choices (picture_id, keep, size, modified, at) VALUES (?, 1, ?, ?, 'x')",
            (picture, size, modified),
        )
        first, second = sorted((picture, other["id"]))
        conn.execute(
            "INSERT INTO not_same (first, second, versions, at) VALUES (?, ?, 'a b', 'x')",
            (first, second),
        )
        recipe = conn.execute(
            """INSERT INTO recipes (name, steps, saving, added_at)
               VALUES ('To TV', '[]', '{}', 'x') RETURNING id"""
        ).fetchone()["id"]
        watch = conn.execute(
            """INSERT INTO watch_folders (path, recipe_id, results, added_at, since)
               VALUES (?, ?, 'Done', 'x', 'x') RETURNING id""",
            (str(path.parent), recipe),
        ).fetchone()["id"]
        conn.execute(
            """INSERT INTO watched (watch_id, path, size, modified, taken, at)
               VALUES (?, ?, ?, ?, 1, 'x')""",
            (watch, str(path), size, modified),
        )
        conn.execute(
            "INSERT INTO desktop_yours (monitor, name, path, at) VALUES ('m', '24G4', ?, 'x')",
            (str(path),),
        )
        conn.execute(
            "INSERT INTO studio_pictures (monitor, picture_id, at) VALUES ('m', ?, 'x')",
            (picture,),
        )
        conn.execute(
            """INSERT INTO jobs (kind, picture_id, source, recipe, state, queued_at, position)
               VALUES ('make', ?, ?, '{}', 'queued', 'x', 1)""",
            (picture, str(path)),
        )
    history.made(
        conn,
        now=NOW,
        job_id=None,
        name=path.name,
        made_for="TV 8K",
        original=path,
        result=path.with_name("Made for the TV.jpg"),
    )


def still_hangs_on(conn: sqlite3.Connection, picture: int, path: Path) -> None:
    """All that `hang_on` gave the picture is still its own, where its file is now."""
    assert favourites.is_favourite(conn, picture)
    caption = conn.execute(
        "SELECT own, short FROM captions WHERE picture_id = ?", (picture,)
    ).fetchone()
    assert (caption["own"], caption["short"]) == ("Our harbour", "a harbour at dusk")
    for table in ("faces", "faces_read", "words_read", "prints", "choices", "studio_pictures"):
        found = conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE picture_id = ?",  # noqa: S608 - known tables
            (picture,),
        ).fetchone()[0]
        assert found == 1, table
    assert conn.execute("SELECT COUNT(*) FROM not_same").fetchone()[0] == 1
    (line,) = history.page(conn).entries
    assert line.original == str(path)
    assert conn.execute("SELECT path FROM watched").fetchone()["path"] == str(path)
    assert conn.execute("SELECT path FROM desktop_yours").fetchone()["path"] == str(path)
    assert conn.execute("SELECT source FROM jobs").fetchone()["source"] == str(path)


def test_a_picture_renamed_in_file_explorer_keeps_its_number_and_all_thats_its_own(
    scanner: Scanner, conn: sqlite3.Connection, paths: DataPaths, tmp_path: Path
):
    phone = tmp_path / "Phone"
    picture = draw(phone / "IMG_2041.jpg")
    draw(phone / "IMG_2042.jpg", size=(80, 60))
    add_folder(conn, phone, now=NOW)
    scan(scanner)
    before = record(conn, picture)
    hang_on(conn, before["id"], picture)
    thumbnails = sorted(paths.cache.rglob("*-thumbnail.webp"))

    renamed = picture.rename(phone / "Harbour at dusk.jpg")
    scan(scanner, [Scope(phone, recursive=False)])  # as the watcher asks, where it happened

    after = record(conn, renamed)
    assert after["id"] == before["id"]
    assert (after["name"], after["gone_at"]) == ("Harbour at dusk.jpg", None)
    assert (after["read_at"], after["found_at"]) == (before["read_at"], before["found_at"])
    assert conn.execute("SELECT COUNT(*) FROM pictures").fetchone()[0] == 2
    still_hangs_on(conn, before["id"], renamed)
    # Nothing about it was read or made again: its thumbnail is the one it had.
    assert sorted(paths.cache.rglob("*-thumbnail.webp")) == thumbnails
    status = scanner.status()
    assert (status.added, status.gone) == (0, 0)


@pytest.mark.parametrize("full", [True, False], ids=["full scan", "where it happened"])
def test_a_picture_moved_to_another_folder_or_library_folder_keeps_its_record(
    full: bool, scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    phone, camera = tmp_path / "Phone", tmp_path / "Camera"
    first = draw(phone / "IMG_2041.jpg")
    second = draw(phone / "IMG_2042.jpg", size=(80, 60))
    draw(camera / "DSC_0001.jpg", size=(96, 72))
    phone_folder = add_folder(conn, phone, now=NOW)
    camera_folder = add_folder(conn, camera, now=NOW)
    scan(scanner)
    ids = {path.name: record(conn, path)["id"] for path in (first, second)}

    trip = phone / "Trip"
    trip.mkdir()
    into_trip = first.rename(trip / first.name)
    into_camera = second.rename(camera / second.name)
    asked = [Scope(phone, recursive=False), Scope(trip), Scope(camera, recursive=False)]
    scan(scanner, None if full else asked)

    moved = record(conn, into_trip)
    assert (moved["id"], moved["folder_id"], moved["dir"]) == (
        ids["IMG_2041.jpg"],
        phone_folder.id,
        "Trip",
    )
    across = record(conn, into_camera)
    assert (across["id"], across["folder_id"], across["dir"]) == (
        ids["IMG_2042.jpg"],
        camera_folder.id,
        "",
    )
    assert conn.execute("SELECT COUNT(*) FROM pictures").fetchone()[0] == 3
    gone = conn.execute("SELECT COUNT(*) FROM pictures WHERE gone_at IS NOT NULL").fetchone()[0]
    assert gone == 0


def test_a_folder_renamed_keeps_every_picture_in_it(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    trip = phone / "Trip"
    pictures = [draw(trip / f"IMG_20{40 + n}.jpg", size=(64 + n, 48)) for n in range(5)]
    draw(trip / "Day 2" / "IMG_2050.jpg", size=(90, 60))
    add_folder(conn, phone, now=NOW)
    scan(scanner)
    before = {row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM pictures")}

    holiday = trip.rename(phone / "Holiday")
    scan(scanner, [Scope(trip), Scope(holiday)])  # as Windows tells of it: a folder renamed

    after = {
        row["name"]: (row["id"], row["dir"], row["gone_at"])
        for row in conn.execute("SELECT id, name, dir, gone_at FROM pictures")
    }
    assert after == {
        name: (number, "Holiday/Day 2" if name == "IMG_2050.jpg" else "Holiday", None)
        for name, number in before.items()
    }
    assert len(pictures) == 5


def test_a_copy_is_never_taken_for_its_original(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    picture = draw(phone / "IMG_2041.jpg")
    add_folder(conn, phone, now=NOW)
    scan(scanner)
    original = record(conn, picture)["id"]

    copy = phone / "Kept" / "IMG_2041.jpg"
    copy.parent.mkdir()
    shutil.copy2(picture, copy)  # its size and time, as File Explorer's copy keeps them
    scan(scanner, [Scope(phone, recursive=False), Scope(copy.parent)])

    assert record(conn, picture)["id"] == original
    assert record(conn, copy)["id"] != original
    assert record(conn, picture)["gone_at"] is None


def test_copies_renamed_at_once_are_never_taken_for_one_another(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    # Two copies of one picture, alike to the byte and the nanosecond, both renamed: nothing says
    # which is which, so neither record goes to the other's file.
    phone = tmp_path / "Phone"
    first = draw(phone / "IMG_2041.jpg")
    second = phone / "IMG_2041 - Copy.jpg"
    shutil.copy2(first, second)
    add_folder(conn, phone, now=NOW)
    scan(scanner)
    before = {record(conn, first)["id"], record(conn, second)["id"]}

    first.rename(phone / "Beach.jpg")
    second.rename(phone / "Beach (2).jpg")
    scan(scanner, [Scope(phone, recursive=False)])

    now = {record(conn, phone / "Beach.jpg")["id"], record(conn, phone / "Beach (2).jpg")["id"]}
    assert now.isdisjoint(before)
    assert (
        conn.execute("SELECT COUNT(*) FROM pictures WHERE gone_at IS NOT NULL").fetchone()[0] == 2
    )


def test_a_folder_deleted_or_moved_out_of_the_library_takes_its_pictures_with_it(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    draw(phone / "Trip" / "IMG_2041.jpg")
    draw(phone / "Trip" / "Day 2" / "IMG_2042.jpg", size=(80, 60))
    kept = draw(phone / "IMG_2043.jpg", size=(96, 72))
    add_folder(conn, phone, now=NOW)
    scan(scanner)

    shutil.move(phone / "Trip", tmp_path / "Elsewhere")
    scan(scanner, [Scope(phone / "Trip")])  # as Windows tells of it: a path gone

    gone = conn.execute("SELECT name FROM pictures WHERE gone_at IS NOT NULL ORDER BY name")
    assert [row["name"] for row in gone] == ["IMG_2041.jpg", "IMG_2042.jpg"]
    assert record(conn, kept)["gone_at"] is None
    assert scanner.status().gone == 2


@pytest.mark.parametrize("went_first", [True, False], ids=["gone first", "found first"])
def test_a_move_seen_by_two_scans_one_after_the_other_keeps_its_record(
    went_first: bool, paths: DataPaths, conn: sqlite3.Connection, tmp_path: Path
):
    # Two quick moves, the second while the first's scan runs: one scan sees the picture gone
    # from where it was, the next sees it where it went (or the other way round).
    phone, camera = tmp_path / "Phone", tmp_path / "Camera"
    picture = draw(phone / "IMG_2041.jpg")
    draw(camera / "DSC_0001.jpg", size=(96, 72))
    add_folder(conn, phone, now=NOW)
    add_folder(conn, camera, now=NOW)
    clock = [0.0]
    moments = (NOW + timedelta(minutes=each) for each in itertools.count())
    scanner = Scanner(
        paths,
        Previews(paths, ffmpeg=lambda: None),
        now=lambda: next(moments),
        clock=lambda: clock[0],
    )
    scan(scanner)
    number = record(conn, picture)["id"]
    favourites.set_favourite(conn, number, True, NOW)

    moved = picture.rename(camera / picture.name)
    first, second = Scope(phone, recursive=False), Scope(camera, recursive=False)
    scan(scanner, [first if went_first else second])
    clock[0] += 5
    scan(scanner, [second if went_first else first])

    assert record(conn, moved)["id"] == number
    assert record(conn, moved)["gone_at"] is None
    assert favourites.is_favourite(conn, number)
    assert conn.execute("SELECT COUNT(*) FROM pictures").fetchone()[0] == 2


def test_a_picture_gone_a_while_before_one_like_it_turns_up_isnt_taken_for_it(
    paths: DataPaths, conn: sqlite3.Connection, tmp_path: Path
):
    phone, camera = tmp_path / "Phone", tmp_path / "Camera"
    picture = draw(phone / "IMG_2041.jpg")
    camera.mkdir()
    add_folder(conn, phone, now=NOW)
    add_folder(conn, camera, now=NOW)
    clock = [0.0]
    moments = (NOW + timedelta(minutes=each) for each in itertools.count())
    scanner = Scanner(
        paths,
        Previews(paths, ffmpeg=lambda: None),
        now=lambda: next(moments),
        clock=lambda: clock[0],
    )
    scan(scanner)
    number = record(conn, picture)["id"]

    kept = tmp_path / "Kept.jpg"
    picture.rename(kept)  # deleted, as far as the library can tell
    scan(scanner, [Scope(phone, recursive=False)])
    clock[0] += 3600  # an hour on, the same file comes back in another folder
    back = kept.rename(camera / picture.name)
    scan(scanner, [Scope(camera, recursive=False)])

    assert record(conn, back)["id"] != number  # a new picture: what went an hour ago stays gone


def test_a_record_made_lately_that_the_owner_gave_something_is_never_let_go_for_another(
    paths: DataPaths, conn: sqlite3.Connection, tmp_path: Path
):
    phone, camera = tmp_path / "Phone", tmp_path / "Camera"
    picture = draw(phone / "IMG_2041.jpg")
    camera.mkdir()
    add_folder(conn, phone, now=NOW)
    add_folder(conn, camera, now=NOW)
    clock = [0.0]
    moments = (NOW + timedelta(minutes=each) for each in itertools.count())
    scanner = Scanner(
        paths,
        Previews(paths, ffmpeg=lambda: None),
        now=lambda: next(moments),
        clock=lambda: clock[0],
    )
    scan(scanner)
    old = record(conn, picture)["id"]

    moved = picture.rename(camera / picture.name)
    scan(scanner, [Scope(camera, recursive=False)])  # found where it went first
    found = record(conn, moved)["id"]
    favourites.set_favourite(conn, found, True, NOW)  # and given a heart there straight away
    clock[0] += 5
    scan(scanner, [Scope(phone, recursive=False)])

    assert record(conn, moved)["id"] == found  # the heart's picture stays as the owner left it
    assert favourites.is_favourite(conn, found)
    assert conn.execute("SELECT gone_at FROM pictures WHERE id = ?", (old,)).fetchone()[0]


def test_a_picture_deleted_is_never_taken_for_one_like_it_that_was_there_beside_it(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    # Two pictures alike to the byte and the nanosecond (copies, or written in one tick), both
    # found by one scan: one moved, then deleted, within the minute. The other was there beside
    # it all along, so it's never the one deleted, moved there.
    phone = tmp_path / "Phone"
    dunes = draw(phone / "Warm dunes.jpg")
    market = phone / "Night market.jpg"
    shutil.copyfile(dunes, market)
    alike = dunes.stat().st_mtime_ns
    os.utime(market, ns=(alike, alike))
    add_folder(conn, phone, now=NOW)
    scan(scanner)
    number, other = record(conn, dunes)["id"], record(conn, market)["id"]

    (phone / "Trip").mkdir()
    moved = dunes.rename(phone / "Trip" / dunes.name)
    scan(scanner)
    assert record(conn, moved)["id"] == number
    moved.unlink()
    scan(scanner)

    assert record(conn, market)["id"] == other
    assert record(conn, market)["gone_at"] is None
    assert conn.execute("SELECT gone_at FROM pictures WHERE id = ?", (number,)).fetchone()[0]


def test_of_two_pictures_alike_found_together_the_one_left_keeps_its_own_record(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    # Two pictures alike to the byte and the nanosecond (a camera's uncompressed frames of one
    # second), found by one scan: one deleted within the minute is never the other, moved.
    phone = tmp_path / "Phone"
    first = draw(phone / "_MG_0041.jpg")
    second = phone / "_MG_0042.jpg"
    shutil.copyfile(first, second)
    alike = first.stat().st_mtime_ns
    os.utime(second, ns=(alike, alike))
    add_folder(conn, phone, now=NOW)
    scan(scanner)
    number, other = record(conn, first)["id"], record(conn, second)["id"]

    first.unlink()
    scan(scanner)

    assert record(conn, second)["id"] == other
    assert record(conn, second)["gone_at"] is None
    assert conn.execute("SELECT gone_at FROM pictures WHERE id = ?", (number,)).fetchone()[0]


def test_a_folder_mado_cant_look_in_keeps_its_pictures(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    phone = tmp_path / "Phone"
    picture = draw(phone / "Trip" / "IMG_2041.jpg")
    add_folder(conn, phone, now=NOW)
    scan(scanner)
    stat = Path.stat

    def refused(self: Path, *, follow_symlinks: bool = True) -> object:
        if "Trip" in self.parts:
            raise PermissionError(13, "Access is denied", str(self))
        return stat(self, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", refused)  # its permissions changed, or a drive slow to answer
    scan(scanner, [Scope(phone / "Trip")])
    scan(scanner, [Scope(phone, recursive=False)])
    monkeypatch.undo()

    assert record(conn, picture)["gone_at"] is None


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows' own")
def test_a_link_into_the_library_is_never_walked_as_a_whole_walk_never_follows_one(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    draw(phone / "IMG_2041.jpg")
    add_folder(conn, phone, now=NOW)
    scan(scanner)

    _winapi.CreateJunction(str(phone), str(phone / "Again"))  # a junction back to itself
    scan(scanner, [Scope(phone / "Again")])  # as Windows tells of it: a folder made

    assert [row["name"] for row in conn.execute("SELECT name FROM pictures")] == ["IMG_2041.jpg"]


def test_a_folder_named_like_a_picture_deleted_takes_its_pictures_with_it(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    inside = draw(phone / "Holiday.png" / "IMG_2041.jpg")
    add_folder(conn, phone, now=NOW)
    scan(scanner)

    shutil.rmtree(phone / "Holiday.png")
    scan(scanner, [Scope(phone, recursive=False)])  # as a deleted "picture" is told of

    assert record(conn, inside)["gone_at"] is not None


def test_a_picture_renamed_only_in_its_case_keeps_its_record_and_takes_its_new_name(
    scanner: Scanner, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    ascii_ = draw(phone / "IMG_2041.jpg")
    other = draw(phone / "Ärger.jpg", size=(80, 60))  # a letter SQLite doesn't fold
    add_folder(conn, phone, now=NOW)
    scan(scanner)
    ids = {record(conn, ascii_)["id"], record(conn, other)["id"]}

    ascii_.rename(phone / "img_2041.jpg")
    other.rename(phone / "ärger.jpg")
    scan(scanner, [Scope(phone, recursive=False)])

    rows = conn.execute("SELECT id, name, path, gone_at FROM pictures ORDER BY id").fetchall()
    assert {row["id"] for row in rows} == ids  # no record new, none gone
    assert sorted((row["name"], row["gone_at"]) for row in rows) == [
        ("img_2041.jpg", None),
        ("ärger.jpg", None),
    ]
    assert sorted(Path(row["path"]).name for row in rows) == ["img_2041.jpg", "ärger.jpg"]
