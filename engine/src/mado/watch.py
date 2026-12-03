"""Keeping the library current while Mado is open, and the pictures from outside it on screen.

- As Mado starts, a scan catches up on what changed while it was closed (once setup is done).
- The library's folders are watched: when a picture is added, changed, removed or renamed, or a
  folder comes, goes or is renamed, a scan of just the folders where it happened starts once
  they've been quiet for half a second (a picture another app is still writing waits for it to
  finish: mado/scan.py). Changes asked for while a scan runs are scanned straight after it.
- A folder that goes (its drive unplugged) is watched again once it's back, with a scan of all of
  it for what changed meanwhile.
- The folders of pictures from outside the library that are shown now (a picture's page, Many at
  once: `show`) are watched too, a few at most and not the folders inside them, for as long as
  they're shown: when one of those pictures changes, is renamed or goes, every screen is told
  (`changed`), and asks again.
"""

import logging
import os
import threading
import time
from collections.abc import Callable, Collection, Iterable
from contextlib import closing
from pathlib import Path, PureWindowsPath
from typing import Protocol

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers.api import BaseObserver
from watchdog.observers.read_directory_changes import WindowsApiEmitter
from watchdog.observers.winapi import (
    FILE_NOTIFY_CHANGE_CREATION,
    FILE_NOTIFY_CHANGE_DIR_NAME,
    FILE_NOTIFY_CHANGE_FILE_NAME,
    FILE_NOTIFY_CHANGE_LAST_WRITE,
    FILE_NOTIFY_CHANGE_SIZE,
)

from mado import db
from mado.config import DataPaths
from mado.core.files import kind_of
from mado.library import Scope

log = logging.getLogger(__name__)

QUIET = 0.5  # seconds without a change before a scan of where it happened starts
TICK = 15.0  # how often the watcher looks around
# How long watchdog gathers what Windows tells before passing it on: its own default, a second,
# would be most of the time a change takes to show.
GATHER = 0.1
# What Windows is asked to tell of: names, sizes and times written. Not a file read (its last
# access), its attributes or its permissions, which change no picture: reading one in another
# app, or Mado reading it, would otherwise look like a change.
TOLD = (
    FILE_NOTIFY_CHANGE_FILE_NAME
    | FILE_NOTIFY_CHANGE_DIR_NAME
    | FILE_NOTIFY_CHANGE_SIZE
    | FILE_NOTIFY_CHANGE_LAST_WRITE
    | FILE_NOTIFY_CHANGE_CREATION
)
SHOWN_FOR = 600.0  # a picture from outside the library shown this long ago is no longer watched
SHOWN_MOST = 4  # folders of pictures from outside the library watched at once, at most
SHOWN_QUIET = 0.2  # seconds after one of them changes before the screens are told


class Scans(Protocol):
    """What the watcher needs of the scanner (mado/scan.py)."""

    def request(self, scopes: Collection[Scope] | None = None) -> None: ...


