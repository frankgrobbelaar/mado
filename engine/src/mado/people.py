"""People: the faces in the library's pictures, found and grouped on the PC, once the owner says
yes (docs/stack/people.md).

- Nothing reads a face till the owner turns people on (the `people` setting; absent, the People
  place invites them). Off, reading stops and people are left out of every screen and search, the
  faces kept; on again, all of it comes back. "Forget the faces" removes every face, number, name
  and grouping, from the backups too, and the pictures stay as they are. Nothing leaves the PC.
- Reading, by search's background reader (mado/search.py), a picture at a time once the scan has
  read it, and again once its file changes: the picture decoded at 2048 at most, YuNet's finds
  read by SFace (mado/faces.py), each face's box and points kept in the database as shares of the
  picture as shown, its 128 numbers in faces.db beside it (never in a backup or the export:
  they're a face as numbers, and reading makes them again), and a small square of it in the
  cache for the People page. A picture read again keeps its faces where their boxes match, so
  what the owner said of them stays. A picture set aside keeps its faces, left out of every
  screen, till it's put back; one renamed by Mado keeps its number and its faces; one moved or
  renamed in File Explorer is followed to where it went, as favourites are.
- Grouping (mado/core/people.py) places new faces with the people already there, never grouping
  anything again; what the owner says (a name, two people the same, a face that isn't someone, a
  person hidden) always wins.
"""

import json
import logging
import re
import secrets
import shutil
import sqlite3
import threading
import time
from collections.abc import Callable, Collection, Generator, Iterable, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path, PureWindowsPath

import numpy as np
import numpy.typing as npt
from PIL import Image

from mado import db
from mado.config import DataPaths
from mado.core.faces import NUMBERS, Found, aligned, crop_box, readable
from mado.core.files import kind_of
from mado.core.naming import QUARANTINE
from mado.core.people import Known, New, Placed, matched, names_in, placed, shown
from mado.core.search import folded
from mado.directml import ModelError
from mado.faces import FaceModels
from mado.libraw import Reader
from mado.pictures import (
    Command,
    InUseError,
    NeedsFfmpegError,
    NeedsReaderError,
    PictureGoneError,
    UnreadableError,
    decode,
)
from mado.previews import version
from mado.search import COUNTED, LISTED, away_folders

log = logging.getLogger(__name__)

type Vector = npt.NDArray[np.float32]

SETTING = "people"  # the settings row: on or off; absent till the owner answers the invitation
SIDE = 2048  # a picture is read for faces this big at most on its longer side
MOST = 50  # faces read in one picture at most, the biggest first (a crowd's)
SQUARE = 192  # the small square a face is shown in, in pixels
NAME = 60  # letters a name has at most
GONE_DAYS = 30  # a picture gone this long takes its faces with it (the quarantine's month)
_CHUNK = 16  # pictures read between looks at what's waiting
_SCHEMA = 1  # faces.db's own version: another one is started again
_LET_GO = 30.0  # seconds Forget the faces waits for a read in flight to let faces.db go
_CHECKPOINT = 5.0  # seconds it waits for the database's log to be written back
_DAMAGED = re.compile(r"^mado \(damaged (\d{4})-(\d{2})-(\d{2}) \d{4}\)(?: \(\d+\))?\.db$")
_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)  # fmt: skip
# The pictures a person is shown in: the library's, there now (on a drive away too), read.
THERE = "p.gone_at IS NULL AND p.folder_id IS NOT NULL AND p.read_at IS NOT NULL"


class NameTakenError(Exception):
    """A name another person has: the window offers to join them."""

    def __init__(self, person: int, name: str) -> None:
        super().__init__(f"Someone else is called {name} already.")
        self.person = person
        self.name = name


class PeopleError(Exception):
    """What the owner asked can't be done, with a sentence why."""


@dataclass(frozen=True)
class Progress:
    """How far reading for faces has got: pictures read as they are now, of those there are."""

    read: int
    of: int
    reading: bool
    failed: int  # pictures that couldn't be read now: tried again after the next scan
    problem: str | None  # a model that couldn't run, and what it said


@dataclass(frozen=True)
class Person:
    """A person as the window shows them: their name (or none), hidden or not, the library's
    pictures they're in now, their faces there, and the face shown for them."""

    id: int
    name: str | None
    hidden: bool
    pictures: int
    faces: int
    face: int | None  # the face shown for them (their biggest)
    face_version: str | None  # its square's address carries it: its key and its picture's file


@dataclass(frozen=True)
class Face:
    """A face in a picture: its box (x, y, width, height, as shares of the picture as shown), and
    its person (none for one on its own)."""

    id: int
    key: int
    picture_id: int
    box: tuple[float, float, float, float]
    person: int | None
    name: str | None
    hidden: bool
    shown: bool  # its person is on the People page


@dataclass(frozen=True)
class PictureFaces:
    """What Mado found of the faces in a picture."""

    state: str  # "off", "never" (a picture reading doesn't read), "waiting", "read"
    faces: list[Face]
    small: int = 0  # faces too small to tell who they are
    edge: int = 0  # cut off by the picture's edge
    turned: int = 0  # turned well away


@dataclass(frozen=True)
class Counts:
    faces: int  # faces found in the library's pictures there now
    people: int  # people the People page shows (hidden ones not)
    hidden: int  # people hidden
    unshown: int  # faces the People page doesn't show: seen once or twice, and not named


@dataclass(frozen=True)
class Forgotten:
    faces: int
    people: int
    named: int
    notes: list[str] = field(default_factory=list[str])  # what Mado couldn't forget, and why


@dataclass
class _State:
    """Grouping's own copy of the faces placed, kept in memory between passes: each person's
    numbers added up, the pictures they're in, the faces counted in them (each with its picture
    and numbers, so a face read again or gone is taken out exactly), and the faces waiting."""

    sums: dict[int, Vector] = field(default_factory=dict[int, Vector])
    pictures: dict[int, set[int]] = field(default_factory=dict[int, set[int]])
    loose: dict[int, tuple[int, Vector]] = field(default_factory=dict[int, tuple[int, Vector]])
    refused: dict[int, set[int]] = field(default_factory=dict[int, set[int]])
    counted: dict[int, tuple[int, int, Vector]] = field(
        default_factory=dict[int, tuple[int, int, Vector]]
    )  # a face, and its person, picture and numbers
    there: dict[tuple[int, int], int] = field(default_factory=dict[tuple[int, int], int])

    def known(self, fresh: Iterable[int]) -> Known:
        people = tuple(self.sums)
        loose = tuple(self.loose)
        return Known(
            people=people,
            sums=np.stack([self.sums[each] for each in people]).astype(np.float32)
            if people
            else np.zeros((0, NUMBERS), np.float32),
            pictures={each: frozenset(self.pictures.get(each, set())) for each in people},
            loose=loose,
            loose_pictures=tuple(self.loose[each][0] for each in loose),
            loose_numbers=np.stack([self.loose[each][1] for each in loose]).astype(np.float32)
            if loose
            else np.zeros((0, NUMBERS), np.float32),
            refused={face: frozenset(no) for face, no in self.refused.items()},
            fresh=frozenset(each for each in fresh if each in self.sums),
        )

    def join(self, face: int, person: int, picture: int, numbers: Vector) -> None:
        self.went(face)
        self.sums[person] = self.sums.get(person, np.zeros(NUMBERS, np.float32)) + numbers
        self.pictures.setdefault(person, set()).add(picture)
        self.counted[face] = (person, picture, numbers)
        self.there[person, picture] = self.there.get((person, picture), 0) + 1

    def moved(self, face: int, person: int | None, picture: int, placed: bool, now: Vector) -> None:
        """A face read again: its new numbers in place of its old. One this copy didn't count
        (its numbers were lost, so it was left out when the copy was made) is counted now."""
        if face in self.counted:
            whose, where, was = self.counted[face]
            self.sums[whose] = self.sums[whose] - was + now
            self.counted[face] = (whose, where, now)
        elif face in self.loose:
            self.loose[face] = (self.loose[face][0], now)
        elif person is not None:
            self.join(face, person, picture, now)
        elif placed:
            self.loose[face] = (picture, now)

    def went(self, face: int) -> None:
        """A face gone (not found again in its changed picture), or joining someone afresh."""
        self.loose.pop(face, None)
        found = self.counted.pop(face, None)
        if found is None:
            return
        whose, where, was = found
        self.sums[whose] = self.sums[whose] - was
        left = self.there.get((whose, where), 1) - 1
        if left > 0:
            self.there[whose, where] = left
            return
        self.there.pop((whose, where), None)
        self.pictures.get(whose, set()).discard(where)
        if not self.pictures.get(whose):
            self.sums.pop(whose, None)
            self.pictures.pop(whose, None)


