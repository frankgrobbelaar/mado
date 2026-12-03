"""Shrinking the library (docs/stack/shrinking.md): pictures made smaller files that look the same,
or are exactly the same, each checked before its original moves into quarantine, proposed first
and reviewed.

- A review names what would shrink and what wouldn't, and why, for a folder, the pictures ticked
  or the whole library, kept in memory for the page that shows it. What it frees is estimated in
  the background from a sample of each kind of picture, shrunk in memory (nothing is written).
- Shrinking goes through mado/changes.py a picture at a time: checked (where the review showed it,
  as it was, its drive connected, not waiting in the queue, not open in another app, its new name
  free, room on its drive), made in memory, its History line written, the new file written beside
  it under a name of its own and checked (it decodes; a JPEG XL rebuilds the very JPEG, byte for
  byte; a WebP's pixels are exactly the original's; an AVIF's within what looks the same; the
  date taken, the camera, the place, the colour profile and the turn kept; the file's own times
  set to the original's, so the library's order doesn't change). Only then, under History's
  MOVES and the library's CHANGING, the original goes into its drive's quarantine and the new
  file takes its place, as one, and the library follows (the same record, so everything that's
  the picture's own stays its own). A check that fails deletes Mado's own new file and leaves the
  original as it is, saying why.
"""

import ctypes
import io
import logging
import os
import secrets
import shutil
import sqlite3
import sys
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Any

import numpy as np
from PIL import Image, ImageOps, JpegImagePlugin

from mado import db, history
from mado.changes import Changes, Left, Outcome, Run
from mado.config import DataPaths
from mado.core.renaming import SIDECARS
from mado.core.shrinking import (
    LOOKS_THE_SAME,
    SMALLER_QUALITY,
    WAYS,
    Facts,
    Into,
    Sample,
    Seen,
    Way,
    Why,
    bucket,
    choose_samples,
    close_enough,
    facts_lost,
    fates,
    freed,
    grey_profile,
    image_problem,
    into,
    jpeg_extras,
    left_words,
    new_name,
    not_smaller,
    partial_name,
    png_chunks,
    png_problem,
    rates,
    shrinks,
    smaller_problem,
    worth,
)
from mado.jobs import drive_of, drive_there
from mado.jpegxl import JpegXLError, NeedsJpegXLError, Tools
from mado.library import CHANGING, HDR_STATES
from mado.moves import MovesError, denied, in_use, move_together
from mado.pictures import UnreadableError, read_facts
from mado.quarantine import Quarantine, movable
from mado.renaming import Pick

log = logging.getLogger(__name__)

KEPT = 4  # reviews kept for pages at once
SAMPLES = 6  # pictures of each kind shrunk in memory for the estimate
SAMPLING_FOR = 20.0  # seconds the estimate spends on one kind at most (one picture at least)
MARGIN = 64 << 20  # room kept on a drive beyond the new file
_CHUNK = 900
_HDR = {value: name for name, value in HDR_STATES.items()}  # as the library keeps it
_COLUMNS = """id, folder_id, path, name, size, modified, format, raw, width, height, hdr,
              read_at, problem, damaged"""


class ShrinkingError(Exception):
    """A review Mado can't shrink from now, with a sentence saying why."""


class StaysError(Exception):
    """A picture that stays as it is, for what its file holds, in words."""


@dataclass(frozen=True)
class Candidate:
    """A library picture the review looked at."""

    seen: Seen
    path: Path
    modified: int


@dataclass(frozen=True)
class Shrinkable:
    """A picture to shrink: a unit of the change."""

    id: int
    path: Path
    size: int
    modified: int
    made: Into

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def pictures(self) -> int:
        return 1


@dataclass
class Estimate:
    """What the estimate has found so far, for each way."""

    samples: list[Sample] = field(default_factory=list[Sample])
    working: set[Way] = field(default_factory=set[Way])  # still sampling for that way
    waiting: bool = False  # Exact waits for Mado's JPEG XL library


@dataclass(frozen=True)
class Review:
    id: str
    pick: Pick
    candidates: tuple[Candidate, ...]  # in the order they'd shrink: by their paths
    left: tuple[tuple[str, str], ...]  # pictures picked that aren't the library's: (why, name)
    # What each candidate becomes each way, or why it stays, its new name another's included
    fated: Mapping[Way, tuple[Into | Why, ...]]

    def chosen(self, way: Way, leave_out: Collection[str] = ()) -> list[tuple[Candidate, Into]]:
        """The pictures this way shrinks, with what each becomes, but those in folders left
        out (by their paths, in one case)."""
        out = {each.casefold() for each in leave_out}
        return [
            (each, fate)
            for each, fate in zip(self.candidates, self.fated[way], strict=True)
            if shrinks(fate) and str(each.path.parent).casefold() not in out
        ]

    def staying(self, way: Way) -> list[tuple[Why, Candidate]]:
        return [
            (fate, each)
            for each, fate in zip(self.candidates, self.fated[way], strict=True)
            if not shrinks(fate)
        ]


