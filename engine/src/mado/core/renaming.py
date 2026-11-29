"""Renaming by date taken (docs/stack/renaming.md): the name a picture is given from the moment it
was taken, the pictures that rename together, names for shots of one second, and checking a
picture just before it's renamed. Pure: mado/renaming.py reads the library and its folders, and
renames.

- The moment is when the camera says it was taken (EXIF's DateTimeOriginal; a HEIC's as any
  picture's; a camera RAW's as Mado's RAW reader reads it), as its clock was set: never moved to
  another time zone. A picture without one keeps its name, unless the owner asks for its file's
  time, which the review marks as a guess.
- Three patterns: "2026-11-14 18.42.07", the default; the same with the old name kept
  ("2026-11-14 18.42.07 IMG_4821"); and compact ("20261114_184207"). Each picture keeps its own
  extension, in lower case. Windows takes every character in them.
- Pictures in one folder with one name before the extension and one moment rename together (a
  camera's RAW and its JPEG), and the files a camera or an app leaves beside a picture under its
  name (sidecars) go with it.
- Shots of one second are numbered "-2", "-3" in the order taken: by their clocks' offsets from
  UTC and then their sub-seconds, when every one of them has them, else by their old names, as
  the camera counted them. Never "(2)": that's how Windows names a copy, and Mado's duplicates
  take a "(2)" for one, so a burst would stop being a burst. A name any other file in the folder
  has, or starts with, is never given.
"""

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import PureWindowsPath
from typing import Literal

from mado.core.files import kind_of

type Pattern = Literal["date", "date-name", "compact"]
type Why = Literal["undated", "named", "long"]

PATTERNS: tuple[Pattern, ...] = ("date", "date-name", "compact")
TOGETHER = timedelta(seconds=2)  # a RAW and its JPEG of one moment, by their clocks
# Files a camera or an app leaves beside a picture under its name: XMP (Lightroom, Bridge,
# darktable, digiKam), Apple's edits (AAE) and a Live Photo's video (MOV), RawTherapee's PP3 and
# DxO's DOP.
SIDECARS = frozenset({".xmp", ".aae", ".mov", ".pp3", ".dop"})
LONGEST = 259  # the longest path Windows' own apps open: MAX_PATH less its closing nought


@dataclass(frozen=True)
class Shot:
    """A picture as renaming sees it."""

    id: int
    name: str  # its file's name: "IMG_4821.JPG"
    raw: bool
    taken: datetime | None  # by its camera's clock, to the second; None when it doesn't say
    file_time: datetime  # its file's time, to the second: a guess at when it was taken
    size: int
    modified: int  # its file's time in nanoseconds: a guess's fraction of a second
    camera: str | None = None

    @property
    def stem(self) -> str:
        return PureWindowsPath(self.name).stem

    @property
    def extension(self) -> str:
        return PureWindowsPath(self.name).suffix.lower()


@dataclass(frozen=True)
class Moment:
    """What else a picture's EXIF says of when it was taken, to order shots of one second."""

    subsec: str | None = None  # its sub-seconds, as written: "07", "123"
    offset: int | None = None  # its clock's offset from UTC, in minutes: 120 for "+02:00"


@dataclass(frozen=True)
class Sidecar:
    name: str  # "IMG_4821.xmp", "IMG_4821.CR3.pp3"
    shot: int  # the picture whose History line it goes with: the one it names, else the RAW
    whole: bool  # named after the picture's whole name, its extension too


@dataclass(frozen=True)
class Unit:
    """Pictures that rename together: one, or a camera's RAW and its JPEG of one moment, with
    the sidecars beside them."""

    shots: tuple[Shot, ...]  # the RAW first
    sidecars: tuple[Sidecar, ...] = ()

    @property
    def key(self) -> int:
        """Its first picture's number, which names it in the review."""
        return min(each.id for each in self.shots)

    @property
    def stem(self) -> str:
        return self.shots[0].stem


@dataclass(frozen=True)
class Renaming:
    old: str
    new: str


