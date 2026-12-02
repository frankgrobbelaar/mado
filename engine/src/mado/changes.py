"""Checked changes to the owner's files (docs/stack/renaming.md): a change the owner approved in a
review (renaming by date taken, deleting pictures, shrinking the library), made a unit at a time
on a thread of its own. The kind hands the runner its units (a picture, or pictures that change
together) and the way to change one, which checks it just before it changes, writes its History
lines before its files move (mado/history.py settles a stop in between) and says why it left one
as it was.

One change runs at a time. It says how far it has got, pauses or stops after the unit it's on
when asked, and survives Mado closing halfway: what's done is in History, the rest isn't touched,
and the change says it was cut short.
"""

import json
import logging
import sqlite3
import threading
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal, Protocol, cast

from mado import db
from mado.config import DataPaths

log = logging.getLogger(__name__)

type Kind = Literal["rename", "delete", "shrink"]
type State = Literal["running", "done", "stopped", "cut"]


@dataclass(frozen=True)
class Left:
    """A picture left as it was, and why, in a sentence saying what Mado did."""

    name: str
    why: str


@dataclass(frozen=True)
class Outcome:
    """What changing one unit did."""

    done: int = 0  # the owner's pictures changed
    left: tuple[Left, ...] = ()


class Unit(Protocol):
    """What the runner needs of a unit: what it's called while it changes, and how many of the
    owner's pictures it changes."""

    @property
    def name(self) -> str: ...

    @property
    def pictures(self) -> int: ...


@dataclass(frozen=True)
class Run:
    """A change as it goes, or went."""

    id: int
    kind: Kind
    state: State
    asked: int  # pictures it was to change
    done: int  # pictures changed so far
    left: tuple[Left, ...]  # left as they were, and why (kept once it's over)
    current: str | None  # the picture it's on
    at: str  # when the owner approved it
    finished_at: str | None
    paused: bool = False  # waiting, after the picture it was on, till the owner goes on


class BusyError(Exception):
    """A change is running: they're made one at a time."""

    def __init__(self) -> None:
        super().__init__(
            "Mado is still making the change you approved before: it can take this one once "
            "that's done, or once you stop it."
        )


