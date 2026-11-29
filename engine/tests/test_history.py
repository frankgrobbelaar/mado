"""History: lines for pictures made, a week of days at a time, their undo, and clearing it."""

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from mado import history
from mado.history import UndoError
from mado.library import add_folder, find_pictures, folders, follow_file
from mado.moves import rename_together
from mado.quarantine import Quarantine, empty
from tests.drawn import draw

NOW = datetime(2026, 11, 22, 14, 2).astimezone()


def _made(conn: sqlite3.Connection, folder: Path, at: datetime, name: str = "Tide.jpg") -> int:
    original = draw(folder / name)
    result = draw(folder / f"{original.stem} (TV 8K).jpg")
    return history.made(
        conn,
        now=at,
        job_id=None,
        name=original.name,
        made_for="TV 8K",
        original=original,
        result=result,
    )


def test_a_new_picture_can_be_taken_away_and_put_back(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    line = _made(conn, tmp_path / "Phone", NOW)
    made = tmp_path / "Phone" / "Tide (TV 8K).jpg"

    taken = history.undo(conn, quarantine, line, NOW)

    assert not made.exists()
    assert taken.aside is not None
    assert Path(taken.aside).is_file()
    assert taken.undone_at is not None
    back = history.redo(conn, quarantine, line, NOW)
    assert made.is_file()
    assert back.aside is None
    assert back.undone_at is None


def test_a_replaced_original_is_put_back_and_the_made_picture_set_aside(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Phone"
    original = draw(folder / "Old harbour.heic", format="PNG")
    aside = quarantine.set_aside(original, NOW)
    result = draw(folder / "Old harbour.jpg")
    line = history.replaced(
        conn,
        now=NOW,
        job_id=None,
        name=original.name,
        made_for="TV 8K",
        original=original,
        result=result,
        aside=aside,
    )

    done = history.undo(conn, quarantine, line, NOW)

    assert original.is_file()
    assert not result.exists()
    assert done.aside is not None
    assert Path(done.aside).name == "Old harbour.jpg"
    with pytest.raises(UndoError, match="undone already"):
        history.undo(conn, quarantine, line, NOW)


def test_an_original_cleared_out_of_quarantine_cant_be_put_back(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    original = draw(tmp_path / "Pier.jpg")
    aside = quarantine.set_aside(original, NOW)
    line = history.replaced(
        conn,
        now=NOW,
        job_id=None,
        name="Pier.jpg",
        made_for="A4 print",
        original=original,
        result=draw(tmp_path / "Pier (made).jpg"),
        aside=aside,
    )
    with conn:
        conn.execute("UPDATE history SET cleared_at = '2026-12-23T03:00:00+02:00'")

    with pytest.raises(UndoError, match="cleared out of quarantine on 2026-12-23"):
        history.undo(conn, quarantine, line, NOW)


def test_history_comes_a_week_of_days_at_a_time_newest_first(
    conn: sqlite3.Connection, tmp_path: Path
):
    for days in range(9):
        _made(conn, tmp_path / str(days), NOW - timedelta(days=days))

    first = history.page(conn)
    second = history.page(conn, before=first.older)

    assert [line.at[:10] for line in first.entries][:2] == ["2026-11-22", "2026-11-21"]
    assert len({line.at[:10] for line in first.entries}) == 7
    assert first.older == "2026-11-16"
    assert [line.at[:10] for line in second.entries] == ["2026-11-15", "2026-11-14"]
    assert second.older is None


def test_a_search_finds_the_lines_that_name_a_picture(conn: sqlite3.Connection, tmp_path: Path):
    _made(conn, tmp_path / "Phone", NOW, "Harbour at dusk.jpg")
    _made(conn, tmp_path / "Phone", NOW, "Little sail.jpg")

    found = history.page(conn, query="harbour dusk")

    assert [line.name for line in found.entries] == ["Harbour at dusk.jpg"]


def test_clearing_history_forgets_lines_but_keeps_what_can_still_be_put_back(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    old = _made(conn, tmp_path / "Old", NOW - timedelta(days=10))
    waiting = _made(conn, tmp_path / "Waiting", NOW - timedelta(days=10))
    history.undo(conn, quarantine, waiting, NOW - timedelta(days=10))  # its picture waits aside
    _made(conn, tmp_path / "New", NOW)

    assert history.clear(conn, keep=timedelta(days=7), now=NOW) == 1

    left = [row["id"] for row in conn.execute("SELECT id FROM history ORDER BY id")]
    assert old not in left
    assert waiting in left
    assert history.clear(conn, keep=None, now=NOW) == 1  # all but the one still aside


def _size(path: Path) -> tuple[int, int]:
    with Image.open(path) as image:
        return image.size


def _replace(
    conn: sqlite3.Connection,
    quarantine: Quarantine,
    path: Path,
    size: tuple[int, int],
    at: datetime,
    made_for: str = "TV 8K",
) -> int:
    """What saving over a picture does: the picture there set aside, a made one in its place."""
    aside = quarantine.set_aside(path, at)
    draw(path, size=size)
    return history.replaced(
        conn,
        now=at,
        job_id=None,
        name=path.name,
        made_for=made_for,
        original=path,
        result=path,
        aside=aside,
    )


def test_a_picture_replaced_twice_is_put_back_newest_first(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    path = draw(tmp_path / "Dunes.jpg", size=(64, 48))
    first = _replace(conn, quarantine, path, (80, 60), NOW)
    second = _replace(conn, quarantine, path, (96, 72), NOW + timedelta(minutes=5), "Phone")

    with pytest.raises(UndoError, match="newest first"):
        history.undo(conn, quarantine, first, NOW + timedelta(minutes=9))
    assert _size(path) == (96, 72)  # nothing moved

    history.undo(conn, quarantine, second, NOW + timedelta(minutes=10))
    assert _size(path) == (80, 60)
    history.undo(conn, quarantine, first, NOW + timedelta(minutes=11))
    assert _size(path) == (64, 48)  # the true original, in its place


def test_a_new_picture_replaced_since_is_taken_away_only_after_that(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    line = _made(conn, tmp_path, NOW)
    made = tmp_path / "Tide (TV 8K).jpg"
    later = _replace(conn, quarantine, made, (96, 72), NOW + timedelta(minutes=5))

    with pytest.raises(UndoError, match="newest first"):
        history.undo(conn, quarantine, line, NOW + timedelta(minutes=9))
    assert made.is_file()

    history.undo(conn, quarantine, later, NOW + timedelta(minutes=10))
    history.undo(conn, quarantine, line, NOW + timedelta(minutes=11))
    assert not made.exists()


def test_more_sizes_made_from_one_picture_are_each_taken_away_in_any_order(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    original = draw(tmp_path / "Reef.jpg")
    lines: list[int] = []
    for at, made_for in ((NOW, "TV 8K"), (NOW + timedelta(minutes=5), "Phone")):
        result = draw(tmp_path / f"Reef ({made_for}).jpg")
        lines.append(
            history.made(
                conn,
                now=at,
                job_id=None,
                name=original.name,
                made_for=made_for,
                original=original,
                result=result,
            )
        )

    history.undo(conn, quarantine, lines[0], NOW + timedelta(minutes=9))

    assert not (tmp_path / "Reef (TV 8K).jpg").exists()
    assert (tmp_path / "Reef (Phone).jpg").is_file()


def test_a_replaced_original_put_back_can_be_replaced_again(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    path = draw(tmp_path / "Lagoon.png", size=(64, 48))
    line = _replace(conn, quarantine, path, (80, 60), NOW)
    history.undo(conn, quarantine, line, NOW + timedelta(minutes=1))
    assert _size(path) == (64, 48)

    again = history.redo(conn, quarantine, line, NOW + timedelta(minutes=2))

    assert _size(path) == (80, 60)
    assert again.undone_at is None
    assert again.aside is not None
    assert _size(Path(again.aside)) == (64, 48)  # the original, set aside again
    history.undo(conn, quarantine, line, NOW + timedelta(minutes=3))
    assert _size(path) == (64, 48)


def test_an_original_replaced_anew_isnt_replaced_again_by_an_older_line(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    path = draw(tmp_path / "Cove.png", size=(64, 48))
    older = _replace(conn, quarantine, path, (80, 60), NOW)
    history.undo(conn, quarantine, older, NOW + timedelta(minutes=1))
    _replace(conn, quarantine, path, (96, 72), NOW + timedelta(minutes=2), "Phone")

    with pytest.raises(UndoError, match="newest first"):
        history.redo(conn, quarantine, older, NOW + timedelta(minutes=3))
    assert _size(path) == (96, 72)


def test_an_original_emptied_out_by_the_owner_says_so(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    path = draw(tmp_path / "Bay.jpg", size=(64, 48))
    line = _replace(conn, quarantine, path, (80, 60), NOW)
    empty(conn, quarantine, tmp_path.drive, now=NOW + timedelta(days=1))

    with pytest.raises(UndoError, match="You emptied it out of quarantine on 2026-11-23"):
        history.undo(conn, quarantine, line, NOW + timedelta(days=2))


def _set_aside(
    conn: sqlite3.Connection, quarantine: Quarantine, folder: Path, name: str, review: int
) -> tuple[int, Path]:
    """A picture set aside from its group, its line first, as a review does it."""
    picture = draw(folder / name)
    target = quarantine.place(picture, NOW)
    line = history.aside(
        conn,
        now=NOW,
        name=name,
        original=picture,
        kept=folder / "Tide.jpg",
        aside=target,
        size=picture.stat().st_size,
        review_id=review,
    )
    quarantine.set_aside(picture, NOW, to=target)
    return line, picture


def _review(conn: sqlite3.Connection) -> int:
    with conn:
        row = conn.execute(
            "INSERT INTO reviews (at, duplicates, bursts) VALUES (?, 1, 0) RETURNING id",
            (NOW.isoformat(),),
        ).fetchone()
    return row["id"]


def test_a_picture_set_aside_from_its_duplicates_is_put_back_where_it_was(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    line, picture = _set_aside(conn, quarantine, tmp_path / "Phone", "Tide (2).jpg", _review(conn))
    assert not picture.exists()

    back = history.undo(conn, quarantine, line, NOW)

    assert picture.is_file()
    assert (back.undone_at, back.aside) == (NOW.isoformat(timespec="seconds"), None)
    with pytest.raises(UndoError, match="undone already"):
        history.undo(conn, quarantine, line, NOW)
    with pytest.raises(UndoError, match="nothing to put back"):
        history.redo(conn, quarantine, line, NOW)


def test_a_picture_set_aside_cant_go_back_over_another_or_once_its_cleared_out(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    review = _review(conn)
    first, picture = _set_aside(conn, quarantine, tmp_path / "Phone", "Tide (2).jpg", review)
    second, _ = _set_aside(conn, quarantine, tmp_path / "Phone", "Tide (3).jpg", review)
    draw(picture)  # a new picture by that name since

    with pytest.raises(UndoError, match=r"another Tide \(2\).jpg in its place"):
        history.undo(conn, quarantine, first, NOW)
    empty(conn, quarantine, Path(str(tmp_path)).drive or "C:", now=NOW)
    with pytest.raises(UndoError, match="emptied it out of quarantine"):
        history.undo(conn, quarantine, second, NOW)


def test_a_line_whose_picture_never_moved_is_simply_undone(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    picture = draw(tmp_path / "Phone" / "Tide (2).jpg")
    line = history.aside(  # written, then Mado stopped before the move
        conn,
        now=NOW,
        name=picture.name,
        original=picture,
        kept=tmp_path / "Phone" / "Tide.jpg",
        aside=quarantine.place(picture, NOW),
        size=picture.stat().st_size,
        review_id=_review(conn),
    )

    back = history.undo(conn, quarantine, line, NOW)

    assert back.undone_at is not None
    assert picture.is_file()


def test_a_review_is_put_back_whole_saying_why_any_couldnt_be(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    review = _review(conn)
    _, first = _set_aside(conn, quarantine, tmp_path / "Phone", "Tide (2).jpg", review)
    _, second = _set_aside(conn, quarantine, tmp_path / "Phone", "Tide (3).jpg", review)
    draw(second)  # in the way

    done, problems = history.undo_review(conn, quarantine, review, NOW)

    assert done == 1
    assert first.is_file()
    assert len(problems) == 1
    assert problems[0].startswith("Tide (3).jpg: There's another")
    lines = history.of_review(conn, review)
    assert [each.name for each in lines] == ["Tide (3).jpg", "Tide (2).jpg"]
    assert history.clear(conn, keep=None, now=NOW) == 1  # what still waits stays
    assert [each.name for each in history.of_review(conn, review)] == ["Tide (3).jpg"]


def test_a_picture_set_aside_on_a_drive_that_isnt_connected_says_so(
    conn: sqlite3.Connection, quarantine: Quarantine
):
    line = history.aside(
        conn,
        now=NOW,
        name="Pier (2).jpg",
        original=Path(r"Q:\Pictures\Pier (2).jpg"),
        kept=Path(r"Q:\Pictures\Pier.jpg"),
        aside=Path(r"Q:\Mado quarantine\2026-11-22\Pier (2).jpg"),
        size=10,
        review_id=_review(conn),
    )

    with pytest.raises(UndoError, match="Q: isn't connected"):
        history.undo(conn, quarantine, line, NOW)


# A picture renamed by date taken, and putting its name back.

TAKEN_NAME = "2026-11-14 18.42.07"
STAMP = NOW.isoformat(timespec="seconds")


def _change(conn: sqlite3.Connection) -> int:
    with conn:
        row = conn.execute(
            """INSERT INTO changes (kind, at, how, asked, state)
               VALUES ('rename', ?, '{"pattern": "date"}', 1, 'done') RETURNING id""",
            (NOW.isoformat(),),
        ).fetchone()
    return row["id"]


def _in_library(conn: sqlite3.Connection, folder: Path) -> None:
    found = add_folder(conn, folder, now=NOW)
    find_pictures(conn, found, stamp=NOW.isoformat())


def _rename(
    conn: sqlite3.Connection,
    old: Path,
    new: Path,
    sidecars: tuple[tuple[str, str], ...] = (),
    change: int | None = None,
) -> int:
    """A picture renamed as Mado renames one: its line first, saying its files are moving, then
    its files, then its records following it."""
    found = conn.execute("SELECT id FROM pictures WHERE path = ?", (str(old),)).fetchone()
    picture = found["id"] if found is not None else None
    (line,) = history.renaming(
        conn, now=NOW, change_id=change, pictures=[history.Moved(old, new, sidecars, picture)]
    )
    rename_together(
        [(old, new), *((old.parent / before, old.parent / after) for before, after in sidecars)]
    )
    with conn:
        follow_file(conn, old, new)
        history.follow_lines(conn, old, new)
        history.moved(conn, [line])
    return line


def _where(conn: sqlite3.Connection) -> list[str]:
    return [row["name"] for row in conn.execute("SELECT name FROM pictures ORDER BY id")]


def test_a_renamed_picture_gets_its_name_back_with_the_files_beside_it(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    old = draw(folder / "IMG_4821.CR3", format="PNG")
    (folder / "IMG_4821.xmp").write_text("edits", encoding="utf-8")
    _in_library(conn, folder)
    new = folder / f"{TAKEN_NAME}.cr3"
    line = _rename(conn, old, new, (("IMG_4821.xmp", f"{TAKEN_NAME}.xmp"),), _change(conn))
    (picture,) = [row["id"] for row in conn.execute("SELECT id FROM pictures")]

    back = history.undo(conn, quarantine, line, NOW)

    assert sorted(each.name for each in folder.iterdir()) == ["IMG_4821.CR3", "IMG_4821.xmp"]
    assert (folder / "IMG_4821.xmp").read_text(encoding="utf-8") == "edits"
    assert (back.kind, back.undone_at, back.moving) == ("renamed", STAMP, None)
    assert _where(conn) == ["IMG_4821.CR3"]
    assert conn.execute("SELECT id FROM pictures").fetchone()[0] == picture  # the same picture
    with pytest.raises(UndoError, match="undone already"):
        history.undo(conn, quarantine, line, NOW)


def test_a_name_is_never_put_back_over_a_file_that_took_it_since(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    old = draw(folder / "IMG_4821.JPG")
    _in_library(conn, folder)
    new = folder / f"{TAKEN_NAME}.jpg"
    line = _rename(conn, old, new)
    draw(old, size=(32, 24))  # a new picture from the camera, by the old name

    with pytest.raises(UndoError, match=r"A file named IMG_4821.JPG is there now"):
        history.undo(conn, quarantine, line, NOW)

    assert new.is_file()
    with Image.open(old) as theirs:
        assert theirs.size == (32, 24)  # never written over
    found = history.entry(conn, line)
    assert found is not None
    assert found.undone_at is None  # it can be put back once that one moves


def test_a_name_whose_sidecars_old_name_is_taken_stays_whole(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    old = draw(folder / "IMG_7000.HEIC", format="PNG")
    (folder / "IMG_7000.AAE").write_text("edits", encoding="utf-8")
    _in_library(conn, folder)
    new = folder / f"{TAKEN_NAME}.heic"
    line = _rename(conn, old, new, (("IMG_7000.AAE", f"{TAKEN_NAME}.aae"),))
    (folder / "IMG_7000.AAE").write_text("another app's", encoding="utf-8")

    with pytest.raises(UndoError, match=r"A file named IMG_7000.AAE is there now"):
        history.undo(conn, quarantine, line, NOW)

    assert new.is_file()
    assert (folder / f"{TAKEN_NAME}.aae").is_file()


def test_a_pictures_names_are_put_back_newest_first(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    old = draw(folder / "IMG_4821.JPG")
    _in_library(conn, folder)
    middle, last = folder / f"{TAKEN_NAME}.jpg", folder / "20261114_184207.jpg"
    first = _rename(conn, old, middle)
    second = _rename(conn, middle, last)

    with pytest.raises(UndoError, match="renamed again since"):
        history.undo(conn, quarantine, first, NOW)
    history.undo(conn, quarantine, second, NOW)
    history.undo(conn, quarantine, first, NOW)

    assert _where(conn) == ["IMG_4821.JPG"]
    assert old.is_file()


def test_a_picture_open_in_another_app_keeps_its_new_name_and_says_so(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    old = draw(folder / "IMG_4821.JPG")
    (folder / "IMG_4821.xmp").write_text("edits", encoding="utf-8")
    _in_library(conn, folder)
    new = folder / f"{TAKEN_NAME}.jpg"
    line = _rename(conn, old, new, (("IMG_4821.xmp", f"{TAKEN_NAME}.xmp"),))

    with (folder / f"{TAKEN_NAME}.xmp").open("rb"), pytest.raises(UndoError, match="another app"):
        history.undo(conn, quarantine, line, NOW)

    names = sorted(each.name for each in folder.iterdir())
    assert names == [f"{TAKEN_NAME}.jpg", f"{TAKEN_NAME}.xmp"]
    assert _where(conn) == [new.name]
    found = history.entry(conn, line)
    assert found is not None
    assert (found.moving, found.undone_at) == (None, None)


def test_a_renamed_pictures_other_lines_follow_it_so_history_still_finds_it(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    old = draw(folder / "IMG_4821.JPG")
    made = history.made(  # a picture made from it: History knows its family by its path
        conn,
        now=NOW,
        job_id=None,
        name=old.name,
        made_for="TV 8K",
        original=old,
        result=draw(folder / "IMG_4821 (TV 8K).jpg"),
    )
    kept = history.aside(  # it was the one kept of its duplicates
        conn,
        now=NOW,
        name="IMG_4821 (2).JPG",
        original=folder / "IMG_4821 (2).JPG",
        kept=old,
        aside=tmp_path / "Mado quarantine" / "IMG_4821 (2).JPG",
        size=10,
        review_id=_review(conn),
    )
    _in_library(conn, folder)
    new = folder / f"{TAKEN_NAME}.jpg"

    _rename(conn, old, new)

    assert (found := history.entry(conn, made)) is not None
    assert found.original == str(new)
    assert (found := history.entry(conn, kept)) is not None
    assert found.kept == str(new)
    taken = history.undo(conn, quarantine, made, NOW)  # its made picture is still taken away
    assert taken.undone_at is not None


def test_a_made_picture_renamed_can_still_be_taken_away(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    line = _made(conn, folder, NOW, "Tide.jpg")
    _in_library(conn, folder)
    result = folder / "Tide (TV 8K).jpg"
    new = folder / f"{TAKEN_NAME}.jpg"
    _rename(conn, result, new)

    taken = history.undo(conn, quarantine, line, NOW)

    assert not new.exists()
    assert taken.aside is not None
    assert Path(taken.aside).is_file()


def test_a_change_is_put_back_whole_saying_why_any_couldnt_be(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    first, second = draw(folder / "IMG_1.JPG"), draw(folder / "IMG_2.JPG")
    _in_library(conn, folder)
    change = _change(conn)
    _rename(conn, first, folder / f"{TAKEN_NAME}.jpg", change=change)
    _rename(conn, second, folder / f"{TAKEN_NAME}-2.jpg", change=change)
    draw(second)  # in the way

    done, problems = history.undo_change(conn, quarantine, change, NOW)

    assert done == 1
    assert first.is_file()
    assert [each.split(":")[0] for each in problems] == [f"{TAKEN_NAME}-2.jpg"]
    assert [each.name for each in history.of_change(conn, change)] == ["IMG_2.JPG", "IMG_1.JPG"]


# A rename a stop caught halfway, settled by what's on the disk.


def _caught(
    conn: sqlite3.Connection,
    folder: Path,
    sidecars: tuple[tuple[str, str], ...] = (),
) -> tuple[int, Path, Path]:
    """A picture whose line was written and then Mado stopped: its files as the test leaves them."""
    old = draw(folder / "IMG_4821.JPG")
    for before, _after in sidecars:
        (folder / before).write_text(before, encoding="utf-8")
    _in_library(conn, folder)
    new = folder / f"{TAKEN_NAME}.jpg"
    (line,) = history.renaming(
        conn, now=NOW, change_id=None, pictures=[history.Moved(old, new, sidecars)]
    )
    return line, old, new


def test_a_rename_caught_after_its_file_moved_is_finished_with_the_files_beside_it(
    conn: sqlite3.Connection, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    pairs = (
        ("IMG_4821.xmp", f"{TAKEN_NAME}.xmp"),
        ("IMG_4821.AAE", f"{TAKEN_NAME}.aae"),
        ("IMG_4821.dop", f"{TAKEN_NAME}.dop"),
    )
    line, old, new = _caught(conn, folder, pairs)
    old.rename(new)
    (folder / "IMG_4821.xmp").rename(folder / f"{TAKEN_NAME}.xmp")  # the AAE and DOP hadn't gone
    (folder / f"{TAKEN_NAME}.dop").write_text("another file", encoding="utf-8")  # took its name

    assert history.settle(conn, NOW) == 1

    settled = history.entry(conn, line)
    assert settled is not None
    assert (settled.moving, settled.undone_at) == (None, None)
    assert settled.sidecars == pairs[:2]  # what went, exactly
    assert _where(conn) == [new.name]
    assert (folder / f"{TAKEN_NAME}.aae").read_text(encoding="utf-8") == "IMG_4821.AAE"
    assert (folder / "IMG_4821.dop").read_text(encoding="utf-8") == "IMG_4821.dop"
    assert (folder / f"{TAKEN_NAME}.dop").read_text(encoding="utf-8") == "another file"


def test_a_rename_caught_before_its_file_moved_is_forgotten(
    conn: sqlite3.Connection, tmp_path: Path
):
    line, old, _new = _caught(conn, tmp_path / "Holiday")

    history.settle(conn, NOW)

    assert history.entry(conn, line) is None
    assert _where(conn) == [old.name]


def test_a_put_back_caught_after_its_file_moved_is_finished_and_one_before_isnt(
    conn: sqlite3.Connection, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    old = draw(folder / "IMG_4821.JPG")
    other = draw(folder / "IMG_4822.JPG")
    _in_library(conn, folder)
    done = _rename(conn, old, folder / f"{TAKEN_NAME}.jpg")
    halted = _rename(conn, other, folder / f"{TAKEN_NAME}-2.jpg")
    with conn:
        conn.execute("UPDATE history SET moving = 'back'")
    (folder / f"{TAKEN_NAME}.jpg").rename(old)  # this one went back; the other didn't

    history.settle(conn, NOW)

    assert (back := history.entry(conn, done)) is not None
    assert back.undone_at == STAMP
    assert (stayed := history.entry(conn, halted)) is not None
    assert (stayed.undone_at, stayed.moving) == (None, None)
    assert sorted(_where(conn)) == [f"{TAKEN_NAME}-2.jpg", "IMG_4821.JPG"]


def test_a_rename_on_a_drive_that_isnt_connected_waits_to_be_settled(conn: sqlite3.Connection):
    (line,) = history.renaming(
        conn,
        now=NOW,
        change_id=None,
        pictures=[history.Moved(Path(r"Q:\Holiday\IMG_4821.JPG"), Path(r"Q:\Holiday\x.jpg"))],
    )

    assert history.settle(conn, NOW) == 0
    assert (found := history.entry(conn, line)) is not None
    assert found.moving == "forth"


def test_clearing_history_never_forgets_a_line_whose_files_are_moving(
    conn: sqlite3.Connection, tmp_path: Path
):
    line, _old, _new = _caught(conn, tmp_path / "Holiday")

    history.clear(conn, keep=None, now=NOW + timedelta(days=60))

    assert history.entry(conn, line) is not None


# What the review of renaming found: records at a name, the queue, the picture itself, pairs.


def test_a_name_goes_back_past_the_record_of_a_picture_gone_from_it_since(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    old = draw(folder / "IMG_0001.JPG")
    _in_library(conn, folder)
    line = _rename(conn, old, folder / f"{TAKEN_NAME}.jpg")
    draw(old, size=(32, 24))  # the camera's counter came round: a new IMG_0001.JPG, read,
    find_pictures(conn, folders(conn)[0], stamp="later")
    old.unlink()  # then deleted: Mado's record of it stays, gone
    find_pictures(conn, folders(conn)[0], stamp="later still")

    history.undo(conn, quarantine, line, NOW)

    rows = conn.execute("SELECT name, gone_at FROM pictures ORDER BY id").fetchall()
    assert [tuple(row) for row in rows] == [("IMG_0001.JPG", None)]  # the gone record let go
    assert old.is_file()


def test_a_name_kept_for_a_picture_set_aside_isnt_given_back(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    old = draw(folder / "IMG_0001.JPG")
    _in_library(conn, folder)
    line = _rename(conn, old, folder / f"{TAKEN_NAME}.jpg")
    draw(old, size=(32, 24))
    find_pictures(conn, folders(conn)[0], stamp="later")
    history.aside(  # the new IMG_0001.JPG set aside from its duplicates: it comes back there
        conn,
        now=NOW,
        name=old.name,
        original=old,
        kept=folder / f"{TAKEN_NAME}.jpg",
        aside=quarantine.place(old, NOW),
        size=10,
        review_id=_review(conn),
    )
    quarantine.set_aside(old, NOW)
    with conn:
        conn.execute("UPDATE pictures SET gone_at = 'x' WHERE name = 'IMG_0001.JPG'")

    with pytest.raises(UndoError, match="set aside"):
        history.undo(conn, quarantine, line, NOW)

    assert (folder / f"{TAKEN_NAME}.jpg").is_file()


def test_a_name_isnt_put_back_on_a_picture_the_queue_is_making(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    old = draw(folder / "IMG_4821.JPG")
    _in_library(conn, folder)
    new = folder / f"{TAKEN_NAME}.jpg"
    line = _rename(conn, old, new)
    with conn:
        conn.execute(
            """INSERT INTO jobs (kind, picture_id, source, recipe, state, queued_at)
               SELECT 'make', id, path, '{}', 'queued', 'x' FROM pictures"""
        )

    with pytest.raises(UndoError, match="waiting in the queue"):
        history.undo(conn, quarantine, line, NOW)

    assert new.is_file()


def test_a_name_is_put_back_only_on_the_picture_mado_renamed(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    old = draw(folder / "IMG_4821.JPG")
    _in_library(conn, folder)
    new = folder / f"{TAKEN_NAME}.jpg"
    line = _rename(conn, old, new)
    new.unlink()  # deleted, and Mado saw it go
    find_pictures(conn, folders(conn)[0], stamp="2026-11-23T10:00:00+00:00")
    draw(new, size=(32, 24))  # another picture took the name since
    find_pictures(conn, folders(conn)[0], stamp="2026-11-23T11:00:00+00:00")

    with pytest.raises(UndoError, match="isn't the picture Mado renamed"):
        history.undo(conn, quarantine, line, NOW)

    assert new.is_file()
    assert not old.exists()


def test_a_pair_a_stop_caught_halfway_is_finished_together(
    conn: sqlite3.Connection, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    raw = draw(folder / "IMG_4821.CR3", format="PNG")
    jpeg = draw(folder / "IMG_4821.JPG")
    _in_library(conn, folder)
    ids = {row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM pictures")}
    new_raw, new_jpeg = folder / f"{TAKEN_NAME}.cr3", folder / f"{TAKEN_NAME}.jpg"
    history.renaming(
        conn,
        now=NOW,
        change_id=None,
        pictures=[
            history.Moved(raw, new_raw, (), ids["IMG_4821.CR3"]),
            history.Moved(jpeg, new_jpeg, (), ids["IMG_4821.JPG"]),
        ],
    )
    raw.rename(new_raw)  # then the power went, before the JPEG's turn

    history.settle(conn, NOW)

    assert sorted(_where(conn)) == [new_raw.name, new_jpeg.name]
    assert new_jpeg.is_file()
    assert all(each.moving is None for each in history.page(conn).entries)


def test_settling_a_line_whose_record_cant_follow_leaves_it_to_try_again(
    conn: sqlite3.Connection, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    line, old, new = _caught(conn, folder)
    old.rename(new)
    with conn:  # a record holds the new name, as no record should: following it fails
        conn.execute(
            """INSERT INTO pictures (folder_id, path, dir, name, size, modified, found_at,
                                     seen_at, taken_at, taken_from)
               VALUES (1, ?, '', ?, 1, 1, 'x', 'x', 'x', 'file')""",
            (str(new), new.name),
        )

    assert history.settle(conn, NOW) == 0  # never raised: a scan after it still runs

    found = history.entry(conn, line)
    assert found is not None
    assert found.moving == "forth"


# What the second review of renaming found.


def test_a_name_goes_back_to_the_picture_though_its_record_was_found_again_since(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    old = draw(folder / "IMG_4821.JPG")
    _in_library(conn, folder)
    new = folder / f"{TAKEN_NAME}.jpg"
    line = _rename(conn, old, new)
    aside = tmp_path / "Aside.jpg"
    new.rename(aside)  # set aside from its duplicates, and Mado saw it go
    find_pictures(conn, folders(conn)[0], stamp="2026-11-23T10:00:00+00:00")
    aside.rename(new)  # put back, and found again
    find_pictures(conn, folders(conn)[0], stamp="2026-11-23T11:00:00+00:00")
    with conn:
        conn.execute("UPDATE pictures SET found_at = '2026-11-23T11:00:00+00:00'")

    history.undo(conn, quarantine, line, NOW)

    assert old.is_file()
    assert not new.exists()


def test_a_name_goes_back_after_its_folder_left_the_library_and_came_back(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    old = draw(folder / "IMG_4821.JPG")
    _in_library(conn, folder)
    new = folder / f"{TAKEN_NAME}.jpg"
    line = _rename(conn, old, new)
    with conn:  # the folder taken out of the library, then added again: a new record
        conn.execute("DELETE FROM pictures")
        conn.execute("DELETE FROM folders")
    found = add_folder(conn, folder, now=NOW)
    find_pictures(conn, found, stamp="2026-11-23T11:00:00+00:00")

    history.undo(conn, quarantine, line, NOW)

    assert old.is_file()
    assert _where(conn) == ["IMG_4821.JPG"]


def _pair(conn: sqlite3.Connection, folder: Path) -> tuple[int, int, int]:
    """A RAW and its JPEG renamed together, as one change: its number, and the two lines."""
    raw = draw(folder / "IMG_4821.CR3", format="PNG")
    jpeg = draw(folder / "IMG_4821.JPG")
    (folder / "IMG_4821.xmp").write_text("edits", encoding="utf-8")
    _in_library(conn, folder)
    change = _change(conn)
    raw_line = _rename(
        conn, raw, folder / f"{TAKEN_NAME}.cr3", (("IMG_4821.xmp", f"{TAKEN_NAME}.xmp"),), change
    )
    jpeg_line = _rename(conn, jpeg, folder / f"{TAKEN_NAME}.jpg", change=change)
    return change, raw_line, jpeg_line


def test_putting_back_one_of_a_raw_and_its_jpeg_puts_back_both(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    _change_id, raw_line, jpeg_line = _pair(conn, folder)

    history.undo(conn, quarantine, jpeg_line, NOW)

    assert sorted(each.name for each in folder.iterdir()) == [
        "IMG_4821.CR3",
        "IMG_4821.JPG",
        "IMG_4821.xmp",
    ]
    for line in (raw_line, jpeg_line):
        found = history.entry(conn, line)
        assert found is not None
        assert found.undone_at == STAMP


def test_a_raw_and_its_jpeg_keep_their_new_name_together_when_one_cant_go_back(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    change, raw_line, _jpeg_line = _pair(conn, folder)
    draw(folder / "IMG_4821.JPG", size=(32, 24))  # another file took the JPEG's old name

    done, problems = history.undo_change(conn, quarantine, change, NOW)

    assert done == 0
    assert len(problems) == 1
    assert "A file named IMG_4821.JPG is there now" in problems[0]
    assert (folder / f"{TAKEN_NAME}.cr3").is_file()  # the RAW kept its new name with it
    found = history.entry(conn, raw_line)
    assert found is not None
    assert found.undone_at is None


def test_a_whole_renaming_put_back_counts_each_picture_of_a_pair(
    conn: sqlite3.Connection, quarantine: Quarantine, tmp_path: Path
):
    folder = tmp_path / "Holiday"
    change, _raw_line, _jpeg_line = _pair(conn, folder)

    assert history.undo_change(conn, quarantine, change, NOW) == (2, [])