@dataclass(frozen=True)
class Row:
    """A unit's new names, as the review shows them."""

    unit: Unit
    taken: datetime  # the moment its name comes from
    guess: bool  # its file's time, not a camera's
    moment: Moment  # its sub-seconds and offset, when its second is shared
    stem: str  # its new name before the extension
    pictures: tuple[Renaming, ...]  # its pictures whose names change, the RAW first
    sidecars: tuple[Renaming, ...]
    second: int  # the units of its folder taken in its second (1: it alone)
    cameras: tuple[str, ...]  # the cameras of its second, when there's more than one
    held: str | None  # a file in its folder that has its name, so it's numbered


@dataclass(frozen=True)
class Left:
    """A picture the plan leaves as it is: no date taken, named so already, or a path that would
    grow too long for Windows."""

    shot: Shot
    why: Why


@dataclass(frozen=True)
class Plan:
    rows: tuple[Row, ...]  # oldest first
    left: tuple[Left, ...]


def stem_of(pattern: Pattern, taken: datetime, old: str) -> str:
    """The name a picture taken at `taken` is given, before its extension (`old`: its old one)."""
    date = f"{taken:%Y-%m-%d %H.%M.%S}"
    match pattern:
        case "date":
            return date
        case "date-name":
            return f"{date} {old}"
        case "compact":
            return f"{taken:%Y%m%d_%H%M%S}"


def named_so(pattern: Pattern, taken: datetime, stem: str) -> bool:
    """Whether a name (before its extension) follows the pattern for its moment already, a later
    shot of its second numbered too."""
    date = re.escape(f"{taken:%Y-%m-%d %H.%M.%S}")
    match pattern:
        case "date":
            shape = rf"{date}(-[0-9]+)?"
        case "date-name":
            shape = rf"{date}(-[0-9]+)?( .+)?"
        case "compact":
            shape = rf"{re.escape(f'{taken:%Y%m%d_%H%M%S}')}(-[0-9]+)?"
    return re.fullmatch(shape, stem, re.IGNORECASE) is not None


def together(first: Shot, second: Shot) -> bool:
    """Whether two pictures of one folder rename together: one name before the extension, and one
    moment by their clocks (or a clock on one of them only)."""
    if first.stem.casefold() != second.stem.casefold():
        return False
    if first.taken is None or second.taken is None:
        return True
    return abs(first.taken - second.taken) <= TOGETHER


def units(shots: Sequence[Shot], names: Collection[str]) -> list[Unit]:
    """One folder's pictures in the units they rename in, each with its sidecars among `names`
    (every file in the folder now)."""
    by_stem: dict[str, list[Shot]] = {}
    for each in shots:
        by_stem.setdefault(each.stem.casefold(), []).append(each)
    groups = [cluster for same in by_stem.values() for cluster in _clusters(same)]
    made = [tuple(sorted(group, key=_raw_first)) for group in groups]
    return _with_sidecars(made, names)


def crowded(found: Sequence[Unit]) -> list[Shot]:
    """The pictures whose sub-seconds and offsets are read, as they put shots of one second in
    order: the picture dating each unit (by its camera's clock) that shares its second with
    another unit of the folder, one dated by its file's time included (a guess's own file time
    orders it)."""
    seconds: dict[datetime, list[Shot | None]] = {}
    for unit in found:
        when = _moment(unit, guesses=True)
        if when is not None:
            taken, guess, dating = when
            seconds.setdefault(taken, []).append(None if guess else dating)
    return [shot for shots in seconds.values() if len(shots) > 1 for shot in shots if shot]