class Shrinks:
    """The reviews made for the page that asks, their estimates, and shrinking what the owner
    approves."""

    def __init__(
        self,
        paths: DataPaths,
        changes: Changes,
        quarantine: Quarantine,
        jpegxl: Tools,
        *,
        now: Callable[[], datetime],
        ended: Callable[[Run], None] = lambda _run: None,
        followed: Callable[[int, tuple[int, int], tuple[int, int]], None] | None = None,
    ) -> None:
        """`followed` hears of each picture shrunk (its number, its file before and after, by
        size and time), so what search read of it holds for its new file."""
        self._paths = paths
        self._changes = changes
        self._quarantine = quarantine
        self._jpegxl = jpegxl
        self._now = now
        self._ended = ended
        self._followed = followed or _nobody
        self._lock = threading.Lock()
        self._reviews: OrderedDict[str, Review] = OrderedDict()
        self._estimates: dict[str, Estimate] = {}
        self._halts: set[str] = set()  # reviews being shrunk: their estimates read no more
        self._away: set[str] = set()  # drives found not connected while shrinking
        self._full: set[str] = set()  # drives found without room for a new file
        self._refused: set[str] = set()  # folders Windows didn't let Mado change

    def review(self, conn: sqlite3.Connection, pick: Pick, way: Way) -> Review:
        """What shrinking the pictures picked takes, for the page that asks: kept for it to
        shrink from, its estimate worked out in the background (the way asked for first)."""
        found = gather(conn, pick)
        estimate = Estimate(working={"exact", "smaller"})
        with self._lock:
            self._reviews[found.id] = found
            self._estimates[found.id] = estimate
            while len(self._reviews) > KEPT:
                gone, _review = self._reviews.popitem(last=False)
                self._estimates.pop(gone, None)
        if (
            way == "exact"
            and found.chosen("exact")
            and any(made == "JPEG XL" for _each, made in found.chosen("exact"))
        ):
            self._jpegxl.ask()  # Exact needs it: fetched now, as the page says
        threading.Thread(
            target=self._sample, args=(found, way), name=f"estimate-{found.id}", daemon=True
        ).start()
        return found

    def review_of(self, review_id: str) -> Review | None:
        with self._lock:
            return self._reviews.get(review_id)

    def estimate_of(self, review_id: str) -> Estimate:
        with self._lock:
            found = self._estimates.get(review_id)
            if found is None:
                return Estimate()
            return Estimate(list(found.samples), set(found.working), found.waiting)

    def forget(self) -> None:
        """Lets go of the reviews (a shrinking ended: the library changed)."""
        with self._lock:
            self._reviews.clear()
            self._estimates.clear()
            self._halts.clear()

    def library_ready(self) -> bool:
        return self._jpegxl.ready()

    def shrink(self, review_id: str, way: Way, leave_out: Collection[str] = ()) -> Run:
        """Shrinks what a review chose, the way chosen, in the background. Raises ShrinkingError,
        or BusyError while a change runs."""
        found = self.review_of(review_id)
        if found is None:
            raise ShrinkingError(
                "Mado let go of what it was asked to shrink: it restarted, or changed pictures "
                "since. Ask again."
            )
        chosen = found.chosen(way, leave_out)
        if not chosen:
            raise ShrinkingError("None of those pictures would shrink, so nothing changed.")
        if any(made == "JPEG XL" for _each, made in chosen) and not self._jpegxl.ready():
            self._jpegxl.ask()
            raise ShrinkingError(
                "Mado is still getting its JPEG XL library, which shrinking exactly needs. It "
                "starts once it's here."
            )
        units = [
            Shrinkable(each.seen.id, each.path, each.seen.size, each.modified, made)
            for each, made in chosen
        ]
        how = {"way": way, "left_out": sorted(leave_out)}
        started = self._changes.run(
            "shrink", how, units, self._shrink, starting=self._afresh, ended=self._over
        )
        with self._lock:  # its estimate reads pictures no more: a picture being read is in use
            self._halts.add(review_id)
            if (estimate := self._estimates.get(review_id)) is not None:
                estimate.working.clear()
                estimate.waiting = False
        return started

    def _afresh(self) -> None:
        with self._lock:
            self._away.clear()
            self._full.clear()
            self._refused.clear()

    def _over(self, run: Run) -> None:
        self.forget()
        self._ended(run)

    # The estimate.

    def _sample(self, review: Review, first: Way) -> None:
        """Each way's kinds of picture sampled, the way asked first; JPEG XL's last, once Mado's
        library for it is here, so Smaller's estimate never waits for it."""
        later: list[Way] = []
        for way in (first, "smaller" if first == "exact" else "exact"):
            try:
                if not self._sample_way(review, way, library=False):
                    later.append(way)
                    continue
            except Exception:  # an estimate never stops anything: it says what it found
                log.exception("Working out what shrinking frees hit a problem")
            self._sampled_way(review.id, way)
        for way in later:
            try:
                if self._wait_for_library(review.id):
                    self._sample_way(review, way, library=True)
            except Exception:
                log.exception("Working out what shrinking exactly frees hit a problem")
            self._sampled_way(review.id, way)

    def _sampled_way(self, review_id: str, way: Way) -> None:
        with self._lock:
            if (estimate := self._estimates.get(review_id)) is not None:
                estimate.working.discard(way)

    def _sample_way(self, review: Review, way: Way, *, library: bool) -> bool:
        """Samples a way's kinds of picture (those becoming JPEG XL only with `library`, once
        it's here); False when some wait for Mado's JPEG XL library."""
        by: dict[tuple[str, Into], list[Candidate]] = {}
        for each, made in review.chosen(way):
            by.setdefault(bucket(each.seen, made), []).append(each)
        waits = False
        for key, items in by.items():
            if self._sampled(review.id, key):
                continue  # the other way sampled it (WebP's the same either way)
            if key[1] == "JPEG XL" and not (library or self._jpegxl.ready()):
                waits = True
                continue
            started = time.monotonic()
            for each in choose_samples(items, SAMPLES):
                if self.review_of(review.id) is None:
                    return True  # let go of meanwhile
                if self._halted(review.id):
                    return True  # shrinking began: it reads the pictures now
                pixels = (each.seen.width or 0) * (each.seen.height or 0)
                try:
                    data = each.path.read_bytes()
                except OSError:
                    continue  # one that won't read says nothing of the rest
                try:
                    made = make(data, key[1], self._jpegxl)
                except StaysError:
                    made = data  # it'd stay as it is: it frees nothing, as the estimate says
                except OSError, UnreadableError, ValueError:
                    continue
                with self._lock:
                    if (estimate := self._estimates.get(review.id)) is not None:
                        estimate.samples.append(Sample(key, len(data), len(made), pixels))
                if time.monotonic() - started > SAMPLING_FOR:
                    break
        return not waits

    def _halted(self, review_id: str) -> bool:
        with self._lock:
            return review_id in self._halts

    def _sampled(self, review_id: str, key: tuple[str, Into]) -> bool:
        with self._lock:
            estimate = self._estimates.get(review_id)
            return estimate is not None and any(each.bucket == key for each in estimate.samples)

    def _wait_for_library(self, review_id: str) -> bool:
        """Waits for Mado's JPEG XL library (fetched as the review asked), as long as the review
        is kept; False when it's let go of first."""
        while not self._jpegxl.ready():
            with self._lock:
                estimate = self._estimates.get(review_id)
                if estimate is None or review_id in self._halts:
                    return False
                estimate.waiting = True
            time.sleep(1)
        with self._lock:
            if (estimate := self._estimates.get(review_id)) is not None:
                estimate.waiting = False
        return True

    # Shrinking a picture.

    def _shrink(self, conn: sqlite3.Connection, change_id: int, unit: Shrinkable) -> Outcome:
        """One picture made a smaller file beside it, checked, then the original into its drive's
        quarantine and the new file in its place, as one, the library following."""
        path = unit.path
        final = path.with_name(new_name(path.name, unit.made))
        why = self._check(conn, unit, final)
        if why is not None:
            return Outcome(0, (Left(unit.name, why),))
        try:
            data = path.read_bytes()
            if not _same(path, unit):
                return Outcome(0, (Left(unit.name, _changed(unit.name)),))
            made = make(data, unit.made, self._jpegxl)
        except StaysError as error:
            return Outcome(0, (Left(unit.name, left_words(unit.name, str(error))),))
        except NeedsJpegXLError:
            said = f"Mado's JPEG XL library went missing, so it left {unit.name} as it is."
            return Outcome(0, (Left(unit.name, said),))
        except OSError as error:
            return Outcome(0, (Left(unit.name, self._unread(unit, error)),))
        if not worth(len(data), len(made)):
            return Outcome(
                0, (Left(unit.name, not_smaller(unit.name, unit.made, len(data), len(made))),)
            )
        drive = drive_of(path)
        free = _free(path.parent)
        if free is not None and free < len(made) + MARGIN:
            with self._lock:
                self._full.add(drive)
            return Outcome(0, (Left(unit.name, _no_room(unit.name, drive)),))
        sidecars = _sidecars(path, final)
        with history.MOVES:
            why = self._check(conn, unit, final, sidecars) or (
                None if _same(path, unit) else _changed(unit.name)
            )
            if why is not None:
                return Outcome(0, (Left(unit.name, why),))
            now = self._now()
            aside = self._quarantine.place(path, now)
            line = history.shrinking(
                conn,
                now=now,
                change_id=change_id,
                picture=history.Shrunk(
                    path, final, aside, tuple(sidecars), unit.id, len(data) - len(made)
                ),
            )
            partial = path.with_name(partial_name(final.name))
            failed = _written(path, partial, made) or self._checked(path, partial, data, unit)
            if failed is not None and failed.startswith("There isn't room"):
                with self._lock:  # the rest on that drive are left at once, as the words say
                    self._full.add(drive)
            if failed is not None:
                partial.unlink(missing_ok=True)  # Mado's own new file, and only that
                history.forget(conn, line)
                return Outcome(0, (Left(unit.name, failed),))
            history.written(conn, line, partial)
            try:
                aside.parent.mkdir(parents=True, exist_ok=True)
            except OSError as error:
                partial.unlink(missing_ok=True)
                history.forget(conn, line)
                said = (
                    f"Mado couldn't make its quarantine folder {aside.parent}: "
                    f"{error.strerror or error}. {unit.name} is as it was."
                )
                return Outcome(0, (Left(unit.name, said),))
            pairs = [(path, aside), (partial, final)]
            pairs += [(path.parent / before, path.parent / after) for before, after in sidecars]
            with CHANGING:
                try:
                    move_together(pairs)
                except MovesError as error:
                    if error.back:
                        partial.unlink(missing_ok=True)
                        history.forget(conn, line)
                    return Outcome(0, (Left(unit.name, self._why_not(unit, error)),))
                try:
                    with conn:
                        history.shrunk_follows(conn, line)
                        history.moved(conn, [line])
                except sqlite3.Error as error:  # its line still says it's moving: settled later
                    log.exception("Mado shrank %s but couldn't note it", unit.name)
                    said = (
                        f"Mado shrank {unit.name} but couldn't note it in its records ({error}): "
                        "it sets them right as it next looks through your folders."
                    )
                    return Outcome(0, (Left(unit.name, said),))
        try:
            stat = final.stat()
            self._followed(unit.id, (unit.size, unit.modified), (stat.st_size, stat.st_mtime_ns))
        except OSError:  # search reads it again: nothing's lost
            pass
        return Outcome(1)

    def _check(
        self,
        conn: sqlite3.Connection,
        unit: Shrinkable,
        final: Path,
        sidecars: Sequence[tuple[str, str]] = (),
    ) -> str | None:
        """Why a picture can't shrink now, in a sentence saying what Mado did, or None."""
        path = unit.path
        drive = drive_of(path)
        if drive in self._away or not drive_there(path):
            with self._lock:
                self._away.add(drive)
            return f"{unit.name} is on {drive}, which isn't connected, so Mado left it as it is."
        if drive in self._full:
            return _no_room(unit.name, drive)
        if str(path.parent).casefold() in self._refused:
            return _refused(path)
        record = conn.execute(
            "SELECT path, size, modified FROM pictures WHERE id = ? AND gone_at IS NULL",
            (unit.id,),
        ).fetchone()
        if record is None or str(record["path"]).casefold() != str(path).casefold():
            return (
                f"{unit.name} was moved, renamed or deleted since you chose it, so Mado left it "
                "as it is."
            )
        if not path.is_file():
            return f"{unit.name} isn't there any more: it was moved, renamed or deleted since."
        if (record["size"], record["modified"]) != (unit.size, unit.modified) or not _same(
            path, unit
        ):
            return _changed(unit.name)
        if _queued(conn, unit.id, path):
            return (
                f"{unit.name} is waiting in the queue, so Mado left it as it is: shrink it once "
                "it's made."
            )
        if not movable(path):
            return (
                f"{unit.name} is open in another app, so Mado left it as it is. Close it there, "
                "then shrink it again."
            )
        names = [final.name, partial_name(final.name), *(after for _before, after in sidecars)]
        for name in names:
            there = path.parent / name
            taken = (
                there.exists()
                or conn.execute(
                    "SELECT 1 FROM pictures WHERE path = ? LIMIT 1", (str(there),)
                ).fetchone()
            )
            if taken:
                return (
                    f"A file named {name} is there already, so Mado left {unit.name} as it is. "
                    "Rename or move that one, then shrink it again."
                )
        return None

    def _checked(self, original: Path, partial: Path, data: bytes, unit: Shrinkable) -> str | None:
        """Why the new file written didn't pass its check, in a sentence saying what Mado did;
        None when it did."""
        try:
            why = check(original, partial, data, unit.made, self._jpegxl)
        except Exception as error:  # whatever its reader raised, it didn't pass
            log.exception("Checking %s's new file hit a problem", unit.name)
            why = f"it wouldn't read back ({error})"
        if why is None:
            return None
        return (
            f"The new file didn't pass Mado's check ({why}), so Mado deleted it and left "
            f"{unit.name} as it is."
        )

    def _unread(self, unit: Shrinkable, error: OSError) -> str:
        if in_use(error):
            return (
                f"{unit.name} is open in another app, so Mado left it as it is. Close it there, "
                "then shrink it again."
            )
        if not drive_there(unit.path):
            drive = drive_of(unit.path)
            with self._lock:
                self._away.add(drive)
            return f"{unit.name} is on {drive}, which isn't connected, so Mado left it as it is."
        return (
            f"Mado couldn't read {unit.name} ({error.strerror or error}), so it left it as it is."
        )

    def _why_not(self, unit: Shrinkable, error: MovesError) -> str:
        """Why a picture's files couldn't change places after all, said of the file that stopped
        them."""
        path = unit.path
        if not drive_there(path):
            drive = drive_of(path)
            with self._lock:
                self._away.add(drive)
            said = f"{unit.name} is on {drive}, which isn't connected, so Mado left it as it is."
        elif in_use(error.error):
            said = (
                f"{error.source.name} is open in another app, so Mado left {unit.name} as it is. "
                "Close it there, then shrink it again."
            )
        elif denied(error.error):
            with self._lock:
                self._refused.add(str(path.parent).casefold())
            said = _refused(path)
        else:
            said = (
                f"Mado couldn't put the new file in {unit.name}'s place: "
                f"{error.error.strerror or error.error}. It's as it was."
            )
        if not error.back:
            said += (
                " Some of its files stayed where they went: Mado sets them right as it next starts."
            )
        return said


