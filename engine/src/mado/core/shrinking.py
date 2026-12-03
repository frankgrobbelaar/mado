"""Shrinking the library (docs/stack/shrinking.md): which pictures become smaller files that look
the same, or are exactly the same, and how; what they'd free, estimated from a sample; and the
checks each new file passes before its original moves. Pure: mado/shrinking.py reads the library
and the files, writes the new files and moves the originals into quarantine.

- A JPEG becomes a JPEG XL that keeps every bit of it (Exact, the default: the very JPEG can be
  rebuilt from it, byte for byte), or an AVIF at a quality measured to look the same (Smaller,
  which saves more but isn't exact).
- A PNG, a TIFF or a BMP becomes a lossless WebP, either way: exactly its pixels.
- Left as they are: a camera RAW (the camera's own data), a HEIC, a picture already AVIF, WebP or
  JPEG XL, a GIF, an animated picture, an HDR photo when Smaller is chosen (Exact keeps its gain
  map, bit for bit), a picture past what its new format holds, one whose new name another picture
  there has or takes first, and any picture the new file wouldn't make at least a tenth (and
  16 KB) smaller.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import PureWindowsPath
from typing import Literal, TypeIs

import numpy as np
import numpy.typing as npt

from mado.core.jpegs import JpegError, end_of, segments

type Way = Literal["exact", "smaller"]
type Into = Literal["JPEG XL", "AVIF", "WebP"]
# Why a picture stays as it is, as the review says it: by what it is, then by how it is now.
type Why = Literal[
    "raw", "heif", "compact", "gif", "hdr", "huge", "other", "unread", "damaged", "queued", "away",
    "taken",
]  # fmt: skip

WAYS: tuple[Way, ...] = ("exact", "smaller")
EXTENSIONS: Mapping[Into, str] = {"JPEG XL": ".jxl", "AVIF": ".avif", "WebP": ".webp"}
SMALLER_QUALITY = 85  # AVIF's quality for Smaller: measured to look the same (shrinking.md)
LOOKS_THE_SAME = 40.0  # dB: an AVIF at least this close to its JPEG's pixels, else it's left
WORTH = 0.9  # a new file at most this share of its original's size…
WORTH_BYTES = 16 << 10  # …and this much smaller, else it isn't worth it
MOST_PIXELS = 100_000_000  # past this, Smaller and WebP leave a picture (checked at full size)
WEBP_SIDE = 16383  # WebP's longest side
PARTIAL = ".mado-shrinking"  # a new file on its way, beside its original
_JPEG, _LOSSLESS = "JPEG", frozenset({"PNG", "TIFF", "BMP"})
_COMPACT = frozenset({"AVIF", "WebP", "JPEG XL"})
_HEIF = frozenset({"HEIC", "HEIF"})


@dataclass(frozen=True)
class Seen:
    """A library picture as the review knows it from the scan."""

    id: int
    name: str
    format: str | None  # as the scan read it: "JPEG", "PNG"…; None till it's read
    raw: bool
    size: int
    width: int | None
    height: int | None
    hdr: str  # "none", "hdr" (a gain map Mado reads), "unreadable"
    read: bool  # the scan has read it
    damaged: bool  # it won't open, or the owner marked it damaged
    queued: bool  # waiting in the queue
    away: bool  # its drive isn't connected


def into(picture: Seen, way: Way) -> Into | Why:
    """What a picture would become, or why it stays as it is."""
    if picture.away:
        return "away"
    if picture.queued:
        return "queued"
    if picture.raw:
        return "raw"
    if picture.damaged:
        return "damaged"
    if not picture.read or picture.format is None:
        return "unread"
    found = picture.format
    if found in _HEIF:
        return "heif"
    if found in _COMPACT:
        return "compact"
    if found == "GIF":
        return "gif"
    if found == _JPEG:
        if way == "exact":
            return "JPEG XL"
        if picture.hdr != "none":
            return "hdr"
        return "AVIF" if _pixels(picture) <= MOST_PIXELS else "huge"
    if found in _LOSSLESS:
        side = max(picture.width or 0, picture.height or 0)
        return "huge" if side > WEBP_SIDE or _pixels(picture) > MOST_PIXELS else "WebP"
    return "other"


def _pixels(picture: Seen) -> int:
    return (picture.width or 0) * (picture.height or 0)


def shrinks(fate: Into | Why) -> TypeIs[Into]:
    """Whether a picture's fate is a new format, rather than why it stays as it is."""
    return fate in EXTENSIONS


