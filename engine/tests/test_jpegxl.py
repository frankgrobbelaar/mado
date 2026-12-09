"""libjxl through its DLL (mado/jpegxl.py): a JPEG made into a JPEG XL that keeps every bit of it,
and the very JPEG rebuilt from it, on made-up pictures."""

import io
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageCms

from mado.jpegxl import JpegXLError, NeedsJpegXLError, Tools, is_jpegxl
from tests.drawn import photo_like


def _jpeg(quality: int = 90, size: tuple[int, int] = (640, 480), **options: object) -> bytes:
    out = io.BytesIO()
    photo_like(size).save(out, "JPEG", quality=quality, **options)
    return out.getvalue()


CMS: Any = ImageCms


def _srgb() -> bytes:
    """An sRGB profile, made now: LittleCMS writes the second it's made into it, so two made a
    second apart differ, and a test compares with the very one it put in."""
    profile: bytes = CMS.ImageCmsProfile(CMS.createProfile("sRGB")).tobytes()
    return profile


def test_a_jpeg_comes_back_byte_for_byte(jpegxl: Tools) -> None:
    library = jpegxl.library()
    for quality in (60, 85, 95):
        jpeg = _jpeg(quality)
        made = library.from_jpeg(jpeg)
        assert is_jpegxl(made[:16])
        assert len(made) < len(jpeg)
        assert library.to_jpeg(made) == jpeg


def test_a_progressive_jpeg_with_its_exif_and_profile_comes_back_too(jpegxl: Tools) -> None:
    exif = Image.Exif()
    exif[0x010F] = "Lumen"
    exif[0x0112] = 6
    jpeg = _jpeg(88, progressive=True, exif=exif.tobytes(), icc_profile=_srgb())
    library = jpegxl.library()
    assert library.to_jpeg(library.from_jpeg(jpeg)) == jpeg


def test_what_isnt_a_jpeg_is_refused_in_words(jpegxl: Tools) -> None:
    with pytest.raises(JpegXLError):
        jpegxl.library().from_jpeg(b"not a jpeg at all" * 10)


def test_a_damaged_jpeg_xl_is_said_as_such(jpegxl: Tools) -> None:
    library = jpegxl.library()
    made = library.from_jpeg(_jpeg())
    with pytest.raises(JpegXLError):
        library.to_jpeg(made[: len(made) // 2])


def test_while_it_isnt_there_it_is_fetched_and_waited_for(tmp_path: Path) -> None:
    asked: list[bool] = []
    tools = Tools(lambda: tmp_path, fetch=lambda: asked.append(True))
    with pytest.raises(NeedsJpegXLError):
        tools.library()
    with pytest.raises(NeedsJpegXLError):
        tools.library()  # asked once a minute at most
    assert asked == [True]
    assert not tools.ready()


def test_a_jpeg_whose_colour_profile_is_damaged_is_refused_in_words(jpegxl: Tools) -> None:
    with pytest.raises(JpegXLError, match="isn't a JPEG libjxl can read"):
        jpegxl.library().from_jpeg(_jpeg(88, icc_profile=b"\0" * 300))


def test_a_jpeg_xl_reads_as_the_jpeg_inside_it_everywhere(jpegxl: Tools, tmp_path: Path) -> None:
    from mado import hdr
    from mado import jpegxl as module
    from mado.core.files import kind_of
    from mado.pictures import decode, read_exif, read_facts
    from tests import hdr_files

    module.install(jpegxl)
    exif = Image.Exif()
    exif[0x010F], exif[0x0110], exif[0x0112] = "Lumen", "X100", 6
    exif.get_ifd(0x8769)[0x9003] = "2026:11:14 18:42:07"
    profile = _srgb()
    jpeg = _jpeg(90, exif=exif.tobytes(), icc_profile=profile)
    original = tmp_path / "IMG_4821.jpg"
    original.write_bytes(jpeg)
    made = tmp_path / "IMG_4821.jxl"
    made.write_bytes(jpegxl.library().from_jpeg(jpeg))
    assert kind_of(made.name) == "picture"
    before, after = read_facts(original, "picture"), read_facts(made, "picture")
    assert after.format == "JPEG XL"
    assert (after.width, after.height, after.taken, after.camera, after.orientation) == (
        before.width,
        before.height,
        before.taken,
        before.camera,
        before.orientation,
    )
    assert (
        decode(made, "picture", longest=None).tobytes()
        == decode(original, "picture", longest=None).tobytes()
    )
    assert read_exif(made, "picture") is not None
    with Image.open(made) as opened:
        assert opened.info.get("icc_profile") == profile
    hdr_jpeg = tmp_path / "Lamp.jpg"
    hdr_jpeg.write_bytes(hdr_files.hdr_jpeg_of(hdr_files.scene((320, 240))))
    hdr_jxl = tmp_path / "Lamp.jxl"
    hdr_jxl.write_bytes(jpegxl.library().from_jpeg(hdr_jpeg.read_bytes()))
    assert hdr.facts(hdr_jxl).state == "hdr"
    assert hdr.read(hdr_jxl, ffmpeg=None, scratch=None) is not None


def test_a_jpeg_xl_waits_while_the_library_is_away(tmp_path: Path, jpegxl: Tools) -> None:
    from mado import jpegxl as module
    from mado.pictures import WaitsForJpegXLError, read_facts

    made = tmp_path / "IMG_1.jxl"
    made.write_bytes(jpegxl.library().from_jpeg(_jpeg()))
    module.install(Tools(lambda: None))
    try:
        with pytest.raises(WaitsForJpegXLError):
            read_facts(made, "picture")
    finally:
        module.install(jpegxl)
