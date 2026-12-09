"""Making a picture to its recipe, and saving it: the work of a job (mado/jobs.py).

1. Reading: the picture decoded at full size, as the library reads it, turned upright.
2. Editing: its edits made in order at its own size (mado/editing.py): parts erased, cut out or
   blurred behind, as the Edit tab picked them, or its subject cut out.
3. Shaping: cropped around its subject (the crop is the part kept, resized from exactly), or its
   edges extended by LaMa (mado/extend.py).
4. Fixing: JPEG blocks, darkness, noise and blur taken out of the part kept (mado/fixing.py),
   before it grows, as the whole picture measures: once it's measured, the plan is made again
   for how dark it is, so a picture that isn't dark isn't brightened, or named for it.
5. Making: four times bigger through the AI model a tile at a time, then resized exactly, or
   without AI for pixel art, screenshots and a picture already big enough (mado/upscale.py).
   With no size, the picture keeps its pixels.
6. Depth: portrait blur, fog and tilt-shift (mado/depth.py), at the size made, from the depth
   of the picture as its edits left it, placed as the picture is.
7. Painting: a painting style (mado/painting.py): a painter's or a picture's style painted at
   the working size and made the size made by plain resampling, a classic means drawn at that
   size; mixed with the picture at its strength; only on a part, as a look is.
8. Looking: its look and finishing touches (mado/looks.py), at the size made, so grain and dust
   never grow into blobs; only on a part, through its mask placed as the picture is.
9. Saving: as a new picture beside the original (or in a folder the owner chose), named after
   it with what it was made for and with, or in the original's place, the original going into
   quarantine; either way written beside first, checked, then put in place, and in History.

What Mado sees in a picture (what it is, where its subject is, its colours) is worked out once
a picture and kept for the engine's life, so the tabs and the job agree.
"""

import json
import logging
import shutil
import sqlite3
import threading
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import datetime
from math import ceil
from pathlib import Path
from typing import Literal, cast

import numpy as np
import numpy.typing as npt
from PIL import Image

from mado import encode, hardware, hdr, history, jpegxl, own_looks, own_styles
from mado.ai import (
    BIREFNET,
    COLOURER,
    COLOURER_FILE,
    DEPTH,
    DEPTH_FILE,
    DETECTOR,
    DETECTOR_FILE,
    FIX_OVERLAP,
    FIX_TILE,
    LAMA,
    MIGAN,
    SAM,
    Ai,
    Timer,
)
from mado.core.depth import DepthError, Depthing, depthing_from
from mado.core.edits import (
    Blur,
    CutOut,
    Edit,
    EditError,
    Erase,
    Subject,
    editing_from,
    models_for,
    parts_from,
)
from mado.core.estimate import key, seconds_for, speed
from mado.core.files import Kind as FileKind
from mado.core.files import kind_of
from mado.core.fixes import FixError, fixing_from, jpeg_quality, stages, unchanged
from mado.core.fixes import models_for as fix_models
from mado.core.framing import Box, subject
from mado.core.gainmap import GainMap
from mado.core.gains import edited as gains_edited
from mado.core.gains import flat as gains_flat
from mado.core.gains import looked as gains_looked
from mado.core.gains import painted as gains_painted
from mado.core.gains import restored as gains_restored
from mado.core.gains import sized as gains_sized
from mado.core.hardware import Place, overlap_for, tile_for
from mado.core.jpegs import JpegError, names_a_place, names_someone
from mado.core.kind import Kind, guess
from mado.core.looks import Look
from mado.core.masks import Mask
from mado.core.models import BEST_PHOTO, Quality
from mado.core.naming import EXTENSIONS, aside_name, new_name, replacement_name
from mado.core.painting import Painting, Style, classic, mado_style, mixed
from mado.core.quality import HDR_FORMATS, Format, gives_back_its_jpeg
from mado.core.recipe import Plan, Recipe, Sizing, Styling, plan
from mado.core.restore import Colours, RestoreError, Restoring, colours_of, restoring_from
from mado.core.restore import Kind as ColourKind
from mado.core.restore import models_for as restore_models
from mado.core.restore import unchanged as restore_unchanged
from mado.core.sizes import DPI, Screen, SizeError, resolve
from mado.core.tiles import count
from mado.core.touches import named
from mado.depth import Depths, depthed, gains_depthed
from mado.directml import ModelError
from mado.editing import EditingError, Editor, cut_quality, picture_key
from mado.extend import Filler, canvas_around, extended, squares_needed
from mado.fixing import MARGIN, Measure, fixed, measure
from mado.hardware import Here
from mado.jobs import (
    PARTIAL,
    DriveGoneError,
    HeldError,
    JobError,
    NoRoomError,
    Stage,
    drive_of,
    drive_there,
    note_writing,
)
from mado.libraw import Reader
from mado.looks import seed_of, styled
from mado.painting import MICROAST, Painter
from mado.pictures import (
    Command,
    InUseError,
    NeedsFfmpegError,
    NeedsReaderError,
    PictureGoneError,
    UnreadableError,
    decode,
    read_exif,
)
from mado.quarantine import InUseMoveError, MoveError, Quarantine, movable, move
from mado.restoring import RestoringError, fill_squares
from mado.upscale import (
    Pixels,
    StoppedError,
    bled,
    by_pixels,
    resize_alpha,
    smaller,
    smoothly,
    through_model,
)

log = logging.getLogger(__name__)

type Report = Callable[[Stage, float], None]  # the stage, and how far within it, 0 to 1

GREY_MODES = ("L", "LA", "I", "I;16", "1", "F")  # a black and white picture's modes
_SMALL = 512  # the copy what a picture is is guessed from, when it's bigger than _AS_IS
_AS_IS = 1024  # pictures this small are looked at pixel by pixel
_GREY = 128  # the grey copy its subject is found in
_COLOURS = 512  # the copy what its colours are is measured on (made 256 there, so grain averages)


@dataclass(frozen=True)
class Picture:
    """The picture a job makes from, as the library knows it."""

    path: Path
    kind: FileKind
    format: str | None
    camera: str | None


@dataclass(frozen=True)
class Seen:
    """What Mado sees in a picture: what it is, where its subject is, and its colours."""

    kind: Kind
    focus: tuple[float, float]
    width: int
    height: int
    profile: str | None  # its colour profile's name: "Display P3"
    alpha: bool  # it has see-through parts
    grey: bool = False  # black and white
    jpeg: int | None = None  # the quality a JPEG was saved at, from its tables; None otherwise
    colours: ColourKind = "colour"  # black and white, a toned print (sepia), or a colour photo
    tone: Literal["sepia", "toned"] | None = None  # a toned print's: sepia's brown, or another
    hdr: Literal["none", "hdr", "unreadable"] = "none"  # an HDR photo's gain map, read or not


@dataclass(frozen=True)
class Saving:
    how: Literal["new", "replace"]
    format: Format
    quality: int | None
    folder: Path | None = None  # new pictures: here, not beside the original
    keep_camera: bool = True
    keep_colours: bool = True
    keep_location: bool = False
    keep_hdr: bool = True  # an HDR photo's gain map, in a format that holds one


@dataclass(frozen=True)
class Saved:
    path: Path
    history_id: int
    bytes: int


class SavingError(Exception):
    """The picture was made but couldn't be kept, with a sentence saying why. The original is as
    it was."""


class InUseSavingError(SavingError):
    """The original couldn't be replaced: another app has it open. Nothing was saved."""


class FullError(SavingError):
    """The drive a picture was being saved to filled up."""

    def __init__(self, folder: Path) -> None:
        drive = folder.drive or folder.anchor or str(folder)
        super().__init__(
            f"There isn't enough space on {drive} for it, so nothing was saved and the original "
            "is as it was. Free some there, then try again."
        )
        self.drive = drive


@dataclass(frozen=True)
class Naming:
    """What a picture made is called, and what History says of it."""

    width: int
    height: int
    named: str  # what its name says it was made for and with: "TV 8K, Warm film"
    made_for: str | None
    look: str | None
    edit: str | None = None  # what was edited: "erased a part"
    fix: str | None = None  # what the fixes did: "took out noise"
    depth: str | None = None  # the depth tools: "portrait blur at f/2.8 and fog"
    restore: str | None = None  # what restoring did: "filled its scratches and dust"

    @classmethod
    def of(cls, made: Plan) -> Naming:
        return cls(
            made.width,
            made.height,
            made.named,
            made.made_for,
            made.look,
            made.edit,
            made.fix,
            made.depth,
            made.restore,
        )


class MissingStyleError(ValueError):
    """A recipe's painting style that isn't there any more (the owner deleted it, or it was left
    out of Mado), with a sentence."""

    def __init__(self) -> None:
        super().__init__(
            "Its painting style isn't in your styles any more, so nothing was made and the "
            "original is as it was. Pick another style, then save again."
        )


class MissingLookError(ValueError):
    """A recipe's look that isn't there any more (the owner deleted it), with a sentence."""

    def __init__(self) -> None:
        super().__init__(
            "Its look isn't in your looks any more, so nothing was made and the original is as "
            "it was. Pick another look, then save again."
        )


