"""How library folders may sit together, where a picture sits in one, a scan's pace, and the
pictures a scan finds moved or renamed."""

from datetime import UTC, datetime
from pathlib import PureWindowsPath

from mado.core.library import (
    Covered,
    Holds,
    Seen,
    fits,
    holding,
    inner_folder,
    moves,
    narrowed,
    time_left,
)

D = PureWindowsPath(r"D:\Pictures\Phone")
E = PureWindowsPath(r"E:\Scans")


def test_a_scan_looks_only_where_things_changed_in_the_library():
    asked = [
        (D / "2026" / "Trip", False),  # a picture added or gone in it
        (D / "2026" / "Trip", False),  # told twice
        (E / "Old" / "Box 3", True),  # a folder moved in
        (PureWindowsPath(r"D:\Elsewhere"), True),  # not the library's
        (D / "Mado quarantine" / "2026-12-03", False),  # nor what a scan never looks in
    ]

    assert narrowed(asked, [D, E]) == [
        (D, D / "2026" / "Trip", False),
        (E, E / "Old" / "Box 3", True),
    ]


def test_a_folder_looked_through_covers_what_changed_inside_it():
    asked = [
        (D / "2026" / "Trip", False),
        (D / "2026", True),
        (D / "2026" / "Trip" / "Day 2", True),
        (D / "2025", False),
        (D, True),  # the whole of it: everything else in it is covered
        (E / "Box", False),
    ]

    assert narrowed(asked, [D, E]) == [(D, D, True), (E, E / "Box", False)]


def test_a_folder_renamed_only_in_its_case_is_looked_through_as_its_written_now():
    asked = [(D / "Trip", True), (D / "trip", True)]  # where it was, then where it went

    assert narrowed(asked, [D]) == [(D, D / "trip", True)]
    assert str(narrowed(asked, [D])[0][1]) == r"D:\Pictures\Phone\trip"


def test_a_library_folder_is_looked_through_as_it_was_asked():
    assert narrowed([(D, False)], [D]) == [(D, D, False)]
    assert narrowed([(PureWindowsPath(r"d:\pictures\phone\TRIP"), False)], [D]) == [
        (D, PureWindowsPath(r"d:\pictures\phone\TRIP"), False)
    ]


def seen(number: int, path: str, size: int = 2_048_000, modified: int = 1_763_000_000_123_456_700):
    return Seen(number, D / path, size, modified)


def test_a_picture_renamed_or_moved_is_the_file_gone_with_its_size_and_time():
    gone = [seen(1, "IMG_2041.jpg"), seen(2, "IMG_2042.jpg", size=3_100_000)]
    found = [seen(7, "Beach.jpg"), seen(8, r"Trip\IMG_2042.jpg", size=3_100_000)]

    assert moves(gone, found) == [(1, 7), (2, 8)]


def test_a_new_picture_of_another_size_or_time_is_never_one_that_went():
    gone = [seen(1, "IMG_2041.jpg")]

    assert moves(gone, [seen(7, "IMG_2041.jpg", size=2_048_001)]) == []
    # To the nanosecond, as Windows keeps it through a move or a rename.
    assert moves(gone, [seen(7, "IMG_2041.jpg", modified=1_763_000_000_123_456_800)]) == []


def test_copies_sharing_a_size_and_time_are_told_apart_by_their_names_or_not_at_all():
    # Two copies of one picture, each moved into a folder of its own: the name tells which.
    gone = [seen(1, "IMG_2041.jpg"), seen(2, "IMG_2041 - Copy.jpg")]
    found = [seen(7, r"Kept\IMG_2041 - Copy.jpg"), seen(8, r"Kept\IMG_2041.jpg")]
    assert moves(gone, found) == [(1, 8), (2, 7)]
    # Both renamed: nothing says which is which, so neither is taken for the other.
    found = [seen(7, "Beach.jpg"), seen(8, "Beach (2).jpg")]
    assert moves(gone, found) == []
    # One went and two came in its place (copied twice, the first deleted): one to one only.
    assert moves([seen(1, "IMG_2041.jpg")], [seen(7, "A.jpg"), seen(8, "B.jpg")]) == []
    assert moves([seen(1, "IMG_2041.jpg")], [seen(7, r"A\IMG_2041.jpg"), seen(8, "B.jpg")]) == [
        (1, 7)
    ]