def fates(
    pictures: Sequence[tuple[str, Seen]], way: Way, taken: Collection[str] = ()
) -> list[Into | Why]:
    """What each picture becomes this way, or why it stays (`into`), the pictures by their paths,
    in the order they'd shrink. One whose new name another picture there has (a JPEG XL called
    IMG_1.jxl already), is `taken` otherwise (paths a new file can't have: a file there, a record
    of a picture not picked), or another takes first (IMG_1.JPEG before IMG_1.JPG, both
    IMG_1.jxl), stays, as shrinking would leave it: names are told apart as Windows tells them,
    whatever their case."""
    claimed = {path.casefold() for path, _picture in pictures} | {each.casefold() for each in taken}
    found: list[Into | Why] = []
    for path, picture in pictures:
        fate = into(picture, way)
        if shrinks(fate):
            cut = max(path.rfind("\\"), path.rfind("/")) + 1  # its folder, as written
            new = (path[:cut] + new_name(path[cut:], fate)).casefold()
            if new in claimed:
                fate = "taken"
            claimed.add(new)
        found.append(fate)
    return found


def new_name(name: str, made: Into) -> str:
    """The new file's name: the same name before the extension (so a camera's RAW and its JPEG
    keep sharing one), the new format's extension."""
    return PureWindowsPath(name).stem + EXTENSIONS[made]


def partial_name(name: str) -> str:
    """The name a new file is written under beside its original, till it's checked: no picture
    extension, so nothing reads it as one meanwhile."""
    return name + PARTIAL


_SOURCES = {
    ".jpg": "JPEG", ".jpeg": "JPEG", ".jpe": "JPEG", ".jfif": "JPEG", ".png": "PNG",
    ".tif": "TIFF", ".tiff": "TIFF", ".bmp": "BMP", ".dib": "BMP", ".jxl": "JPEG XL",
    ".avif": "AVIF", ".webp": "WebP",
}  # fmt: skip


def format_of_name(name: str) -> str | None:
    """The format of a file shrinking makes, or one it shrinks, by its extension, as the scan
    names it."""
    return _SOURCES.get(PureWindowsPath(name).suffix.casefold())


def worth(before: int, after: int) -> bool:
    """Whether a new file is meaningfully smaller: at least a tenth, and 16 KB."""
    return after <= before * WORTH and before - after >= WORTH_BYTES


# The estimate: each kind of picture sampled, the rest reckoned from it.


type Bucket = tuple[str, Into]  # the source's format and what it becomes


def bucket(picture: Seen, made: Into) -> Bucket:
    return (picture.format or "", made)


@dataclass(frozen=True)
class Sample:
    """A picture shrunk in memory for the estimate: its size before and after, and its pixels."""

    bucket: Bucket
    before: int
    after: int
    pixels: int


@dataclass(frozen=True)
class Rate:
    """What a bucket's samples say: the share of its size a picture keeps (JPEG XL, WebP), or
    the bytes a pixel its new file takes (AVIF, whose size follows the picture, not its JPEG's
    quality). `sampled`: how many said it."""

    share: float
    per_pixel: float
    sampled: int


