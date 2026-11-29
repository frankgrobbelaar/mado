"""Checked changes: a change the owner approved, made a unit at a time in the background, saying
how far it has got, stopped after the unit it's on, and cut short by Mado closing."""

import sqlite3
import threading
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime

import pytest

from mado import db
from mado.changes import BusyError, Changes, Left, Outcome, cut_short
from mado.config import DataPaths

NOW = datetime(2026, 11, 24, 9, 30).astimezone()


@dataclass(frozen=True)
class Piece:
    name: str
    pictures: int = 1


def _changes(paths: DataPaths, conn: sqlite3.Connection) -> Changes:
    del conn  # migrated, so the changes table is there
    return Changes(paths, now=lambda: NOW)


def _row(conn: sqlite3.Connection, change_id: int) -> sqlite3.Row:
    return conn.execute("SELECT * FROM changes WHERE id = ?", (change_id,)).fetchone()


def test_a_change_goes_through_each_unit_in_turn_and_says_how_it_went(
    paths: DataPaths, conn: sqlite3.Connection
):
    changes = _changes(paths, conn)
    seen: list[tuple[int, str]] = []

    def change(_conn: sqlite3.Connection, change_id: int, piece: Piece) -> Outcome:
        seen.append((change_id, piece.name))
        return Outcome(piece.pictures)

    started = changes.run(
        "rename", {"pattern": "date"}, [Piece("IMG_1.JPG"), Piece("IMG_2.CR3", 2)], change
    )
    assert changes.wait(10)

    assert (started.state, started.asked, started.done) == ("running", 3, 0)
    assert seen == [(started.id, "IMG_1.JPG"), (started.id, "IMG_2.CR3")]
    run = changes.find(conn, started.id)
    assert run is not None
    assert (run.state, run.done, run.left, run.current) == ("done", 3, (), None)
    row = _row(conn, started.id)
    assert (row["kind"], row["state"], row["asked"], row["how"]) == (
        "rename",
        "done",
        3,
        '{"pattern": "date"}',
    )
    assert row["finished_at"] == NOW.isoformat(timespec="seconds")


def test_a_unit_left_as_it_was_says_why_and_the_rest_carry_on(
    paths: DataPaths, conn: sqlite3.Connection
):
    changes = _changes(paths, conn)
    left = Left("IMG_1.JPG", "IMG_1.JPG is open in another app, so Mado left it as it is.")

    def change(_conn: sqlite3.Connection, _change_id: int, piece: Piece) -> Outcome:
        if piece.name == "IMG_1.JPG":
            return Outcome(0, (left,))
        if piece.name == "IMG_2.JPG":
            raise RuntimeError("the disk said no")
        return Outcome(1)

    started = changes.run("rename", {}, [Piece(f"IMG_{n}.JPG") for n in (1, 2, 3)], change)
    assert changes.wait(10)

    run = changes.find(conn, started.id)
    assert run is not None
    assert (run.state, run.done) == ("done", 1)
    assert run.left[0] == left
    assert run.left[1].name == "IMG_2.JPG"
    assert "the disk said no" in run.left[1].why
    assert "as it was" in run.left[1].why


def _blocked(go: threading.Event, started: threading.Event) -> Callable[..., Outcome]:
    def change(_conn: sqlite3.Connection, _change_id: int, piece: Piece) -> Outcome:
        started.set()
        go.wait(10)
        return Outcome(piece.pictures)

    return change


def test_a_change_stops_after_the_unit_its_on_and_one_runs_at_a_time(
    paths: DataPaths, conn: sqlite3.Connection
):
    changes = _changes(paths, conn)
    go, began = threading.Event(), threading.Event()
    started = changes.run("rename", {}, [Piece("a.jpg"), Piece("b.jpg")], _blocked(go, began))
    assert began.wait(10)

    def anything(_conn: sqlite3.Connection, _change_id: int, piece: Piece) -> Outcome:
        return Outcome(piece.pictures)

    with pytest.raises(BusyError):
        changes.run("rename", {}, [Piece("c.jpg")], anything)
    running = changes.running()
    assert running is not None
    assert (running.id, running.current) == (started.id, "a.jpg")
    changes.stop(started.id)
    go.set()
    assert changes.wait(10)

    run = changes.find(conn, started.id)
    assert run is not None
    assert (run.state, run.done) == ("stopped", 1)
    assert changes.running() is None
    assert _row(conn, started.id)["state"] == "stopped"


def test_mado_closing_cuts_a_change_short_after_the_unit_its_on(
    paths: DataPaths, conn: sqlite3.Connection
):
    changes = _changes(paths, conn)
    go, began = threading.Event(), threading.Event()
    started = changes.run("rename", {}, [Piece("a.jpg"), Piece("b.jpg")], _blocked(go, began))
    assert began.wait(10)
    threading.Timer(0.1, go.set).start()

    changes.shutdown()

    assert _row(conn, started.id)["state"] == "cut"
    run = changes.find(conn, started.id)
    assert run is not None
    assert (run.state, run.done) == ("cut", 1)


def test_a_change_an_engine_was_making_when_it_stopped_is_said_cut_short(
    paths: DataPaths, conn: sqlite3.Connection
):
    with conn:
        conn.execute(
            """INSERT INTO changes (kind, at, how, asked, state)
               VALUES ('rename', 'x', '{}', 4, 'running')"""
        )
        conn.execute(
            """INSERT INTO history (at, kind, name, original, result, change_id)
               VALUES ('x', 'renamed', 'a.jpg', 'D:\\a.jpg', 'D:\\b.jpg', 1)"""
        )

    cut_short(conn, NOW)

    run = _changes(paths, conn).find(conn, 1)
    assert run is not None
    assert (run.state, run.asked, run.done, run.finished_at) == (
        "cut",
        4,
        1,
        NOW.isoformat(timespec="seconds"),
    )


def test_a_change_no_one_knows_isnt_found(paths: DataPaths, conn: sqlite3.Connection):
    with closing(db.connect(paths.database)) as other:
        assert _changes(paths, conn).find(other, 9) is None
