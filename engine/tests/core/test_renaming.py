"""Renaming by date taken: the names, the pictures that rename together, the same second, and
checking a picture just before it's renamed."""

from datetime import datetime, timedelta

import pytest

from mado.core.renaming import (
    LONGEST,
    Moment,
    Now,
    Pattern,
    Shot,
    Unit,
    crowded,
    named_so,
    plan,
    problem,
    stem_of,
    together,
    units,
)

MOMENT = datetime(2026, 11, 14, 18, 42, 7)
FOLDER = r"D:\Pictures\Holiday"


def shot(
    picture: int,
    name: str,
    taken: datetime | None = MOMENT,
    *,
    raw: bool | None = None,
    camera: str | None = "Lumen X100",
    file_time: datetime | None = None,
    modified: int = 0,
) -> Shot:
    return Shot(
        id=picture,
        name=name,
        raw=name.casefold().endswith((".cr3", ".dng", ".nef")) if raw is None else raw,
        taken=taken,
        file_time=file_time or datetime(2026, 11, 20, 9, 30, 0),
        size=1000 + picture,
        modified=modified,
        camera=camera,
    )


def names_of(found: list[Unit]) -> list[list[str]]:
    return [[each.name for each in unit.shots] for unit in found]


def renamed(
    shots: list[Shot],
    names: list[str] | None = None,
    pattern: Pattern = "date",
    *,
    guesses: bool = False,
) -> dict[str, str]:
    """Each file's old name and new one, as the plan has them."""
    listed = names if names is not None else [each.name for each in shots]
    found = plan(FOLDER, units(shots, listed), {}, listed, pattern, guesses=guesses)
    return {each.old: each.new for row in found.rows for each in (*row.pictures, *row.sidecars)}


# The names.


def test_the_default_name_is_the_moment_taken_with_dots_where_windows_refuses_colons():
    assert stem_of("date", MOMENT, "IMG_4821") == "2026-11-14 18.42.07"


def test_the_other_patterns_keep_the_old_name_or_are_compact():
    assert stem_of("date-name", MOMENT, "IMG_4821") == "2026-11-14 18.42.07 IMG_4821"
    assert stem_of("compact", MOMENT, "IMG_4821") == "20261114_184207"


@pytest.mark.parametrize("pattern", ["date", "date-name", "compact"])
def test_no_name_holds_a_character_windows_cant_take(pattern: Pattern):
    stem = stem_of(pattern, MOMENT, "IMG_4821")

    assert not set(stem) & set('<>:"/\\|?*')
    assert stem == stem.strip(" .")


def test_a_picture_named_so_already_is_left_as_it_is():
    assert named_so("date", MOMENT, "2026-11-14 18.42.07")
    assert named_so("date", MOMENT, "2026-11-14 18.42.07-3")  # the third of its second
    assert not named_so("date", MOMENT, "2026-11-14 18.42.08")
    assert not named_so("date", MOMENT, "2026-11-14 18.42.07 IMG_4821")
    assert named_so("date-name", MOMENT, "2026-11-14 18.42.07 IMG_4821")
    assert named_so("date-name", MOMENT, "2026-11-14 18.42.07")  # its date is in front already
    assert not named_so("date-name", MOMENT, "IMG_4821")
    assert named_so("compact", MOMENT, "20261114_184207")
    assert named_so("compact", MOMENT, "20261114_184207-2")
    assert not named_so("compact", MOMENT, "2026-11-14 18.42.07")


def test_a_picture_is_renamed_in_its_own_folder_with_its_extension_in_lower_case():
    found = renamed([shot(1, "IMG_4821.JPG")])

    assert found == {"IMG_4821.JPG": "2026-11-14 18.42.07.jpg"}


def test_each_pattern_names_a_picture_its_own_way():
    pictures = [shot(1, "IMG_4821.JPG")]

    assert renamed(pictures, pattern="date-name") == {
        "IMG_4821.JPG": "2026-11-14 18.42.07 IMG_4821.jpg"
    }
    assert renamed(pictures, pattern="compact") == {"IMG_4821.JPG": "20261114_184207.jpg"}