def see(image: Image.Image, picture: Picture, size: tuple[int, int] | None = None) -> Seen:
    """What a picture is and where its subject is, from the picture decoded at full size, or from
    a smaller copy of it (its thumbnail) with its own `size` as shown."""
    rgb = image.convert("RGB")
    longest = max(rgb.size)
    small = rgb if longest <= _AS_IS else _shrunk(rgb, _SMALL, Image.Resampling.NEAREST)
    grey = np.asarray(_shrunk(rgb.convert("L"), _GREY, Image.Resampling.BOX), np.float32)
    grey /= 255.0
    width, height = size or image.size
    kind = guess(
        np.asarray(small),
        name=picture.path.name,
        camera=picture.camera,
        format_=picture.format,
        width=width,
        height=height,
    )
    profile = image.info.get("icc_profile")
    colours = _colours(image)
    return Seen(
        kind=kind,
        focus=subject(grey),
        width=width,
        height=height,
        profile=encode.profile_name(profile if isinstance(profile, bytes) else None),
        alpha=_see_through(image),
        grey=image.mode in GREY_MODES,
        # A JPEG XL Mado shrank keeps its JPEG, blocks and tables too.
        jpeg=jpeg_quality_of(picture.path) if picture.format in ("JPEG", "JPEG XL") else None,
        colours=colours.kind,
        tone=colours.tone,
        hdr=hdr.facts(picture.path).state if picture.kind != "raw" else "none",
    )


def _colours(image: Image.Image) -> Colours:
    """What a picture's colours are (mado/core/restore.py), from a small copy of it, its
    see-through parts left out: a grey picture's are black and white whatever it measures."""
    if image.mode in GREY_MODES:
        return Colours("grey", None, 0.0, 0.0)
    small = _shrunk(image, _COLOURS, Image.Resampling.BOX)
    colours, alpha = split_alpha(small)
    shown = None if alpha is None else alpha > 0
    return colours_of((colours / np.float32(255)).astype(np.float32), shown)


def jpeg_quality_of(path: Path) -> int | None:
    """A JPEG's own quality, from its tables (read from its header, nothing decoded; a JPEG XL's
    from the JPEG it keeps); None for any other file, or one that can't be read."""
    try:
        with Image.open(path) as image:
            if image.format not in ("JPEG", "JXL"):
                return None
            tables = cast("dict[int, list[int]]", getattr(image, "quantization", {}) or {})
    except OSError, ValueError, Image.DecompressionBombError:
        return None
    return jpeg_quality(tables)


def _see_through(image: Image.Image) -> bool:
    """Whether a picture has parts that are see-through, not only a channel for them."""
    if "transparency" in image.info:
        return True
    if "A" not in image.getbands():
        return False
    lowest = image.getchannel("A").getextrema()[0]
    return isinstance(lowest, int | float) and lowest < 255


class Sight:
    """What Mado sees in each picture, by its version, worked out once; and the picture last
    decoded at full size, the canvas last extended and the picture last made small for a preview,
    kept for the previews that follow. Each is made under a lock of its own, so two asking at once
    (the Looks tab's picture with its look and without) wait for one making, not make it twice."""

    def __init__(self, ffmpeg: Callable[[], Command | None], reader: Reader | None = None) -> None:
        self._ffmpeg = ffmpeg
        self.reader = reader  # camera RAW's, once it's there
        self._seen: dict[tuple[str, str], Seen] = {}
        self._decoded: tuple[tuple[str, str], Image.Image] | None = None
        self._extended: tuple[tuple[object, ...], tuple[Pixels, Box, tuple[int, int]]] | None = None
        self._fitted: tuple[tuple[object, ...], Image.Image] | None = None
        self._measured: dict[tuple[object, ...], Measure] = {}
        self._lock = threading.Lock()  # what's kept
        self._decoding = threading.Lock()
        self._extending = threading.Lock()
        self._fitting = threading.Lock()

    def fitted(self, key: tuple[object, ...], make: Callable[[], Image.Image]) -> Image.Image:
        """The picture made small for a preview (`key` says which picture, shape and size), the
        last one kept: the next look tried on it takes moments."""
        with self._fitting:
            with self._lock:
                if self._fitted is not None and self._fitted[0] == key:
                    return self._fitted[1]
            image = make()
            with self._lock:
                self._fitted = (key, image)
            return image

    def measured(self, key: tuple[object, ...], image: Callable[[], Image.Image]) -> Measure:
        """What the fixes take from the whole picture (`key` says which picture, version and
        edits; `image` is it as the edits leave it), worked out once."""
        with self._lock:
            found = self._measured.get(key)
        if found is not None:
            return found
        found = measure(image())
        with self._lock:
            if len(self._measured) > 64:
                self._measured.clear()
            self._measured[key] = found
        return found

    def picture(self, picture: Picture, version: str) -> Image.Image:
        """The picture decoded at full size, upright. Raises what decoding raises."""
        key = (str(picture.path).casefold(), version)
        with self._decoding:
            with self._lock:
                if self._decoded is not None and self._decoded[0] == key:
                    return self._decoded[1]
            image = decode(
                picture.path,
                picture.kind,
                longest=None,
                ffmpeg=self._ffmpeg(),
                reader=self.reader,
            )
            with self._lock:
                self._decoded = (key, image)
            return image

    def of(self, picture: Picture, version: str) -> Seen:
        """What Mado sees in the picture."""
        key = (str(picture.path).casefold(), version)
        with self._lock:
            found = self._seen.get(key)
        if found is not None:
            return found
        found = see(self.picture(picture, version), picture)
        with self._lock:
            if len(self._seen) > 200:
                self._seen.clear()
            self._seen[key] = found
        return found

    def glance(
        self,
        picture: Picture,
        version: str,
        size: tuple[int, int],
        thumbnail: Callable[[], Path],
    ) -> Seen:
        """What Mado sees in the picture at a glance, without decoding it whole: from its
        thumbnail (made now if it hasn't been) and its `size` as the library read it. Enough for
        a plan that asks for nothing, which a picture's page asks for as it opens: going through
        pictures, none is decoded whole (a camera RAW developed, a huge picture) while another's
        tools wait. What it saw whole, it says instead."""
        key = (str(picture.path).casefold(), version)
        with self._lock:
            found = self._seen.get(key)
        if found is not None:
            return found
        try:
            with Image.open(thumbnail()) as small:
                small.load()
                return see(small, picture, size)
        except (OSError, ValueError) as error:
            raise UnreadableError(f"Mado couldn't open it ({error}).") from error

    def extended(
        self,
        picture: Picture,
        version: str,
        canvas: Box,
        fill: Callable[[], Filler],
        *,
        image: Image.Image | None = None,
        also: object = None,
    ) -> tuple[Pixels, Box, tuple[int, int]]:
        """The picture (or `image`, the picture as its edits left it, which `also` names) on an
        extended canvas, its new edges drawn by LaMa: the last one kept. A picture with
        see-through parts comes with them as a fourth channel, carried onto the canvas as Save
        carries them."""
        key = (str(picture.path).casefold(), version, canvas, also)
        with self._extending:
            with self._lock:
                if self._extended is not None and self._extended[0] == key:
                    return self._extended[1]
            shown = image if image is not None else self.picture(picture, version)
            colours, clear = split_alpha(shown)
            pixels, kept, at = extended(colours, canvas, fill())
            if clear is not None:
                spread = _extended_alpha(clear, pixels.shape[1], pixels.shape[0], at)
                pixels = np.dstack([pixels, spread])
            made = (pixels, kept, at)
            with self._lock:
                self._extended = (key, made)
            return made


def planned(
    recipe: Recipe,
    seen: Seen,
    starts_on: dict[Literal["photo", "drawing"], Quality],
    fix_starts_on: Quality = "fast",
    stops: float | None = None,
) -> Plan:
    """The plan for a recipe, from what Mado sees in the picture (and `stops`, how dark it
    measures as its edits leave it, once the dark photo fix has measured it)."""
    return plan(
        recipe,
        seen.width,
        seen.height,
        guessed_kind=seen.kind,
        found_focus=seen.focus,
        starts_on=starts_on,
        fix_starts_on=fix_starts_on,
        stops=stops,
        jpeg_saved_at=seen.jpeg,
        colours=seen.colours,
    )


@dataclass(frozen=True)
class Made:
    """A picture made, and its plan as it was made: made again for how dark the picture measured,
    when the dark photo fix asked; and an HDR photo's gain map, as the tools left it (None when
    it was none, or they left no HDR)."""

    image: Image.Image
    plan: Plan
    gain: GainMap | None = None


