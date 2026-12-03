"""The library's folders: how they may sit together, where a picture sits inside one, how long a
scan has left, and which pictures a scan found moved or renamed. mado/library.py does the
looking."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import PureWindowsPath

from mado.core.files import skipped_folder

_MIN_FOR_PACE = 5  # pictures read before a pace is worth going by


@dataclass(frozen=True)
class Seen:
    """A picture's file as a scan saw it: its record's number, where it is, its size and its
    last-written time (nanoseconds), which Windows keeps through a move or a rename; when it was
    seen (`at`): one gone, the last time a scan saw it; one found new, when a scan found it; and,
    for one gone, when a scan first found it (`since`)."""

    id: int
    path: PureWindowsPath
    size: int
    modified: int
    at: datetime | None = None
    since: datetime | None = None


def moves(gone: Sequence[Seen], found: Sequence[Seen]) -> list[tuple[int, int]]:
    """Which pictures a scan found gone are files it found new (`found`): moved or renamed in
    File Explorer, each a pair of the record gone and the record found, one to one. A file
    moved or renamed keeps its size and its time to the nanosecond, and a moved one its name
    too: a size and time that only one file gone and one found share are a pair, and where
    copies share them, the name tells which went where, else none of them is taken for
    another. A copy leaves its original where it is, so it's never among those gone; and a file
    found before one gone was last seen, or by the very scan that first found it, was there
    beside it then, another file however alike (copies, or a camera's frames of one second, each
    the same size), so it's never that one moved."""
    by_file: defaultdict[tuple[int, int], tuple[list[Seen], list[Seen]]] = defaultdict(
        lambda: ([], [])
    )
    for each in gone:
        by_file[each.size, each.modified][0].append(each)
    for each in found:
        by_file[each.size, each.modified][1].append(each)
    pairs: list[tuple[int, int]] = []
    for went, came in by_file.values():
        if len(went) == 1:
            came = [each for each in came if _moved(went[0], each)]
        if len(went) == 1 and len(came) == 1:
            pairs.append((went[0].id, came[0].id))
            continue
        names_went = _by_name(went)
        names_came = _by_name(came)
        for name, (one, *more) in names_went.items():
            others = [each for each in names_came.get(name, []) if _moved(one, each)]
            if not more and len(others) == 1:
                pairs.append((one.id, others[0].id))
    return sorted(pairs)


def _moved(went: Seen, came: Seen) -> bool:
    """Whether a file found new could be one gone, moved there: found no earlier than the one gone
    was last seen (by the scan that last saw it, moved while that scan went on, or after), and
    later than the one gone was first found. Two files the same scan first found were side by
    side then; a file copied in and moved during the very scan that first found it is let go
    with them, a record so new it holds nothing of the owner's."""
    if came.at is None:
        return True
    seen_since = went.at is None or came.at >= went.at
    found_before = went.since is None or went.since < came.at
    return seen_since and found_before


def _by_name(pictures: Sequence[Seen]) -> dict[str, list[Seen]]:
    named: dict[str, list[Seen]] = {}
    for each in pictures:
        named.setdefault(each.path.name.casefold(), []).append(each)
    return named


@dataclass(frozen=True)
class Covered:
    """The new folder is already in the library, or inside a folder that is."""

    by: PureWindowsPath


@dataclass(frozen=True)
class Holds:
    """The new folder holds folders already in the library, which it takes in."""

    folders: tuple[PureWindowsPath, ...]


def fits(new: PureWindowsPath, existing: Iterable[PureWindowsPath]) -> Covered | Holds | None:
    """How a new library folder sits beside the ones already there. None: on its own."""
    folders = list(existing)
    for folder in folders:
        if new == folder or new.is_relative_to(folder):
            return Covered(folder)
    held = tuple(folder for folder in folders if folder.is_relative_to(new))
    return Holds(held) if held else None


def holding(picture: PureWindowsPath, folders: Iterable[PureWindowsPath]) -> PureWindowsPath | None:
    """The library folder a picture is in, as a scan would find it there: None outside every
    one, or in a folder inside one that a scan never looks into (a quarantine, a hidden one)."""
    for folder in folders:
        if picture.parent == folder or picture.parent.is_relative_to(folder):
            inside = picture.parent.relative_to(folder).parts
            return None if any(skipped_folder(part) for part in inside) else folder
    return None


def narrowed(
    asked: Iterable[tuple[PureWindowsPath, bool]], folders: Iterable[PureWindowsPath]
) -> list[tuple[PureWindowsPath, PureWindowsPath, bool]]:
    """Where a scan of what changed looks: each folder asked about (with the folders inside it,
    or only what's in it) in the library folder holding it, as (library folder, folder, all of
    it), in the order asked; never outside the library or in a folder a scan never looks into,
    and never twice, as a folder looked through all of covers what's inside it."""
    library = list(folders)
    placed: dict[tuple[str, bool], tuple[PureWindowsPath, PureWindowsPath, bool]] = {}
    for path, recursive in asked:
        key = (str(path).casefold(), recursive)
        if key in placed:  # told again: as last written (a folder renamed only in its case)
            placed[key] = (placed[key][0], path, recursive)
        elif (root := holding(path / "_", library)) is not None:
            placed[key] = (root, path, recursive)
    wholes = {folded for folded, recursive in placed if recursive}
    return [
        (root, path, recursive)
        for (folded, _), (root, path, recursive) in placed.items()
        if not (not recursive and folded in wholes)
        and not any(str(parent).casefold() in wholes for parent in path.parents)
    ]


def inner_folder(root: PureWindowsPath, picture: PureWindowsPath) -> str:
    """The folders between a library folder and a picture in it, as "2026/Holiday"; "" for one
    at the top."""
    return "/".join(picture.parent.relative_to(root).parts)


def time_left(done: int, total: int, elapsed: float) -> float | None:
    """Seconds left at the pace so far, or None until there's enough of a pace to go by."""
    if done >= total:
        return 0.0
    if done < _MIN_FOR_PACE:
        return None
    return (total - done) * elapsed / done