def test_a_picture_named_so_already_isnt_in_the_plan_and_says_so():
    pictures = [shot(1, "2026-11-14 18.42.07.jpg"), shot(2, "IMG_4822.JPG", MOMENT + timedelta(1))]

    found = plan(
        FOLDER, units(pictures, [p.name for p in pictures]), {}, [p.name for p in pictures]
    )

    assert [each.pictures[0].old for each in found.rows] == ["IMG_4822.JPG"]
    assert [(each.shot.name, each.why) for each in found.left] == [
        ("2026-11-14 18.42.07.jpg", "named")
    ]


# A picture without a date taken.


def test_a_picture_without_a_date_taken_keeps_its_name_by_default():
    pictures = [shot(1, "Screenshot.png", None)]

    found = plan(FOLDER, units(pictures, ["Screenshot.png"]), {}, ["Screenshot.png"])

    assert found.rows == ()
    assert [(each.shot.name, each.why) for each in found.left] == [("Screenshot.png", "undated")]


def test_asked_to_its_file_time_names_it_marked_as_a_guess():
    pictures = [shot(1, "Screenshot.png", None, file_time=datetime(2026, 11, 2, 7, 5, 9))]

    found = plan(FOLDER, units(pictures, ["Screenshot.png"]), {}, ["Screenshot.png"], guesses=True)

    assert found.rows[0].pictures[0].new == "2026-11-02 07.05.09.png"
    assert found.rows[0].guess
    assert found.rows[0].taken == datetime(2026, 11, 2, 7, 5, 9)


def test_a_date_taken_always_wins_over_the_files_time():
    pictures = [shot(1, "IMG_4821.JPG", file_time=datetime(2026, 1, 1))]

    found = plan(FOLDER, units(pictures, ["IMG_4821.JPG"]), {}, ["IMG_4821.JPG"], guesses=True)

    assert not found.rows[0].guess
    assert found.rows[0].pictures[0].new == "2026-11-14 18.42.07.jpg"


# The same second.


def test_shots_of_one_second_are_numbered_in_the_order_taken_never_as_copies():
    pictures = [shot(1, "IMG_4821.JPG"), shot(2, "IMG_4822.JPG"), shot(3, "IMG_4823.JPG")]

    found = renamed(pictures)

    assert found == {
        "IMG_4821.JPG": "2026-11-14 18.42.07.jpg",
        "IMG_4822.JPG": "2026-11-14 18.42.07-2.jpg",
        "IMG_4823.JPG": "2026-11-14 18.42.07-3.jpg",
    }
    assert not any("(" in name for name in found.values())  # "(2)" is how a copy is named


def test_the_cameras_sub_seconds_put_them_in_the_order_taken():
    pictures = [shot(1, "IMG_0009.JPG"), shot(2, "IMG_0010.JPG"), shot(3, "IMG_0002.JPG")]
    moments = {1: Moment("70"), 2: Moment("05"), 3: Moment("4")}
    listed = [each.name for each in pictures]

    found = plan(FOLDER, units(pictures, listed), moments, listed)

    assert [row.pictures[0].old for row in found.rows] == [
        "IMG_0010.JPG",  # .05
        "IMG_0002.JPG",  # .4
        "IMG_0009.JPG",  # .70
    ]
    assert [row.stem for row in found.rows] == [
        "2026-11-14 18.42.07",
        "2026-11-14 18.42.07-2",
        "2026-11-14 18.42.07-3",
    ]


def test_without_sub_seconds_for_every_shot_the_old_names_order_them_as_the_camera_counted():
    pictures = [shot(1, "IMG_10.JPG"), shot(2, "IMG_9.JPG"), shot(3, "IMG_11.JPG")]
    moments = {1: Moment("10"), 3: Moment("90")}  # one shot without
    listed = [each.name for each in pictures]

    found = plan(FOLDER, units(pictures, listed), moments, listed)

    assert [row.pictures[0].old for row in found.rows] == ["IMG_9.JPG", "IMG_10.JPG", "IMG_11.JPG"]