def rates(samples: Iterable[Sample]) -> dict[Bucket, Rate]:
    """Each bucket's rate from its samples."""
    by: dict[Bucket, list[Sample]] = {}
    for each in samples:
        by.setdefault(each.bucket, []).append(each)
    found: dict[Bucket, Rate] = {}
    for key, some in by.items():
        before = sum(each.before for each in some)
        after = sum(each.after if worth(each.before, each.after) else each.before for each in some)
        pixels = sum(each.pixels for each in some)
        found[key] = Rate(
            share=after / before if before else 1.0,
            per_pixel=sum(each.after for each in some) / pixels if pixels else 0.0,
            sampled=len(some),
        )
    return found


def freed(picture: Seen, made: Into, rate: Rate | None) -> int | None:
    """About how much shrinking a picture frees, by its bucket's rate; None till it's sampled."""
    if rate is None:
        return None
    if made == "AVIF":
        after = _pixels(picture) * rate.per_pixel
        return picture.size - int(after) if worth(picture.size, int(after)) else 0
    return round(picture.size * (1 - rate.share))


def choose_samples[T](items: Sequence[T], most: int) -> list[T]:
    """`most` of a bucket's pictures, spread across it (its folders, its sizes), for the sample."""
    if len(items) <= most:
        return list(items)
    step = len(items) / most
    return [items[int(step * at + step / 2)] for at in range(most)]


# The checks, before an original moves.


def close_enough(
    original: npt.NDArray[np.uint8], made: npt.NDArray[np.uint8], *, rows: int = 256
) -> float:
    """How close a new file's pixels are to its original's, in dB (PSNR over every channel),
    worked out a band of rows at a time so a big picture needs little memory; 99 when exactly
    the same."""
    if original.shape != made.shape:
        return 0.0
    total = 0.0
    count = 0
    for start in range(0, original.shape[0], rows):
        a = original[start : start + rows].astype(np.float32)
        b = made[start : start + rows].astype(np.float32)
        total += float(np.square(a - b).sum())
        count += a.size
    if count == 0 or total == 0:
        return 99.0
    return float(10 * np.log10(255 * 255 / (total / count)))


@dataclass(frozen=True)
class Facts:
    """What a picture says of itself that shrinking keeps: its size as shown (its turn is checked
    with its pixels, upright), when and with what it was taken, whether it carries a place, its
    colour profile and its gain map."""

    width: int
    height: int
    taken: str | None
    camera: str | None
    located: bool
    profile: bytes | None
    hdr: str


def facts_lost(before: Facts, after: Facts) -> str | None:
    """What a new file lost of its original's facts, in words; None when it kept them all."""
    if (before.width, before.height) != (after.width, after.height):
        return "its size or the way it's turned"
    if before.taken != after.taken:
        return "when it was taken"
    if before.camera != after.camera:
        return "the camera's details"
    if before.located and not after.located:
        return "where it was taken"
    if before.profile != after.profile:
        return "its colour profile"
    if before.hdr == "hdr" and after.hdr != "hdr":
        return "its HDR (the gain map)"
    return None


# What each part of a file says, as mado/shrinking.py reads it: why one stays as it is.

# A TIFF's tags a WebP keeps or needs nothing of: its layout, its words and EXIF (which go in the
# WebP's EXIF), its colour profile and XMP. Any other (Photoshop's layers and paths, IPTC) stays.
TIFF_TAGS = frozenset(
    {
        254, 255, 256, 257, 258, 259, 262, 266, 269, 270, 271, 272, 273, 274, 277, 278, 279, 280,
        281, 282, 283, 284, 296, 297, 305, 306, 315, 316, 317, 320, 322, 323, 324, 325, 338, 339,
        700, 33432, 34665, 34675, 34853,
    }
)  # fmt: skip
# A PNG's chunks a WebP keeps, or needs nothing of: the picture, its see-through colour, its
# profile, its EXIF and words (said apart), and hints for apps that change nothing seen.
PNG_CHUNKS = frozenset(
    {
        "IHDR", "PLTE", "IDAT", "IEND", "tRNS", "sRGB", "iCCP", "gAMA", "cHRM", "eXIf", "tEXt",
        "zTXt", "iTXt", "pHYs", "sBIT", "bKGD", "tIME", "hIST", "sPLT", "iDOT", "acTL", "fcTL",
        "fdAT",
    }
)  # fmt: skip
_SRGB_GAMMA = 45455  # gAMA's 1/2.2, as sRGB's
_SRGB_CHROMA = (31270, 32900, 64000, 33000, 30000, 60000, 15000, 6000)  # D65, and sRGB's primaries
_CLOSE = 600  # gAMA's and cHRM's own steps a value may be off by and still be sRGB's
_EXIF, _XMP = b"Exif\0", b"http://ns.adobe.com/xap/1.0/\0"
_EXTENDED_XMP = b"http://ns.adobe.com/xmp/extension/\0"
_ICC, _MPF, _ADOBE = b"ICC_PROFILE\0", b"MPF\0", b"Adobe"
_SOS, _COM, _APP13 = 0xDA, 0xFE, 0xED