class Changes:
    """Makes one change at a time, on a thread of its own, and says how it goes."""

    def __init__(self, paths: DataPaths, *, now: Callable[[], datetime]) -> None:
        self._paths = paths
        self._now = now
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._closing = threading.Event()
        self._going = threading.Event()  # set while it may go on: cleared to pause it
        self._going.set()
        self._thread: threading.Thread | None = None
        self._live: Run | None = None

    def run[U: Unit](
        self,
        kind: Kind,
        how: Mapping[str, object],
        units: Sequence[U],
        apply: Callable[[sqlite3.Connection, int, U], Outcome],
        *,
        starting: Callable[[], None] = lambda: None,
        ended: Callable[[Run], None] = lambda _run: None,
    ) -> Run:
        """Starts a change of `units`, each changed in turn by `apply` (given the database and the
        change's number); `starting` hears as it starts (never when another runs), and `ended`
        once it's over, however it ends. What the owner chose (`how`) is kept with it. BusyError
        while another runs."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise BusyError
            starting()
            at = self._stamp()
            asked = sum(unit.pictures for unit in units)
            with closing(db.connect(self._paths.database)) as conn, conn:
                change_id: int = conn.execute(
                    """INSERT INTO changes (kind, at, how, asked, state)
                       VALUES (?, ?, ?, ?, 'running') RETURNING id""",
                    (kind, at, json.dumps(dict(how)), asked),
                ).fetchone()[0]
            self._stop.clear()
            self._going.set()
            started = Run(change_id, kind, "running", asked, 0, (), None, at, None)
            self._live = started
            self._thread = threading.Thread(
                target=self._work,
                args=(started, list(units), apply, ended),
                name=f"change-{change_id}",
                daemon=True,
            )
            self._thread.start()
            return started

    def find(self, conn: sqlite3.Connection, change_id: int) -> Run | None:
        """A change as it goes, or as History remembers it once this engine doesn't."""
        live = self._live
        if live is not None and live.id == change_id:
            return live
        row = conn.execute(
            """SELECT c.*, (SELECT COUNT(*) FROM history AS h
                            WHERE h.change_id = c.id AND h.moving IS NULL) AS done
               FROM changes AS c WHERE c.id = ?""",
            (change_id,),
        ).fetchone()
        if row is None:
            return None
        return Run(
            id=row["id"],
            kind=row["kind"],
            state=row["state"],
            asked=row["asked"],
            done=row["done"],
            left=left_of(row["left"]),
            current=None,
            at=row["at"],
            finished_at=row["finished_at"],
        )

    def running(self) -> Run | None:
        """The change running now, if one is."""
        live = self._live
        return live if live is not None and live.state == "running" else None

    def stop(self, change_id: int) -> Run | None:
        """Stops the change after the unit it's on; None when it isn't this engine's."""
        live = self._live
        if live is None or live.id != change_id:
            return None
        if live.state == "running":
            self._stop.set()
            self._going.set()  # a paused change stops at once
        return live

    def pause(self, change_id: int) -> Run | None:
        """Pauses the change after the unit it's on, till `resume`; None when it isn't this
        engine's. Mado closing meanwhile cuts it short, as it would cut it short going."""
        return self._paused(change_id, paused=True)

    def resume(self, change_id: int) -> Run | None:
        """The change goes on from where it paused; None when it isn't this engine's."""
        return self._paused(change_id, paused=False)

    def _paused(self, change_id: int, *, paused: bool) -> Run | None:
        with self._lock:
            live = self._live
            if live is None or live.id != change_id:
                return None
            if live.state == "running":
                if paused:
                    self._going.clear()
                else:
                    self._going.set()
                self._live = replace(live, paused=paused)
            return self._live

    def wait(self, timeout: float | None = None) -> bool:
        """Waits for the change running now to end; False while it still runs."""
        thread = self._thread
        if thread is None:
            return True
        thread.join(timeout)
        return not thread.is_alive()

    def shutdown(self) -> None:
        """The engine is stopping: the change stops after the unit it's on, cut short."""
        self._closing.set()
        self._going.set()
        if (thread := self._thread) is not None:
            thread.join(timeout=2)  # the app ends the engine 3 seconds after asking

    def _work[U: Unit](
        self,
        started: Run,
        units: list[U],
        apply: Callable[[sqlite3.Connection, int, U], Outcome],
        ended: Callable[[Run], None],
    ) -> None:
        change_id = started.id
        state: State = "done"
        with closing(db.connect(self._paths.database)) as conn:
            try:
                for unit in units:
                    self._going.wait()  # paused: after the unit it was on, till it goes on
                    if self._closing.is_set():
                        state = "cut"
                        break
                    if self._stop.is_set():
                        state = "stopped"
                        break
                    self._on(unit.name)
                    try:
                        outcome = apply(conn, change_id, unit)
                    except Exception as error:  # one unit never stops the rest
                        log.exception("Changing %s hit a problem", unit.name)
                        said = f"Mado couldn't change {unit.name}: {error}. It's as it was."
                        outcome = Outcome(0, (Left(unit.name, said),))
                    self._took(outcome)
            finally:
                finished = self._stamp()
                live = self._ended(started, state, finished)
                left = json.dumps([[each.name, each.why] for each in live.left])
                try:
                    with conn:
                        conn.execute(
                            "UPDATE changes SET state = ?, finished_at = ?, left = ? WHERE id = ?",
                            (state, finished, left, change_id),
                        )
                except sqlite3.Error:
                    log.exception("Mado couldn't note how a change ended")
                try:
                    ended(live)
                except Exception:
                    log.exception("Telling of a change's end hit a problem")

    def _on(self, name: str) -> None:
        with self._lock:
            if self._live is not None:
                self._live = replace(self._live, current=name)

    def _took(self, outcome: Outcome) -> None:
        with self._lock:
            if self._live is not None:
                self._live = replace(
                    self._live,
                    done=self._live.done + outcome.done,
                    left=(*self._live.left, *outcome.left),
                )

    def _ended(self, started: Run, state: State, finished: str) -> Run:
        with self._lock:
            live = self._live if self._live is not None else started
            self._live = replace(
                live, state=state, current=None, finished_at=finished, paused=False
            )
            return self._live

    def _stamp(self) -> str:
        return self._now().isoformat(timespec="seconds")


def left_of(written: str | None) -> tuple[Left, ...]:
    """What a change left as it was, as its row keeps it."""
    try:
        found: object = json.loads(written or "[]")
    except ValueError:
        return ()
    kept: list[Left] = []
    for each in cast("list[object]", found) if isinstance(found, list) else []:
        pair = cast("list[object]", each) if isinstance(each, list) else []
        if len(pair) == 2:
            kept.append(Left(str(pair[0]), str(pair[1])))
    return tuple(kept)


def cut_short(conn: sqlite3.Connection, now: datetime) -> None:
    """Changes an engine was making when it stopped (Mado closing, a crash), said as cut short:
    what they did is in History, and the rest was never touched. As the engine starts, before
    anything can start another."""
    with conn:
        conn.execute(
            """UPDATE changes SET state = 'cut', finished_at = COALESCE(finished_at, ?)
               WHERE state = 'running'""",
            (now.isoformat(timespec="seconds"),),
        )