def make(
    image: Image.Image,
    made: Plan,
    ai: Ai,
    *,
    report: Report,
    stop: Callable[[], bool],
    timer: Timer | None = None,
    seed: int = 0,
    editor: Editor | None = None,
    key: str = "",
    keep: bool = True,
    fix_timer: Timer | None = None,
    replan: Callable[[float], Plan] | None = None,
    depths: Depths | None = None,
    found_focus: tuple[float, float] = (0.5, 0.5),
    gain: GainMap | None = None,
) -> Made:
    """The picture made to its plan, from the picture decoded at full size and upright: its
    edits (by `editor`, `key` naming the picture and its version, keeping their masks unless
    it's a batch's picture, made once), restoring at its own size (its scratches filled, its
    colour), its fixes on the part kept, its size, its depth tools at
    that size (by `depths`, from the depth of the picture as its edits left it; portrait blur in
    focus at its subject, or `found_focus` without one, unless it says where), its painting
    style, then its look and touches at that size (`seed` grows them), the style and the look
    only on a part when they say so. Its colour profile comes with it, and an HDR photo's gain
    map (`gain`, upright as the picture) follows every step (mado/core/gains.py). A dark
    photo's fix measures the picture as restoring leaves it, and `replan` makes the plan again
    for how dark it is. Raises StoppedError when stopped, ModelError when a model can't run,
    EditingError for edits Mado can't make, RestoringError for a mask Mado won't fill."""
    edits = made.editing.edits if made.editing else ()
    parts = made.styling.parts if made.styling else ()
    painted_parts = made.painting.parts if made.painting else ()
    restoring = made.restoring
    if (edits or parts or painted_parts or restoring) and editor is None:
        raise EditingError("Mado can't make edits here.")
    edited = image
    if edits and editor is not None:
        report("editing", 0.0)
        recorded: dict[int, Mask] = {}
        edited = editor.state(
            image,
            key,
            edits,
            stop=stop,
            report=lambda done: report("editing", done / len(edits)),
            keep=keep,
            masks=recorded,
        )
        if gain is not None:
            gain = _gain_edited(gain, edits, recorded, editor, image.size, key)
    restored = edited
    if restoring is not None and editor is not None:
        if stop():
            raise StoppedError
        report("restoring", 0.0)
        restored = editor.restored(edited, key, edits, restoring, stop=stop, keep=keep)
        report("restoring", 1.0)
        if gain is not None:
            gain = _gain_restored(gain, edited, restoring, editor, key, edits, keep=keep)
    measured = None
    if made.fixing is not None and made.fixing.dark is not None:  # only the dark fix measures
        measured = measure(restored)
        if replan is not None:
            made = replan(measured.stops)
    sized = (
        restored
        if made.method == "keep" and made.fixing is None
        else _sized(restored, made, ai, report, stop, timer, measured, fix_timer)
    )
    if gain is not None:  # the fixes keep it as it is; the size crops and resizes it
        gain = gains_sized(gain, made.frame, restored.size, (made.width, made.height))
    if made.depthing is not None:
        if depths is None or editor is None:
            raise EditingError("Mado can't make the depth tools here.")
        report("depthing", 0.0)
        sized, gain = depth_made(
            image,
            edited,
            sized,
            made,
            made.depthing,
            depths,
            editor,
            key=key,
            keep=keep,
            found_focus=found_focus,
            stop=stop,
            gain=gain,
        )
        report("depthing", 1.0)
    if made.painting is not None:
        if stop():
            raise StoppedError
        report("painting", 0.0)
        painted = paint(sized, made.painting, ai.painter)
        where: npt.NDArray[np.float32] | None = None
        if painted_parts and editor is not None:
            mask = editor.look_mask(image, key, edits, painted_parts, keep=keep)
            painted = only_on(painted, sized, placed(mask, made, painted.size))
            if gain is not None:
                shown = placed(mask, made, gain.size)
                where = (np.asarray(shown, np.float32) / 255.0).astype(np.float32)
        if gain is not None:
            gain = gains_painted(gain, made.painting, where)
        report("painting", 1.0)
        sized = painted
    if made.styling is None:
        return Made(sized, made, _kept_gain(gain))
    report("looking", 0.0)
    looked = styled(sized, made.styling, seed=seed, stop=stop)
    if parts and editor is not None:
        mask = editor.look_mask(image, key, edits, parts, keep=keep)
        looked = only_on(looked, sized, placed(mask, made, looked.size))
    if gain is not None:
        gain = gains_looked(gain)
    report("looking", 1.0)
    return Made(looked, made, _kept_gain(gain))


def _gain_edited(
    gain: GainMap,
    edits: tuple[Edit, ...],
    recorded: dict[int, Mask],
    editor: Editor,
    size: tuple[int, int],
    key: str,
) -> GainMap | None:
    """An HDR photo's gain map as the edits leave it, each by its mask: those made now as they
    were made, the rest as they were kept. None when one isn't there to follow (no HDR kept)."""
    kept = editor.masks_of(size, key, edits) if len(recorded) < len(edits) else []
    masks = [
        recorded[at] if at in recorded else (kept[at] if kept else None) for at in range(len(edits))
    ]
    steps = [(edit, mask) for edit, mask in zip(edits, masks, strict=True) if mask is not None]
    if len(steps) < len(edits):
        log.warning("An edit's mask wasn't there to follow, so the HDR wasn't kept.")
        return None
    return gains_edited(gain, steps)


def _gain_restored(
    gain: GainMap,
    edited: Image.Image,
    restoring: Restoring,
    editor: Editor,
    key: str,
    edits: tuple[Edit, ...],
    *,
    keep: bool = True,
) -> GainMap:
    """An HDR photo's gain map as restoring leaves its picture (`edited`, as its edits left it):
    filled where its scratches were, and one channel when its colour is brought in or back
    (mado/core/gains.py)."""
    filled = (
        editor.filled_mask(edited, key, edits, restoring, keep=keep)
        if restoring.scratches is not None
        else None
    )
    recoloured = restoring.colour is not None or restoring.faded is not None
    return gains_restored(gain, filled, recoloured=recoloured)


def _kept_gain(gain: GainMap | None) -> GainMap | None:
    """A gain map worth keeping: one that still brightens something."""
    return None if gain is None or gains_flat(gain) else gain


def paint(
    image: Image.Image,
    painting: Painting,
    painter: Painter,
    *,
    working: Image.Image | None = None,
    reach: float | None = None,
) -> Image.Image:
    """The picture, as the size step left it, with its painting: a painter's or a picture's style
    painted at the working size (`working`, when a preview has it already) and made this size by
    plain resampling, or a classic means drawn at this size (`reach`: a hundredth of the picture
    made's short side, in these pixels, when this isn't all of it); mixed with the picture at its
    strength, in the picture's own colours when asked. Its see-through parts and colour profile
    are kept, and a grey picture comes back grey when the painting leaves it so. Raises
    ModelError when the style's network can't run."""
    profile = image.info.get("icc_profile")
    grey = image.mode in GREY_MODES
    pixels, alpha = split_alpha(image)
    picture = Image.fromarray(pixels, "RGB")
    style = painting.style
    if style.kind == "classic":
        drawn = classic(picture, style, painting.amount, reach=reach or min(picture.size) / 100)
    else:
        small = working if working is not None else painter.paint(picture, style)
        drawn = small.resize(picture.size, Image.Resampling.LANCZOS)
    result = mixed(drawn, picture, painting.strength, colours=painting.keeps_colours)
    if alpha is not None:
        result.putalpha(Image.fromarray(alpha, "L"))
    elif grey and _all_grey(result):
        result = result.convert("L")
    if isinstance(profile, bytes):
        result.info["icc_profile"] = profile
    return result


def _all_grey(image: Image.Image) -> bool:
    pixels = np.asarray(image)
    return bool(
        np.array_equal(pixels[..., 0], pixels[..., 1])
        and np.array_equal(pixels[..., 1], pixels[..., 2])
    )


def placed(mask: npt.NDArray[np.uint8], made: Plan, size: tuple[int, int]) -> Image.Image:
    """A mask at the picture's own size, placed as the size step places the picture (cropped, or
    on its extended canvas, where what's at the picture's edge carries on), `size` big."""
    height, width = mask.shape
    frame = made.frame
    if frame.shape == "extend" and frame.sides != "none":
        left, top, canvas_width, canvas_height = canvas_around(frame.canvas, width, height)
        padded = np.pad(
            mask,
            ((top, canvas_height - top - height), (left, canvas_width - left - width)),
            mode="edge",
        )
        kept = Box(
            frame.canvas.x + left, frame.canvas.y + top, frame.canvas.width, frame.canvas.height
        )
        shown = Image.fromarray(padded, "L")
    else:
        kept = frame.kept
        shown = Image.fromarray(mask, "L")
    box = (kept.x, kept.y, kept.x + kept.width, kept.y + kept.height)
    return shown.resize(size, Image.Resampling.BILINEAR, box=box)


def only_on(looked: Image.Image, plain: Image.Image, mask: Image.Image) -> Image.Image:
    """A look only where the mask says, the picture as it was elsewhere."""
    profile = looked.info.get("icc_profile")
    joined = Image.composite(looked, plain.convert(looked.mode), mask)
    if isinstance(profile, bytes):
        joined.info["icc_profile"] = profile
    return joined


def depth_made(
    image: Image.Image,
    edited: Image.Image,
    sized: Image.Image,
    made: Plan,
    depthing: Depthing,
    depths: Depths,
    editor: Editor,
    *,
    key: str,
    keep: bool,
    found_focus: tuple[float, float],
    stop: Callable[[], bool] = lambda: False,
    gain: GainMap | None = None,
) -> tuple[Image.Image, GainMap | None]:
    """`sized`, the picture made (or a preview of it, its own size), with its depth tools: from
    the depth of the picture (`image`, decoded; `key` naming it and its version) as its edits
    left it (`edited`, made once already; tilt-shift alone needs none), portrait blur with the
    subject's own edges, each placed as the size step places the picture; and an HDR photo's
    gain map (`gain`, at its own size) given the same tools. Raises ModelError when a model
    can't run, EditingError, StoppedError when stopped."""
    edits = made.editing.edits if made.editing else ()
    width, height = edited.size
    if depthing.portrait is not None or depthing.fog is not None:
        near = depths.read(image, key, edits, keep=keep, edited=edited).near
    else:
        near = np.zeros((2, 2), np.float32)  # tilt-shift goes by place alone
    mask = None
    if depthing.portrait is not None:
        quality = depthing.portrait.quality or cut_quality(depths.ai)
        found, _place = editor.subject(image, key, edits, quality, keep=keep, edited=edited)
        if found.any():
            mask = np.asarray(placed(found, made, sized.size))
    made_image = depthed(
        sized,
        depthing,
        near,
        canvas_of(made),
        (width, height),
        mask=mask,
        found_focus=found_focus,
        stop=stop,
    ).image
    if gain is not None:
        gain = gains_depthed(
            gain,
            sized,
            depthing,
            near,
            canvas_of(made),
            (width, height),
            mask=mask,
            found_focus=found_focus,
        )
    return made_image, gain


def canvas_of(made: Plan) -> tuple[float, float, float, float]:
    """The part of the picture a plan makes, in its pixels: its crop, or its canvas when its
    edges are extended."""
    frame = made.frame
    shown = frame.canvas if frame.shape == "extend" and frame.sides != "none" else frame.kept
    return (shown.x, shown.y, shown.width, shown.height)


