"""Which pictures shrink and how, the estimate, and the checks (mado/core/shrinking.py)."""

import numpy as np

from mado.core.jpegs import segment
from mado.core.shrinking import (
    Facts,
    Sample,
    Seen,
    choose_samples,
    close_enough,
    facts_lost,
    fates,
    freed,
    grey_profile,
    image_problem,
    into,
    jpeg_extras,
    new_name,
    partial_name,
    png_chunks,
    png_problem,
    rates,
    smaller_problem,
    worth,
)


def _seen(**changes: object) -> Seen:
    values: dict[str, object] = {
        "id": 1,
        "name": "IMG_4821.JPG",
        "format": "JPEG",
        "raw": False,
        "size": 4_000_000,
        "width": 4032,
        "height": 3024,
        "hdr": "none",
        "read": True,
        "damaged": False,
        "queued": False,
        "away": False,
    }
    values.update(changes)
    return Seen(**values)  # pyright: ignore[reportArgumentType]


def test_a_jpeg_becomes_jpeg_xl_exactly_or_avif_smaller() -> None:
    assert into(_seen(), "exact") == "JPEG XL"
    assert into(_seen(), "smaller") == "AVIF"


def test_lossless_pictures_become_lossless_webp_either_way() -> None:
    for format_ in ("PNG", "TIFF", "BMP"):
        assert into(_seen(format=format_), "exact") == "WebP"
        assert into(_seen(format=format_), "smaller") == "WebP"


def test_what_stays_as_it_is_and_why() -> None:
    assert into(_seen(raw=True, format="CR3"), "exact") == "raw"
    assert into(_seen(format="HEIC"), "exact") == "heif"
    for format_ in ("AVIF", "WebP", "JPEG XL"):
        assert into(_seen(format=format_), "smaller") == "compact"
    assert into(_seen(format="GIF"), "exact") == "gif"
    assert into(_seen(hdr="hdr"), "smaller") == "hdr"
    assert into(_seen(hdr="hdr"), "exact") == "JPEG XL"  # kept bit for bit, its gain map too
    assert into(_seen(read=False, format=None), "exact") == "unread"
    assert into(_seen(damaged=True), "exact") == "damaged"
    assert into(_seen(queued=True), "exact") == "queued"
    assert into(_seen(away=True), "exact") == "away"
    assert into(_seen(format="PSD"), "exact") == "other"


def test_a_huge_picture_stays_where_its_new_format_cant_take_it() -> None:
    assert into(_seen(width=12000, height=9000), "smaller") == "huge"
    assert into(_seen(width=12000, height=9000), "exact") == "JPEG XL"
    assert into(_seen(format="PNG", width=20000, height=1000), "exact") == "huge"


def test_a_new_name_another_picture_has_or_takes_first_keeps_a_picture_as_it_is() -> None:
    # In the order they'd shrink: IMG_1.JPEG and IMG_1.JPG would both be IMG_1.jxl, so the
    # second stays, as would img_2.jpg beside a JPEG XL called IMG_2.jxl already (Windows tells
    # names apart whatever their case); a picture of the same name in another folder, or one
    # becoming another format, takes its own.
    pictures = [
        (r"D:\Holiday\IMG_1.JPEG", _seen(name="IMG_1.JPEG")),
        (r"D:\Holiday\IMG_1.JPG", _seen(name="IMG_1.JPG")),
        (r"D:\Holiday\IMG_1.png", _seen(name="IMG_1.png", format="PNG")),
        (r"D:\Holiday\img_2.jpg", _seen(name="img_2.jpg")),
        (r"D:\Holiday\IMG_2.jxl", _seen(name="IMG_2.jxl", format="JPEG XL")),
        (r"D:\Other\IMG_1.JPG", _seen(name="IMG_1.JPG")),
    ]

    assert fates(pictures, "exact") == ["JPEG XL", "taken", "WebP", "taken", "compact", "JPEG XL"]
    assert fates(pictures, "smaller") == ["AVIF", "taken", "WebP", "AVIF", "compact", "AVIF"]


def test_a_new_name_taken_outside_the_pictures_listed_keeps_a_picture_as_it_is() -> None:
    # As shrinking's own check would find it: a file there with that name, or a record of a
    # picture not picked (or gone, waiting in quarantine), whatever their case.
    pictures = [
        (r"D:\Holiday\IMG_1.JPG", _seen(name="IMG_1.JPG")),
        (r"D:\Holiday\IMG_2.JPG", _seen(name="IMG_2.JPG")),
    ]

    assert fates(pictures, "exact", {r"D:\HOLIDAY\img_1.JXL"}) == ["taken", "JPEG XL"]
    assert fates(pictures, "smaller", {r"D:\Holiday\IMG_1.jxl"}) == ["AVIF", "AVIF"]


