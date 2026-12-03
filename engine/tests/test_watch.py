"""Keeping the library current while Mado is open: catching up as it starts, watching the
library's folders and scanning where something changed, and following the pictures from outside
the library on screen."""

import json
import os
import shutil
import sqlite3
import time
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from watchdog.events import (
    DirCreatedEvent,
    DirDeletedEvent,
    DirModifiedEvent,
    DirMovedEvent,
    EventsLostEvent,
    FileAttribEvent,
    FileClosedEvent,
    FileCreatedEvent,
    FileDeletedEvent,
    FileModifiedEvent,
    FileMovedEvent,
    FileSystemEvent,
)
from watchdog.observers import winapi
from watchdog.observers.read_directory_changes import WindowsApiEmitter

from mado.config import DataPaths
from mado.library import Scope, add_folder, find_pictures, folders
from mado.watch import (
    GATHER,
    QUIET,
    SHOWN_FOR,
    SHOWN_MOST,
    SHOWN_QUIET,
    TOLD,
    Changes,
    Shown,
    Watcher,
    observe,
)
from tests.drawn import draw

NOW = datetime(2026, 11, 22, 9, 14, tzinfo=UTC)


class Scans:
    """A scanner that only counts the scans it's asked for, and where each was to look (None:
    everywhere)."""

    def __init__(self) -> None:
        self.asked = 0
        self.where: list[list[Scope] | None] = []

    def request(self, scopes: Iterable[Scope] | None = None) -> None:
        self.asked += 1
        self.where.append(None if scopes is None else list(scopes))


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def scans() -> Scans:
    return Scans()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def watcher(paths: DataPaths, scans: Scans, clock: Clock) -> Iterator[Watcher]:
    found = Watcher(paths, scans, clock=clock)
    yield found
    found.stop()