class Numbers:
    """Each face's 128 numbers, in faces.db beside the database, by the face's key: never in a
    backup or the export, started again when it's lost or damaged (reading makes them again)."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._opening = threading.Lock()
        self._users = 0  # connections to faces.db open now, through `opened` and `held`
        self._let_go = threading.Condition()

    @contextmanager
    def opened(self) -> Generator[sqlite3.Connection]:
        """faces.db for a `with`, counted, so forgetting waits for it to be let go."""
        with self.held():
            conn = self.connect()
            try:
                yield conn
            finally:
                conn.close()

    @contextmanager
    def held(self) -> Generator[None]:
        """faces.db in use for a `with` (attached to the database, say): counted the same."""
        with self._let_go:
            self._users += 1
        try:
            yield
        finally:
            with self._let_go:
                self._users -= 1
                self._let_go.notify_all()

    def connect(self) -> sqlite3.Connection:
        with self._opening:
            try:
                return self._open()
            except sqlite3.DatabaseError as error:
                if "locked" in str(error) or "busy" in str(error):
                    raise
                log.warning("faces.db can't be used (%s), so Mado reads the faces again", error)
                self._delete()
                return self._open()

    def _open(self) -> sqlite3.Connection:
        conn = db.connect(self._path)
        try:
            version: int = conn.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, _SCHEMA):
                raise sqlite3.DatabaseError(f"its version is {version}, not {_SCHEMA}")
            if version == 0:
                conn.executescript(
                    f"""BEGIN IMMEDIATE;
                    CREATE TABLE IF NOT EXISTS numbers (
                        key     INTEGER PRIMARY KEY,  -- the face's, in the database
                        numbers BLOB NOT NULL         -- 128 32-bit floats, made one long
                    ) STRICT;
                    PRAGMA user_version = {_SCHEMA};
                    COMMIT;"""
                )
            conn.execute("SELECT 1 FROM numbers LIMIT 1").fetchone()
        except BaseException:
            conn.close()
            raise
        return conn

    def _delete(self) -> bool:
        """faces.db and its log deleted. False when Windows wouldn't let one go (it's open)."""
        gone = True
        for each in (self._path, *self._path.parent.glob(f"{self._path.name}-*")):
            try:
                each.unlink(missing_ok=True)
            except OSError as error:
                log.warning("Mado couldn't delete %s now: %s", each.name, error)
                gone = False
        return gone

    def forget_all(self, wait: float = _LET_GO) -> str | None:
        """Every face's numbers gone, the file with them, once nothing of Mado's has it open
        (waiting up to `wait` for a read in flight, which stops at the picture it's on). Where
        Windows still won't let the file go (something else has it open), its numbers are written
        over and emptied where it is, and a sentence says so; None when the file is gone."""
        with self._let_go:
            self._let_go.wait_for(lambda: self._users == 0, timeout=wait)
        with self._opening:
            if self._delete():
                return None
            try:
                with closing(db.connect(self._path)) as conn:
                    conn.execute("PRAGMA secure_delete = ON")
                    with conn:
                        conn.execute("DELETE FROM numbers")
                    conn.execute("VACUUM")
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error as error:
                log.warning("Mado couldn't empty faces.db: %s", error)
                return (
                    "Something else has Mado's file of faces' numbers open, so Mado couldn't "
                    f"delete or empty it ({error}). Forget the faces again once Mado restarts."
                )
            if self._delete():
                return None
            return (
                "Something else had Mado's file of faces' numbers open, so Mado emptied it where "
                "it is rather than deleting it: no face's numbers are left in it."
            )

    def keep(self, conn: sqlite3.Connection, kept: Iterable[tuple[int, Vector]]) -> None:
        rows = [(key, np.asarray(vector, "<f4").tobytes()) for key, vector in kept]
        if rows:
            with conn:
                conn.executemany(
                    "INSERT INTO numbers (key, numbers) VALUES (?, ?)"
                    " ON CONFLICT (key) DO UPDATE SET numbers = excluded.numbers",
                    rows,
                )

    def forget(self, conn: sqlite3.Connection, keys: Iterable[int]) -> None:
        with conn:
            conn.executemany("DELETE FROM numbers WHERE key = ?", [(key,) for key in keys])

    def some(self, conn: sqlite3.Connection, keys: Sequence[int]) -> dict[int, Vector]:
        found: dict[int, Vector] = {}
        for start in range(0, len(keys), 500):
            chunk = list(keys[start : start + 500])
            for row in conn.execute(
                "SELECT key, numbers FROM numbers WHERE key IN (SELECT value FROM json_each(?))",
                (json.dumps(chunk),),
            ):
                found[row["key"]] = _vector(row["numbers"])
        return found

    def every(self, conn: sqlite3.Connection) -> dict[int, Vector]:
        return {
            row["key"]: _vector(row["numbers"]) for row in conn.execute("SELECT * FROM numbers")
        }

    def keys(self, conn: sqlite3.Connection) -> set[int]:
        return {row[0] for row in conn.execute("SELECT key FROM numbers")}


def _vector(blob: bytes) -> Vector:
    return np.frombuffer(blob, "<f4").astype(np.float32)


class People:
    """The faces in the library's pictures and the people they're grouped into."""

    def __init__(
        self,
        paths: DataPaths,
        models: FaceModels,
        *,
        ffmpeg: Callable[[], Command | None],
        reader: Reader | None,
        wake: Callable[[], None],
        now: Callable[[], datetime],
    ) -> None:
        """`wake` asks the background reader to look for pictures to read now."""
        self.numbers = Numbers(paths.faces)
        self.models = models
        self._paths = paths
        self._squares = paths.cache / "faces"
        self._ffmpeg = ffmpeg
        self._reader = reader
        self._wake = wake
        self._now = now
        self._lock = threading.RLock()  # grouping, and what the owner says
        self._state: _State | None = None
        self._fresh: set[int] = set()  # people waiting faces are compared with at the next pass
        # Pictures that couldn't be read now, by number (with the file they were): tried again
        # after the next scan. Pictures in a quarantine apart: never read, never counted.
        self._skipped: dict[int, tuple[int, int, int]] = {}
        self._aside: set[int] = set()
        self._problem: str | None = None
        self._reading = False
        self._tidied = False
        # Forgetting the faces, or turning people off, moves this on: a picture being read then
        # keeps nothing it found, so a read in flight never brings forgotten faces back.
        self._generation = 0

    # On or off.

    def on(self, conn: sqlite3.Connection) -> bool:
        return self.answer(conn) is True

    def answer(self, conn: sqlite3.Connection) -> bool | None:
        """The owner's answer: on, off, or None till they answer the invitation."""
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (SETTING,)).fetchone()
        if row is None:
            return None
        try:
            value: object = json.loads(row["value"])
        except ValueError:
            return None
        return value is True

    def turn(self, conn: sqlite3.Connection, on: bool) -> None:
        """Turns people on (its models fetched now, the library read for faces) or off (reading
        stops; what was found is kept, left out of every screen)."""
        with conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?)"
                " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (SETTING, json.dumps(on)),
            )
        if not on:
            with self._lock:
                self._generation += 1
        if on:
            with self._lock:
                self._problem = None
                self._skipped.clear()
            self.models.fetch()
            self._wake()

    def again(self) -> None:
        """Try again: a model that couldn't run, and pictures that couldn't be read."""
        with self._lock:
            self._problem = None
            self._skipped.clear()
        self._wake()

    # Reading, by search's background reader.

    def read_some(self, conn: sqlite3.Connection, stop: Callable[[], bool]) -> bool:
        """Reads the next few pictures for faces, and places what's found. False when there was
        nothing to read (people off, its models not here, nothing new)."""
        if not self.on(conn):
            return self._resting()
        if not self.models.ready():
            self.models.fetch(by_itself=True)  # gone from the tools folder: asked for again
            return self._resting()
        with self._lock:
            if self._problem is not None:
                return self._resting()
        todo = self._waiting(conn)
        if not todo:
            placed_any = self.group(conn)
            if not self._tidied:
                self._tidy(conn)
                self._tidied = True
            return self._resting() or placed_any
        with self._lock:
            self._reading = True
            self._tidied = False
            generation = self._generation
        with self.numbers.opened() as side:
            for row in todo:
                if stop() or generation != self._generation:
                    break  # stopped, or the faces forgotten: faces.db let go at once
                if not self._read_one(conn, side, row):
                    break
        self.group(conn)
        return True

    def _resting(self) -> bool:
        with self._lock:
            self._reading = False
        return False

    def read_now(self, conn: sqlite3.Connection, picture_id: int) -> bool:
        """Reads one picture for faces now, when it isn't read as it is (its page asks). False
        when it can't be: people off, its models not here, a picture reading doesn't read."""
        if not self.on(conn) or not self.models.ready():
            return False
        row = conn.execute(
            f"SELECT p.* FROM pictures AS p WHERE p.id = ? AND {LISTED}",  # noqa: S608 - fixed
            (picture_id,),
        ).fetchone()
        if row is None or _in_a_quarantine(row["path"]):
            return False
        with self._lock:
            if row["id"] in self._skipped:
                return False  # it couldn't be read just now: tried again after the next scan
        with self.numbers.opened() as side:
            done = self._read_one(conn, side, row)
        self.group(conn)
        return done

    def _waiting(self, conn: sqlite3.Connection) -> list[sqlite3.Row]:
        """The next pictures to read, newest file first: not read as their files are now (or with
        a face whose numbers went), on drives connected, not left as unreadable now."""
        away = sorted(away_folders(conn))
        with self._lock:
            # Left by number: a picture that changes is tried again after the scan that finds it.
            left = sorted({*self._skipped, *self._aside})
        with self._attached(conn):
            rows = conn.execute(
                f"""SELECT p.* FROM pictures AS p
                    LEFT JOIN faces_read AS r ON r.picture_id = p.id
                    WHERE {LISTED}
                      AND (r.picture_id IS NULL OR r.size != p.size OR r.modified != p.modified
                           OR EXISTS (
                               SELECT 1 FROM faces AS f WHERE f.picture_id = p.id
                                 AND NOT EXISTS (
                                     SELECT 1 FROM kept.numbers AS n WHERE n.key = f.key)))
                      AND p.folder_id NOT IN (SELECT value FROM json_each(?))
                      AND p.id NOT IN (SELECT value FROM json_each(?))
                      AND p.path NOT LIKE ?
                    ORDER BY p.modified DESC, p.id LIMIT ?""",  # noqa: S608 - fixed fragments
                (json.dumps(away), json.dumps(left), f"%\\{QUARANTINE}\\%", _CHUNK),
            ).fetchall()
        wanted: list[sqlite3.Row] = []
        for row in rows:
            if _in_a_quarantine(row["path"]):  # however its path is written
                with self._lock:
                    self._aside.add(row["id"])
            else:
                wanted.append(row)
        if rows and not wanted:
            return self._waiting(conn)
        return wanted

    def _read_one(
        self, conn: sqlite3.Connection, side: sqlite3.Connection, row: sqlite3.Row
    ) -> bool:
        """Reads one picture's faces and keeps them. False when a model couldn't run: it's said,
        and reading for faces rests till Try again or the next scan."""
        with self._lock:
            generation = self._generation
        try:
            picture = decode(
                Path(row["path"]),
                kind_of(row["name"]) or "picture",
                longest=SIDE,
                ffmpeg=self._ffmpeg(),
                reader=self._reader,
                resample=Image.Resampling.BOX,  # quick, and as smooth as halving needs
            ).convert("RGB")
        except (
            PictureGoneError,
            NeedsFfmpegError,
            NeedsReaderError,
            InUseError,
            UnreadableError,
            OSError,
            ValueError,
        ) as error:
            log.info("Mado couldn't read %s for faces now: %s", row["path"], error)
            self._skip(row)
            return True
        try:
            found = sorted(self.models.find(picture), key=lambda f: -(f.box[2] * f.box[3]))
            read: list[tuple[Found, Vector]] = []
            counts = {"small": 0, "edge": 0, "turned": 0}
            for face in found:
                why = readable(face, picture.width, picture.height)
                if why != "ok":
                    counts[why] += 1
                elif len(read) >= MOST:
                    counts["small"] += 1  # a crowd's smallest faces
                else:
                    read.append((face, self.models.numbers(aligned(picture, face.points))))
        except ModelError as error:
            log.warning("Mado couldn't read faces in %s: %s", row["path"], error)
            with self._lock:
                self._problem = str(error)
            return False
        except Exception:  # whatever it was, one picture never stops reading
            log.exception("Reading %s for faces hit a problem", row["path"])
            self._skip(row)
            return True
        self._keep(conn, side, row, picture, read, counts, generation)
        return True

    def _keep(
        self,
        conn: sqlite3.Connection,
        side: sqlite3.Connection,
        row: sqlite3.Row,
        picture: Image.Image,
        read: list[tuple[Found, Vector]],
        counts: dict[str, int],
        generation: int,
    ) -> None:
        """A picture's faces, as its file is now, in place of what was read before: a face found
        again (its box overlapping the one before) keeps its number, person and what the owner
        said of it; the rest are new, and those not found again go. Nothing is kept when the
        faces were forgotten (or people turned off) while it was read. Grouping's copy follows:
        a person's numbers take a face's new ones, and lose a face that went."""
        width, height = picture.size
        boxes = [
            (f.box[0] / width, f.box[1] / height, f.box[2] / width, f.box[3] / height)
            for f, _ in read
        ]
        points = [
            json.dumps([round(v, 5) for x, y in f.points for v in (x / width, y / height)])
            for f, _ in read
        ]
        with self._lock:
            if generation != self._generation or not self.on(conn):
                return
            before = conn.execute(
                "SELECT id, key, x, y, w, h, person_id, placed FROM faces WHERE picture_id = ?"
                " ORDER BY id",
                (row["id"],),
            ).fetchall()
            again = matched([(b["x"], b["y"], b["w"], b["h"]) for b in before], boxes)
            keys: dict[int, int] = {now: before[was]["key"] for was, now in again.items()}
            for now in range(len(read)):
                keys.setdefault(now, secrets.randbits(62))
            gone = [b for at, b in enumerate(before) if at not in again]
            self.numbers.keep(side, [(keys[now], read[now][1]) for now in range(len(read))])
            with conn:
                for was, now in again.items():
                    x, y, w, h = boxes[now]
                    conn.execute(
                        "UPDATE faces SET x = ?, y = ?, w = ?, h = ?, points = ?, score = ?"
                        " WHERE id = ?",
                        (x, y, w, h, points[now], read[now][0].score, before[was]["id"]),
                    )
                conn.executemany("DELETE FROM faces WHERE id = ?", [(b["id"],) for b in gone])
                conn.executemany(
                    """INSERT INTO faces (key, picture_id, x, y, w, h, points, score)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    [
                        (keys[now], row["id"], *boxes[now], points[now], read[now][0].score)
                        for now in range(len(read))
                        if now not in again.values()
                    ],
                )
                conn.execute(
                    """INSERT INTO faces_read (picture_id, size, modified, small, edge, turned, at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT (picture_id) DO UPDATE SET size = excluded.size,
                           modified = excluded.modified, small = excluded.small,
                           edge = excluded.edge, turned = excluded.turned, at = excluded.at""",
                    (
                        row["id"],
                        row["size"],
                        row["modified"],
                        counts["small"],
                        counts["edge"],
                        counts["turned"],
                        self._now().isoformat(timespec="seconds"),
                    ),
                )
            self.numbers.forget(side, [b["key"] for b in gone])
            for b in gone:
                (self._squares / f"{b['key']}.webp").unlink(missing_ok=True)
            if self._state is not None:
                for was, now in again.items():
                    face = before[was]
                    self._state.moved(face["id"], face["person_id"], row["id"],
                                      bool(face["placed"]), read[now][1])  # fmt: skip
                for b in gone:
                    self._state.went(b["id"])
            for now, (face, _numbers) in enumerate(read):
                self._square(picture, face.box, keys[now])

    def _square(
        self, picture: Image.Image, box: tuple[float, float, float, float], key: int
    ) -> Path:
        """The small square a face is shown in, kept in the cache."""
        target = self._squares / f"{key}.webp"
        square = picture.crop(crop_box(box, picture.width, picture.height))
        if square.width > SQUARE:
            square = square.resize((SQUARE, SQUARE), Image.Resampling.LANCZOS)
        self._squares.mkdir(parents=True, exist_ok=True)
        part = target.with_name(f"{target.stem}.part.webp")
        square.save(part, "WEBP", quality=82)
        part.replace(target)
        return target

    def square(self, conn: sqlite3.Connection, face_id: int) -> Path:
        """A face's small square, made again from its picture when the cache lost it. Raises
        KeyError for a face that isn't there, and the picture's own errors when it can't be read
        now."""
        row = conn.execute(
            "SELECT f.key, f.x, f.y, f.w, f.h, p.path, p.name FROM faces AS f"
            " JOIN pictures AS p ON p.id = f.picture_id WHERE f.id = ?",
            (face_id,),
        ).fetchone()
        if row is None:
            raise KeyError(face_id)
        kept = self._squares / f"{row['key']}.webp"
        if kept.is_file():
            return kept
        with self._lock:
            generation = self._generation
        picture = decode(
            Path(row["path"]),
            kind_of(row["name"]) or "picture",
            longest=SIDE,
            ffmpeg=self._ffmpeg(),
            reader=self._reader,
        ).convert("RGB")
        w, h = picture.size
        box = (row["x"] * w, row["y"] * h, row["w"] * w, row["h"] * h)
        with self._lock:
            # Written only while the face is still there and people still on: a square asked
            # for as the faces are forgotten (or people turned off) is let go.
            still = conn.execute("SELECT 1 FROM faces WHERE id = ?", (face_id,)).fetchone()
            if generation != self._generation or still is None or not self.on(conn):
                raise KeyError(face_id)
            return self._square(picture, box, row["key"])

    def _skip(self, row: sqlite3.Row) -> None:
        with self._lock:
            self._skipped[row["id"]] = (row["id"], row["size"], row["modified"])

    def forget_skipped(self) -> None:
        """A scan ended: what couldn't be read is tried once more, and reading tidies again once
        it has nothing left (the scan may have found pictures gone, their faces with them)."""
        with self._lock:
            self._skipped.clear()
            self._aside.clear()
            self._problem = None
            self._tidied = False

    def let_go(self) -> None:
        """Pictures' records were deleted (a folder taken out of the library), their faces with
        them: grouping's copy is made again, and reading tidies once it has nothing left."""
        with self._lock:
            self._state = None
            self._tidied = False

    def _attached(self, conn: sqlite3.Connection) -> _Attached:
        return _Attached(conn, self.numbers, self._paths.faces)

    # Grouping.

    def group(self, conn: sqlite3.Connection) -> bool:
        """Places the faces not placed yet (just read, or taken out of a person) with the people
        they're like, and the waiting faces with the people the owner made or changed. True when
        anything was placed."""
        if not self.on(conn):
            return False
        with self._lock:
            state = self._state_of(conn)
            rows = conn.execute(
                f"""SELECT f.id, f.key, f.picture_id FROM faces AS f
                    JOIN pictures AS p ON p.id = f.picture_id
                    WHERE f.placed = 0 AND {THERE} ORDER BY f.id"""  # noqa: S608 - fixed
            ).fetchall()
            if not rows and not self._fresh:
                return False
            with self.numbers.opened() as side:
                numbers = self.numbers.some(side, [row["key"] for row in rows])
            rows = [row for row in rows if row["key"] in numbers]
            changed = False
            for start in range(0, max(len(rows), 1), 256):
                chunk = rows[start : start + 256]
                new = New(
                    faces=tuple(row["id"] for row in chunk),
                    pictures=tuple(row["picture_id"] for row in chunk),
                    numbers=np.stack([numbers[row["key"]] for row in chunk]).astype(np.float32)
                    if chunk
                    else np.zeros((0, NUMBERS), np.float32),
                )
                done = placed(state.known(self._fresh), new)
                if not self._still_there(conn, done):
                    # Faces or people went behind its back (their pictures' records deleted):
                    # the copy is made again from the records, and the pass done afresh.
                    self._state = None
                    state = self._state_of(conn)
                    done = placed(state.known(self._fresh), new)
                self._fresh.clear()
                changed = self._apply(conn, state, new, done) or changed
            return changed

    def _still_there(self, conn: sqlite3.Connection, done: Placed) -> bool:
        """Whether every face and person a pass names is still in the records."""
        faces = sorted({f for members in done.started for f in members} | set(done.joined))
        people = sorted({p for p in done.joined.values() if p >= 0})
        if not faces and not people:
            return True
        found_faces: int = conn.execute(
            "SELECT COUNT(*) FROM faces WHERE id IN (SELECT value FROM json_each(?))",
            (json.dumps(faces),),
        ).fetchone()[0]
        found_people: int = conn.execute(
            "SELECT COUNT(*) FROM people WHERE id IN (SELECT value FROM json_each(?))",
            (json.dumps(people),),
        ).fetchone()[0]
        return found_faces == len(faces) and found_people == len(people)

    def _apply(self, conn: sqlite3.Connection, state: _State, new: New, done: Placed) -> bool:
        made_at = self._now().isoformat(timespec="seconds")
        numbers = {face: new.numbers[at] for at, face in enumerate(new.faces)}
        pictures = dict(zip(new.faces, new.pictures, strict=True))
        for face, (picture, vector) in state.loose.items():
            numbers.setdefault(face, vector)
            pictures.setdefault(face, picture)
        started: list[int] = []
        with conn:
            for members in done.started:
                person = _made(conn.execute("INSERT INTO people (made_at) VALUES (?)", (made_at,)))
                started.append(person)
                for face in members:
                    conn.execute(
                        "UPDATE faces SET person_id = ?, placed = 1 WHERE id = ?", (person, face)
                    )
            for face, person in done.joined.items():
                whose = started[-1 - person] if person < 0 else person
                conn.execute(
                    "UPDATE faces SET person_id = ?, placed = 1 WHERE id = ? AND person_id IS NULL",
                    (whose, face),
                )
            conn.executemany(
                "UPDATE faces SET placed = 1 WHERE id = ?", [(face,) for face in new.faces]
            )
        for members, person in zip(done.started, started, strict=True):
            for face in members:
                state.join(face, person, pictures[face], numbers[face])
        for face, person in done.joined.items():
            whose = started[-1 - person] if person < 0 else person
            state.join(face, whose, pictures[face], numbers[face])
        taken = {f for members in done.started for f in members} | set(done.joined)
        for face in new.faces:
            if face not in taken:
                state.loose[face] = (pictures[face], numbers[face])
        return bool(done.started or done.joined)

    def _state_of(self, conn: sqlite3.Connection) -> _State:
        """Grouping's copy of the faces placed, made from the records when there's none."""
        if self._state is not None:
            return self._state
        state = _State()
        with self.numbers.opened() as side:
            numbers = self.numbers.every(side)
        for row in conn.execute(
            """SELECT f.id, f.key, f.picture_id, f.person_id, f.placed, p.gone_at
               FROM faces AS f JOIN pictures AS p ON p.id = f.picture_id"""
        ):
            vector = numbers.get(row["key"])
            if vector is None:  # its picture is read again first
                continue
            if row["person_id"] is not None:
                state.join(row["id"], row["person_id"], row["picture_id"], vector)
            elif row["placed"] and row["gone_at"] is None:
                state.loose[row["id"]] = (row["picture_id"], vector)
        for row in conn.execute("SELECT face_id, person_id FROM refused"):
            state.refused.setdefault(row["face_id"], set()).add(row["person_id"])
        self._state = state
        return state

    def _changed(self, *fresh: int) -> None:
        """The owner changed people: grouping's copy is made again, and the waiting faces are
        compared with `fresh` at the next pass."""
        self._state = None
        self._fresh.update(fresh)

    # What the owner says.

    def rename(self, conn: sqlite3.Connection, person: int, name: str | None) -> None:
        """Gives a person a name (None takes it away). Raises NameTakenError when someone else has
        it, PeopleError for a name too long, KeyError for a person that isn't there."""
        cleaned = _cleaned(name)
        with self._lock:
            self._there(conn, person)
            if cleaned is not None:
                other = self._named(conn, cleaned)
                if other is not None and other[0] != person:
                    raise NameTakenError(other[0], other[1])
            with conn:
                conn.execute("UPDATE people SET name = ? WHERE id = ?", (cleaned, person))

    def hide(self, conn: sqlite3.Connection, person: int, hidden: bool) -> None:
        with self._lock:
            self._there(conn, person)
            with conn:
                conn.execute("UPDATE people SET hidden = ? WHERE id = ?", (int(hidden), person))

    def join(self, conn: sqlite3.Connection, keep: int, other: int) -> None:
        """Two people the same: `other`'s faces join `keep`, who takes `other`'s name if they had
        none (and stays hidden if either was). What the owner said a face isn't goes with it."""
        if keep == other:
            raise PeopleError("That's the same person already.")
        with self._lock:
            kept = self._there(conn, keep)
            joining = self._there(conn, other)
            with conn:
                if kept["name"] is None and joining["name"] is not None:
                    conn.execute("UPDATE people SET name = NULL WHERE id = ?", (other,))
                    conn.execute("UPDATE people SET name = ? WHERE id = ?", (joining["name"], keep))
                if joining["hidden"]:
                    conn.execute("UPDATE people SET hidden = 1 WHERE id = ?", (keep,))
                conn.execute("UPDATE faces SET person_id = ? WHERE person_id = ?", (keep, other))
                conn.execute(
                    """INSERT OR IGNORE INTO refused (face_id, person_id)
                       SELECT face_id, ? FROM refused WHERE person_id = ?""",
                    (keep, other),
                )
                conn.execute(
                    """DELETE FROM refused WHERE person_id = ?
                         AND face_id IN (SELECT id FROM faces WHERE person_id = ?)""",
                    (keep, keep),
                )
                conn.execute("DELETE FROM people WHERE id = ?", (other,))
            self._changed(keep)
        self.group(conn)

    def take_out(self, conn: sqlite3.Connection, person: int, faces: Sequence[int]) -> int:
        """Faces that aren't this person ("Not Ana"): they leave them, never to join them again,
        and are placed afresh (with someone else, or starting a person of their own). A person
        left with no face goes. Says how many faces left."""
        with self._lock:
            self._there(conn, person)
            ids = [
                row["id"]
                for row in conn.execute(
                    "SELECT id FROM faces WHERE person_id = ? AND id IN"
                    " (SELECT value FROM json_each(?))",
                    (person, json.dumps(list(faces))),
                )
            ]
            with conn:
                conn.executemany(
                    "UPDATE faces SET person_id = NULL, placed = 0 WHERE id = ?",
                    [(face,) for face in ids],
                )
                conn.executemany(
                    "INSERT OR IGNORE INTO refused (face_id, person_id) VALUES (?, ?)",
                    [(face, person) for face in ids],
                )
                conn.execute(
                    "DELETE FROM people WHERE id = ? AND NOT EXISTS"
                    " (SELECT 1 FROM faces WHERE person_id = ?)",
                    (person, person),
                )
            self._changed()
        self.group(conn)
        return len(ids)

    def faces_in(self, conn: sqlite3.Connection, person: int, pictures: Sequence[int]) -> list[int]:
        """A person's faces in some pictures (the ticked ones, for "Not Ana")."""
        return [
            row["id"]
            for row in conn.execute(
                "SELECT id FROM faces WHERE person_id = ? AND picture_id IN"
                " (SELECT value FROM json_each(?))",
                (person, json.dumps(list(pictures))),
            )
        ]

    def name_face(self, conn: sqlite3.Connection, face: int, name: str) -> int:
        """A face given a name on its picture's page: the person it's with (none named yet) takes
        the name, or the face (or its person) joins the person who has it already, or a person
        starts with it. Says who it's with now. Raises PeopleError for a face that's someone
        else's (say Not them first), KeyError for one that isn't there."""
        cleaned = _cleaned(name)
        if cleaned is None:
            raise PeopleError("Type a name first.")
        with self._lock:
            row = conn.execute(
                "SELECT f.id, f.person_id, p.name FROM faces AS f"
                " LEFT JOIN people AS p ON p.id = f.person_id WHERE f.id = ?",
                (face,),
            ).fetchone()
            if row is None:
                raise KeyError(face)
            other = self._named(conn, cleaned)
            whose: int | None = row["person_id"]
            if whose is not None and row["name"] is not None:
                if other is not None and other[0] == whose:
                    return whose
                raise PeopleError(f"That's {row['name']}. Say they're not {row['name']} first.")
            if other is not None and whose is not None:  # an unnamed person who's them
                self.join(conn, other[0], whose)
                return other[0]
            if other is not None:  # a face on its own who's them
                person = other[0]
                with conn:
                    conn.execute(
                        "UPDATE faces SET person_id = ?, placed = 1 WHERE id = ?", (person, face)
                    )
                    conn.execute(
                        "DELETE FROM refused WHERE face_id = ? AND person_id = ?", (face, person)
                    )
            elif whose is not None:
                with conn:
                    conn.execute("UPDATE people SET name = ? WHERE id = ?", (cleaned, whose))
                return whose
            else:
                with conn:
                    person = _made(
                        conn.execute(
                            "INSERT INTO people (name, made_at) VALUES (?, ?)",
                            (cleaned, self._now().isoformat(timespec="seconds")),
                        )
                    )
                    conn.execute(
                        "UPDATE faces SET person_id = ?, placed = 1 WHERE id = ?", (person, face)
                    )
            self._changed(person)
        self.group(conn)  # the faces waiting compared with them now, as the owner said it
        return person

    def _there(self, conn: sqlite3.Connection, person: int) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM people WHERE id = ?", (person,)).fetchone()
        if row is None:
            raise KeyError(person)
        return row

    def _named(self, conn: sqlite3.Connection, name: str) -> tuple[int, str] | None:
        """Who has a name already, however it's written ("zoe" for "Zoë"), as a search finds
        names: two people with names a search can't tell apart would be found as one."""
        wanted = folded(" ".join(name.split()))
        for row in conn.execute("SELECT id, name FROM people WHERE name IS NOT NULL"):
            if folded(" ".join(str(row["name"]).split())) == wanted:
                return row["id"], row["name"]
        return None

    # What the window shows.

    def listed(
        self,
        conn: sqlite3.Connection,
        *,
        hidden: bool = False,
        people: list[Person] | None = None,
    ) -> list[Person]:
        """The people the People page shows (or those hidden), most pictures first."""
        return [
            each
            for each in (self._people(conn) if people is None else people)
            if each.hidden == hidden and shown(named=each.name is not None, pictures=each.pictures)
        ]

    def everyone(self, conn: sqlite3.Connection) -> list[Person]:
        """Everyone with a face in a picture there now, shown or not."""
        return self._people(conn)

    def person(self, conn: sqlite3.Connection, person: int) -> Person | None:
        found = self._people(conn, [person])
        if found:
            return found[0]
        row = conn.execute("SELECT * FROM people WHERE id = ?", (person,)).fetchone()
        if row is None:
            return None
        return Person(row["id"], row["name"], bool(row["hidden"]), 0, 0, None, None)

    def _people(
        self, conn: sqlite3.Connection, only: Collection[int] | None = None
    ) -> list[Person]:
        """People with a face in a picture there now (of `only`, when given), most pictures
        first, each with their biggest face. Counted from the faces' own index, the pictures not
        there (a few: gone, outside the library, not read) left out by number, as looking up
        every face's picture takes a big library's People page a tenth of a second or more."""
        chosen = json.dumps(sorted(only)) if only is not None else None
        rows = conn.execute(
            f"""SELECT f.person_id, COUNT(DISTINCT f.picture_id) AS pictures, COUNT(*) AS faces,
                       f.id AS face, f.key AS face_key, f.picture_id AS face_picture,
                       MAX(f.w * f.h) AS area
                FROM faces AS f
                WHERE f.person_id IS NOT NULL
                  AND (? IS NULL OR f.person_id IN (SELECT value FROM json_each(?)))
                  AND f.picture_id NOT IN (SELECT p.id FROM pictures AS p WHERE NOT ({THERE}))
                GROUP BY f.person_id""",  # noqa: S608 - fixed
            (chosen, chosen),
        ).fetchall()
        if not rows:
            return []
        named = {
            row["id"]: row
            for row in conn.execute(
                "SELECT id, name, hidden FROM people WHERE id IN (SELECT value FROM json_each(?))",
                (json.dumps([row["person_id"] for row in rows]),),
            )
        }
        files = {
            row["id"]: version(row["modified"], row["size"])
            for row in conn.execute(
                "SELECT id, size, modified FROM pictures"
                " WHERE id IN (SELECT value FROM json_each(?))",
                (json.dumps([row["face_picture"] for row in rows]),),
            )
        }
        found = [
            Person(
                row["person_id"],
                named[row["person_id"]]["name"],
                bool(named[row["person_id"]]["hidden"]),
                row["pictures"],
                row["faces"],
                row["face"],
                f"{row['face_key']:x}.{files.get(row['face_picture'], '')}",
            )
            for row in rows
            if row["person_id"] in named
        ]
        return sorted(
            found,
            key=lambda p: (-p.pictures, p.name is None, (p.name or "").casefold(), p.id),
        )

    def counts(self, conn: sqlite3.Connection, people: list[Person] | None = None) -> Counts:
        """Faces found, people shown and hidden, and the faces not shown (of `people`, everyone
        with a face there now, when the caller has them already)."""
        people = self._people(conn) if people is None else people
        on_page = [p for p in people if shown(named=p.name is not None, pictures=p.pictures)]
        faces: int = conn.execute(
            f"SELECT COUNT(*) FROM faces AS f JOIN pictures AS p ON p.id = f.picture_id WHERE {THERE}"  # noqa: S608, E501 - fixed
        ).fetchone()[0]
        return Counts(
            faces=faces,
            people=sum(1 for p in on_page if not p.hidden),
            hidden=sum(1 for p in on_page if p.hidden),
            unshown=faces - sum(p.faces for p in on_page),
        )

    def picture_faces(self, conn: sqlite3.Connection, picture_id: int) -> PictureFaces:
        """The faces in a picture, read now when it isn't read as it is (and can be)."""
        if not self.on(conn):
            return PictureFaces("off", [])
        row = conn.execute(
            f"SELECT p.* FROM pictures AS p WHERE p.id = ? AND {LISTED}",  # noqa: S608 - fixed
            (picture_id,),
        ).fetchone()
        if row is None or _in_a_quarantine(row["path"]):
            return PictureFaces("never", [])
        read = self._read_as_it_is(conn, row)
        if read is None and self.read_now(conn, picture_id):
            read = self._read_as_it_is(conn, row)
        if read is None:
            return PictureFaces("waiting", [])
        persons = {
            row["person_id"]
            for row in conn.execute(
                "SELECT person_id FROM faces WHERE picture_id = ? AND person_id IS NOT NULL",
                (picture_id,),
            )
        }
        people = {p.id: p for p in self._people(conn, persons)}
        faces: list[Face] = []
        for each in conn.execute(
            """SELECT f.*, pe.name, pe.hidden FROM faces AS f
               LEFT JOIN people AS pe ON pe.id = f.person_id
               WHERE f.picture_id = ? ORDER BY f.x""",
            (picture_id,),
        ):
            person = people.get(each["person_id"]) if each["person_id"] is not None else None
            faces.append(
                Face(
                    id=each["id"],
                    key=each["key"],
                    picture_id=picture_id,
                    box=(each["x"], each["y"], each["w"], each["h"]),
                    person=each["person_id"],
                    name=each["name"],
                    hidden=bool(each["hidden"]),
                    shown=person is not None
                    and shown(named=person.name is not None, pictures=person.pictures),
                )
            )
        return PictureFaces("read", faces, read["small"], read["edge"], read["turned"])

    def _read_as_it_is(self, conn: sqlite3.Connection, row: sqlite3.Row) -> sqlite3.Row | None:
        found = conn.execute(
            "SELECT * FROM faces_read WHERE picture_id = ? AND size = ? AND modified = ?",
            (row["id"], row["size"], row["modified"]),
        ).fetchone()
        return found if isinstance(found, sqlite3.Row) else None

    def names(self, conn: sqlite3.Connection) -> dict[int, str]:
        """Every named person not hidden, by their number: what a search finds by name."""
        if not self.on(conn):
            return {}
        return {
            row["id"]: row["name"]
            for row in conn.execute(
                "SELECT id, name FROM people WHERE name IS NOT NULL AND hidden = 0"
            )
        }

    def named_in(self, conn: sqlite3.Connection, words: str) -> tuple[list[int], str]:
        """The people a search names, and the rest of its words."""
        names = self.names(conn)
        return names_in(words, names) if names else ([], words)

    def progress(self, conn: sqlite3.Connection) -> Progress:
        """How far reading for faces has got: a picture read as its file is now, of the library's
        pictures that open (those the scan hasn't read yet to come; one on a drive away counted
        once it's read)."""
        away = away_folders(conn)
        read = of = 0
        for row in conn.execute(
            f"""SELECT p.folder_id, COUNT(*) AS pictures,
                       SUM(p.read_at IS NOT NULL AND r.picture_id IS NOT NULL) AS done
                FROM pictures AS p NOT INDEXED
                LEFT JOIN faces_read AS r
                  ON r.picture_id = p.id AND r.size = p.size AND r.modified = p.modified
                WHERE {COUNTED} GROUP BY p.folder_id"""  # noqa: S608 - fixed
            # NOT INDEXED: the folders' index makes SQLite look up every row it counts, ten
            # times slower than reading the table through on a big library.
        ):
            done: int = row["done"] or 0
            read += done
            of += done if row["folder_id"] in away else row["pictures"]
        with self._lock:
            skipped = dict(self._skipped)
            reading, problem = self._reading, self._problem
        failed = 0
        if skipped:
            for row in conn.execute(
                "SELECT id, size, modified FROM pictures"
                " WHERE id IN (SELECT value FROM json_each(?))",
                (json.dumps(sorted(skipped)),),
            ):
                failed += skipped.get(row["id"]) == (row["id"], row["size"], row["modified"])
        return Progress(read, of, reading, failed, problem)

    # Following, tidying and forgetting.

    def follow(self, conn: sqlite3.Connection) -> int:
        """Faces whose picture a scan found gone follow it to where it went: a picture the same
        scan found new, with the same size and file time and not read for faces yet, the same name
        first (it moved), then the same folder (it was renamed). Says how many pictures."""
        # One look: a picture gone that a picture found by the same scan matches (a move or a
        # rename is one gone and one found at once), rather than a look through the library for
        # each picture gone, which a big library's month of pictures set aside made seconds long.
        pairs = conn.execute(
            """SELECT g.id AS was, g.name AS was_name, g.path AS was_path,
                      n.id AS now, n.name AS now_name, n.path AS now_path
               FROM pictures AS g
               JOIN faces_read AS r ON r.picture_id = g.id
               JOIN pictures AS n
                 ON n.found_at = g.gone_at AND n.size = g.size AND n.modified = g.modified
               WHERE g.gone_at IS NOT NULL AND n.gone_at IS NULL
                 AND NOT EXISTS (SELECT 1 FROM faces_read AS m WHERE m.picture_id = n.id)
               ORDER BY g.id, n.id"""
        ).fetchall()
        choices: dict[int, list[sqlite3.Row]] = {}
        for pair in pairs:
            choices.setdefault(pair["was"], []).append(pair)
        taken: set[int] = set()
        followed = 0
        for was, found in choices.items():
            name = str(found[0]["was_name"]).casefold()
            folder = str(PureWindowsPath(found[0]["was_path"]).parent).casefold()
            free = [each for each in found if each["now"] not in taken]
            if not free:
                continue
            best = min(
                free,
                key=lambda each: (
                    str(each["now_name"]).casefold() != name,
                    str(PureWindowsPath(each["now_path"]).parent).casefold() != folder,
                    each["now"],
                ),
            )
            taken.add(best["now"])
            with self._lock, conn:
                conn.execute(
                    "UPDATE faces SET picture_id = ? WHERE picture_id = ?", (best["now"], was)
                )
                conn.execute(
                    "UPDATE faces_read SET picture_id = ? WHERE picture_id = ?", (best["now"], was)
                )
                self._state = None
            followed += 1
        return followed

    def _tidy(self, conn: sqlite3.Connection) -> None:
        """Once reading has nothing left: the faces of pictures gone a month (the quarantine's
        month: a picture set aside comes back with its faces within it), numbers and squares of
        faces no longer there, and people left with no face, go."""
        cutoff = self._now() - timedelta(days=GONE_DAYS)
        long_gone = [
            (row["id"],)
            for row in conn.execute(
                """SELECT p.id, p.gone_at FROM pictures AS p
                   WHERE p.gone_at IS NOT NULL
                     AND p.id IN (SELECT picture_id FROM faces_read)
                     AND NOT EXISTS (
                         SELECT 1 FROM history AS h
                         WHERE h.kind IN ('deleted', 'aside') AND h.aside IS NOT NULL
                           AND h.cleared_at IS NULL AND h.undone_at IS NULL
                           AND (h.picture_id = p.id OR h.original = p.path))"""
            )  # one waiting in quarantine comes back with its faces, however long it waits
            if _before(row["gone_at"], cutoff)
        ]
        with self._lock, conn:
            conn.executemany("DELETE FROM faces WHERE picture_id = ?", long_gone)
            conn.executemany("DELETE FROM faces_read WHERE picture_id = ?", long_gone)
            if long_gone:
                self._state = None
        with self._lock:
            keys = {row[0] for row in conn.execute("SELECT key FROM faces")}
            with self.numbers.opened() as side:
                self.numbers.forget(side, self.numbers.keys(side) - keys)
            if self._squares.is_dir():
                for each in self._squares.glob("*.webp"):
                    stem = each.stem.removesuffix(".part")
                    if not stem.isdigit() or int(stem) not in keys:
                        each.unlink(missing_ok=True)
            with conn:
                emptied = conn.execute(
                    "DELETE FROM people WHERE NOT EXISTS"
                    " (SELECT 1 FROM faces WHERE person_id = people.id)"
                ).rowcount
            if emptied:
                self._state = None

    def forget(self, conn: sqlite3.Connection) -> Forgotten:
        """Every face, number, name and grouping gone from Mado's records, its backups and its
        cache, and people off till the owner turns it on again; the pictures stay as they are."""
        notes: list[str] = []
        with self._lock:
            faces: int = conn.execute("SELECT COUNT(*) FROM faces").fetchone()[0]
            people: int = conn.execute("SELECT COUNT(*) FROM people").fetchone()[0]
            named: int = conn.execute(
                "SELECT COUNT(*) FROM people WHERE name IS NOT NULL"
            ).fetchone()[0]
            # Off first, and a new generation: nothing starts reading, and a read in flight
            # keeps nothing and lets faces.db go after the picture it's on.
            self._generation += 1
            with conn:
                conn.execute("DELETE FROM settings WHERE key = ?", (SETTING,))
            _wipe(conn)
            self._state = None
            self._fresh.clear()
            self._skipped.clear()
            self._aside.clear()
            self._problem = None
        # Not under the lock: a read in flight takes it to see the faces were forgotten.
        said = self.numbers.forget_all()
        if said is not None:
            notes.append(said)
        with self._lock:
            shutil.rmtree(self._squares, ignore_errors=True)
            if not _checkpointed(conn):
                notes.append(
                    "Mado's records were busy, so the faces they held are written over the next "
                    "time Mado writes them back, in moments."
                )
        for copy in self._copies():
            said = _wipe_copy(copy)
            if said is not None:
                notes.append(said)
        return Forgotten(faces, people, named, notes)

    def _copies(self) -> list[Path]:
        """Every copy of Mado's records it keeps: the backups (one being written too), and
        records damaged past use, set aside beside the database."""
        folder = self._paths.backups
        found = [
            *(sorted(folder.glob("*.db")) if folder.is_dir() else []),
            *(sorted(folder.glob("*.partial")) if folder.is_dir() else []),
        ]
        root = self._paths.root
        if root.is_dir():
            found += sorted(each for each in root.glob("*.db") if _DAMAGED.match(each.name))
        return found


def _wipe(conn: sqlite3.Connection) -> None:
    """Every face, name and grouping out of a database, their bytes written over as they go."""
    conn.execute("PRAGMA secure_delete = ON")
    try:
        with conn:
            conn.execute("DELETE FROM refused")
            conn.execute("DELETE FROM faces")
            conn.execute("DELETE FROM faces_read")
            conn.execute("DELETE FROM people")
    finally:
        conn.execute("PRAGMA secure_delete = OFF")


def _wipe_copy(path: Path) -> str | None:
    """A copy of the records (a backup, or records damaged past use and set aside) with its
    faces, names, groupings and people's setting taken out (one from before people has none).
    One that won't open is left as it is, never deleted, and a sentence says so."""
    try:
        # Opened only if it's there (a backup being written is renamed when it's done): never
        # made afresh.
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=rw", uri=True, timeout=10)) as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}
            if "faces" not in tables:
                return None
            conn.row_factory = sqlite3.Row
            _wipe(conn)
            with conn:
                conn.execute("DELETE FROM settings WHERE key = ?", (SETTING,))
            conn.execute("VACUUM")
    except sqlite3.Error as error:
        log.warning("Mado couldn't take the faces out of %s: %s", path.name, error)
        return f"{_copy_said(path)} wouldn't open, so whatever faces it holds are still in it."
    return None


def _copy_said(path: Path) -> str:
    """A copy of the records, as the owner knows it: "The records set aside as damaged on 2
    November" or "The backup mado 2026-11-28 0300.db"."""
    found = _DAMAGED.match(path.name)
    if found is not None:
        month = _MONTHS[int(found.group(2)) - 1]
        return f"The records set aside as damaged on {int(found.group(3))} {month}"
    return f"The backup {path.name}"


def _checkpointed(conn: sqlite3.Connection) -> bool:
    """The database's log written back into it, so what was deleted is written over there too,
    waiting a few seconds while something else reads it."""
    deadline = time.monotonic() + _CHECKPOINT
    while True:
        try:
            busy = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
        except sqlite3.Error:
            busy = 1
        if not busy:
            return True
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)


def _before(stamp: object, cutoff: datetime) -> bool:
    try:
        moment = datetime.fromisoformat(str(stamp))
    except ValueError:
        return False
    return (moment if moment.tzinfo else moment.astimezone()) <= cutoff


def _made(cursor: sqlite3.Cursor) -> int:
    """The number of the row an INSERT made."""
    made = cursor.lastrowid
    if made is None:
        raise sqlite3.OperationalError("SQLite made no row.")
    return made


def _cleaned(name: str | None) -> str | None:
    if name is None:
        return None
    cleaned = " ".join(name.split())
    if not cleaned:
        return None
    if len(cleaned) > NAME:
        raise PeopleError(f"A name can be {NAME} letters at most.")
    return cleaned


def _in_a_quarantine(path: str) -> bool:
    folded = QUARANTINE.casefold()
    return any(part.casefold() == folded for part in PureWindowsPath(path).parts)


class _Attached:
    """faces.db attached to a connection to the database as `kept`, for a `with`."""

    def __init__(self, conn: sqlite3.Connection, numbers: Numbers, path: Path) -> None:
        self._conn = conn
        self._numbers = numbers
        self._path = path

    def __enter__(self) -> None:
        self._held = self._numbers.held()
        self._held.__enter__()
        try:
            with closing(self._numbers.connect()):  # made as it should be, first
                pass
            self._conn.execute("ATTACH DATABASE ? AS kept", (str(self._path),))
        except BaseException:
            self._held.__exit__(None, None, None)
            raise

    def __exit__(self, *_exc: object) -> None:
        try:
            self._conn.execute("DETACH DATABASE kept")
        finally:
            self._held.__exit__(None, None, None)