def plan(
    folder: str,
    found: Sequence[Unit],
    moments: Mapping[int, Moment],
    names: Collection[str],
    pattern: Pattern = "date",
    *,
    guesses: bool = False,
    longest: int = LONGEST,
) -> Plan:
    """New names for one folder's units, each from its moment by `pattern`: never one another file
    in the folder (`names`, every file there now) has or starts with, nor one given another unit,
    the shots of one second numbered in the order taken (by their `moments`, each its dating
    picture's). A unit without a date taken is left as it is (named by its file's time, when
    `guesses`), as is one named so already, and one whose path would grow longer than Windows
    allows."""
    holders = _holders(names)
    left: list[Left] = []
    dated: list[_Dated] = []
    seconds: dict[datetime, list[Shot]] = {}  # each second's dating pictures, named so or not
    for unit in found:
        when = _moment(unit, guesses)
        if when is None:
            left.extend(Left(each, "undated") for each in unit.shots)
            continue
        taken, guess, dating = when
        seconds.setdefault(taken, []).append(dating)
        if all(named_so(pattern, taken, each.stem) for each in unit.shots):
            left.extend(Left(each, "named") for each in unit.shots)
            continue
        dated.append(_Dated(unit, taken, guess, dating, stem_of(pattern, taken, unit.stem)))
    buckets: dict[str, list[_Dated]] = {}
    for each in dated:
        buckets.setdefault(each.base.casefold(), []).append(each)
    claimed: set[str] = set()
    rows: list[Row] = []
    for bucket in sorted(buckets.values(), key=lambda some: (some[0].taken, some[0].base)):
        for each in _in_order(bucket, moments):
            row = _row(folder, each, moments, holders, claimed, seconds[each.taken], longest)
            if row is None:
                left.extend(Left(shot, "long") for shot in each.unit.shots)
                continue
            claimed.add(row.stem.casefold())
            rows.append(row)
    return Plan(tuple(rows), tuple(left))


@dataclass(frozen=True)
class Now:
    """A file just before it's renamed, beside what the review showed of it."""

    connected: bool = True  # its drive is connected
    recorded: bool = True  # the library has it where the review showed it
    there: bool = True  # its file is there
    same: bool = True  # its size and time are as the review showed them
    queued: bool = False  # it's waiting in the queue to be made
    in_use: bool = False  # it's open in another app
    taken: str | None = None  # a file has the name it was to have since
    kept: str | None = None  # Mado's record of another picture holds that name (set aside, gone)


def problem(name: str, now: Now, *, drive: str) -> str | None:
    """Why a picture (or a file beside it) can't be renamed now, in a sentence saying what Mado
    did; None when it can."""
    if not now.connected:
        return f"{name} is on {drive}, which isn't connected, so Mado left it as it is."
    if not now.recorded:
        return f"{name} was renamed or moved since the review opened, so Mado left it as it is."
    if not now.there:
        return (
            f"{name} isn't there any more: it was renamed, moved or deleted since the review "
            "opened, so Mado didn't rename it."
        )
    if not now.same:
        return f"{name} changed since the review opened, so Mado left it as it is."
    if now.queued:
        return (
            f"{name} is waiting in the queue, so Mado left its name as it is: rename it once it's "
            "made."
        )
    if now.in_use:
        return (
            f"{name} is open in another app, so Mado left it as it is. Close it there, then "
            "rename it again."
        )
    if now.taken is not None:
        return f"A file named {now.taken} is there now, so Mado left {name} as it is."
    if now.kept is not None:
        return (
            f"Mado keeps the name {now.kept} for a picture that was there (set aside, or gone "
            f"since), so it left {name} as it is."
        )
    return None


def with_partners(said: str, others: Sequence[str]) -> str:
    """A unit's problem, said of one of its files, with the rest of it, which keeps its name too."""
    if not others:
        return said
    if len(others) == 1:
        return f"{said} {others[0]} kept its name too: they go together."
    rest = ", ".join(others[:-1])
    return f"{said} {rest} and {others[-1]} kept their names too: they go together."


def offset_words(minutes: int) -> str:
    """An offset from UTC as EXIF writes it: "+02:00", "-05:30"."""
    sign = "-" if minutes < 0 else "+"
    hours, rest = divmod(abs(minutes), 60)
    return f"{sign}{hours:02d}:{rest:02d}"


# The rest is how.


@dataclass(frozen=True)
class _Dated:
    unit: Unit
    taken: datetime
    guess: bool
    dating: Shot  # the picture its moment comes from
    base: str  # its name by the pattern, before any number


def _raw_first(shot: Shot) -> tuple[bool, str]:
    return (not shot.raw, shot.name.casefold())