def _nobody(_picture: int, _before: tuple[int, int], _after: tuple[int, int]) -> None:
    """Nobody hears of a picture shrunk: a stand-in for search, which reads it again."""


# Making and checking a new file.


def make(data: bytes, made: Into, jpegxl: Tools) -> bytes:
    """A picture's file (`data`) made into `made`, in memory. Raises StaysError for a picture
    whose file holds what the new format can't keep."""
    if made == "JPEG XL":
        try:
            return jpegxl.library().from_jpeg(data)
        except JpegXLError as error:
            raise StaysError(f"libjxl can't keep it exactly: {error}") from None
    try:
        with Image.open(io.BytesIO(data)) as image:
            return _avif(image, data) if made == "AVIF" else _webp(image, data)
    except StaysError:
        raise
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise StaysError(f"it wouldn't open ({error})") from None


def _avif(image: Image.Image, data: bytes) -> bytes:
    problem = smaller_problem(
        mode=image.mode,
        extras=jpeg_extras(data),
        pictures=getattr(image, "n_frames", 1),
        grey=grey_profile(_profile(image)),
    )
    if problem is not None:
        raise StaysError(problem)
    sampling = JpegImagePlugin.get_sampling(image)
    image.load()
    out = io.BytesIO()
    options: dict[str, object] = {
        "quality": SMALLER_QUALITY,
        "speed": 6,
        "subsampling": {0: "4:4:4", 1: "4:2:2"}.get(sampling, "4:2:0"),
    }
    _keep(options, image)
    image.save(out, "AVIF", **options)
    return out.getvalue()