def grey_profile(profile: bytes | None) -> bool:
    """Whether a colour profile is a grey one (its colour space GRAY), which a new file's colours
    can't take: a WebP and an AVIF hold colours."""
    return profile is not None and profile[16:20] == b"GRAY"


def png_chunks(data: bytes) -> list[tuple[str, bytes]]:
    """A PNG's chunks, in order: each one's type, and its data when it's small (a gamma, a
    chromaticity), else nothing."""
    found: list[tuple[str, bytes]] = []
    at = 8
    while at + 8 <= len(data):
        length = int.from_bytes(data[at : at + 4], "big")
        kind = data[at + 4 : at + 8].decode("latin-1")
        found.append((kind, data[at + 8 : at + 8 + length] if length <= 64 else b""))
        if kind == "IEND":
            break
        at += 12 + length
    return found


def png_problem(
    *,
    depth: int,
    frames: int,
    notes: Sequence[str],
    chunks: Sequence[tuple[str, bytes]] = (),
    grey: bool = False,
) -> str | None:
    """Why a PNG stays as it is (16 bits a colour, animated, words from the app that made it, a
    grey colour profile, or a part a WebP has no room for), in words; None when it can shrink."""
    if depth > 8:
        return "it has 16 bits a colour, more than a WebP holds"
    if frames > 1:
        return "it's animated"
    kept = [each for each in notes if each != "XML:com.adobe.xmp"]  # XMP goes in the WebP
    if kept:
        return f"it holds words from the app that made it ({kept[0]}), which a WebP can't keep"
    if grey:
        return "its colour profile is a grey one, which a WebP's colours can't take"
    kinds = {kind for kind, _payload in chunks}
    for kind, payload in chunks:
        if kind not in PNG_CHUNKS:
            return f"it holds a part a WebP can't keep (its {kind} chunk)"
        managed = "iCCP" in kinds or "sRGB" in kinds  # a profile, or sRGB said: these give way
        gamma = int.from_bytes(payload, "big") if kind == "gAMA" and len(payload) == 4 else None
        if gamma is not None and not managed and abs(gamma - _SRGB_GAMMA) > _CLOSE:
            return "it says its own gamma, which a WebP can't keep"
        if kind == "cHRM" and not managed and len(payload) == 32:
            values = [int.from_bytes(payload[at : at + 4], "big") for at in range(0, 32, 4)]
            if any(abs(a - b) > _CLOSE for a, b in zip(values, _SRGB_CHROMA, strict=True)):
                return "it says its own colours' primaries, which a WebP can't keep"
    return None


def image_problem(
    *,
    mode: str,
    frames: int,
    bits: int = 8,
    tags: Collection[int] = (),
    grey: bool = False,
) -> str | None:
    """Why a TIFF or BMP stays as it is (more than one picture, more than 8 bits a colour, colours
    a WebP can't hold, a grey colour profile, or a tag a WebP has no room for), in words; None when
    it can shrink."""
    if frames > 1:
        return "it holds more than one picture"
    if bits > 8:
        return f"it has {bits} bits a colour, more than a WebP holds"
    if mode not in ("RGB", "RGBA", "L", "LA", "P", "PA", "1"):
        return f"its colours are kept as {mode}, which a WebP can't hold exactly"
    if grey:
        return "its colour profile is a grey one, which a WebP's colours can't take"
    extra = sorted(set(tags) - TIFF_TAGS)
    if extra:
        return f"it holds a part a WebP can't keep (TIFF tag {extra[0]})"
    return None