class Watcher:
    def __init__(
        self,
        paths: DataPaths,
        scanner: Scans,
        *,
        clock: Callable[[], float] = time.monotonic,
        changed: Callable[[], None] = lambda: None,
    ) -> None:
        """`changed` hears when a picture from outside the library that's shown now changes on
        disk (mado/feed.py), so the screen showing it asks again."""
        self._paths = paths
        self._scanner = scanner
        self._clock = clock
        self._changed = changed
        self._lock = threading.Lock()
        self._changed_at: float | None = None  # when a picture last changed, not yet scanned
        # Where things changed since the last scan was asked for, each place once (a big folder
        # renamed tells of each picture in it).
        self._where: dict[tuple[str, bool], Scope] = {}
        self._everywhere = False  # a change whose place isn't known: the whole library
        self._watched: dict[str, BaseObserver] = {}
        self._away: set[str] = set()  # library folders that went: scanned whole once back
        # Pictures from outside the library shown now, by path: when they were last shown; the
        # folders holding them watched, and when one of them last changed, not yet told.
        self._shown: dict[str, tuple[Path, float]] = {}
        self._outside: dict[str, BaseObserver] = {}
        self._shown_changed_at: float | None = None
        self._stopping = threading.Event()
        self._wake = threading.Event()  # a change noticed, or stopping
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Watches the folders, then catches up on what changed while Mado was closed, so
        nothing that arrives as it starts falls in between; then looks round until `stop`."""
        try:
            self._follow_folders()
        except Exception:  # the next look round tries again
            log.exception("Mado couldn't start watching the library")
        self.catch_up()
        self._thread = threading.Thread(target=self._loop, name="watch", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        for observer in (*self._watched.values(), *self._outside.values()):
            observer.stop()
        self._watched.clear()
        self._outside.clear()

    def catch_up(self) -> bool:
        """Asks for a scan of what changed while Mado was closed. False when it didn't: setup
        isn't done, or there are no folders."""
        with closing(db.connect(self._paths.database)) as conn:
            set_up = conn.execute("SELECT value FROM settings WHERE key = 'set_up'").fetchone()
            has_folders = conn.execute("SELECT 1 FROM folders LIMIT 1").fetchone() is not None
        if set_up is None or set_up["value"] != "true" or not has_folders:
            return False
        self._scanner.request()
        return True

    def follow(self) -> None:
        """A folder was added to the library, or taken out: watch it, or stop, now rather than at
        the next look round, so a picture saved into a new folder straight away is noticed."""
        self._wake.set()

    def notice(self, where: Scope | None = None) -> None:
        """Something changed in a library folder: `where` (a folder, with the folders inside it
        or not), or somewhere not known, which the whole library's scan covers."""
        with self._lock:
            self._changed_at = self._clock()
            if where is None:
                self._everywhere = True
            else:
                self._where.setdefault((os.path.normcase(where.path), where.recursive), where)
        self._wake.set()

    def show(self, pictures: Iterable[Path]) -> None:
        """Pictures from outside the library shown now (a picture's page, Many at once): their
        folders are watched while they're shown, the latest shown first, so the screen hears
        when one of them changes, is renamed or goes. Shown again within SHOWN_FOR keeps them
        watched."""
        now = self._clock()
        with self._lock:
            for picture in pictures:
                self._shown[str(picture).casefold()] = (picture, now)
        self._wake.set()

    @property
    def pending(self) -> bool:
        """A change was noticed and hasn't been scanned yet."""
        with self._lock:
            return self._changed_at is not None

    @property
    def settling(self) -> bool:
        """A change was noticed and its folder hasn't been quiet long enough to scan yet."""
        return self._quiet_in() is not None

    def tick(self) -> None:
        """One look around: follow the folders, scan where things changed once they're quiet,
        and tell the screens of the pictures shown that changed."""
        self._follow_folders()
        self._follow_shown()
        now = self._clock()
        where: list[Scope] | None = None
        with self._lock:
            changed = self._changed_at
            ready = changed is not None and now - changed >= QUIET
            if ready:
                where = None if self._everywhere else list(self._where.values())
                self._changed_at, self._where, self._everywhere = None, {}, False
            shown = self._shown_changed_at
            tell = shown is not None and now - shown >= SHOWN_QUIET
            if tell:
                self._shown_changed_at = None
        if ready:
            self._scanner.request(where)
        if tell:
            self._changed()

    def _quiet_in(self) -> float | None:
        """Seconds till the changes waiting have been quiet long enough: None with none waiting."""
        now = self._clock()
        with self._lock:
            waits = [
                when + quiet - now
                for when, quiet in (
                    (self._changed_at, QUIET),
                    (self._shown_changed_at, SHOWN_QUIET),
                )
                if when is not None
            ]
        return max(min(waits), 0.0) if waits else None

    def _loop(self) -> None:
        while not self._stopping.is_set():
            # A change wakes the watcher; it then waits till the folder has been quiet.
            wait = self._quiet_in()
            if wait is not None:
                if self._stopping.wait(wait):
                    return
            else:
                self._wake.wait(TICK)
            self._wake.clear()
            if self._stopping.is_set():
                return
            try:
                self.tick()
            except Exception:  # the watcher must outlive any one bad look around
                log.exception("Watching the library hit a problem")

    def _follow_folders(self) -> None:
        """Watches every library folder that's there, stops watching forgotten ones, and watches
        a folder again when it comes back (a drive plugged in again), with a scan of it for what
        changed meanwhile: Windows stops telling about a folder once it goes."""
        with closing(db.connect(self._paths.database)) as conn:
            wanted = {row["path"] for row in conn.execute("SELECT path FROM folders")}
        for path, observer in list(self._watched.items()):
            if path not in wanted:
                self._watched.pop(path).stop()
            elif not Path(path).is_dir() or not all(e.is_alive() for e in observer.emitters):
                self._watched.pop(path).stop()
                self._away.add(path)
                self.notice()  # its pictures went with it
        self._away &= wanted
        for path in wanted - set(self._watched):
            if not Path(path).is_dir():
                self._away.add(path)  # its drive unplugged: watched, and looked through, once back
                continue
            try:
                observer = observe(path, Changes(self.notice, self._holds, self._paths.root))
            except OSError as error:
                log.warning("Mado can't watch %s: %s", path, error)
                continue
            self._watched[path] = observer
            if path in self._away:  # back: what changed while it was away
                self._away.discard(path)
                self.notice(Scope(Path(path)))

    def _follow_shown(self) -> None:
        """Watches the folders of the pictures from outside the library shown lately, the latest
        first, a few at most; never one in the library (watched already), nor Mado's own."""
        now = self._clock()
        with self._lock:
            for key, (_picture, when) in list(self._shown.items()):
                if now - when > SHOWN_FOR:
                    del self._shown[key]
            latest = sorted(self._shown.values(), key=lambda each: each[1], reverse=True)
        library = [PureWindowsPath(path) for path in self._watched]
        own = PureWindowsPath(self._paths.root)
        wanted: dict[str, Path] = {}
        for picture, _when in latest:
            folder = picture.parent
            key = os.path.normcase(folder)
            place = PureWindowsPath(folder)
            if key in wanted or place.is_relative_to(own):
                continue
            if any(place.is_relative_to(each) for each in library):
                continue
            if len(wanted) == SHOWN_MOST:
                break
            wanted[key] = folder
        for key, observer in list(self._outside.items()):
            if key not in wanted or not all(e.is_alive() for e in observer.emitters):
                self._outside.pop(key).stop()
        for key, folder in wanted.items():
            if key in self._outside or not folder.is_dir():
                continue
            try:
                self._outside[key] = observe(
                    str(folder), Shown(self._shown_changed, self._is_shown), recursive=False
                )
            except OSError as error:
                log.warning("Mado can't watch %s: %s", folder, error)

    def _shown_changed(self) -> None:
        with self._lock:
            self._shown_changed_at = self._clock()
        self._wake.set()

    def _is_shown(self, path: str) -> bool:
        with self._lock:
            return path.casefold() in self._shown

    def _holds(self, path: str) -> bool:
        """Whether the library has a picture at this path, or in a folder there."""
        folder = path.rstrip("\\/") + "\\"
        with closing(db.connect(self._paths.database)) as conn:
            row = conn.execute(
                """SELECT 1 FROM pictures
                   WHERE gone_at IS NULL AND folder_id IS NOT NULL
                     AND (lower(path) = lower(?) OR lower(substr(path, 1, ?)) = lower(?))
                   LIMIT 1""",
                (path, len(folder), folder),
            ).fetchone()
        return row is not None