def _clusters(same: list[Shot]) -> list[list[Shot]]:
    """Pictures of one name before the extension, in the units they rename in: those with clocks
    within TOGETHER of the one before; one without a clock goes with the only such unit, else
    alone (which unit it was would be a guess). Without any clock, by their files' times."""
    dated = sorted(
        ((each.taken, each) for each in same if each.taken is not None),
        key=lambda pair: (pair[0], pair[1].id),
    )
    undated = [each for each in same if each.taken is None]
    found = _chained(dated)
    if len(found) == 1:
        return [[*found[0], *undated]]
    if found:
        return [*found, *([each] for each in undated)]
    return _chained(sorted(((each.file_time, each) for each in undated), key=_by_time))


def _by_time(pair: tuple[datetime, Shot]) -> tuple[datetime, int]:
    return pair[0], pair[1].id


def _chained(timed: list[tuple[datetime, Shot]]) -> list[list[Shot]]:
    found: list[list[Shot]] = []
    last: datetime | None = None
    for moment, each in timed:
        if last is not None and found and moment - last <= TOGETHER:
            found[-1].append(each)
        else:
            found.append([each])
        last = moment
    return found


def _with_sidecars(made: list[tuple[Shot, ...]], names: Collection[str]) -> list[Unit]:
    """Each unit with the files beside it under its name: by a picture's whole name, that
    picture's; by the name before the extension, the unit's (its RAW's line), as long as every
    picture of that name in the folder is in that one unit."""
    whole = {each.name.casefold(): (at, each.id) for at, group in enumerate(made) for each in group}
    by_stem: dict[str, list[int]] = {}
    for at, group in enumerate(made):
        by_stem.setdefault(group[0].stem.casefold(), []).append(at)
    pictures_named: dict[str, set[str]] = {}
    for name in names:
        if kind_of(name) is not None:
            stem = PureWindowsPath(name).stem.casefold()
            pictures_named.setdefault(stem, set()).add(name.casefold())
    found: list[list[Sidecar]] = [[] for _ in made]
    for name in names:
        path = PureWindowsPath(name)
        if path.suffix.casefold() not in SIDECARS or kind_of(name) is not None:
            continue
        rest = path.stem.casefold()
        if rest in whole:
            at, shot = whole[rest]
            found[at].append(Sidecar(name, shot, whole=True))
            continue
        owners = by_stem.get(rest, [])
        if len(owners) != 1:
            continue  # no picture of its name, or two could claim it: it stays where it is
        group = made[owners[0]]
        if pictures_named.get(rest, set()) <= {each.name.casefold() for each in group}:
            found[owners[0]].append(Sidecar(name, group[0].id, whole=False))
    return [
        Unit(group, tuple(sorted(sidecars, key=lambda each: each.name.casefold())))
        for group, sidecars in zip(made, found, strict=True)
    ]


def _moment(unit: Unit, guesses: bool) -> tuple[datetime, bool, Shot] | None:
    """When a unit was taken, whether that's a guess, and the picture it comes from: a camera's
    clock (a JPEG's before its RAW's, as EXIF wrote it), else its file's time when `guesses`."""
    dated = [(each.taken, each) for each in unit.shots if each.taken is not None]
    if dated:
        taken, dating = next(((t, s) for t, s in dated if not s.raw), dated[0])
        return taken, False, dating
    if not guesses:
        return None
    first = min(unit.shots, key=lambda each: (each.file_time, each.id))
    return first.file_time, True, first


def _in_order(bucket: list[_Dated], moments: Mapping[int, Moment]) -> list[_Dated]:
    """Units given the same name, in the order taken: by their clocks' offsets from UTC (when
    every one has one and they differ: the same reading is an earlier moment further east), then
    their sub-seconds (when every one has them), then their old names as the camera counted them."""
    if len(bucket) < 2:
        return bucket
    offsets = [_offset(each, moments) for each in bucket]
    fractions = [_fraction(each, moments) for each in bucket]
    by_offset = None not in offsets and len(set(offsets)) > 1
    by_fraction = None not in fractions

    def key(at: int) -> tuple[int, float, tuple[tuple[int, int, str], ...], int]:
        each = bucket[at]
        return (
            -(offsets[at] or 0) if by_offset else 0,
            (fractions[at] or 0.0) if by_fraction else 0.0,
            _natural(each.unit.stem),
            each.unit.key,
        )

    return [bucket[at] for at in sorted(range(len(bucket)), key=key)]