def smaller_problem(
    *, mode: str, extras: Sequence[str], pictures: int, grey: bool = False
) -> str | None:
    """Why a JPEG stays as it is when Smaller is chosen (an AVIF keeps a JPEG's picture, EXIF, XMP
    and colour profile, and nothing else it holds), in words; None when it can."""
    if mode not in ("RGB", "L"):
        return "its colours are kept as CMYK, which an AVIF can't hold exactly"
    if pictures > 1:
        return "it holds more than one picture"
    if grey:
        return "its colour profile is a grey one, which an AVIF's colours can't take"
    if extras:
        return f"it holds {extras[0]}, which an AVIF can't keep (Exact keeps it)"
    return None


def jpeg_extras(data: bytes) -> list[str]:
    """What a JPEG holds besides its picture, EXIF, XMP and colour profile, each in words: a
    comment, IPTC captions, a second picture, extended XMP (a depth map), another app's segment,
    or data after its picture ends (a motion photo's video). Empty when it holds nothing else, or
    can't be read (its own reading says why)."""
    found: list[str] = []
    try:
        scan_at = 0
        for each in segments(data):
            payload = data[each.start + 4 : each.end]
            marker = each.marker
            if marker == _SOS:
                scan_at = each.end
                break
            if marker == _COM:
                found.append("a comment")
            elif marker == 0xE1:
                if payload.startswith(_EXTENDED_XMP):
                    found.append("extended XMP (a depth map, say)")
                elif not payload.startswith((_EXIF, _XMP)):
                    found.append("an APP1 segment another app keeps")
            elif marker == 0xE2:
                if payload.startswith(_MPF):
                    found.append("a second picture")
                elif not payload.startswith(_ICC):
                    found.append("an APP2 segment another app keeps")
            elif marker == _APP13:
                found.append("IPTC captions or keywords")
            elif 0xE3 <= marker <= 0xEF and not (marker == 0xEE and payload.startswith(_ADOBE)):
                found.append(f"an APP{marker - 0xE0} segment another app keeps")
    except JpegError:
        return found
    end = end_of(data, scan_at) if scan_at else None
    if end is not None and data[end:].strip(b"\0"):
        found.append("data after its picture ends (a motion photo's video, say)")
    return found


# The words.

WHY: Mapping[Why, str] = {
    "raw": "Camera RAW: the camera's own data, kept as it is",
    "heif": "HEIC: a phone's own format, small already",
    "compact": "AVIF, WebP or JPEG XL already",
    "gif": "GIF: often animated, with little to gain",
    "hdr": "HDR photos: Smaller would make their gain map again, so Exact keeps them",
    "huge": "Too big for the new format",
    "other": "A format Mado doesn't shrink",
    "unread": "Not read yet",
    "damaged": "Won't open",
    "queued": "Waiting in the queue",
    "away": "On a drive that isn't connected",
    "taken": (
        "Another picture has the same new name, beside it or deleted and waiting in quarantine"
    ),
}


def left_words(name: str, why: str) -> str:
    """A picture left as it was after a file check, in a sentence saying what Mado did."""
    return f"Mado left {name} as it is: {why}."


def not_smaller(name: str, made: Into, before: int, after: int) -> str:
    return (
        f"Mado left {name} as it is: as {made} it would be {_size(after)} against "
        f"{_size(before)}, not enough smaller to be worth it."
    )


def _size(count: int) -> str:
    if count >= 1 << 20:
        return f"{count / (1 << 20):.1f} MB"
    return f"{max(1, round(count / 1024))} KB"