def _sized(
    image: Image.Image,
    made: Plan,
    ai: Ai,
    report: Report,
    stop: Callable[[], bool],
    timer: Timer | None,
    measured: Measure | None = None,
    fix_timer: Timer | None = None,
) -> Image.Image:
    """The picture cropped or extended, its fixes made on the part kept (as `measured` from the
    whole picture, when the dark photo fix measured it), and made the size its plan says."""
    profile = image.info.get("icc_profile")
    grey = image.mode in GREY_MODES
    pixels, alpha = split_alpha(image)
    kept = made.frame.kept
    target = (made.width, made.height)
    at = (0, 0)  # where the picture is on what's made: its canvas, when extended
    if made.frame.shape == "extend" and made.frame.sides != "none":
        report("shaping", 0.0)
        fill = ai.filler()  # LaMa's time apart: the timer learns the upscaler's pace
        pixels, kept, at = extended(
            pixels,
            made.frame.canvas,
            fill,
            told=lambda done, total: report("shaping", done / total),
            stop=stop,
        )
        if alpha is not None:
            alpha = _extended_alpha(alpha, pixels.shape[1], pixels.shape[0], at)
    if made.fixing is not None:
        report("fixing", 0.0)
        pixels, kept, cut = fixed_part(
            pixels,
            kept,
            made,
            measured,
            ai,
            at=at,
            told=lambda done, total: report("fixing", done / max(total, 1)),
            stop=stop,
            timer=fix_timer,
        )
        if alpha is not None:
            alpha = np.ascontiguousarray(alpha[cut[1] : cut[3], cut[0] : cut[2]])
    if made.method != "keep":  # a picture only fixed isn't made bigger: no step to show for it
        report("making", 0.0)
    match made.method:
        case "ai":
            assert made.model is not None  # noqa: S101 - the plan names one for "ai"
            tiling = ai.tiling(made.model, timer)
            out = through_model(
                pixels,
                kept,
                target,
                tiling,
                told=lambda done, total: report("making", done / total),
                stop=stop,
            )
        case "pixels":
            out = by_pixels(pixels, kept, target)
        case "smooth":
            out = smoothly(pixels, kept, target)
        case "shrink" | "keep":
            out = smaller(pixels, kept, target)
    result = Image.fromarray(out)
    if alpha is not None:
        result.putalpha(Image.fromarray(resize_alpha(alpha, kept, target)))
    elif grey:
        result = result.convert("L")
    if isinstance(profile, bytes):
        result.info["icc_profile"] = profile
    return result


def fixed_part(
    pixels: Pixels,
    kept: Box,
    made: Plan,
    measured: Measure | None,
    ai: Ai,
    *,
    at: tuple[int, int] = (0, 0),
    told: Callable[[int, int], None] = lambda _done, _total: None,
    stop: Callable[[], bool] = lambda: False,
    timer: Timer | None = None,
) -> tuple[Pixels, Box, tuple[int, int, int, int]]:
    """The part of `pixels` a plan keeps, in whole pixels, with its fixes made: the part, where
    the kept box is on it, and where it was cut from (left, top, right, bottom). It's fixed with
    the picture round it (`MARGIN`, as a preview of a part is), so its edges see what's beside
    them, then cut back. `at` is where the picture itself is on `pixels` (its canvas, when
    extended), so the fixes go by the picture's own places."""
    assert made.fixing is not None  # noqa: S101 - asked for with fixes
    height, width = pixels.shape[:2]
    left, top = max(int(kept.x), 0), max(int(kept.y), 0)
    right = min(ceil(kept.x + kept.width), width)
    bottom = min(ceil(kept.y + kept.height), height)
    outer_left, outer_top = max(left - MARGIN, 0), max(top - MARGIN, 0)
    outer_right, outer_bottom = min(right + MARGIN, width), min(bottom + MARGIN, height)
    around = np.ascontiguousarray(pixels[outer_top:outer_bottom, outer_left:outer_right])
    made_around = fixed(
        around,
        made.fixing,
        measured,
        made.fix_quality,
        ai,
        at=(outer_left - at[0], outer_top - at[1]),
        told=told,
        stop=stop,
        timer=timer,
    )
    made_part = np.ascontiguousarray(
        made_around[top - outer_top : bottom - outer_top, left - outer_left : right - outer_left]
    )
    moved = Box(kept.x - left, kept.y - top, kept.width, kept.height)
    return made_part, moved, (left, top, right, bottom)


def write(
    result: Image.Image,
    picture: Picture,
    size: tuple[int, int],
    saving: Saving,
    path: Path,
    *,
    dpi: int | None,
    reader: Reader | None = None,
    gain: GainMap | None = None,
) -> int:
    """Writes a picture made to `path` as Save would (its format and quality, and what's kept of
    its original: a camera RAW's by `reader`; an HDR photo's gain map, `gain`, in a format that
    holds one), checks it, and says how many bytes it came to. Raises encode.SaveError."""
    profile = result.info.get("icc_profile")
    kept_profile = profile if isinstance(profile, bytes) else None
    image = result
    if kept_profile is not None and not saving.keep_colours:
        image, kept_profile = encode.in_srgb(result, kept_profile), None
    exif = encode.prepared_exif(
        read_exif(picture.path, picture.kind, reader),
        keep_camera=saving.keep_camera,
        keep_location=saving.keep_location,
        size=size,
        dpi=dpi,
    )
    keeps_hdr = gain is not None and saving.keep_hdr and saving.format in HDR_FORMATS
    encode.save(
        image,
        path,
        saving.format,
        saving.quality,
        exif=exif,
        profile=kept_profile,
        dpi=dpi,
        gain_map=gain if keeps_hdr else None,
    )
    encode.check(path, size)
    return path.stat().st_size


def its_jpeg(picture: Picture, saving: Saving, seen: Seen) -> bytes | None:
    """The very JPEG a JPEG XL keeps, when saving it as it is in JPEG gives that back, byte for
    byte: asked for at the quality it was saved at or more, its date and camera's details and
    its colours kept, its HDR kept (or no gain map in it, read or not), where it was taken kept
    (or not said), and no one in it named (face tags another app wrote, which Save never writes
    into a copy). None when it's made as before, so nothing left unticked goes with it."""
    if picture.format != jpegxl.FORMAT or saving.format != "JPEG":
        return None
    try:
        jpeg = jpegxl.jpeg_of(picture.path)
        placed, named = names_a_place(jpeg), names_someone(jpeg)
    except OSError, JpegError:
        return None  # made as before, which says what's wrong with it
    leaves_out = (
        not saving.keep_camera
        or not saving.keep_colours
        or (seen.hdr != "none" and not saving.keep_hdr)
        or (placed and not saving.keep_location)
        or named
    )
    return jpeg if gives_back_its_jpeg(saving.quality, seen.jpeg, leaves_out=leaves_out) else None


def write_its_jpeg(jpeg: bytes, path: Path) -> int:
    """Writes the very JPEG a picture keeps to `path`, checks it came out byte for byte, and says
    how many bytes it came to. Raises encode.SaveError, or OSError as writing it does."""
    path.write_bytes(jpeg)
    if path.read_bytes() != jpeg:
        raise encode.SaveError("The picture didn't come out whole, so Mado didn't keep it.")
    return len(jpeg)


def into(saving: Saving, original: Path) -> Path:
    """The folder a picture made is saved in: beside its original (or in its place), a folder by
    name beside it ("Edited"), or a folder of its own."""
    if saving.how == "replace" or saving.folder is None:
        return original.parent
    return saving.folder if saving.folder.is_absolute() else original.parent / saving.folder


def keep(
    written: Callable[[Path], int],
    picture: Picture,
    naming: Naming,
    saving: Saving,
    *,
    conn: sqlite3.Connection,
    quarantine: Quarantine,
    now: datetime,
    job_id: int | None,
    writing: Callable[[Path], None] = lambda _path: None,
) -> Saved:
    """Saves a picture made: as a new picture named after what it was made for and with, or in
    its original's place. `written` writes it to the file it's given and says how big it came
    out (`write`, or a copy of one See it first made); `writing` hears that file first, so a job
    cut short knows what to clear away. History's line is written before any picture moves, so a
    job cut short while saving can be finished or taken back from it (mado/jobs.py). Raises
    SavingError (FullError when the drive filled up)."""
    label = naming.named
    extension = EXTENSIONS[saving.format]
    original = picture.path
    folder = into(saving, original)
    if saving.how == "new":
        name = new_name(original.stem, label, extension, lambda each: (folder / each).exists())
        target = folder / name
    else:
        name = replacement_name(original.name, extension)
        target = folder / name
        if target != original and target.exists():  # another picture has that name
            name = aside_name(name, lambda each: (folder / each).exists())
            target = folder / name
    partial = target.with_name(target.name + PARTIAL)
    writing(partial)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        size = written(partial)
    except encode.SaveError as error:
        partial.unlink(missing_ok=True)
        if error.full:
            raise FullError(folder) from None
        raise SavingError(str(error)) from None
    except OSError as error:
        partial.unlink(missing_ok=True)
        if encode.full(error):
            raise FullError(folder) from None
        raise SavingError(_unsaved(folder, error)) from None
    with history.MOVES:  # an undo waits till the picture is in place
        if saving.how == "new":
            entry = history.made(
                conn,
                now=now,
                job_id=job_id,
                name=original.name,
                made_for=naming.made_for,
                look=naming.look,
                original=original,
                result=target,
                edit=naming.edit,
                fix=naming.fix,
                depth=naming.depth,
                restore=naming.restore,
            )
            try:
                target = _into_place(
                    partial,
                    target,
                    (original.stem, label, extension),
                    lambda moved: history.renamed(conn, entry, moved),
                )
            except MoveError as error:
                partial.unlink(missing_ok=True)
                history.forget(conn, entry)
                raise SavingError(str(error)) from None
            return Saved(target, entry, size)
        aside = quarantine.place(original, now)
        entry = history.replaced(
            conn,
            now=now,
            job_id=job_id,
            name=original.name,
            made_for=naming.made_for,
            look=naming.look,
            original=original,
            result=target,
            aside=aside,
            edit=naming.edit,
            fix=naming.fix,
            depth=naming.depth,
            restore=naming.restore,
        )
        _replacing(
            partial, target, original, aside, quarantine, now, lambda: history.forget(conn, entry)
        )
        return Saved(target, entry, size)