def test_a_picture_staying_for_its_own_reasons_takes_no_name() -> None:
    pictures = [
        (r"D:\Holiday\IMG_1.JPEG", _seen(name="IMG_1.JPEG", queued=True)),
        (r"D:\Holiday\IMG_1.JPG", _seen(name="IMG_1.JPG")),
    ]

    assert fates(pictures, "exact") == ["queued", "JPEG XL"]


def test_the_new_name_keeps_the_name_before_the_extension() -> None:
    assert new_name("IMG_4821.JPG", "JPEG XL") == "IMG_4821.jxl"
    assert new_name("Screenshot 2026-11-14.png", "WebP") == "Screenshot 2026-11-14.webp"
    assert partial_name("IMG_4821.jxl") == "IMG_4821.jxl.mado-shrinking"


def test_a_new_file_is_worth_it_at_a_tenth_and_16_kb_smaller() -> None:
    assert worth(1_000_000, 900_000)
    assert not worth(1_000_000, 900_001)
    assert not worth(100_000, 85_000)  # a tenth, but under 16 KB
    assert worth(200_000, 150_000)


def test_the_estimate_reckons_each_kind_from_its_sample() -> None:
    samples = [
        Sample(("JPEG", "JPEG XL"), 1000_000, 820_000, 12_000_000),
        Sample(("JPEG", "JPEG XL"), 2000_000, 1680_000, 12_000_000),
        Sample(("JPEG", "AVIF"), 4_000_000, 1_000_000, 10_000_000),
        Sample(("JPEG", "AVIF"), 1_000_000, 980_000, 10_000_000),  # not worth it: kept as it was
    ]
    found = rates(samples)
    exact = found["JPEG", "JPEG XL"]
    assert exact.sampled == 2
    assert abs(exact.share - 2_500_000 / 3_000_000) < 1e-9
    assert freed(_seen(size=3_000_000), "JPEG XL", exact) == 500_000
    smaller = found["JPEG", "AVIF"]
    assert smaller.per_pixel == (1_000_000 + 980_000) / 20_000_000
    picture = _seen(size=4_000_000, width=4000, height=3000)
    assert freed(picture, "AVIF", smaller) == 4_000_000 - int(12_000_000 * smaller.per_pixel)
    small_jpeg = _seen(size=600_000, width=4000, height=3000)  # its AVIF would be bigger
    assert freed(small_jpeg, "AVIF", smaller) == 0
    assert freed(picture, "AVIF", None) is None


def test_the_sample_is_spread_across_its_pictures() -> None:
    assert choose_samples(list(range(5)), 8) == [0, 1, 2, 3, 4]
    assert choose_samples(list(range(100)), 4) == [12, 37, 62, 87]


def test_pixels_close_enough_in_db() -> None:
    rng = np.random.default_rng(1)
    original = rng.integers(0, 256, (600, 400, 3), dtype=np.uint8)
    assert close_enough(original, original.copy()) == 99.0
    noisy = np.clip(original.astype(np.int16) + rng.integers(-2, 3, original.shape), 0, 255)
    assert 40 < close_enough(original, noisy.astype(np.uint8)) < 50
    assert close_enough(original, original[:, :300]) == 0.0


def test_what_a_new_file_lost_of_its_facts() -> None:
    kept = Facts(4032, 3024, "2026-11-14T18:42:07", "Lumen X100", True, b"p3", "hdr")
    assert facts_lost(kept, kept) is None
    turned = Facts(3024, 4032, "2026-11-14T18:42:07", "Lumen X100", True, b"p3", "hdr")
    assert facts_lost(kept, turned) == "its size or the way it's turned"
    assert facts_lost(kept, Facts(4032, 3024, None, "Lumen X100", True, b"p3", "hdr")) == (
        "when it was taken"
    )
    no_place = Facts(4032, 3024, "2026-11-14T18:42:07", "Lumen X100", False, b"p3", "hdr")
    assert facts_lost(kept, no_place) == "where it was taken"
    no_profile = Facts(4032, 3024, "2026-11-14T18:42:07", "Lumen X100", True, None, "hdr")
    assert facts_lost(kept, no_profile) == "its colour profile"
    flat = Facts(4032, 3024, "2026-11-14T18:42:07", "Lumen X100", True, b"p3", "none")
    assert facts_lost(kept, flat) == "its HDR (the gain map)"


def test_the_parts_of_a_file_that_keep_it_as_it_is() -> None:
    assert png_problem(depth=8, frames=1, notes=["XML:com.adobe.xmp"]) is None
    assert png_problem(depth=16, frames=1, notes=[]) is not None
    assert png_problem(depth=8, frames=12, notes=[]) == "it's animated"
    said = png_problem(depth=8, frames=1, notes=["parameters"])
    assert said is not None
    assert "parameters" in said
    assert image_problem(mode="RGB", frames=1) is None
    assert image_problem(mode="CMYK", frames=1) is not None
    assert image_problem(mode="RGB", frames=3) == "it holds more than one picture"
    assert smaller_problem(mode="RGB", extras=[], pictures=1) is None
    assert smaller_problem(mode="CMYK", extras=[], pictures=1) is not None
    assert smaller_problem(mode="RGB", extras=["a comment"], pictures=1) is not None
    assert smaller_problem(mode="RGB", extras=[], pictures=2) is not None


