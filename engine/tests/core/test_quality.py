"""How a picture is saved: when Save, with nothing made, gives back the very JPEG a picture keeps
rather than making one."""

from mado.core.quality import gives_back_its_jpeg


def test_its_own_quality_or_more_gives_back_the_very_jpeg() -> None:
    # A JPEG can't come back better than it was saved, so asking for more gives back the same.
    assert gives_back_its_jpeg(92, 92, leaves_out=False)
    assert gives_back_its_jpeg(100, 92, leaves_out=False)
    assert gives_back_its_jpeg(None, 92, leaves_out=False)  # no quality asked: as it was


def test_less_asks_for_a_smaller_one_made() -> None:
    assert not gives_back_its_jpeg(80, 92, leaves_out=False)


def test_leaving_anything_out_makes_it_again() -> None:
    assert not gives_back_its_jpeg(92, 92, leaves_out=True)


def test_a_quality_it_cant_tell_makes_it_again() -> None:
    assert not gives_back_its_jpeg(92, None, leaves_out=False)