def _into_place(
    partial: Path,
    target: Path,
    naming: tuple[str, str, str],
    renamed: Callable[[Path], None],
) -> Path:
    """A new picture from beside its place into it; the next number when the name was taken
    meanwhile, `renamed` hearing it first. `naming` is the original's stem, what it was made for
    and the extension."""
    for _ in range(50):
        try:
            move(partial, target)
            return target
        except MoveError:
            if not target.exists():
                raise
            target = target.parent / new_name(*naming, _taken_in(target.parent))
            renamed(target)
    raise MoveError(f"Mado couldn't find a free name for it in {target.parent}.")


def _taken_in(folder: Path) -> Callable[[str], bool]:
    """Whether a name is taken in a folder."""
    return lambda name: (folder / name).exists()


def _replacing(
    partial: Path,
    target: Path,
    original: Path,
    aside: Path,
    quarantine: Quarantine,
    now: datetime,
    forget: Callable[[], None],
) -> None:
    """The original into quarantine at `aside`, the made picture into its place; the original
    back if that doesn't work, and History's line forgotten (`forget`). Raises SavingError."""
    try:
        quarantine.set_aside(original, now, to=aside)
    except MoveError as error:
        partial.unlink(missing_ok=True)
        forget()
        if isinstance(error, InUseMoveError):
            raise InUseSavingError(str(error)) from None
        raise SavingError(str(error)) from None
    try:
        move(partial, target)
    except MoveError as error:
        partial.unlink(missing_ok=True)
        try:
            quarantine.put_back(aside, original)
        except MoveError:  # the line stays, so History can put it back
            raise SavingError(
                f"{error} The original waits in quarantine, and History puts it back."
            ) from None
        forget()
        raise SavingError(str(error)) from None


def split_alpha(image: Image.Image) -> tuple[Pixels, npt.NDArray[np.uint8] | None]:
    """A picture's colours, with what its see-through parts hide carried in from what shows (so
    making it bigger brings in no dark fringe), and its see-through parts apart: None for a solid
    picture."""
    if image.mode in ("P", "PA", "La", "RGBa") or "transparency" in image.info:
        image = image.convert("RGBA")  # see-through parts as a channel of their own
    pixels: Pixels = np.asarray(image.convert("RGB"))
    if "A" not in image.getbands():
        return pixels, None
    alpha = np.asarray(image.getchannel("A"))
    return bled(pixels, alpha), alpha


def _extended_alpha(
    seen: npt.NDArray[np.uint8], width: int, height: int, at: tuple[int, int]
) -> npt.NDArray[np.uint8]:
    """See-through parts on an extended canvas, the picture's at `at`: what's drawn new is as
    see-through as the picture's edge beside it (a sticker's nothing stays nothing, a solid
    picture's new edges are solid)."""
    left, top = at
    right, bottom = width - left - seen.shape[1], height - top - seen.shape[0]
    return np.pad(seen, ((top, bottom), (left, right)), mode="edge")


def _shrunk(image: Image.Image, longest: int, how: Image.Resampling) -> Image.Image:
    scale = longest / max(image.size)
    if scale >= 1:
        return image
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    return image.resize(size, how)


def _unsaved(folder: Path, error: OSError) -> str:
    if error.errno == 28:  # ENOSPC
        return f"There isn't enough space in {folder} for it. Free some, then try again."
    return f"Mado couldn't save it in {folder}: {error.strerror or error}."


# The jobs' side: what a job's recipe says, how long it should take, and making it.


def recipe_from(
    data: dict[str, object],
    screens: list[Screen],
    looks: Callable[[str], Look | None],
    styles: Callable[[dict[str, object]], Style | None] = lambda _asked: None,
) -> Recipe:
    """A recipe as a job keeps it (JSON: its edit, restore, fix, size, depth, paint and look
    steps, any of them none), the owner's screens naming theirs, `looks` finding a look by its id
    and `styles` a painting step's style (mado/own_styles.py's `resolve`). A job Mado 0.1 kept is
    its size step alone, flat. Raises SizeError for a size Mado can't make, MissingLookError for a
    look that isn't there any more, MissingStyleError for a painting style that isn't, EditError
    for edits it can't make, FixError for fixes it can't read, DepthError for a depth step it
    can't read, RestoreError for a restore step it can't read."""
    if isinstance(data.get("size"), str):  # Mado 0.1's: the size step's fields, flat
        return Recipe(sizing=_sizing_from(data, screens))
    size, look = data.get("size"), data.get("look")
    sizing = (
        _sizing_from(cast("dict[str, object]", size), screens) if isinstance(size, dict) else None
    )
    styling: Styling | None = None
    if isinstance(look, dict):
        asked = cast("dict[str, object]", look)
        found = looks(str(asked.get("look", "")))
        if found is None:
            raise MissingLookError
        strength, amounts = asked.get("strength"), asked.get("touches")
        styling = Styling(
            look=found,
            strength=min(max(float(strength), 0.0), 1.0)
            if isinstance(strength, int | float)
            else 1.0,
            touches=named(cast("dict[str, int]", amounts) if isinstance(amounts, dict) else {}),
            parts=parts_from(asked.get("parts")),
        )
    return Recipe(
        sizing=sizing,
        styling=styling,
        editing=editing_from(data.get("edit")),
        fixing=fixing_from(data.get("fix")),
        depthing=depthing_from(data.get("depth")),
        painting=_painting_from(data.get("paint"), styles),
        restoring=restoring_from(data.get("restore")),
    )


def _painting_from(
    data: object, styles: Callable[[dict[str, object]], Style | None]
) -> Painting | None:
    """The painting step as a job keeps it: its style, strength, whether the picture keeps its
    own colours, a classic style's setting and the parts it's only on. Raises MissingStyleError
    for a style that isn't there any more."""
    if not isinstance(data, dict):
        return None
    asked = cast("dict[str, object]", data)
    style = styles(asked)
    if style is None:
        raise MissingStyleError
    strength, setting = asked.get("strength"), asked.get("setting")
    return Painting(
        style,
        strength=min(max(float(strength), 0.0), 1.0) if isinstance(strength, int | float) else 1.0,
        colours=asked.get("colours") is True,
        setting=min(max(int(setting), 0), 100) if isinstance(setting, int | float) else None,
        parts=parts_from(asked.get("parts")),
    )


def _sizing_from(data: dict[str, object], screens: list[Screen]) -> Sizing:
    """The size step as a job keeps it."""
    focus = data.get("focus")
    point: tuple[float, float] | None = None
    if isinstance(focus, list):
        values = cast("list[object]", focus)
        if len(values) == 2 and all(isinstance(each, int | float) for each in values):
            point = (float(cast("float", values[0])), float(cast("float", values[1])))
    kind, quality = data.get("kind"), data.get("quality")
    return Sizing(
        size=resolve(str(data.get("size", "")), screens),
        shape="extend" if data.get("shape") == "extend" else "crop",
        focus=point,
        kind=kind if kind in ("photo", "drawing", "pixels", "screenshot") else None,
        quality=quality if quality in ("fast", "best") else None,
        clean=data.get("clean") is not False,
    )


def dpi_of(recipe: Recipe) -> int | None:
    """The dots to the inch a picture made to `recipe` says: a print's 300."""
    return DPI if recipe.sizing is not None and recipe.sizing.size.purpose == "print" else None


def saving_from(data: dict[str, object]) -> Saving:
    """How a job saves its picture, as it keeps it (JSON)."""
    format_ = data.get("format")
    quality, folder = data.get("quality"), data.get("folder")
    return Saving(
        how="replace" if data.get("how") == "replace" else "new",
        format=format_ if format_ in ("JPEG", "PNG", "WebP", "AVIF") else "JPEG",
        quality=quality if isinstance(quality, int) else None,
        folder=Path(folder) if isinstance(folder, str) and folder else None,
        keep_camera=data.get("keepCamera") is not False,
        keep_colours=data.get("keepColours") is not False,
        keep_location=data.get("keepLocation") is True,
        keep_hdr=data.get("keepHdr") is not False,
    )


