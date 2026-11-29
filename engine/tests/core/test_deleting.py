"""Deleting pictures: which files go together, a RAW and its JPEG asked about, and checking a
picture just before it goes."""

from datetime import datetime

from mado.core.deleting import Going, Now, going, problem, with_partners
from mado.core.renaming import Shot

MOMENT = datetime(2026, 11, 14, 18, 42, 7)


def shot(picture: int, name: str, taken: datetime | None = MOMENT) -> Shot:
    return Shot(
        id=picture,
        name=name,
        raw=name.casefold().endswith((".cr3", ".dng")),
        taken=taken,
        file_time=datetime(2026, 11, 20, 9, 30),
        size=1000 + picture,
        modified=0,
    )


def files(found: tuple[Going, ...]) -> list[tuple[list[str], list[str]]]:
    return [
        ([each.name for each in unit.shots], [each.name for each in unit.sidecars])
        for unit in found
    ]


def test_a_picture_goes_with_the_files_beside_it_under_its_name():
    shots = [shot(1, "IMG_4821.JPG"), shot(2, "IMG_4822.JPG")]
    names = ["IMG_4821.JPG", "IMG_4821.xmp", "IMG_4821.JPG.aae", "IMG_4822.JPG", "notes.txt"]

    found = going(shots, names, {1})

    assert files(found.alone) == [(["IMG_4821.JPG"], ["IMG_4821.JPG.aae", "IMG_4821.xmp"])]
    assert found.together == found.alone
    assert found.partners == ()


def test_a_raw_and_its_jpeg_asked_for_together_go_as_one_with_what_they_share():
    shots = [shot(1, "IMG_4821.JPG"), shot(2, "IMG_4821.CR3")]
    names = ["IMG_4821.JPG", "IMG_4821.CR3", "IMG_4821.xmp"]

    found = going(shots, names, {1, 2})

    assert files(found.alone) == [(["IMG_4821.CR3", "IMG_4821.JPG"], ["IMG_4821.xmp"])]
    assert found.partners == ()
    sidecar = found.alone[0].sidecars[0]
    assert sidecar.shot == 2  # the RAW's line keeps what they share


def test_deleting_one_of_a_raw_and_its_jpeg_leaves_the_other_and_what_they_share_unless_asked():
    shots = [shot(1, "IMG_4821.JPG"), shot(2, "IMG_4821.CR3")]
    names = ["IMG_4821.JPG", "IMG_4821.CR3", "IMG_4821.xmp", "IMG_4821.JPG.aae"]

    found = going(shots, names, {1})

    assert files(found.alone) == [(["IMG_4821.JPG"], ["IMG_4821.JPG.aae"])]
    assert [each.name for each in found.partners] == ["IMG_4821.CR3"]
    assert files(found.together) == [
        (["IMG_4821.CR3", "IMG_4821.JPG"], ["IMG_4821.JPG.aae", "IMG_4821.xmp"])
    ]


def test_pictures_of_one_name_taken_apart_are_no_pair_and_share_nothing():
    later = datetime(2027, 3, 2, 10, 0, 0)  # the camera's counter went round
    shots = [shot(1, "IMG_0001.JPG"), shot(2, "IMG_0001.CR3", later)]
    names = ["IMG_0001.JPG", "IMG_0001.CR3", "IMG_0001.xmp"]

    found = going(shots, names, {1})

    assert files(found.alone) == [(["IMG_0001.JPG"], [])]  # the XMP could be either's: it stays
    assert found.partners == ()


def test_a_file_named_like_a_picture_the_library_doesnt_know_stays():
    shots = [shot(1, "IMG_4821.JPG")]  # a RAW beside it the library hasn't read
    names = ["IMG_4821.JPG", "IMG_4821.CR3", "IMG_4821.xmp"]

    found = going(shots, names, {1})

    assert files(found.alone) == [(["IMG_4821.JPG"], [])]


def test_a_picture_is_checked_before_it_goes_and_each_problem_says_what_mado_did():
    assert problem("IMG_1.JPG", Now(), drive="D:") is None
    assert "isn't connected" in (problem("IMG_1.JPG", Now(connected=False), drive="E:") or "")
    assert "E:" in (problem("IMG_1.JPG", Now(connected=False), drive="E:") or "")
    assert "since you chose it" in (problem("IMG_1.JPG", Now(recorded=False), drive="") or "")
    assert "isn't there" in (problem("IMG_1.JPG", Now(there=False), drive="") or "")
    assert "changed since" in (problem("IMG_1.JPG", Now(same=False), drive="") or "")
    assert "queue" in (problem("IMG_1.JPG", Now(queued=True), drive="") or "")
    assert "open in another app" in (problem("IMG_1.JPG", Now(in_use=True), drive="") or "")
    said = problem("IMG_1.JPG", Now(in_use=True), drive="") or ""
    assert with_partners(said, ["IMG_1.CR3"]).endswith("IMG_1.CR3 stayed too: they go together.")
    assert with_partners(said, ["a.CR3", "b.DNG"]).endswith(
        "a.CR3 and b.DNG stayed too: they go together."
    )