def test_two_cameras_in_one_second_are_put_in_the_order_taken_by_their_offsets():
    # One camera an hour ahead of the other: its 18:42:07 came an hour sooner.
    pictures = [
        shot(1, "DSC_5000.JPG", camera="Pixelworks PW-7 Pro"),
        shot(2, "IMG_0001.JPG", camera="Lumen X100"),
    ]
    moments = {1: Moment("10", 0), 2: Moment("90", 60)}
    listed = [each.name for each in pictures]

    found = plan(FOLDER, units(pictures, listed), moments, listed)

    assert [row.pictures[0].old for row in found.rows] == ["IMG_0001.JPG", "DSC_5000.JPG"]
    assert all(row.cameras == ("Lumen X100", "Pixelworks PW-7 Pro") for row in found.rows)
    assert all(row.second == 2 for row in found.rows)


def test_one_camera_in_a_second_names_no_cameras():
    pictures = [shot(1, "IMG_4821.JPG"), shot(2, "IMG_4822.JPG")]
    listed = [each.name for each in pictures]

    found = plan(FOLDER, units(pictures, listed), {}, listed)

    assert all(row.cameras == () for row in found.rows)


def test_guesses_of_one_second_are_put_in_order_by_their_files_own_fractions():
    first = datetime(2026, 11, 2, 7, 5, 9)
    pictures = [
        shot(1, "b.png", None, file_time=first, modified=900_000_000),
        shot(2, "a.png", None, file_time=first, modified=100_000_000),
    ]
    listed = [each.name for each in pictures]

    found = plan(FOLDER, units(pictures, listed), {}, listed, guesses=True)

    assert [row.pictures[0].old for row in found.rows] == ["a.png", "b.png"]


def test_the_old_name_kept_tells_a_seconds_shots_apart_without_numbers():
    pictures = [shot(1, "IMG_4821.JPG"), shot(2, "IMG_4822.JPG")]

    assert renamed(pictures, pattern="date-name") == {
        "IMG_4821.JPG": "2026-11-14 18.42.07 IMG_4821.jpg",
        "IMG_4822.JPG": "2026-11-14 18.42.07 IMG_4822.jpg",
    }


def test_only_the_pictures_sharing_a_second_have_their_sub_seconds_read():
    pictures = [
        shot(1, "IMG_1.JPG"),
        shot(2, "IMG_2.JPG"),
        shot(3, "IMG_3.JPG", MOMENT + timedelta(seconds=5)),  # alone in its second
        shot(4, "IMG_4.CR3"),
        shot(5, "IMG_4.JPG"),  # a pair, dated by its JPEG
        shot(6, "notes.png", None, file_time=MOMENT),  # a guess in that second: it counts
        shot(7, "scan.png", None, file_time=MOMENT + timedelta(days=1)),
    ]

    found = units(pictures, [each.name for each in pictures])

    assert sorted(each.id for each in crowded(found)) == [1, 2, 5]


# Never a name that's taken.


def test_a_name_another_file_has_is_never_given_and_the_plan_says_which():
    listed = ["IMG_4821.JPG", "2026-11-14 18.42.07.mp4"]  # a video, not a picture

    found = plan(FOLDER, units([shot(1, "IMG_4821.JPG")], listed), {}, listed)

    assert found.rows[0].pictures[0].new == "2026-11-14 18.42.07-2.jpg"
    assert found.rows[0].held == "2026-11-14 18.42.07.mp4"


def test_a_name_held_by_any_file_starting_with_it_counts_as_taken():
    # A sidecar left by another picture of that second holds its name too.
    listed = ["IMG_4822.CR3", "2026-11-14 18.42.07.cr3.xmp", "2026-11-14 18.42.07-2"]

    found = plan(FOLDER, units([shot(2, "IMG_4822.CR3")], listed), {}, listed)

    assert found.rows[0].pictures[0].new == "2026-11-14 18.42.07-3.cr3"


def test_a_picture_named_so_holds_its_name_against_the_next_shot_of_its_second():
    pictures = [shot(1, "2026-11-14 18.42.07.jpg"), shot(2, "IMG_4822.JPG")]

    found = renamed(pictures)

    assert found == {"IMG_4822.JPG": "2026-11-14 18.42.07-2.jpg"}


def test_no_two_pictures_ever_get_one_name_whatever_their_case():
    pictures = [shot(1, "img_0001.jpg"), shot(2, "IMG_0002.JPG"), shot(3, "Img_0003.Jpg")]

    found = renamed(pictures)

    assert len({name.casefold() for name in found.values()}) == 3