def _webp(image: Image.Image, data: bytes) -> bytes:
    frames: int = getattr(image, "n_frames", 1)
    grey = grey_profile(_profile(image))
    if image.format == "PNG":
        depth = data[24] if len(data) > 24 else 8  # IHDR's bit depth
        notes = list(getattr(image, "text", {}).keys())
        chunks = png_chunks(data)
        problem = png_problem(depth=depth, frames=frames, notes=notes, chunks=chunks, grey=grey)
    else:
        bits, tags = _tiff_tags(image)
        problem = image_problem(mode=image.mode, frames=frames, bits=bits, tags=tags, grey=grey)
    if problem is not None:
        raise StaysError(problem)
    image.load()
    options: dict[str, object] = {"lossless": True, "exact": True, "method": 4}
    _keep(options, image)
    shown = image
    if image.mode not in ("RGB", "RGBA") or "transparency" in image.info:  # a see-through colour
        shown = image.convert("RGBA" if _see_through(image) else "RGB")
    out = io.BytesIO()
    shown.save(out, "WEBP", **options)
    return out.getvalue()


def _profile(image: Image.Image) -> bytes | None:
    found = image.info.get("icc_profile")
    return found if isinstance(found, bytes) and found else None


def _tiff_tags(image: Image.Image) -> tuple[int, list[int]]:
    """A TIFF's bits a colour (Pillow reads 16 as 8) and its tags; a BMP's 8 and none."""
    tags: Any = getattr(image, "tag_v2", None)
    if tags is None:
        return 8, []
    found: Any = tags.get(258, 8)
    values: list[object] = [*found] if isinstance(found, tuple | list) else [found]  # pyright: ignore[reportUnknownArgumentType]
    bits = max((each for each in values if isinstance(each, int)), default=8)
    return bits, [int(each) for each in tags]