def set_up(conn: sqlite3.Connection, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    add_folder(conn, folder, now=NOW)
    with conn:
        conn.execute("INSERT INTO settings (key, value) VALUES ('set_up', ?)", (json.dumps(True),))


def wait_for(happened: Callable[[], bool]) -> bool:
    """Windows tells the watcher within moments."""
    for _ in range(50):
        if happened():
            return True
        time.sleep(0.1)
    return False


def test_as_mado_starts_a_scan_catches_up(
    watcher: Watcher, scans: Scans, conn: sqlite3.Connection, tmp_path: Path
):
    set_up(conn, tmp_path / "Phone")

    assert watcher.catch_up()
    assert scans.asked == 1


def test_no_catching_up_before_setup_or_without_folders(
    watcher: Watcher, scans: Scans, conn: sqlite3.Connection, tmp_path: Path
):
    assert not watcher.catch_up()  # no setup, no folders
    with conn:
        conn.execute("INSERT INTO settings (key, value) VALUES ('set_up', 'true')")
    assert not watcher.catch_up()  # set up, but nothing to look at
    assert scans.asked == 0


def test_a_change_asks_for_a_scan_once_the_folder_is_quiet(
    watcher: Watcher, scans: Scans, clock: Clock, conn: sqlite3.Connection
):
    watcher.notice()

    watcher.tick()
    assert scans.asked == 0  # still settling: a card's pictures may still be copying
    assert watcher.settling

    clock.now += QUIET
    watcher.tick()
    assert scans.asked == 1
    assert not watcher.pending

    watcher.tick()
    assert scans.asked == 1  # once per change


def test_a_change_is_scanned_within_moments_of_the_folder_going_quiet(
    watcher: Watcher, scans: Scans, clock: Clock, conn: sqlite3.Connection, tmp_path: Path
):
    set_up(conn, tmp_path / "Phone")
    watcher.start()  # catches up, then watches
    assert scans.asked == 1

    watcher.notice()
    clock.now += QUIET  # and the folder has been quiet since

    assert wait_for(lambda: scans.asked == 2)  # not a whole look-around later


def test_a_new_picture_in_a_watched_folder_is_noticed(
    watcher: Watcher, scans: Scans, clock: Clock, conn: sqlite3.Connection, tmp_path: Path
):
    folder = tmp_path / "Phone"
    set_up(conn, folder)
    watcher.tick()  # starts watching the folder
    time.sleep(0.5)  # Windows takes a moment to start telling

    draw(folder / "IMG_2041.jpg")
    assert wait_for(lambda: watcher.pending)
    time.sleep(0.5)  # "created" comes with "modified" just after; both count
    clock.now += QUIET
    watcher.tick()

    assert scans.asked == 1


def test_folders_are_watched_from_the_moment_mado_starts(
    watcher: Watcher, conn: sqlite3.Connection, tmp_path: Path
):
    folder = tmp_path / "Phone"
    set_up(conn, folder)

    watcher.start()
    time.sleep(0.5)  # Windows takes a moment to start telling
    draw(folder / "IMG_2041.jpg")  # a phone syncing as Windows starts, say

    assert wait_for(lambda: watcher.pending)  # not at the first look round, 15 seconds on


def test_a_folder_added_while_mado_runs_is_watched_at_once(
    watcher: Watcher, conn: sqlite3.Connection, tmp_path: Path
):
    with conn:
        conn.execute("INSERT INTO settings (key, value) VALUES ('set_up', 'true')")
    watcher.start()  # nothing to watch yet
    folder = tmp_path / "Phone"
    folder.mkdir()
    add_folder(conn, folder, now=NOW)

    watcher.follow()  # as the API does when a folder is added
    time.sleep(0.5)  # Windows takes a moment to start telling
    draw(folder / "IMG_2041.jpg")

    assert wait_for(lambda: watcher.pending)  # not at the next look round, 15 seconds on


def test_files_that_arent_pictures_go_unnoticed(
    watcher: Watcher, conn: sqlite3.Connection, tmp_path: Path
):
    folder = tmp_path / "Phone"
    set_up(conn, folder)
    watcher.tick()
    time.sleep(0.5)

    (folder / "notes.txt").write_text("not a picture", encoding="utf-8")
    time.sleep(1)

    assert not watcher.pending


def test_a_folder_of_pictures_moved_out_of_the_library_is_noticed(
    watcher: Watcher, conn: sqlite3.Connection, tmp_path: Path
):
    folder = tmp_path / "Phone"
    draw(folder / "Trip" / "IMG.jpg")
    set_up(conn, folder)
    find_pictures(conn, folders(conn)[0], stamp=NOW.isoformat())
    watcher.tick()
    time.sleep(0.5)

    (folder / "Trip").rename(tmp_path / "Elsewhere")

    assert wait_for(lambda: watcher.pending)


def test_a_folder_that_comes_back_is_watched_again(
    watcher: Watcher, scans: Scans, clock: Clock, conn: sqlite3.Connection, tmp_path: Path
):
    folder = tmp_path / "Phone"
    set_up(conn, folder)
    watcher.tick()
    time.sleep(0.5)
    shutil.rmtree(folder)  # its drive unplugged, say
    time.sleep(0.5)
    watcher.tick()
    folder.mkdir()
    watcher.tick()
    clock.now += QUIET
    watcher.tick()  # a scan for whatever changed while it was away
    assert scans.asked == 1
    time.sleep(0.5)

    draw(folder / "IMG.jpg")

    assert wait_for(lambda: watcher.pending)


def test_a_folder_that_goes_has_its_handle_closed_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # watchdog 6 closed a folder's handle itself when the folder went, and again when it was
    # stopped: by then the number could be another file's (the database's), and closing that
    # crashed Kura's engine. watchdog 7 closes it once, in the thread that reads the folder.
    closed: list[object] = []
    close: Callable[[Any], None] = vars(winapi)["_close_directory_handle"]

    def closing(handle: Any) -> None:
        closed.append(handle)
        close(handle)

    monkeypatch.setattr(winapi, "_close_directory_handle", closing)
    folder = tmp_path / "Phone"
    folder.mkdir()
    observer = observe(str(folder), Changes(lambda _where: None, holds=lambda _path: True))
    time.sleep(0.3)

    shutil.rmtree(folder)  # its drive unplugged, say
    assert wait_for(lambda: bool(closed))
    observer.stop()
    observer.join(timeout=5)

    assert len(closed) == 1


def test_what_counts_as_a_change_to_the_library():
    trip = r"D:\Pictures\Phone\Trip"
    picture = rf"{trip}\IMG_2041.jpg"
    noticed: list[Scope] = []
    changes = Changes(noticed.append, holds=lambda path: path in (trip, picture))

    def counts(event: FileSystemEvent) -> bool:
        noticed.clear()
        changes.on_any_event(event)
        return bool(noticed)

    assert counts(FileCreatedEvent(rf"{trip}\IMG_2042.HEIC"))
    assert counts(FileModifiedEvent(picture))  # still copying
    assert counts(FileClosedEvent(picture))
    assert counts(FileMovedEvent(picture, rf"{trip}\Beach.jpg"))
    assert counts(FileCreatedEvent(rf"{trip}\_MG_0042.CR3"))  # RAW is listed too
    assert counts(DirCreatedEvent(r"D:\Pictures\Phone\2026"))  # a folder moved in
    assert counts(FileDeletedEvent(trip))  # how Windows tells of a folder moved out or deleted
    assert counts(FileDeletedEvent(picture))
    assert not counts(DirModifiedEvent(trip))  # something written in it
    assert not counts(FileCreatedEvent(rf"{trip}\notes.txt"))
    assert not counts(FileDeletedEvent(r"D:\Pictures\Phone\Downloads\old.part"))


def test_what_counts_as_a_change_to_a_picture_from_outside_the_library_on_screen():
    downloads = r"C:\Users\Me\Downloads"
    dropped = rf"{downloads}\Dropped.jpg"
    told: list[bool] = []
    shown = Shown(lambda: told.append(True), shown=lambda path: path == dropped)

    def tells(event: FileSystemEvent) -> bool:
        told.clear()
        shown.on_any_event(event)
        return bool(told)

    assert tells(FileModifiedEvent(dropped))  # saved again
    assert tells(FileAttribEvent(dropped))  # written with its time set back, as a copy ends
    assert tells(FileMovedEvent(dropped, rf"{downloads}\Renamed.jpg"))
    assert tells(FileDeletedEvent(dropped))
    assert tells(EventsLostEvent(downloads, is_directory=True))  # what Windows couldn't tell
    assert not tells(FileCreatedEvent(rf"{downloads}\Other.jpg"))  # nothing to it
    assert not tells(DirModifiedEvent(downloads))


def test_what_mado_writes_in_its_own_data_folder_is_never_a_change_to_the_library():
    data = Path(r"C:\Users\owner\AppData\Local\Mado")
    noticed: list[Scope] = []
    changes = Changes(noticed.append, holds=lambda _path: False, away=data)

    changes.on_any_event(FileCreatedEvent(rf"{data}\cache\pictures\0\7-1-thumbnail.webp"))
    changes.on_any_event(FileCreatedEvent(rf"{data}\pasted\Pasted 2026-11-23 14.05.png"))
    assert noticed == []
    # A picture moved out of it into the library is one, where it went.
    pictures = Path(r"C:\Users\owner\Pictures")
    changes.on_any_event(FileMovedEvent(rf"{data}\pasted\Pasted.png", rf"{pictures}\Pasted.png"))
    changes.on_any_event(FileCreatedEvent(rf"{pictures}\Mado.png"))
    assert noticed == [Scope(pictures, recursive=False)] * 2


def test_a_scan_looks_through_where_each_change_happened():
    phone = Path(r"D:\Pictures\Phone")
    trip = phone / "Trip"
    noticed: list[Scope] = []
    changes = Changes(noticed.append, holds=lambda path: Path(path) == trip)

    def where(event: FileSystemEvent) -> list[Scope]:
        noticed.clear()
        changes.on_any_event(event)
        return list(noticed)

    # A picture: the folder it's in, not the folders inside that.
    assert where(FileCreatedEvent(str(trip / "IMG_2042.jpg"))) == [Scope(trip, recursive=False)]
    assert where(FileModifiedEvent(str(trip / "IMG_2042.jpg"))) == [Scope(trip, recursive=False)]
    assert where(FileDeletedEvent(str(trip / "IMG_2042.jpg"))) == [Scope(trip, recursive=False)]
    # Renamed or moved: where it was and where it went, in the one scan that matches the two.
    assert where(FileMovedEvent(str(trip / "IMG_2042.jpg"), str(phone / "Beach.jpg"))) == [
        Scope(trip, recursive=False),
        Scope(phone, recursive=False),
    ]
    # A folder that came, went or was renamed: all of it.
    assert where(DirCreatedEvent(str(phone / "2026"))) == [Scope(phone / "2026")]
    assert where(FileDeletedEvent(str(trip))) == [Scope(trip)]  # a folder gone, told as a file
    assert where(DirMovedEvent(str(trip), str(phone / "Holiday"))) == [
        Scope(trip),
        Scope(phone / "Holiday"),
    ]
    # What Windows couldn't tell (too much changed at once): the whole folder watched.
    assert where(EventsLostEvent(str(phone), is_directory=True)) == [Scope(phone)]
    assert where(DirDeletedEvent(str(phone / "Empty"))) == []  # nothing of the library's there
    # watchdog tells of each picture in a folder renamed or moved in, after the folder itself:
    # the folder's own scope covers them all.
    holiday = phone / "Holiday"
    assert (
        where(FileMovedEvent(str(trip / "a.jpg"), str(holiday / "a.jpg"), is_synthetic=True)) == []
    )
    assert where(FileCreatedEvent(str(holiday / "a.jpg"), is_synthetic=True)) == []
    assert where(DirCreatedEvent(str(holiday / "Day 2"), is_synthetic=True)) == []
    # A picture's time set back as a copy ends (watchdog's "attrib", as Windows tells it): changed.
    assert where(FileAttribEvent(str(trip / "IMG_2042.jpg"))) == [Scope(trip, recursive=False)]


def test_changes_noticed_before_a_scan_are_scanned_together_where_they_happened(
    watcher: Watcher, scans: Scans, clock: Clock, conn: sqlite3.Connection, tmp_path: Path
):
    phone = tmp_path / "Phone"
    watcher.notice(Scope(phone / "Trip", recursive=False))
    clock.now += QUIET / 2
    watcher.notice(Scope(phone / "Holiday"))

    clock.now += QUIET / 2
    watcher.tick()
    assert scans.asked == 0  # the second change started its quiet period afresh
    clock.now += QUIET / 2
    watcher.tick()

    assert scans.where == [[Scope(phone / "Trip", recursive=False), Scope(phone / "Holiday")]]
    watcher.notice(Scope(phone, recursive=False))
    watcher.notice()  # somewhere not known: the whole library
    clock.now += QUIET
    watcher.tick()
    assert scans.where[-1] is None


def test_a_place_told_of_many_times_is_looked_through_once(
    watcher: Watcher, scans: Scans, clock: Clock, conn: sqlite3.Connection
):
    # A folder of 10,000 pictures renamed: Windows tells of each picture in it.
    trip = Path(r"D:\Pictures\Phone\Trip")
    for _ in range(10_000):
        watcher.notice(Scope(trip, recursive=False))
        watcher.notice(Scope(Path(r"d:\pictures\phone\TRIP"), recursive=False))
    watcher.notice(Scope(trip))

    clock.now += QUIET
    watcher.tick()

    assert scans.where == [[Scope(trip, recursive=False), Scope(trip)]]


def test_a_change_is_scanned_half_a_second_after_its_folder_goes_quiet(
    watcher: Watcher, scans: Scans, clock: Clock, conn: sqlite3.Connection
):
    assert QUIET == 0.5
    watcher.notice(Scope(Path(r"D:\Pictures\Phone"), recursive=False))

    clock.now += QUIET - 0.01
    watcher.tick()
    assert scans.asked == 0
    clock.now += 0.01
    watcher.tick()
    assert scans.asked == 1


def test_a_folder_away_longer_than_a_moment_is_scanned_whole_once_its_back(
    watcher: Watcher, scans: Scans, clock: Clock, conn: sqlite3.Connection, tmp_path: Path
):
    folder = tmp_path / "Phone"
    set_up(conn, folder)
    watcher.tick()
    time.sleep(0.3)
    folder.rename(tmp_path / "Unplugged")  # its drive unplugged, say
    time.sleep(0.5)
    watcher.tick()  # its observer goes
    clock.now += QUIET
    watcher.tick()  # the scan for its pictures going: they're as Mado last saw them
    assert scans.asked == 1

    clock.now += 600  # ten minutes on, it's back
    (tmp_path / "Unplugged").rename(folder)
    watcher.tick()
    clock.now += QUIET
    watcher.tick()

    assert scans.where[-1] == [Scope(folder)]  # what changed while it was away


def test_a_folder_away_as_mado_starts_is_scanned_whole_once_it_comes(
    watcher: Watcher, scans: Scans, clock: Clock, conn: sqlite3.Connection, tmp_path: Path
):
    folder = tmp_path / "Phone"
    set_up(conn, folder)
    folder.rename(tmp_path / "Unplugged")  # its drive unplugged before Mado started
    watcher.tick()
    clock.now += QUIET
    watcher.tick()
    assert scans.asked == 0

    (tmp_path / "Unplugged").rename(folder)  # plugged in
    watcher.tick()
    clock.now += QUIET
    watcher.tick()

    assert scans.where == [[Scope(folder)]]


def test_windows_tells_only_of_names_sizes_and_times_written_and_soon(tmp_path: Path):
    # Reading a picture (its last access) or changing its attributes changes no picture: Mado
    # reading one, or another app, would otherwise start a scan. And watchdog's own gathering,
    # a second, would be most of the time a change takes to show.
    assert not TOLD & winapi.FILE_NOTIFY_CHANGE_LAST_ACCESS
    assert not TOLD & winapi.FILE_NOTIFY_CHANGE_ATTRIBUTES
    assert not TOLD & winapi.FILE_NOTIFY_CHANGE_SECURITY
    assert GATHER <= 0.1
    folder = tmp_path / "Phone"
    folder.mkdir()
    observer = observe(str(folder), Changes(lambda _where: None, holds=lambda _path: False))
    try:
        (emitter,) = observer.emitters
        assert isinstance(emitter, WindowsApiEmitter)
        assert emitter.notify_filter == TOLD
        assert emitter.timeout == GATHER
    finally:
        observer.stop()
        observer.join(timeout=5)


def test_a_picture_from_outside_the_library_on_screen_tells_its_screen_when_it_changes(
    paths: DataPaths, scans: Scans, conn: sqlite3.Connection, tmp_path: Path
):
    told: list[bool] = []
    watcher = Watcher(paths, scans, changed=lambda: told.append(True))
    downloads = tmp_path / "Downloads"
    picture = draw(downloads / "Dropped.jpg")
    neighbour = draw(downloads / "Other.jpg")
    try:
        watcher.show([picture])
        watcher.tick()  # watches its folder
        time.sleep(0.3)

        draw(neighbour, size=(80, 60))  # anything else there is nothing to it
        time.sleep(0.5)
        watcher.tick()
        assert told == []

        picture.rename(downloads / "Renamed.jpg")
        assert wait_for(lambda: watcher.settling)
        time.sleep(SHOWN_QUIET)
        watcher.tick()
        assert told == [True]
        assert scans.asked == 0  # it isn't the library's: nothing to scan
    finally:
        watcher.stop()


def test_a_few_folders_of_pictures_shown_are_watched_the_latest_first_and_only_while_shown(
    paths: DataPaths, scans: Scans, clock: Clock, conn: sqlite3.Connection, tmp_path: Path
):
    watcher = Watcher(paths, scans, clock=clock)
    folders_ = [tmp_path / f"Folder {n}" for n in range(SHOWN_MOST + 2)]
    try:
        for folder in folders_:
            watcher.show([draw(folder / "Dropped.jpg")])
            clock.now += 1
        library = tmp_path / "Phone"
        set_up(conn, library)
        watcher.show([draw(library / "IMG_2041.jpg")])  # the library's: watched already
        watcher.show([paths.root / "pasted" / "Pasted 2026-12-03 09.00.png"])  # Mado's own
        watcher.tick()

        watched = {os.path.normcase(key) for key in vars(watcher)["_outside"]}
        assert watched == {os.path.normcase(folder) for folder in folders_[-SHOWN_MOST:]}

        clock.now += SHOWN_FOR + 1  # not shown for ten minutes: nobody needs them
        watcher.tick()
        assert vars(watcher)["_outside"] == {}
    finally:
        watcher.stop()