def observe(path: str, changes: FileSystemEventHandler, *, recursive: bool = True) -> BaseObserver:
    """Starts watching a folder, and everything in it unless it's not `recursive`."""
    observer = BaseObserver(WindowsApiEmitter, timeout=GATHER, notify_filter=TOLD)
    observer.schedule(changes, path, recursive=recursive)
    observer.start()
    return observer


class Changes(FileSystemEventHandler):
    """Tells the watcher where a picture, or a folder that holds or may hold pictures, came,
    went or changed: the folder it's in, or the folder itself with all inside it. Something
    written inside a folder isn't a change: files tell for themselves. Windows tells of a folder
    moved out or deleted as a file gone, so a gone path counts when the library has pictures
    there (`holds`). What Windows couldn't tell, as too much changed at once, is the whole of
    the folder watched. Nothing in `away`, Mado's own data folder, is a change: its cache and
    pasted pictures aren't the library's, and Mado writes them itself."""

    def __init__(
        self,
        notice: Callable[[Scope], None],
        holds: Callable[[str], bool],
        away: Path | None = None,
    ) -> None:
        self._notice = notice
        self._holds = holds
        self._away = os.path.normcase(away) if away is not None else None

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.is_synthetic:
            # watchdog's own, for each picture in a folder renamed or moved in, after the
            # folder's event, whose scope covers them all: thousands of them for a big folder.
            return
        source = str(event.src_path)
        target = str(event.dest_path) if event.dest_path else ""
        if self._in_away(source) and (not target or self._in_away(target)):
            return
        for where in self._where(event, source, target):
            if not self._in_away(str(where.path)):
                self._notice(where)

    def _where(self, event: FileSystemEvent, source: str, target: str) -> list[Scope]:
        here = Path(source)
        match event.event_type:
            case "created":
                if event.is_directory:
                    return [Scope(here)]  # a folder moved in, or made
                return [Scope(here.parent, recursive=False)] if _picture(source) else []
            case "modified" | "closed" | "attrib":
                # "attrib": a file's time set back, as a copy ends (Windows tells of nothing
                # else of a file's attributes or permissions here: `TOLD`).
                if event.is_directory or not _picture(source):
                    return []
                return [Scope(here.parent, recursive=False)]
            case "deleted":
                if _picture(source):
                    return [Scope(here.parent, recursive=False)]
                return [Scope(here)] if self._holds(source) else []
            case "moved":
                if event.is_directory:
                    return [Scope(here), Scope(Path(target))]
                found: list[Scope] = []
                if _picture(source):
                    found.append(Scope(here.parent, recursive=False))
                elif self._holds(source):
                    found.append(Scope(here))
                if _picture(target) and not self._in_away(target):
                    found.append(Scope(Path(target).parent, recursive=False))
                return found
            case "events_lost":
                return [Scope(here)]  # what Windows couldn't tell: the whole of it
            case _:
                return []  # opened, or closed without writing

    def _in_away(self, path: str) -> bool:
        if self._away is None:
            return False
        folded = os.path.normcase(path)
        return folded == self._away or folded.startswith(self._away.rstrip(os.sep) + os.sep)


class Shown(FileSystemEventHandler):
    """Tells the watcher when a picture from outside the library that's shown now changes,
    is renamed, or goes (`shown` says which pictures those are); anything else in its folder
    (a download coming in, say) is nothing to it."""

    def __init__(self, changed: Callable[[], None], shown: Callable[[str], bool]) -> None:
        self._changed = changed
        self._shown = shown

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.event_type == "events_lost":  # what Windows couldn't tell: ask again anyway
            self._changed()
            return
        if event.event_type not in ("created", "modified", "attrib", "closed", "deleted", "moved"):
            return
        paths = [str(event.src_path), str(event.dest_path) if event.dest_path else ""]
        if any(path and self._shown(path) for path in paths):
            self._changed()


def _picture(path: str) -> bool:
    return kind_of(Path(path).name) is not None
