"""Renaming and moving files as one, for a change the owner approved (renaming by date taken,
mado/renaming.py; deleting pictures into quarantine, mado/deleting.py) and for History putting it
back (mado/history.py): each file never over another (Windows refuses a rename onto a name that's
taken, rather than replace that file), and all of them or none: when one can't be moved, those
moved before it go back as they were. And whether another app is writing to a file now."""

import ctypes
import errno
import functools
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

_IN_USE = (32, 33)  # Windows' sharing and lock violations: another app has the file open
_DENIED = 5  # Windows' "access is denied": a folder Mado may not change, say
_OTHER_VOLUME = 17  # Windows' "cannot move the file to a different disk drive"
_PARTIAL = ".mado-partial"  # a copy on its way to another volume


class MovesError(Exception):
    """A file that couldn't be renamed, and why; `back` says those renamed before it went back
    as they were."""

    def __init__(self, source: Path, target: Path, error: OSError, *, back: bool) -> None:
        super().__init__(str(error))
        self.source = source
        self.target = target
        self.error = error
        self.back = back


def rename_together(pairs: Sequence[tuple[Path, Path]]) -> None:
    """Renames each file to its new name in turn. Raises MovesError, having put back the ones
    renamed before it (or as many as would go)."""
    done: list[tuple[Path, Path]] = []
    for source, target in pairs:
        try:
            source.rename(target)  # refused, never replacing, when the name is taken
        except OSError as error:
            raise MovesError(source, target, error, back=_back(done)) from error
        done.append((source, target))


def move_together(pairs: Sequence[tuple[Path, Path]]) -> None:
    """Moves each file to its new place in turn, as deleting sets a picture and the files beside
    it aside (and History puts them back): a rename on the same volume; onto another (a library
    folder that's a drive of its own mounted in a folder), a copy beside its new place, checked,
    put in place, then the original removed. Never over another file. Raises MovesError, having
    moved back the ones moved before it (or as many as would go)."""
    done: list[tuple[Path, Path]] = []
    for source, target in pairs:
        try:
            _move(source, target)
        except OSError as error:
            raise MovesError(source, target, error, back=_back_moved(done)) from error
        done.append((source, target))


def _move(source: Path, target: Path) -> None:
    try:
        source.rename(target)  # refused, never replacing, when the name is taken
    except OSError as error:
        if error.errno != errno.EXDEV and getattr(error, "winerror", None) != _OTHER_VOLUME:
            raise
        _copy_across(source, target)


def _copy_across(source: Path, target: Path) -> None:
    if target.exists():
        raise FileExistsError(errno.EEXIST, "There's a file with that name already", str(target))
    partial = target.with_name(target.name + _PARTIAL)
    try:
        shutil.copy2(source, partial)
        if partial.stat().st_size != source.stat().st_size:
            raise OSError(errno.EIO, "The copy came out the wrong size", str(source))
        partial.rename(target)
    except OSError:
        partial.unlink(missing_ok=True)
        raise
    try:
        source.unlink()
    except OSError:  # it stays where it was: its copy goes, never two of it
        target.unlink(missing_ok=True)
        raise


def _back_moved(done: list[tuple[Path, Path]]) -> bool:
    """Moves back each file moved, every one tried though another won't go."""
    whole = True
    for source, target in reversed(done):
        try:
            _move(target, source)
        except OSError:
            whole = False
    return whole


def in_use(error: OSError) -> bool:
    """Whether a file couldn't be renamed because another app has it open."""
    return getattr(error, "winerror", None) in _IN_USE


def being_written(path: Path) -> bool:
    """Whether another app has a file open to write to it now: one still being copied in (a
    card's pictures, a big file over the network), saved or downloaded. Asked by opening it to
    read while letting no one else write, which Windows refuses while someone does. Others may
    still read, rename or delete it meanwhile, so an app saving by putting its new file in this
    one's place is never stopped by Mado's asking. A file that isn't there, or that can't be
    asked about, isn't being written as far as Mado can tell."""
    if sys.platform != "win32":
        return False
    kernel = _kernel()
    read, open_existing = 0x80000000, 3
    share = 0x1 | 0x4  # others may read it, rename it or delete it: only writing to it waits
    handle = kernel.CreateFileW(str(path), read, share, None, open_existing, 0, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        return ctypes.get_last_error() in _IN_USE
    kernel.CloseHandle(ctypes.c_void_p(handle))
    return False


@functools.cache
def _kernel() -> Any:
    """Windows' own file calls, set up once: a scan asks about every new file."""
    kernel: Any = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    return kernel


def denied(error: OSError) -> bool:
    """Whether Windows doesn't let Mado change names there (the folder's permissions)."""
    return getattr(error, "winerror", None) == _DENIED or (
        error.errno == errno.EACCES and not in_use(error)
    )


def taken(error: OSError) -> bool:
    """Whether another file has the name already."""
    return isinstance(error, FileExistsError)


def _back(done: list[tuple[Path, Path]]) -> bool:
    """Puts back each file renamed, every one tried though another won't go."""
    whole = True
    for source, target in reversed(done):
        try:
            target.rename(source)
        except OSError:
            whole = False
    return whole