def test_a_file_found_before_one_gone_was_last_seen_is_never_it_moved():
    # It was there beside it then: another file, however alike (a copy, or a picture written in
    # the same tick, the same size).
    before, last_seen, after = (
        datetime(2026, 12, 3, 10, minute, tzinfo=UTC) for minute in (0, 1, 2)
    )
    gone = [Seen(1, D / "Warm dunes.jpg", 1081, 7, at=last_seen)]
    beside = Seen(7, D / "Night market.jpg", 1081, 7, at=before)
    moved = Seen(8, D / r"Trip\Warm dunes.jpg", 1081, 7, at=after)

    assert moves(gone, [beside]) == []
    assert moves(gone, [beside, moved]) == [(1, 8)]
    # Found by the scan that last saw the one gone: moved while that scan went on.
    assert moves(gone, [Seen(8, D / "Dunes.jpg", 1081, 7, at=last_seen)]) == [(1, 8)]


def test_two_files_found_by_one_scan_are_never_one_of_them_moved():
    # Side by side as that scan found them: a camera's uncompressed frames of one second, each the
    # same size, its time to the second.
    first, then = (datetime(2026, 12, 3, 10, minute, tzinfo=UTC) for minute in (0, 1))
    gone = [Seen(1, D / "_MG_0041.CR3", 25_000_000, 7, at=first, since=first)]

    assert moves(gone, [Seen(7, D / "_MG_0042.CR3", 25_000_000, 7, at=first)]) == []
    # Found by a later scan, it's the one gone, moved; so it is for one found long before.
    moved = Seen(8, D / r"Kept\_MG_0041.CR3", 25_000_000, 7, at=then)
    assert moves(gone, [moved]) == [(1, 8)]
    older = [Seen(1, D / "_MG_0041.CR3", 25_000_000, 7, at=then, since=first)]
    assert moves(older, [Seen(8, D / r"Kept\_MG_0041.CR3", 25_000_000, 7, at=then)]) == [(1, 8)]


def test_names_are_matched_however_they_are_written():
    gone = [seen(1, "IMG_2041.JPG"), seen(2, "img_2042.jpg")]
    found = [seen(7, r"Trip\img_2041.jpg"), seen(8, r"Trip\IMG_2042.JPG")]

    assert moves(gone, found) == [(1, 7), (2, 8)]


def test_a_picture_is_in_the_library_folder_a_scan_would_find_it_in():
    phone = PureWindowsPath(r"D:\Pictures\Phone")
    scans = PureWindowsPath(r"E:\Scans")

    assert holding(PureWindowsPath(r"D:\Pictures\Phone\2026\Pier.jpg"), [scans, phone]) == phone
    assert holding(PureWindowsPath(r"d:\pictures\phone\Pier.jpg"), [phone]) == phone
    assert holding(PureWindowsPath(r"D:\Elsewhere\Pier.jpg"), [phone, scans]) is None
    # A folder a scan never looks into: the picture isn't the library's.
    hidden = PureWindowsPath(r"D:\Pictures\Phone\.thumbs\Pier.jpg")
    aside = PureWindowsPath(r"D:\Pictures\Phone\Mado quarantine\2026-11-22\Pier.jpg")
    assert holding(hidden, [phone]) is None
    assert holding(aside, [phone]) is None


def test_a_folder_on_its_own_fits_beside_the_others():
    existing = [PureWindowsPath(r"D:\Pictures\Phone")]

    assert fits(PureWindowsPath(r"D:\Pictures\Camera"), existing) is None


def test_a_folder_already_in_the_library_or_inside_one_is_covered():
    phone = PureWindowsPath(r"D:\Pictures\Phone")

    assert fits(phone, [phone]) == Covered(phone)
    assert fits(PureWindowsPath(r"D:\Pictures\Phone\2026"), [phone]) == Covered(phone)


def test_a_folder_holding_library_folders_takes_them_in():
    phone = PureWindowsPath(r"D:\Pictures\Phone")
    camera = PureWindowsPath(r"D:\Pictures\Camera")
    scans = PureWindowsPath(r"E:\Scans")

    assert fits(PureWindowsPath(r"D:\Pictures"), [phone, camera, scans]) == Holds((phone, camera))


def test_a_picture_sits_in_its_library_folder_by_the_folders_between():
    root = PureWindowsPath(r"D:\Pictures\Phone")

    assert inner_folder(root, PureWindowsPath(r"D:\Pictures\Phone\IMG_2041.HEIC")) == ""
    assert inner_folder(root, PureWindowsPath(r"D:\Pictures\Phone\2026\Holiday\IMG.jpg")) == (
        "2026/Holiday"
    )


def test_time_left_waits_for_a_pace_then_goes_by_it():
    assert time_left(done=2, total=100, elapsed=1.0) is None  # too few to go by
    assert time_left(done=10, total=100, elapsed=5.0) == 45.0
    assert time_left(done=100, total=100, elapsed=50.0) == 0.0