# Kept together.


def test_a_raw_and_its_jpeg_of_one_moment_get_one_name_with_their_own_extensions():
    pictures = [shot(1, "IMG_4821.JPG"), shot(2, "IMG_4821.CR3")]

    found = units(pictures, [each.name for each in pictures])

    assert names_of(found) == [["IMG_4821.CR3", "IMG_4821.JPG"]]  # the RAW first
    assert renamed(pictures) == {
        "IMG_4821.CR3": "2026-11-14 18.42.07.cr3",
        "IMG_4821.JPG": "2026-11-14 18.42.07.jpg",
    }


def test_a_raw_and_a_jpeg_of_one_name_but_far_apart_in_time_rename_apart():
    # A camera's counter goes round: two IMG_0001s years apart.
    pictures = [shot(1, "IMG_0001.JPG"), shot(2, "IMG_0001.CR3", datetime(2024, 3, 1, 9, 0, 0))]

    found = units(pictures, [each.name for each in pictures])

    assert sorted(names_of(found)) == [["IMG_0001.CR3"], ["IMG_0001.JPG"]]


def test_a_jpeg_without_a_date_goes_with_its_raw():
    pictures = [shot(1, "IMG_4821.CR3"), shot(2, "IMG_4821.jpg", None)]

    assert renamed(pictures) == {
        "IMG_4821.CR3": "2026-11-14 18.42.07.cr3",
        "IMG_4821.jpg": "2026-11-14 18.42.07.jpg",
    }


def test_a_pair_takes_its_jpegs_moment():
    pictures = [shot(1, "IMG_4821.CR3", MOMENT + timedelta(seconds=1)), shot(2, "IMG_4821.JPG")]

    found = plan(
        FOLDER, units(pictures, [p.name for p in pictures]), {}, [p.name for p in pictures]
    )

    assert found.rows[0].taken == MOMENT


def test_pairs_in_one_second_are_numbered_together():
    pictures = [
        shot(1, "IMG_4821.CR3"),
        shot(2, "IMG_4821.JPG"),
        shot(3, "IMG_4822.CR3"),
        shot(4, "IMG_4822.JPG"),
    ]

    assert renamed(pictures) == {
        "IMG_4821.CR3": "2026-11-14 18.42.07.cr3",
        "IMG_4821.JPG": "2026-11-14 18.42.07.jpg",
        "IMG_4822.CR3": "2026-11-14 18.42.07-2.cr3",
        "IMG_4822.JPG": "2026-11-14 18.42.07-2.jpg",
    }


def test_sidecars_follow_their_picture_by_its_name_or_its_whole_name():
    pictures = [shot(1, "IMG_4821.CR3"), shot(2, "IMG_4821.JPG"), shot(3, "IMG_7000.HEIC")]
    listed = [
        "IMG_4821.CR3",
        "IMG_4821.JPG",
        "IMG_4821.xmp",  # Lightroom's, by the name
        "IMG_4821.CR3.pp3",  # RawTherapee's, by the whole name
        "IMG_7000.HEIC",
        "IMG_7000.AAE",  # Apple's edits
        "IMG_7000.MOV",  # a Live Photo's video
        "IMG_7000.txt",  # not a sidecar
    ]

    found = renamed(pictures, listed)

    assert found == {
        "IMG_4821.CR3": "2026-11-14 18.42.07.cr3",
        "IMG_4821.JPG": "2026-11-14 18.42.07.jpg",
        "IMG_4821.xmp": "2026-11-14 18.42.07.xmp",
        "IMG_4821.CR3.pp3": "2026-11-14 18.42.07.cr3.pp3",
        "IMG_7000.HEIC": "2026-11-14 18.42.07-2.heic",
        "IMG_7000.AAE": "2026-11-14 18.42.07-2.aae",
        "IMG_7000.MOV": "2026-11-14 18.42.07-2.mov",
    }