def estimated(
    made: Plan,
    here: Here,
    cut_on: Place | None = None,
    fix_on: Place | None = None,
    paint_on: Place | None = None,
    depth_on: Place | None = None,
    restore_on: tuple[Place, Place] | None = None,
) -> float:
    """How long making a plan takes here, in seconds. `cut_on`: where cutting out a subject at
    its best runs (on the processor, unless the card has a great deal of room); `fix_on`: where
    the fixes' models run (None: where this PC runs the models); `paint_on`: where its painting
    style's network runs (None: where this PC runs the models); `depth_on`: where the depth
    model runs; `restore_on`: where the scratch detector and DDColor run."""
    pixels = made.width * made.height
    canvas = made.frame.canvas
    seconds = _edit_seconds(made, here.place, cut_on or "processor")
    seconds += restore_seconds(made, here.place, restore_on)
    seconds += fix_seconds(made, here, fix_on)
    seconds += depth_seconds(made, depth_on or here.place, cut_on or "processor")
    seconds += paint_seconds(made, paint_on or here.place)
    if made.styling is not None:
        drawn = made.styling.touches.spatial()
        seconds += pixels / 1e6 * (_LOOK_SECONDS + (_TOUCHES_SECONDS if drawn else 0.0))
        if made.styling.parts:
            seconds += _EDIT_SECONDS["mask"] * pixels / 1e6
    if made.frame.shape == "extend" and made.frame.sides != "none":
        width, height = round(made.frame.kept.width), round(made.frame.kept.height)
        left, top, canvas_width, canvas_height = canvas_around(canvas, width, height)
        drawn = squares_needed(
            (canvas_width, canvas_height), (left, top, left + width, top + height)
        )
        seconds += drawn * _LAMA_SECONDS[here.place]
    if made.method != "ai" or made.model is None:
        return seconds + seconds_for(None, here.place, 0, 0, pixels, here.speeds)
    tile = tile_for(made.model, here.place, here.card)
    tiles = count(ceil(canvas.width), ceil(canvas.height), tile, overlap_for(tile))
    return seconds + seconds_for(made.model.id, here.place, tiles, tile, pixels, here.speeds)


def restore_seconds(
    made: Plan, place: Place, restore_on: tuple[Place, Place] | None = None
) -> float:
    """About how long a plan's restoring takes here, at the picture's own size: the detector at
    its two canvases and LaMa over every square of the copy it fills on (scratches usually cross
    most of a picture), DDColor once, and laying colour or faded colours on, by the megapixel.
    `restore_on`: where the detector and DDColor run (None: where this PC runs the models);
    LaMa runs where this PC runs the models."""
    restoring = made.restoring
    if restoring is None:
        return 0.0
    width, height = made.source
    megapixels = width * height / 1e6
    find_on, colour_on = restore_on or (place, place)
    seconds = 0.0
    if restoring.scratches is not None:
        seconds += _FIND_SECONDS[find_on] + fill_squares(width, height) * _FILL_SECONDS[place]
        seconds += _FILL_LAY_SECONDS * megapixels
    if restoring.colour:
        seconds += _COLOUR_SECONDS[colour_on] + _COLOUR_LAY_SECONDS * megapixels
    if restoring.faded:
        seconds += _FADED_LAY_SECONDS * megapixels
    return seconds


# What restoring takes on the owner's PC, measured at 12 MP (docs/stack/restoring.md): the
# detector at both its canvases (0.58 s on the card, 8.8 on the processor), LaMa a square (six
# squares and the fill laid back: 2.9 s and 14.7), DDColor at its square (0.48 and 1.4), and laying
# the fill back, colour (4.1 s) or faded colours (1.2 s) on, a megapixel of the picture.
_FIND_SECONDS: dict[Place, float] = {"card": 0.6, "processor": 8.8}
_FILL_SECONDS: dict[Place, float] = {"card": 0.3, "processor": 2.25}
_COLOUR_SECONDS: dict[Place, float] = {"card": 0.5, "processor": 1.4}
_FILL_LAY_SECONDS = 0.09
_COLOUR_LAY_SECONDS = 0.34
_FADED_LAY_SECONDS = 0.1


def fix_seconds(made: Plan, here: Here, fix_on: Place | None = None) -> float:
    """About how long a plan's fixes take here (their models `fix_on`, or where this PC runs
    the models): each model's tiles over the part kept with its margin (a dark photo's denoise
    as dark as it measures, or as if it's dark till then), and brightening and local contrast by
    the megapixel."""
    if made.fixing is None:
        return 0.0
    width = ceil(made.frame.kept.width) + 2 * MARGIN
    height = ceil(made.frame.kept.height) + 2 * MARGIN
    tiles = count(width, height, FIX_TILE, FIX_OVERLAP)
    place = fix_on or here.place
    seconds = 0.0
    for stage in stages(made.fixing, made.fix_quality, made.fix_stops):
        if stage.model is None:
            seconds += _NUMPY_SECONDS * width * height / 1e6
        else:
            megapixels = tiles * FIX_TILE * FIX_TILE / 1e6
            seconds += megapixels * speed(stage.model.id, place, here.speeds)
            seconds += tiles * _PER_FIX_TILE
    return seconds


def depth_seconds(made: Plan, depth_on: Place, cut_on: Place) -> float:
    """About how long a plan's depth tools take: reading its depth (none for tilt-shift alone),
    finding its subject for portrait blur (Fast, or Best where it runs), and each tool by the
    megapixel of the picture made."""
    depthing = made.depthing
    if depthing is None:
        return 0.0
    megapixels = made.width * made.height / 1e6
    seconds = 0.0
    if depthing.portrait is not None or depthing.fog is not None:
        seconds += _DEPTH_READ_SECONDS[depth_on]
    if depthing.portrait is not None:
        best = depthing.portrait.quality == "best"
        seconds += _CUT_SECONDS[cut_on] if best else _CUT_SECONDS["fast"]
        seconds += _DEPTH_TOOL_SECONDS["portrait"] * megapixels
    if depthing.fog is not None:
        seconds += _DEPTH_TOOL_SECONDS["fog"] * megapixels
    if depthing.tilt is not None:
        seconds += _DEPTH_TOOL_SECONDS["tilt"] * megapixels
    return seconds


# What the depth tools take on the owner's PC (docs/stack/depth.md): reading a picture's depth,
# and each tool for a megapixel of the picture made.
_DEPTH_READ_SECONDS: dict[Place, float] = {"card": 0.3, "processor": 0.8}
_DEPTH_TOOL_SECONDS = {"portrait": 0.3, "fog": 0.16, "tilt": 0.3}


def paint_seconds(made: Plan, place: Place) -> float:
    """About how long a plan's painting takes: a network once at the working size (where it
    runs), or a classic means at the size made; then made that size and mixed, by the megapixel
    (docs/stack/styles.md has what was measured)."""
    if made.painting is None:
        return 0.0
    megapixels = made.width * made.height / 1e6
    style = made.painting.style
    if style.kind == "classic":
        each, at_least = _CLASSIC_SECONDS.get(style.id, (0.1, 0.3))
        seconds = max(at_least, each * megapixels)
    else:
        seconds = _NETWORK_SECONDS[(style.kind, place)]
    seconds += _MIX_SECONDS * megapixels
    if made.painting.parts:
        seconds += _EDIT_SECONDS["mask"] * megapixels
    return seconds


# What painting takes on the owner's PC (docs/stack/styles.md): a painter's network or MicroAST
# at the working size, on the card or the processor; a classic means by the megapixel made, and
# at least, as the oil and the cartoon work where their squares are a few pixels across; making
# the painting the size made and mixing it with the picture, by the megapixel.
_NETWORK_SECONDS: dict[tuple[str, Place], float] = {
    ("painter", "card"): 0.34,
    ("painter", "processor"): 2.6,
    ("picture", "card"): 0.22,
    ("picture", "processor"): 1.55,
}
_CLASSIC_SECONDS: dict[str, tuple[float, float]] = {
    "pencil": (0.045, 0.05),
    "coloured-pencil": (0.12, 0.1),
    "oil": (0.035, 0.3),
    "cartoon": (0.045, 0.35),
}
_MIX_SECONDS = 0.04

_NUMPY_SECONDS = 0.15  # a megapixel brightened, or given local contrast, on the owner's i5-9600K
_PER_FIX_TILE = 0.01  # each fix tile laid back in place


def _edit_seconds(made: Plan, place: Place, cut_on: Place) -> float:
    """About how long a plan's edits take, at the picture's own size."""
    if made.editing is None:
        return 0.0
    megapixels = made.frame.kept.width * made.frame.kept.height / 1e6
    seconds = 0.0
    for edit in made.editing.edits:
        seconds += _EDIT_SECONDS["mask"] * megapixels
        match edit:
            case Erase(parts=parts, quality=quality):
                seconds += (_READ_SECONDS[place] if parts else 0.0) + _ERASE_SECONDS[
                    (quality, place)
                ]
            case CutOut():
                seconds += _READ_SECONDS[place]
            case Blur():
                seconds += _READ_SECONDS[place] + _EDIT_SECONDS["blur"] * megapixels
            case Subject(quality=quality):
                seconds += _CUT_SECONDS[cut_on] if quality == "best" else _CUT_SECONDS["fast"]
    return seconds


# What the edits take on the owner's PC (docs/stack/editing.md): SAM reading a picture, each
# erase's model (Fast, Best) and cutting out a subject (Fast on the processor, Best where it
# runs), and per megapixel, making a mask the picture's size and blurring behind a part.
_READ_SECONDS: dict[Place, float] = {"card": 0.4, "processor": 1.8}
_ERASE_SECONDS: dict[tuple[str, Place], float] = {
    ("fast", "card"): 0.15,
    ("fast", "processor"): 1.2,
    ("best", "card"): 0.45,
    ("best", "processor"): 3.2,
}
_CUT_SECONDS: dict[str, float] = {"fast": 0.3, "card": 3.0, "processor": 9.5}
_EDIT_SECONDS = {"mask": 0.1, "blur": 0.05}