def _keep(options: dict[str, object], image: Image.Image) -> None:
    """What a new file keeps of its original's: its EXIF (the date taken, the camera, the place,
    the turn), its colour profile and its XMP."""
    exif = image.info.get("exif")
    if not exif:
        found = image.getexif()
        exif = found.tobytes() if len(found) else None
    if exif:
        options["exif"] = exif
    if profile := image.info.get("icc_profile"):
        options["icc_profile"] = profile
    xmp = image.info.get("xmp") or image.info.get("XML:com.adobe.xmp")
    if xmp:
        options["xmp"] = xmp.encode() if isinstance(xmp, str) else xmp


def _see_through(image: Image.Image) -> bool:
    return "A" in image.getbands() or "transparency" in image.info


def check(original: Path, made_path: Path, data: bytes, made: Into, jpegxl: Tools) -> str | None:
    """Why the new file at `made_path` doesn't stand in for its original (whose bytes are
    `data`), in words; None when it does: a JPEG XL rebuilds the very JPEG, byte for byte; a
    WebP's pixels are exactly the original's, an AVIF's close enough to look the same, each
    upright, with the original's date taken, camera, place, colour profile and gain map."""
    new = made_path.read_bytes()
    if made == "JPEG XL":
        try:
            rebuilt = jpegxl.library().to_jpeg(new)
        except JpegXLError as error:
            return f"it wouldn't read back: {error}"
        if rebuilt != data:
            return "the JPEG rebuilt from it isn't the very same"
        return None
    lossless = made == "WebP"  # compared with their see-through parts (all seen, or none)
    before, before_pixels = _seen(original, io.BytesIO(data), see_through=lossless)
    after, after_pixels = _seen(made_path, io.BytesIO(new), see_through=lossless)
    if (lost := facts_lost(before, after)) is not None:
        return f"it lost {lost}"
    if made == "WebP":
        if not np.array_equal(before_pixels, after_pixels):
            return "its pixels aren't exactly the original's"
        return None
    closeness = close_enough(before_pixels, after_pixels)
    if closeness < LOOKS_THE_SAME:
        return f"it came out {closeness:.1f} dB from the original, short of looking the same"
    return None