def test_a_tiff_of_more_than_8_bits_or_with_parts_a_webp_cant_hold_stays() -> None:
    assert image_problem(mode="RGB", frames=1, bits=16) is not None  # Pillow reads it as 8 bits
    assert image_problem(mode="RGB", frames=1, tags=[256, 257, 258, 34665, 34675, 700]) is None
    layers = image_problem(mode="RGB", frames=1, tags=[256, 37724])  # Photoshop's layers
    assert layers is not None
    assert "37724" in layers


def test_a_grey_colour_profile_isnt_put_on_colours() -> None:
    grey = b"\0" * 16 + b"GRAY" + b"\0" * 108
    rgb = b"\0" * 16 + b"RGB " + b"\0" * 108
    assert grey_profile(grey)
    assert not grey_profile(rgb)
    assert not grey_profile(None)
    assert image_problem(mode="L", frames=1, grey=True) is not None
    assert png_problem(depth=8, frames=1, notes=[], grey=True) is not None
    assert smaller_problem(mode="L", extras=[], pictures=1, grey=True) is not None


def _png(*chunks: tuple[bytes, bytes]) -> bytes:
    out = b"\x89PNG\r\n\x1a\n"
    for kind, payload in chunks:
        out += len(payload).to_bytes(4, "big") + kind + payload + b"\0\0\0\0"
    return out


def test_a_pngs_chunks_say_what_a_webp_would_lose() -> None:
    plain = _png((b"IHDR", b"\0" * 13), (b"IDAT", b"pixels"), (b"IEND", b""))
    assert [kind for kind, _payload in png_chunks(plain)] == ["IHDR", "IDAT", "IEND"]
    assert png_problem(depth=8, frames=1, notes=[], chunks=png_chunks(plain)) is None
    signed = _png((b"IHDR", b"\0" * 13), (b"caBX", b"a provenance claim"), (b"IEND", b""))
    said = png_problem(depth=8, frames=1, notes=[], chunks=png_chunks(signed))
    assert said is not None
    assert "caBX" in said
    srgb_gamma = _png((b"IHDR", b"\0" * 13), (b"gAMA", (45455).to_bytes(4, "big")))
    assert png_problem(depth=8, frames=1, notes=[], chunks=png_chunks(srgb_gamma)) is None
    odd_gamma = _png((b"IHDR", b"\0" * 13), (b"gAMA", (100000).to_bytes(4, "big")))
    assert png_problem(depth=8, frames=1, notes=[], chunks=png_chunks(odd_gamma)) is not None
    with_profile = _png(
        (b"IHDR", b"\0" * 13), (b"iCCP", b"profile"), (b"gAMA", (100000).to_bytes(4, "big"))
    )
    assert png_problem(depth=8, frames=1, notes=[], chunks=png_chunks(with_profile)) is None


def _jpeg(*middle: bytes, after: bytes = b"") -> bytes:
    scan = segment(0xDA, b"\x01\x01\x00\x00\x3f\x00") + b"\x12\xff\x00\x34\xff\xd0\x56"
    return b"\xff\xd8" + b"".join(middle) + scan + b"\xff\xd9" + after


def test_what_a_jpeg_holds_beyond_its_picture_exif_xmp_and_profile() -> None:
    exif = segment(0xE1, b"Exif\0\0MM")
    xmp = segment(0xE1, b"http://ns.adobe.com/xap/1.0/\0<x/>")
    profile = segment(0xE2, b"ICC_PROFILE\0\x01\x01" + b"p" * 20)
    jfif = segment(0xE0, b"JFIF\0\x01\x02")
    assert jpeg_extras(_jpeg(jfif, exif, xmp, profile)) == []
    assert jpeg_extras(_jpeg(exif, after=b"\0\0")) == []  # zeros padding its end
    motion = jpeg_extras(_jpeg(exif, after=b"ftypmp42 a phone's video"))
    assert len(motion) == 1
    assert "after its picture" in motion[0]
    assert len(jpeg_extras(_jpeg(segment(0xFE, b"made with an app")))) == 1  # a comment
    assert len(jpeg_extras(_jpeg(segment(0xED, b"Photoshop 3.0\0 IPTC")))) == 1
    extended = segment(0xE1, b"http://ns.adobe.com/xmp/extension/\0depth")
    assert len(jpeg_extras(_jpeg(extended))) == 1
    assert len(jpeg_extras(_jpeg(segment(0xE2, b"MPF\0two pictures")))) == 1