def test_a_sidecar_by_name_goes_with_the_raw_and_by_whole_name_with_its_own_picture():
    pictures = [shot(1, "IMG_4821.JPG"), shot(2, "IMG_4821.CR3")]
    listed = ["IMG_4821.JPG", "IMG_4821.CR3", "IMG_4821.xmp", "IMG_4821.JPG.xmp"]

    (unit,) = units(pictures, listed)

    assert {each.name: each.shot for each in unit.sidecars} == {
        "IMG_4821.xmp": 2,  # the RAW's
        "IMG_4821.JPG.xmp": 1,
    }


def test_a_sidecar_two_pictures_could_claim_is_left_where_it_is():
    pictures = [shot(1, "IMG_0001.JPG"), shot(2, "IMG_0001.HEIC", datetime(2024, 3, 1, 9, 0, 0))]
    listed = ["IMG_0001.JPG", "IMG_0001.HEIC", "IMG_0001.xmp"]

    found = units(pictures, listed)

    assert all(unit.sidecars == () for unit in found)


def test_together_means_one_folder_one_name_and_one_moment():
    assert together(shot(1, "IMG_1.JPG"), shot(2, "img_1.cr3"))
    assert not together(shot(1, "IMG_1.JPG"), shot(2, "IMG_2.CR3"))
    assert not together(shot(1, "IMG_1.JPG"), shot(2, "IMG_1.CR3", MOMENT + timedelta(minutes=5)))


# A path too long for Windows.


def test_a_name_that_would_make_the_path_too_long_for_windows_is_left_out():
    deep = "D:\\" + "\\".join(["A folder deep inside another"] * 8 + ["Trip"])
    assert len(deep) + len("\\IMG_4821.JPG") <= LONGEST
    assert len(deep) + len("\\2026-11-14 18.42.07.jpg") > LONGEST

    found = plan(deep, units([shot(1, "IMG_4821.JPG")], ["IMG_4821.JPG"]), {}, ["IMG_4821.JPG"])

    assert found.rows == ()
    assert [(each.shot.name, each.why) for each in found.left] == [("IMG_4821.JPG", "long")]


def test_a_path_already_longer_than_windows_allows_can_still_get_shorter():
    deep = "D:\\" + "\\".join(["A folder deep inside another"] * 9)
    old = "A very long name from a phone app that wrote far too much into it.JPG"

    found = plan(deep, units([shot(1, old)], [old]), {}, [old])

    assert found.rows[0].pictures[0].new == "2026-11-14 18.42.07.jpg"


# The plan's order.


def test_the_plan_lists_a_folders_pictures_oldest_first():
    pictures = [
        shot(1, "c.jpg", MOMENT + timedelta(days=1)),
        shot(2, "a.jpg", MOMENT - timedelta(days=1)),
        shot(3, "b.jpg"),
    ]
    listed = [each.name for each in pictures]

    found = plan(FOLDER, units(pictures, listed), {}, listed)

    assert [row.pictures[0].old for row in found.rows] == ["a.jpg", "b.jpg", "c.jpg"]


# Checking a picture just before it's renamed.


def test_a_picture_as_the_review_showed_it_can_be_renamed():
    assert problem("IMG_4821.JPG", Now(), drive="D:") is None


@pytest.mark.parametrize(
    ("now", "said"),
    [
        (Now(connected=False), "IMG_4821.JPG is on D:, which isn't connected"),
        (Now(recorded=False), "IMG_4821.JPG was renamed or moved since the review"),
        (Now(there=False), "IMG_4821.JPG isn't there any more"),
        (Now(same=False), "IMG_4821.JPG changed since the review"),
        (Now(queued=True), "IMG_4821.JPG is waiting in the queue"),
        (Now(in_use=True), "IMG_4821.JPG is open in another app"),
        (Now(taken="2026-11-14 18.42.07.jpg"), "A file named 2026-11-14 18.42.07.jpg is there now"),
        (Now(kept="2026-11-14 18.42.07.jpg"), "Mado keeps the name 2026-11-14 18.42.07.jpg for"),
    ],
)
def test_a_picture_that_isnt_as_the_review_showed_it_is_left_with_a_sentence(now: Now, said: str):
    found = problem("IMG_4821.JPG", now, drive="D:")

    assert found is not None
    assert found.startswith(said)
    assert "Mado" in found  # says what Mado did