def _offset(each: _Dated, moments: Mapping[int, Moment]) -> int | None:
    if each.guess:
        return None
    found = moments.get(each.dating.id)
    return found.offset if found is not None else None


def _fraction(each: _Dated, moments: Mapping[int, Moment]) -> float | None:
    if each.guess:
        return (each.dating.modified % 1_000_000_000) / 1e9
    found = moments.get(each.dating.id)
    if found is None or found.subsec is None:
        return None
    return int(found.subsec) / 10 ** len(found.subsec)


def _natural(text: str) -> tuple[tuple[int, int, str], ...]:
    """A name as people count: "IMG_9" before "IMG_10"."""
    return tuple(
        (0, int(part), "") if part[0] in "0123456789" else (1, 0, part)
        for part in re.split(r"([0-9]+)", text.casefold())
        if part
    )


def _holders(names: Collection[str]) -> dict[str, list[str]]:
    """Every name before a dot in each file's name (and its whole name), with the files that hold
    it: a name is taken by a file with that name, or one starting with it and a dot."""
    found: dict[str, list[str]] = {}
    for name in names:
        folded = name.casefold()
        for at, letter in enumerate(folded):
            if letter == ".":
                found.setdefault(folded[:at], []).append(name)
        found.setdefault(folded, []).append(name)
    return found


def _row(
    folder: str,
    each: _Dated,
    moments: Mapping[int, Moment],
    holders: Mapping[str, list[str]],
    claimed: set[str],
    second: list[Shot],
    longest: int,
) -> Row | None:
    """A unit's row: the first of its name free (no other file has or starts with it, and no unit
    took it), numbered from "-2"; None when its path would grow too long for Windows."""
    own = {shot.name.casefold() for shot in each.unit.shots}
    own |= {sidecar.name.casefold() for sidecar in each.unit.sidecars}
    number, held = 1, None
    while True:
        stem = each.base if number == 1 else f"{each.base}-{number}"
        holding = [name for name in holders.get(stem.casefold(), []) if name.casefold() not in own]
        if not holding and stem.casefold() not in claimed:
            break
        if held is None and holding:
            held = holding[0]
        number += 1
    pictures = tuple(
        Renaming(shot.name, f"{stem}{shot.extension}")
        for shot in each.unit.shots
        if shot.name.casefold() != f"{stem}{shot.extension}".casefold()
    )
    extensions = {shot.id: shot.extension for shot in each.unit.shots}
    sidecars = tuple(
        Renaming(sidecar.name, new)
        for sidecar in each.unit.sidecars
        if sidecar.name.casefold() != (new := _sidecar_name(sidecar, stem, extensions)).casefold()
    )
    if _too_long(folder, (*pictures, *sidecars), longest):
        return None
    cameras = tuple(sorted({shot.camera for shot in second if shot.camera}))
    return Row(
        unit=each.unit,
        taken=each.taken,
        guess=each.guess,
        moment=moments.get(each.dating.id, Moment()) if len(second) > 1 else Moment(),
        stem=stem,
        pictures=pictures,
        sidecars=sidecars,
        second=len(second),
        cameras=cameras if len(cameras) > 1 and len(second) > 1 else (),
        held=held,
    )


def _sidecar_name(sidecar: Sidecar, stem: str, extensions: Mapping[int, str]) -> str:
    suffix = PureWindowsPath(sidecar.name).suffix.lower()
    if sidecar.whole:
        return f"{stem}{extensions.get(sidecar.shot, '')}{suffix}"
    return f"{stem}{suffix}"


def _too_long(folder: str, renamings: Sequence[Renaming], longest: int) -> bool:
    """Whether a new name makes a path longer than Windows' own apps open, and longer than it
    was."""
    place = PureWindowsPath(folder)
    for each in renamings:
        new, old = len(str(place / each.new)), len(str(place / each.old))
        if new > longest and new > old:
            return True
    return False