def _seen(path: Path, file: io.BytesIO, *, see_through: bool) -> tuple[Facts, np.ndarray]:
    """A picture's facts as shrinking keeps them, and its pixels upright, in the colours of its
    file (no profile applied): RGBA when `see_through` (a picture whose every part shows has its
    see-through channel all opaque, however its file keeps it, which a WebP may leave out), else
    RGB."""
    found = read_facts(path, "picture")
    with Image.open(file) as image:
        profile = image.info.get("icc_profile") or None
        upright = ImageOps.exif_transpose(image)
        mode = "RGBA" if see_through else "RGB"
        pixels = np.asarray(upright.convert(mode))
    if mode == "RGBA":
        hidden = pixels[..., 3] == 0  # what see-through parts hide may differ: unseen
        pixels = pixels.copy()
        pixels[hidden] = 0
    facts = Facts(
        found.width,
        found.height,
        found.taken.isoformat() if found.taken else None,
        found.camera,
        found.located,
        profile if isinstance(profile, bytes) else None,
        found.hdr,
    )
    return facts, pixels


def _written(original: Path, partial: Path, made: bytes) -> str | None:
    """Writes the new file beside its original under a name of its own, on the disk (not only in
    Windows' memory) before anything checks it, with the original's own times, so the library's
    order doesn't change; a sentence saying what went wrong, or None."""
    made_it = False
    try:
        with partial.open("xb") as out:
            made_it = True
            out.write(made)
            out.flush()
            os.fsync(out.fileno())  # on the disk before the original goes, not only in memory
        stat = original.stat()
        os.utime(partial, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        _created(partial, stat.st_birthtime_ns)
    except OSError as error:
        if made_it:  # Mado's own new file; never one there before (open refused it)
            partial.unlink(missing_ok=True)
        full = error.errno == 28 or getattr(error, "winerror", None) in (39, 112)
        if full:
            return (
                f"There isn't room on {drive_of(original)} for the new file beside "
                f"{original.name}, so Mado left it as it is."
            )
        return (
            f"Mado couldn't write the new file beside {original.name} "
            f"({error.strerror or error}), so it left it as it is."
        )
    return None


def _created(path: Path, ns: int) -> None:
    """Sets a file's time of creation (Windows' own, which File Explorer shows as Date created)."""
    if sys.platform != "win32":
        return
    kernel: Any = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    write_attributes, share_all, open_existing = 0x100, 0x7, 3
    handle = kernel.CreateFileW(
        str(path), write_attributes, share_all, None, open_existing, 0, None
    )
    if handle in (None, ctypes.c_void_p(-1).value):
        return
    try:
        ticks = ns // 100 + 116444736000000000  # since 1601, in tenths of a microsecond
        stamp = ctypes.c_ulonglong(ticks)
        kernel.SetFileTime(ctypes.c_void_p(handle), ctypes.byref(stamp), None, None)
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


def _sidecars(path: Path, final: Path) -> list[tuple[str, str]]:
    """The files beside a picture named after its whole name ("IMG_4821.JPG.xmp"), which follow
    it to the new file's ("IMG_4821.jxl.xmp"): their names before and after. Those named after the
    name before its extension ("IMG_4821.xmp") stay as they are: it doesn't change."""
    try:
        names = [entry.name for entry in os.scandir(path.parent)]
    except OSError:
        return []
    found: list[tuple[str, str]] = []
    whole = path.name.casefold()
    for name in names:
        each = PureWindowsPath(name)
        if each.stem.casefold() == whole and each.suffix.casefold() in SIDECARS:
            found.append((name, final.name + each.suffix))
    return found


def _same(path: Path, unit: Shrinkable) -> bool:
    try:
        stat = path.stat()
    except OSError:
        return False
    return (stat.st_size, stat.st_mtime_ns) == (unit.size, unit.modified)


def _free(folder: Path) -> int | None:
    try:
        return shutil.disk_usage(folder).free
    except OSError:
        return None


def _queued(conn: sqlite3.Connection, picture_id: int, path: Path) -> bool:
    found = conn.execute(
        """SELECT 1 FROM jobs WHERE state IN ('queued', 'running')
           AND (picture_id = ? OR source = ? COLLATE NOCASE) LIMIT 1""",
        (picture_id, str(path)),
    ).fetchone()
    return found is not None


def _changed(name: str) -> str:
    return (
        f"{name} changed since you chose to shrink it, so Mado left it as it is. Look at it "
        "again, then shrink it if you still want to."
    )


def _no_room(name: str, drive: str) -> str:
    return (
        f"There isn't room on {drive} for the new file beside {name}, so Mado left it and the "
        "rest there as they are. The originals in quarantine take room till they're cleared out: "
        f"emptying {drive}'s quarantine in Settings makes room sooner."
    )


def _refused(path: Path) -> str:
    return (
        f"Windows doesn't let Mado change files in {path.parent}, so {path.name} and the rest "
        "there stayed as they are."
    )


# The review: the library's pictures picked, as the scan read them.


def gather(conn: sqlite3.Connection, pick: Pick) -> Review:
    """The pictures picked, as the scan read them: the library's alone (a picture from outside
    it is left out, said), each with whether it's waiting in the queue and whether its drive is
    connected."""
    rows, left = _picked(conn, pick)
    queued_ids, queued_paths = _waiting(conn)
    drives: dict[str, bool] = {}
    candidates: list[Candidate] = []
    for row in sorted(rows, key=lambda each: str(each["path"]).casefold()):
        path = Path(row["path"])
        drive = drive_of(path)
        if drive not in drives:
            drives[drive] = drive_there(path)
        seen = Seen(
            id=row["id"],
            name=row["name"],
            format=row["format"],
            raw=bool(row["raw"]),
            size=row["size"],
            width=row["width"],
            height=row["height"],
            hdr=_HDR.get(row["hdr"] or 0, "none"),
            read=row["read_at"] is not None and (not row["raw"] or row["width"] is not None),
            damaged=bool(row["problem"]) or bool(row["damaged"]),
            queued=row["id"] in queued_ids or str(path).casefold() in queued_paths,
            away=not drives[drive],
        )
        candidates.append(Candidate(seen, path, row["modified"]))
    named = [(str(each.path), each.seen) for each in candidates]
    taken = _names_taken(conn, candidates)
    fated: dict[Way, tuple[Into | Why, ...]] = {
        way: tuple(fates(named, way, taken)) for way in WAYS
    }
    return Review(secrets.token_hex(8), pick, tuple(candidates), tuple(left), fated)


def _names_taken(conn: sqlite3.Connection, candidates: Sequence[Candidate]) -> set[str]:
    """The new names (as paths, folded) the pictures couldn't be given because a record keeps
    them, as shrinking's own check finds as each picture shrinks: another picture's, picked or
    not, or one deleted and waiting in quarantine to come back. Read from the records alone, no
    folder listed, so a big library's review stays quick; a file that isn't a picture (a sidecar
    left behind) is found as the picture shrinks, and said then."""
    wanted: set[str] = set()
    for each in candidates:
        whole = str(each.path).casefold()
        cut = max(whole.rfind("\\"), whole.rfind("/")) + 1  # as core/shrinking.py's fates
        for way in WAYS:
            fate = into(each.seen, way)
            if shrinks(fate):
                wanted.add(whole[:cut] + new_name(whole[cut:], fate))
    if not wanted:
        return set()
    return wanted & {str(row[0]).casefold() for row in conn.execute("SELECT path FROM pictures")}


def _picked(
    conn: sqlite3.Connection, pick: Pick
) -> tuple[list[sqlite3.Row], list[tuple[str, str]]]:
    left: list[tuple[str, str]] = []
    match pick.how:
        case "library":
            rows = conn.execute(
                f"""SELECT {_COLUMNS} FROM pictures
                    WHERE folder_id IS NOT NULL AND gone_at IS NULL"""  # noqa: S608 - fixed columns
            ).fetchall()
        case "folder":
            inside = pick.dir.strip("/")
            rows = conn.execute(
                f"""SELECT {_COLUMNS} FROM pictures
                    WHERE folder_id = ? AND gone_at IS NULL
                      AND (? = '' OR dir = ? OR substr(dir, 1, ?) = ?)""",  # noqa: S608 - fixed columns
                (pick.folder, inside, inside, len(inside) + 1, f"{inside}/"),
            ).fetchall()
        case "ticked":
            rows: list[sqlite3.Row] = []
            ids = list(dict.fromkeys(pick.ids))
            for start in range(0, len(ids), _CHUNK):
                some = ids[start : start + _CHUNK]
                marks = ", ".join("?" for _ in some)
                found = conn.execute(
                    f"SELECT {_COLUMNS} FROM pictures WHERE id IN ({marks}) AND gone_at IS NULL",  # noqa: S608 - ?s
                    some,
                ).fetchall()
                left.extend(("outside", row["name"]) for row in found if row["folder_id"] is None)
                rows.extend(row for row in found if row["folder_id"] is not None)
    return rows, left


def _waiting(conn: sqlite3.Connection) -> tuple[set[int], set[str]]:
    ids: set[int] = set()
    paths: set[str] = set()
    for row in conn.execute(
        "SELECT picture_id, source FROM jobs WHERE state IN ('queued', 'running')"
    ):
        if row["picture_id"] is not None:
            ids.add(row["picture_id"])
        paths.add(str(row["source"]).casefold())
    return ids, paths


def folders_of(
    review: Review, way: Way, leave_out: Collection[str] = ()
) -> Iterator[tuple[Path, list[tuple[Candidate, Into]]]]:
    """The pictures a way shrinks, by folder, in the order of their paths."""
    by: dict[str, tuple[Path, list[tuple[Candidate, Into]]]] = {}
    for each, made in review.chosen(way):
        key = str(each.path.parent).casefold()
        by.setdefault(key, (each.path.parent, []))[1].append((each, made))
    for key in sorted(by):
        yield by[key]


def freed_by(
    pictures: Sequence[tuple[Candidate, Into]], estimate: Estimate
) -> tuple[int | None, int]:
    """About what shrinking these pictures frees, by the estimate's rates (None while a kind
    among them isn't sampled yet), and how many pictures the rates came from."""
    found = rates(estimate.samples)
    total = 0
    sampled: set[tuple[str, Into]] = set()
    for each, made in pictures:
        key = bucket(each.seen, made)
        rate = found.get(key)
        value = freed(each.seen, made, rate)
        if value is None:
            return None, 0
        sampled.add(key)
        total += value
    return total, sum(found[key].sampled for key in sampled)


def told(run: Run, freed_: int) -> tuple[str, str]:
    """What the notification says of a shrinking that finished by itself."""
    title = f"Shrank {run.done:,} {'picture' if run.done == 1 else 'pictures'}"
    body = f"They free {_gb(freed_)} once their originals leave quarantine. History puts them back."
    if run.left:
        body += f" {len(run.left):,} stayed as they were: History says why."
    return title, body


def _gb(count: int) -> str:
    """A size as the window says it: decimal, "9.4 GB", "312 MB", "640 KB"."""
    if count >= 10**9:
        return f"{count / 10**9:.1f} GB"
    if count >= 10**6:
        return f"{count / 10**6:.0f} MB"
    return f"{max(1, round(count / 10**3))} KB"


def freed_of(paths: DataPaths, change_id: int) -> int:
    """What a shrinking's lines free, as History counts it."""
    with closing(db.connect(paths.database)) as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(bytes), 0) FROM history WHERE change_id = ? AND moving IS NULL",
            (change_id,),
        ).fetchone()
    return int(row[0])