def waiting_for(made: Plan, ai: Ai) -> list[str]:
    """The downloads a plan waits for: the Best photo model, LaMa to extend edges or erase at its
    best, the editing models its edits and its look's part use, and its fixes' models."""
    found: list[str] = []
    if made.model is not None and made.model.download and ai.file(made.model) is None:
        found.append(made.model.download)
    edits = models_for(made.editing, cut_quality=cut_quality(ai))
    if (made.styling is not None and made.styling.parts) or (
        made.painting is not None and made.painting.parts
    ):
        edits.add("select")
    extending = made.frame.shape == "extend" and made.frame.sides != "none"
    if (extending or "erase-best" in edits) and ai.lama_file() is None:
        found.append(LAMA)
    wanted = {
        "select": (SAM, "vision_encoder.onnx"),
        "erase-fast": (MIGAN, "migan-pipeline-v2.onnx"),
    }
    wanted["cut-best"] = (BIREFNET, "birefnet-lite.onnx")
    for need, (download, file) in wanted.items():
        if need in edits and ai.edit_file(download, file) is None:
            found.append(download)
    for model in fix_models(made.fixing, made.fix_quality):
        if ai.fix_file(model) is None:
            found.append(model.id)
    for download in restore_models(made.restoring):
        if download == LAMA:
            missing = ai.lama_file() is None and LAMA not in found
        else:
            file = DETECTOR_FILE if download == DETECTOR else COLOURER_FILE
            missing = ai.restore_file(download, file) is None
        if missing:
            found.append(download)
    depthing = made.depthing
    reads = depthing is not None and (depthing.portrait is not None or depthing.fog is not None)
    if reads and ai.edit_file(DEPTH, DEPTH_FILE) is None:
        found.append(DEPTH)
    if (
        depthing is not None
        and depthing.portrait is not None
        and depthing.portrait.quality == "best"
        and BIREFNET not in found
        and ai.edit_file(BIREFNET, "birefnet-lite.onnx") is None
    ):
        found.append(BIREFNET)
    if made.painting is not None:
        painter = ai.painter.needs(made.painting.style)
        if painter is not None:
            found.append(painter)
    return found


# What an edit step's needs (core/edits.py's `models_for`) take of the downloads: cutting out at
# Fast takes u2netp, which comes with Mado.
_EDITS_USE = {"select": SAM, "erase-fast": MIGAN, "erase-best": LAMA, "cut-best": BIREFNET}


def may_use(recipe: dict[str, object]) -> set[str]:
    """The downloads a job's recipe (as the jobs table keeps it: its order's `recipe`) may use,
    whatever its picture turns out to be and whichever of Fast and Best this PC makes it at:
    more than it will, never less, so a download taken off the PC never leaves a picture in the
    queue without it. A step Mado can't read uses none: its job fails saying why anyway."""
    found: set[str] = set()
    size = recipe.get("size")
    sizing = recipe if isinstance(size, str) else size  # Mado 0.1 kept the size step flat
    if isinstance(sizing, dict):
        asked = cast("dict[str, object]", sizing)
        best = asked.get("quality") != "fast" and asked.get("kind") in (None, "photo")
        if best and BEST_PHOTO.download is not None:
            found.add(BEST_PHOTO.download)
        if asked.get("shape") == "extend":
            found.add(LAMA)
    for step in ("look", "paint"):
        kept = recipe.get(step)
        if isinstance(kept, dict) and cast("dict[str, object]", kept).get("parts"):
            found.add(SAM)  # on just a part, picked with a click
    paint = recipe.get("paint")
    if isinstance(paint, dict):
        style_id = str(cast("dict[str, object]", paint).get("style", ""))
        style = mado_style(style_id)
        if style is not None and style.download is not None:
            found.add(style.download)
        elif style_id == "picture" or style_id.startswith(own_styles.YOURS):
            found.add(MICROAST)
    with suppress(EditError):
        needs = models_for(editing_from(recipe.get("edit")), cut_quality="best")
        found.update(_EDITS_USE[need] for need in needs if need in _EDITS_USE)
    with suppress(FixError):
        fixing = fixing_from(recipe.get("fix"))
        found.update(each.id for jpeg in ("fast", "best") for each in fix_models(fixing, jpeg))
    with suppress(RestoreError):
        found.update(restore_models(restoring_from(recipe.get("restore"))))
    with suppress(DepthError):
        depthing = depthing_from(recipe.get("depth"))
        portrait = depthing.portrait if depthing is not None else None
        if portrait is not None or (depthing is not None and depthing.fog is not None):
            found.add(DEPTH)
        if portrait is not None and portrait.quality != "fast":
            found.add(BIREFNET)  # the subject portrait blur keeps sharp, at Best
    return found


_LAMA_SECONDS: dict[Place, float] = {"card": 0.35, "processor": 3.0}  # a square drawn
# Seconds a megapixel takes through a look's table, and for its touches drawn across it: the
# owner's i5-9600K (docs/stack/looks.md).
_LOOK_SECONDS = 0.02
_TOUCHES_SECONDS = 0.1


class Maker:
    """A job's work: reading its picture, making it to its recipe, saving it as the owner chose,
    and learning this PC's speed from it."""

    def __init__(
        self,
        ai: Ai,
        quarantine: Quarantine,
        ffmpeg: Callable[[], Command | None],
        *,
        now: Callable[[], datetime],
        kept: Path | None = None,
        editor: Editor | None = None,
        reader: Reader | None = None,
        depths: Depths | None = None,
        scratch: Path | None = None,
    ) -> None:
        """`kept`: where See it first's pictures wait for their jobs; one is let go once its
        job has saved it. `editor` makes a recipe's edits (and a look's part); `reader` reads
        camera RAW; `depths` reads a picture's depth for the depth tools; `scratch`, a folder of
        Mado's own, takes a HEIC's gain map on its way to ffmpeg."""
        self._ai = ai
        self._quarantine = quarantine
        self._ffmpeg = ffmpeg
        self._reader = reader
        self._now = now
        self._kept = kept
        self._editor = editor
        self._depths = depths
        self._scratch = scratch

    def __call__(
        self,
        conn: sqlite3.Connection,
        row: sqlite3.Row,
        report: Report,
        stop: Callable[[], bool],
        expect: Callable[[float], None],
    ) -> Path:
        order = cast("dict[str, dict[str, object]]", json.loads(row["recipe"]))
        try:
            recipe = recipe_from(
                order["recipe"],
                screens_kept(conn),
                lambda look: own_looks.resolve(conn, look),
                lambda asked: own_styles.resolve(conn, asked),
            )
        except (
            SizeError,
            MissingLookError,
            MissingStyleError,
            EditError,
            FixError,
            DepthError,
            RestoreError,
        ) as error:
            raise JobError(str(error)) from None
        saving = saving_from(order["saving"])
        picture = picture_of(conn, row["picture_id"], Path(row["source"]))
        if saving.how == "replace" and picture.kind == "raw":
            raise JobError(NO_RAW_REPLACE)  # Mado can't write RAW: never one put in its place
        if saving.how == "replace" and order.get("as_is"):
            raise JobError(AS_IS_NEW)  # saved as it is: always a new picture
        job_id: int = row["id"]
        seen_first = _seen_first(order.get("made"), picture)
        if seen_first is not None:  # See it first made this one already, just as it's asked for
            sample, naming = seen_first
            report("saving", 0.0)
            saved = self._keep(
                lambda partial: _copied(sample, partial, (naming.width, naming.height)),
                picture,
                naming,
                saving,
                conn=conn,
                job_id=job_id,
            )
            self._let_go(sample)
            report("saving", 1.0)
            return saved.path
        report("reading", 0.0)
        if saving.how == "replace" and not movable(picture.path):
            raise HeldError(picture.path.name, "replace")  # asked first: not made for nothing
        try:
            image = decode(
                picture.path,
                picture.kind,
                longest=None,
                ffmpeg=self._ffmpeg(),
                reader=self._reader,
            )
        except InUseError:  # waits, and is tried again by itself
            raise HeldError(picture.path.name, "read") from None
        except (UnreadableError, PictureGoneError, NeedsFfmpegError, NeedsReaderError) as error:
            raise _drive_gone(picture.path) or JobError(str(error)) from None
        now_version = _file_version(picture.path)
        edited_on = recipe.editing.version if recipe.editing else None
        if edited_on is not None and edited_on != now_version:
            raise JobError(_CHANGED.format(name=picture.path.name))
        # Only scratches' strokes are tied to the picture as it was painted on.
        scratched = recipe.restoring is not None and recipe.restoring.scratches is not None
        restored_on = recipe.restoring.version if recipe.restoring and scratched else None
        if restored_on is not None and restored_on != now_version:
            raise JobError(_RESTORE_CHANGED.format(name=picture.path.name))
        here = self._ai.where()
        seen = see(image, picture)
        starts_on, fix_starts_on = self._ai.starts_on(here), self._ai.fix_starts_on()
        made = planned(recipe, seen, starts_on, fix_starts_on)
        as_is = bool(order.get("as_is"))  # saved as it is: something to save, with nothing made
        if made.empty and not as_is:
            raise JobError(nothing_to_make(recipe))
        kept_jpeg = its_jpeg(picture, saving, seen) if as_is and made.empty else None
        if kept_jpeg is not None:  # a JPEG XL saved as it is: the JPEG it keeps, not made again
            report("saving", 0.0)
            saved = self._keep(
                lambda partial: write_its_jpeg(kept_jpeg, partial),
                picture,
                Naming.of(made),
                saving,
                conn=conn,
                job_id=job_id,
            )
            report("saving", 1.0)
            return saved.path
        if waiting_for(made, self._ai):
            raise JobError(
                "It needs a model Mado downloads the first time it's asked for. Download it on "
                "the tab that asked for it, then save again."
            )
        if made.see_through and saving.format not in ("PNG", "WebP"):
            saving = replace(saving, format="PNG", quality=None)  # a cut-out keeps its nothing
        gain = self._gain(picture, seen, saving)
        fixers = fix_models(made.fixing, made.fix_quality)
        painting_on = self._ai.painter.place(made.painting.style) if made.painting else None
        expect(
            estimated(
                made,
                here,
                self._ai.edit_place(BIREFNET),
                self._ai.fix_place(fixers),
                paint_on=painting_on,
                depth_on=self._ai.depth_place(),
                restore_on=(
                    self._ai.restore_place(DETECTOR),
                    self._ai.restore_place(COLOURER),
                ),
            )
        )
        timer = Timer()
        fix_timers = {model.id: Timer() for model in fixers}
        if stop():  # cancelled while it was read: a way without a model never asks again
            raise StoppedError
        try:
            making = make(
                image,
                made,
                self._ai,
                report=report,
                stop=stop,
                timer=timer,
                seed=seed_of(picture.path),
                editor=self._editor,
                key=picture_key(picture.path, now_version or ""),
                # A batch's picture is made once: nothing kept. A picture's own Save is tied to
                # its version by its edits or by restoring, and keeps what they found.
                keep=edited_on is not None or restored_on is not None,
                fix_timer=_one_timer(fix_timers),
                replan=lambda stops: planned(recipe, seen, starts_on, fix_starts_on, stops),
                depths=self._depths,
                found_focus=seen.focus,
                gain=gain,
            )
        except ModelError as error:
            raise JobError(f"{error} Nothing was saved; the original is as it was.") from None
        except (EditingError, RestoringError) as error:
            raise JobError(str(error)) from None
        result, made, gain = making.image, making.plan, making.gain
        if made.empty and not as_is:  # measured, its fixes change nothing in it
            raise JobError(nothing_to_make(recipe))
        if stop():  # cancelled as its last tile was made
            raise StoppedError
        report("saving", 0.0)  # past cancelling from here: a picture half moved helps no one
        dpi = dpi_of(recipe)
        saved = self._keep(
            lambda partial: write(
                result,
                picture,
                (made.width, made.height),
                saving,
                partial,
                dpi=dpi,
                reader=self._reader,
                gain=gain,
            ),
            picture,
            Naming.of(made),
            saving,
            conn=conn,
            job_id=job_id,
        )
        paces: dict[str, float] = {}
        pace = timer.per_megapixel
        if made.model is not None and pace is not None:
            paces[key(made.model.id, here.place)] = pace
        if len(fix_timers) == 1:  # a fix's own pace, when one model made them all
            [(model_id, clock)] = fix_timers.items()
            if clock.per_megapixel is not None:  # where it ran: the processor, the card full
                paces[key(model_id, clock.place or here.place)] = clock.per_megapixel
        hardware.learn(conn, paces, self._now())  # one picture, however many models it took
        report("saving", 1.0)
        return saved.path

    def _gain(self, picture: Picture, seen: Seen, saving: Saving) -> GainMap | None:
        """The picture's gain map, when it's an HDR photo Mado reads, kept in a format that holds
        one; else None (one that won't read now is said as kept as it is in its log)."""
        if not saving.keep_hdr or saving.format not in HDR_FORMATS or seen.hdr != "hdr":
            return None
        return hdr.read(picture.path, ffmpeg=self._ffmpeg(), scratch=self._scratch)

    def _let_go(self, sample: Path) -> None:
        """See it first's picture, saved: it goes, when it's one Mado keeps for its jobs."""
        if self._kept is None or sample.parent != self._kept:
            return
        try:
            sample.unlink(missing_ok=True)
        except OSError as error:
            log.warning("Mado couldn't let go of %s: %s", sample, error)

    def _keep(
        self,
        written: Callable[[Path], int],
        picture: Picture,
        naming: Naming,
        saving: Saving,
        *,
        conn: sqlite3.Connection,
        job_id: int,
    ) -> Saved:
        """Saves a job's picture: a drive that filled up is the queue's to wait for room on."""
        try:
            return keep(
                written,
                picture,
                naming,
                saving,
                conn=conn,
                quarantine=self._quarantine,
                now=self._now(),
                job_id=job_id,
                writing=lambda partial: note_writing(conn, job_id, partial),
            )
        except FullError as error:
            raise NoRoomError(error.drive, str(error)) from None
        except InUseSavingError:  # waits, and is tried again by itself
            raise HeldError(picture.path.name, "replace") from None
        except SavingError as error:
            gone = _drive_gone(picture.path, into(saving, picture.path))
            if gone is not None and history.for_job(conn, job_id) is None:  # nothing moved
                raise gone from None
            raise JobError(str(error)) from None


_CHANGED = (
    "{name} changed since you edited it, so the parts you picked may not be where they were. "
    "Nothing was saved, and the picture is as it is now. Open it and edit it again."
)
_RESTORE_CHANGED = (
    "{name} changed since you checked its scratches, so the mask may not be where they are. "
    "Nothing was saved, and the picture is as it is now. Open it and check them again."
)
NO_RAW_REPLACE = (
    "Mado can't write camera RAW, so it saves a new picture beside it: the RAW stays exactly as "
    "it is."
)
AS_IS_NEW = (
    "Saved as it is, it's a copy in the format you chose: a new picture beside the original, "
    "which stays exactly as it is."
)
AS_IS_ALL_NEW = (
    "With no steps, each picture is saved as it is, as a copy in the format you chose: new "
    "pictures, the originals staying exactly as they are."
)


def nothing_to_make(recipe: Recipe) -> str:
    """What a job with nothing to make says: why its fixes change nothing in its picture (it
    isn't dark, or isn't a JPEG), why a batch's restoring doesn't (it's in colour already, or
    black and white), or that it was asked for nothing at all."""
    alone = recipe.sizing is None and recipe.styling is None and recipe.painting is None
    if recipe.restoring is not None and recipe.fixing is None and alone:
        said = restore_unchanged(recipe.restoring)
        return f"{said} Nothing was saved, and the original is as it was."
    if recipe.fixing is not None and recipe.restoring is None and alone:
        return f"{unchanged(recipe.fixing)} Nothing was saved, and the original is as it was."
    return (
        "There was nothing to make: no size, and no style or look that changes it. Nothing was "
        "saved, and the original is as it was."
    )


def _one_timer(timers: dict[str, Timer]) -> Timer | None:
    """The timer a picture's fixes are timed by, when one model makes them all (its pace is then
    that model's own); None when it takes more than one."""
    return next(iter(timers.values())) if len(timers) == 1 else None


def _file_version(path: Path) -> str | None:
    """A picture's version as its file is now (mado/previews.py names its copies by it)."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return f"{stat.st_mtime_ns:x}-{stat.st_size:x}"


def _drive_gone(*paths: Path) -> DriveGoneError | None:
    """The drive of the first of these paths that isn't connected any more: a batch's picture
    waits in line for it rather than failing."""
    for path in paths:
        if not drive_there(path):
            return DriveGoneError(drive_of(path))
    return None


def _seen_first(found: object, picture: Picture) -> tuple[Path, Naming] | None:
    """A picture See it first made for this job, as it's asked for now, when it's still there
    and its original hasn't changed since: what it was written to, and what it's called."""
    if not isinstance(found, dict):
        return None
    made = cast("dict[str, object]", found)
    source = made.get("source")
    if not isinstance(source, str) or source.casefold() != str(picture.path).casefold():
        return None  # made from another picture: this one's made afresh
    path, version_ = made.get("path"), made.get("version")
    width, height, named = made.get("width"), made.get("height"), made.get("named")
    if not (
        isinstance(path, str)
        and isinstance(version_, str)
        and isinstance(width, int)
        and isinstance(height, int)
        and isinstance(named, str)
    ):
        return None
    try:
        stat = picture.path.stat()
    except OSError:
        return None
    if f"{stat.st_mtime_ns:x}-{stat.st_size:x}" != version_ or not Path(path).is_file():
        return None
    made_for, look, edit = made.get("madeFor"), made.get("look"), made.get("edit")
    fix, depth, restore = made.get("fix"), made.get("depth"), made.get("restore")
    return Path(path), Naming(
        width,
        height,
        named,
        made_for if isinstance(made_for, str) else None,
        look if isinstance(look, str) else None,
        edit if isinstance(edit, str) else None,
        fix if isinstance(fix, str) else None,
        depth if isinstance(depth, str) else None,
        restore if isinstance(restore, str) else None,
    )


def _copied(sample: Path, partial: Path, size: tuple[int, int]) -> int:
    """A picture See it first made, copied to where a job writes its picture, and checked."""
    shutil.copyfile(sample, partial)
    encode.check(partial, size)
    return partial.stat().st_size


def picture_of(conn: sqlite3.Connection, picture_id: int | None, source: Path) -> Picture:
    """The picture a job makes from: as the library has it, or its file as it was asked for."""
    row = (
        conn.execute("SELECT * FROM pictures WHERE id = ?", (picture_id,)).fetchone()
        if picture_id is not None
        else None
    )
    if row is None:
        return Picture(source, kind_of(source.name) or "picture", None, None)
    path = Path(row["path"])
    return Picture(path, kind_of(path.name) or "picture", row["format"], row["camera"])


def screens_kept(conn: sqlite3.Connection) -> list[Screen]:
    """The owner's screens Mado remembers (mado/api/making.py keeps them)."""
    row = conn.execute("SELECT value FROM settings WHERE key = 'screens'").fetchone()
    try:
        kept: object = json.loads(row["value"]) if row else []
    except ValueError:
        return []
    found: list[Screen] = []
    for each in cast("list[object]", kept) if isinstance(kept, list) else []:
        if isinstance(each, dict):
            screen = cast("dict[str, object]", each)
            name, width, height = screen.get("name"), screen.get("width"), screen.get("height")
            if isinstance(name, str) and isinstance(width, int) and isinstance(height, int):
                found.append(Screen(name, width, height))
    return found
