"""Captions: a sentence for every library picture saying what it shows, written on the PC by
Florence-2 (mado/florence.py) and found by search (docs/stack/captions.md).

- Writing, on search's own thread (mado/search.py), once search has read the library: newest file
  first, a few pictures a turn, so a picture search hasn't read yet always comes first; again once
  a picture's file changes; a picture whose page is open first of all. From the thumbnail the scan
  made, as search reads it, so nothing is decoded twice. Never a picture from outside the library
  by itself (its page has one written when asked), one in a quarantine, one that won't open or is
  marked as damaged, nor one on a drive that isn't connected (whose captions stay). It pauses with
  search's reading, rests while its model can't run, and takes turns with the queue on the card.
- Keeping: in the database (`captions`, and FTS5's `caption_words`), by the file as it was read,
  with the owner's own words, which Mado never writes over nor loses: they follow a picture moved
  or renamed in File Explorer, and a picture's record deleted (its folder taken out of the
  library) keeps them in `kept_captions` for the same file to take back. Reading never writes to a
  picture.
- Turned off (Settings › General › Search), nothing more is written; what was written stays, shown
  and found, as writing it again would take the same hours.
"""

import json
import logging
import sqlite3
import threading
import time
from collections import deque
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import PureWindowsPath
from typing import Protocol

from PIL import Image

from mado.core.captions import Column, Matched, own_index, own_query, readable_size, terms_query
from mado.core.hardware import Place
from mado.core.naming import QUARANTINE
from mado.directml import ModelError
from mado.florence import Written
from mado.pictures import NeedsFfmpegError, NeedsReaderError, PictureGoneError, UnreadableError
from mado.previews import Previews, Source
from mado.search import COUNTED, LISTED, away_folders

log = logging.getLogger(__name__)

SETTING = "captions"  # Settings' `captions`: on unless the owner turns it off
CHUNK = 4  # pictures written a turn, so a picture search hasn't read waits little
OWN_MOST = 500  # letters in the owner's own words at most
# While the queue makes a picture, writing rests this many times as long as its turn on the card
# took, as search's reading does.
_SHARE = 9.0
_REST_MOST = 5.0
_TIMED = 24  # captions whose time says how long the rest will take
# A picture's caption is written for its file as it is now (Mado's, or the picture kept as too
# small to read).
WRITTEN = "c.size = p.size AND c.modified = p.modified"
_NOTHING = Written("", "processor", 0.0, 0.0)  # what a picture not given to the model took
_FOLLOWED = "captions_followed"  # the settings row: the latest scan whose gone pictures followed


class Writer(Protocol):
    """What writes captions: Florence-2 (mado/florence.py)."""

    def ready(self) -> bool: ...

    def fetch(self) -> None:
        """Fetches the model as what needs it asks by itself."""
        ...

    def get(self) -> None:
        """Fetches the model as the owner asks: even after a download refused before."""
        ...

    def place(self) -> Place: ...

    def write(self, picture: Image.Image) -> Written: ...


@dataclass(frozen=True)
class Progress:
    """How far writing captions has got, of the pictures search reads."""

    on: bool  # the owner wants them written
    written: int  # pictures with Mado's caption for their file as it is now
    of: int
    reading: bool  # writing now
    failed: int  # pictures that couldn't be read now: tried again after the next scan
    problem: str | None  # the model couldn't run: what it said
    each: float | None = None  # seconds a caption has taken lately, rests included
    busy: bool = False  # the queue has the graphics card: writing takes its turns more slowly


@dataclass(frozen=True)
class Caption:
    """A picture's caption, for its page: the owner's own words, and Mado's for its file as it
    is now ('' when Mado found nothing to say; None while it hasn't written one for it)."""

    own: str | None
    mado: str | None
    small: bool  # too small for Mado to say what it shows
    changed: bool  # the owner's words were written before the picture changed


class CaptionError(Exception):
    """A caption that can't be kept, with a sentence saying why."""


class Captions:
    """The library's captions: written in the background, kept, the owner's own words, and what
    a search's words find in them."""

    def __init__(
        self,
        previews: Previews,
        writer: Writer,
        *,
        busy: Callable[[], bool] = lambda: False,
        now: Callable[[], datetime],
    ) -> None:
        """`busy` says whether the queue is making a picture."""
        self.writer = writer
        self._previews = previews
        self._busy = busy
        self._now = now
        self._lock = threading.Lock()
        self._wanted: list[int] = []  # the library's pictures whose page is open: written first
        self._asked: list[int] = []  # pictures from outside the library the owner asked about
        self._skipped: set[tuple[int, int, int]] = set()  # pictures that couldn't be read now
        self._problem: str | None = None  # the model couldn't run
        self._reading = False
        self._times: deque[float] = deque(maxlen=_TIMED)  # the latest captions' seconds

    # The owner's choice.

    def on(self, conn: sqlite3.Connection) -> bool:
        """Whether captions are written (Settings › General › Search): on till turned off."""
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (SETTING,)).fetchone()
        try:
            return row is None or json.loads(row["value"]) is not False
        except ValueError:
            return True

    def again(self) -> None:
        """Tries again what couldn't be read, and a model that couldn't run."""
        with self._lock:
            self._skipped.clear()
            self._problem = None

    def problem(self) -> str | None:
        with self._lock:
            return self._problem

    def skipped(self, row: sqlite3.Row) -> bool:
        """Whether a picture couldn't be read for a caption now, as its file is."""
        with self._lock:
            return (row["id"], row["size"], row["modified"]) in self._skipped

    # Writing.

    def want(self, picture_id: int) -> None:
        """Writes this library picture's caption next (its page is open), once writing can: the
        page open last first."""
        with self._lock:
            if picture_id in self._wanted:
                self._wanted.remove(picture_id)
            self._wanted.insert(0, picture_id)

    def ask(self, picture_id: int) -> None:
        """Writes the caption of a picture from outside the library once the model is here, as
        the owner asked for it before it was."""
        with self._lock:
            if picture_id not in self._asked:
                self._asked.append(picture_id)

    def asked(self, picture_id: int) -> bool:
        with self._lock:
            return picture_id in self._asked

    def asking(self) -> bool:
        """Whether a picture from outside the library waits to be described, as the owner asked,
        and can be now (the model here and running): it is whether reading is paused or not."""
        if not self.writer.ready() or self.problem() is not None:
            return False
        with self._lock:
            return bool(self._asked)

    def pressing(self, conn: sqlite3.Connection) -> bool:
        """Whether there are captions to write before anything else, that can be written now: one
        the owner asked for, or a page waits for (while captions are on). Those that can't (the
        model isn't here, or can't run) wait, keeping their place."""
        if not self.writer.ready() or self.problem() is not None:
            return False
        with self._lock:
            asked, wanted = bool(self._asked), bool(self._wanted)
        return asked or (wanted and self.on(conn))

    def read_asked(self, conn: sqlite3.Connection, stop: Callable[[], bool]) -> bool:
        """Describes the pictures from outside the library the owner asked about before the model
        was here. False when there were none to describe now."""
        if not self.writer.ready() or self.problem() is not None:
            return False
        wrote = False
        # Each stays asked till it's written, so its page says it's being described meanwhile.
        while (asked := self._first_asked()) is not None:
            if stop():
                return True  # its turn first when reading goes on
            try:
                self.write_now(conn, asked)
            except ModelError as error:
                log.warning("Mado's caption writer couldn't describe picture %s: %s", asked, error)
                with self._lock:
                    self._problem = str(error)  # its turn again, after Try again
                return True
            except CaptionError as error:
                log.info("Mado couldn't describe picture %s: %s", asked, error)
            except Exception:  # whatever it was, one picture asked about never stops reading
                log.exception("Describing picture %s hit a problem", asked)
            with self._lock:
                if asked in self._asked:
                    self._asked.remove(asked)
            wrote = True
        return wrote

    def read_wanted(
        self, conn: sqlite3.Connection, stop: Callable[[], bool], rest: Callable[[float], object]
    ) -> bool:
        """Writes the captions the owner asked for and the pages wait for. False when there were
        none to write now; those that can't be written now keep their place."""
        if not self.writer.ready() or self.problem() is not None:
            return False
        wrote = self.read_asked(conn, stop)
        if not self.on(conn):
            with self._lock:
                self._wanted.clear()  # off: a page shows that, and wants none
            return wrote
        away = away_folders(conn)
        while (wanted := self._next_wanted()) is not None:
            row = conn.execute(
                f"""SELECT p.* FROM pictures AS p WHERE p.id = ? AND {LISTED}
                      AND NOT EXISTS (
                          SELECT 1 FROM captions AS c WHERE c.picture_id = p.id AND {WRITTEN})""",  # noqa: S608 - fixed fragments
                (wanted,),
            ).fetchone()
            if row is None:
                continue  # written meanwhile, or no longer one reading reads
            if stop():
                self.want(wanted)  # its place kept for when reading goes on
                return True
            self._write_rows(conn, [row], stop, rest, away=away)
            if self.problem() is not None:
                self.want(wanted)  # the model couldn't run: first again after Try again
                return True
            wrote = True
        return wrote

    def _first_asked(self) -> int | None:
        with self._lock:
            return self._asked[0] if self._asked else None

    def _next_wanted(self) -> int | None:
        with self._lock:
            return self._wanted.pop(0) if self._wanted else None

    def read_some(
        self, conn: sqlite3.Connection, stop: Callable[[], bool], rest: Callable[[float], object]
    ) -> bool:
        """Writes the next few captions not written for pictures as they are now, newest file
        first. False when there were none, or writing is off or can't run."""
        if not (self.on(conn) and self.writer.ready() and self.problem() is None):
            return False
        away = away_folders(conn)
        with self._lock:
            skipped = [list(each) for each in self._skipped]
        rows = conn.execute(
            f"""SELECT p.* FROM pictures AS p
                WHERE {LISTED}
                  AND NOT EXISTS (
                      SELECT 1 FROM captions AS c WHERE c.picture_id = p.id AND {WRITTEN})
                  AND p.folder_id NOT IN (SELECT value FROM json_each(?))
                  AND NOT EXISTS (
                      SELECT 1 FROM json_each(?) AS s
                      WHERE s.value ->> 0 = p.id AND s.value ->> 1 = p.size
                        AND s.value ->> 2 = p.modified)
                ORDER BY p.modified DESC, p.id LIMIT ?""",  # noqa: S608 - fixed fragments
            (json.dumps(sorted(away)), json.dumps(skipped), CHUNK),
        ).fetchall()
        if not rows:
            with self._lock:
                self._reading = False
            return False

        def stop_or_waited_for() -> bool:  # a page or the owner waits: theirs is next
            return stop() or self.pressing(conn)

        return self._write_rows(conn, rows, stop_or_waited_for, rest, away=away)

    def _write_rows(
        self,
        conn: sqlite3.Connection,
        rows: list[sqlite3.Row],
        stop: Callable[[], bool],
        rest: Callable[[float], object],
        *,
        away: set[int],
    ) -> bool:
        wrote = False
        with self._lock:
            self._reading = True
        try:
            for row in rows:
                if stop() or not self.on(conn):  # turned off: not one more
                    return True
                if row["folder_id"] in away or in_a_quarantine(row["path"]):
                    self._skip(row)
                    continue
                began = time.perf_counter()
                written = self._write_one(conn, row)
                if written is None:
                    return True  # the model can't run: said, and it rests till Try again
                wrote = True
                if written.place == "card" and written.card > 0 and self._busy():
                    rest(min(written.card * _SHARE, _REST_MOST))
                if written.seconds > 0:
                    with self._lock:
                        self._times.append(time.perf_counter() - began)
        finally:
            with self._lock:
                self._reading = False
        return wrote or bool(rows)

    def _write_one(self, conn: sqlite3.Connection, row: sqlite3.Row) -> Written | None:
        """One picture's captions, kept as soon as they're written; a picture too small to read
        kept as that. None when the model couldn't run."""
        if not readable_size(row["width"], row["height"]):
            self._keep(conn, row, _NOTHING, small=True)
            return _NOTHING
        thumbnail = thumbnail_of(self._previews, row)
        if thumbnail is None or not readable_size(thumbnail.width, thumbnail.height):
            if thumbnail is not None:  # a tiny picture with no size read: its thumbnail's
                self._keep(conn, row, _NOTHING, small=True)
            else:
                self._skip(row)
            return _NOTHING
        try:
            written = self.writer.write(thumbnail)
        except ModelError as error:
            log.warning("Mado's caption writer couldn't read %s: %s", row["path"], error)
            with self._lock:
                self._problem = str(error)
            return None
        except Exception:  # whatever it was, one picture never stops writing
            log.exception("Writing a caption for %s hit a problem", row["path"])
            self._skip(row)
            return _NOTHING
        self._keep(conn, row, written)
        return written

    def _keep(
        self, conn: sqlite3.Connection, row: sqlite3.Row, written: Written, *, small: bool = False
    ) -> None:
        """Mado's caption of a picture as its file is now, or the picture kept as too small;
        nothing once its record is gone (its folder taken out while it was written)."""
        with conn:
            conn.execute(
                """INSERT INTO captions (picture_id, size, modified, short, small, read_at)
                   SELECT id, ?, ?, ?, ?, ? FROM pictures WHERE id = ?
                   ON CONFLICT (picture_id) DO UPDATE SET size = excluded.size,
                       modified = excluded.modified, short = excluded.short,
                       small = excluded.small, read_at = excluded.read_at""",
                (
                    row["size"],
                    row["modified"],
                    None if small else written.short,
                    int(small),
                    self._now().isoformat(timespec="seconds"),
                    row["id"],
                ),
            )
            _index(conn, row["id"])

    def _skip(self, row: sqlite3.Row) -> None:
        with self._lock:
            self._skipped.add((row["id"], row["size"], row["modified"]))

    def write_now(self, conn: sqlite3.Connection, picture_id: int) -> None:
        """Writes the caption of a picture from outside the library, as its page asks: there and
        then, as no reading ever reads one. Raises ModelError while the model isn't here or can't
        run, CaptionError when the picture can't be read."""
        row = conn.execute("SELECT * FROM pictures WHERE id = ?", (picture_id,)).fetchone()
        if row is None or row["problem"] is not None or in_a_quarantine(row["path"]):
            raise CaptionError("Mado can't read that picture for a caption.")
        if not readable_size(row["width"], row["height"]):
            self._keep(conn, row, _NOTHING, small=True)
            return
        thumbnail = thumbnail_of(self._previews, row)
        if thumbnail is None:
            raise CaptionError("Mado couldn't read that picture for a caption just now.")
        self._keep(conn, row, self.writer.write(thumbnail))

    # How far it's got.

    def progress(self, conn: sqlite3.Connection, *, away: set[int] | None = None) -> Progress:
        """How far writing has got, counted a library folder at a time as search's reading is:
        a picture the scan hasn't read is still to come; one on a drive that isn't connected
        counts only once it's written."""
        gone = away_folders(conn) if away is None else away
        written = of = 0
        for row in conn.execute(
            f"""SELECT p.folder_id, COUNT(*) AS pictures,
                       SUM(listed AND EXISTS (
                           SELECT 1 FROM captions AS c
                           WHERE c.picture_id = p.id AND {WRITTEN})) AS written
                FROM (SELECT p.*, p.read_at IS NOT NULL AS listed FROM pictures AS p
                      WHERE {COUNTED}) AS p
                GROUP BY p.folder_id"""  # noqa: S608 - fixed fragments
        ):
            done = row["written"] or 0
            written += done
            of += done if row["folder_id"] in gone else row["pictures"]
        with self._lock:
            skipped = [list(each) for each in self._skipped]
            reading, problem = self._reading, self._problem
            each = sum(self._times) / len(self._times) if self._times else None
        failed: int = conn.execute(
            f"""SELECT COUNT(*) FROM pictures AS p
                WHERE {LISTED} AND p.folder_id NOT IN (SELECT value FROM json_each(?))
                  AND EXISTS (
                      SELECT 1 FROM json_each(?) AS s
                      WHERE s.value ->> 0 = p.id AND s.value ->> 1 = p.size
                        AND s.value ->> 2 = p.modified)""",  # noqa: S608 - fixed
            (json.dumps(sorted(gone)), json.dumps(skipped)),
        ).fetchone()[0]
        busy = self.writer.ready() and self.writer.place() == "card" and self._busy()
        return Progress(self.on(conn), written, of, reading, failed, problem, each, busy)

    # A picture's caption.

    def caption_of(self, conn: sqlite3.Connection, picture_id: int) -> Caption | None:
        """A picture's caption as its page shows it (the owner's words it left behind when its
        record went taken back first); None when there's no row for it yet."""
        claim(conn, picture_id)
        row = conn.execute(
            """SELECT c.*, p.size AS now_size, p.modified AS now_modified
               FROM captions AS c JOIN pictures AS p ON p.id = c.picture_id
               WHERE c.picture_id = ?""",
            (picture_id,),
        ).fetchone()
        if row is None:
            return None
        current = (row["size"], row["modified"]) == (row["now_size"], row["now_modified"])
        own: str | None = row["own"]
        changed = own is not None and (row["own_size"], row["own_modified"]) != (
            row["now_size"],
            row["now_modified"],
        )
        return Caption(
            own=own,
            mado=row["short"] if current and not row["small"] else None,
            small=bool(row["small"]) and current,
            changed=changed,
        )

    def keep_own(self, conn: sqlite3.Connection, picture_id: int, text: str) -> None:
        """The owner's own words for a picture, never written over by Mado's: empty, or Mado's
        caption as it is, gives Mado's back. Raises CaptionError for one too long, or a picture
        that isn't there."""
        words = " ".join(text.split())
        if len(words) > OWN_MOST:
            raise CaptionError(f"A caption can be {OWN_MOST} letters long at most.")
        row = conn.execute(
            "SELECT id, size, modified FROM pictures WHERE id = ?", (picture_id,)
        ).fetchone()
        if row is None:
            raise CaptionError("That picture isn't there any more.")
        mine = self.caption_of(conn, picture_id)
        if not words or (mine is not None and words == mine.mado):
            words = ""
        with conn:
            conn.execute(
                """INSERT INTO captions (picture_id, own, own_size, own_modified, own_at)
                   SELECT id, ?, ?, ?, ? FROM pictures WHERE id = ?
                   ON CONFLICT (picture_id) DO UPDATE SET own = excluded.own,
                       own_size = excluded.own_size, own_modified = excluded.own_modified,
                       own_at = excluded.own_at""",
                (
                    words or None,
                    row["size"] if words else None,
                    row["modified"] if words else None,
                    self._now().isoformat(timespec="seconds") if words else None,
                    picture_id,
                ),
            )
            _index(conn, picture_id)

    def still_right(self, conn: sqlite3.Connection, picture_id: int) -> None:
        """The owner's words still say what the picture shows, now that it changed."""
        with conn:
            conn.execute(
                """UPDATE captions SET own_size = p.size, own_modified = p.modified
                   FROM pictures AS p
                   WHERE p.id = captions.picture_id AND captions.picture_id = ?
                     AND captions.own IS NOT NULL""",
                (picture_id,),
            )

    # Search.

    def matched(
        self, conn: sqlite3.Connection, terms: list[str], *, english: bool = True
    ) -> dict[int, Matched]:
        """The library's pictures whose captions have every term: the owner's own words, in
        any language, and Mado's caption, in English as Florence-2 writes it, for a search in
        English (only as the file is now)."""
        queries: list[tuple[Column, str]] = []
        if (own := own_query(terms)) is not None:
            queries.append(("own", own))
        if english:
            queries.append(("short", terms_query(terms, "short")))
        found: dict[int, Matched] = {}
        for column, query in queries:
            current = "" if column == "own" else "AND c.size = p.size AND c.modified = p.modified"
            with suppress(sqlite3.OperationalError):  # a term FTS5 can't take finds nothing
                for row in conn.execute(
                    f"""SELECT p.id FROM caption_words AS w
                        JOIN captions AS c ON c.picture_id = w.rowid
                        JOIN pictures AS p ON p.id = c.picture_id
                        WHERE caption_words MATCH ? {current} AND {LISTED}""",  # noqa: S608
                    (query,),
                ):
                    was = found.get(row["id"], Matched())
                    found[row["id"]] = Matched(
                        own=was.own or column == "own", short=was.short or column == "short"
                    )
        return found

    def texts(self, conn: sqlite3.Connection, ids: list[int]) -> dict[int, str]:
        """The captions shown for some pictures: the owner's words, else Mado's for the file as
        it is now."""
        return {
            row["picture_id"]: row["shown"]
            for row in conn.execute(
                """SELECT c.picture_id,
                          COALESCE(c.own, CASE WHEN c.size = p.size AND c.modified = p.modified
                                               THEN NULLIF(c.short, '') END) AS shown
                   FROM captions AS c JOIN pictures AS p ON p.id = c.picture_id
                   WHERE c.picture_id IN (SELECT value FROM json_each(?))""",
                (json.dumps(ids),),
            )
            if row["shown"]
        }


def follow(conn: sqlite3.Connection) -> int:
    """After a scan, captions follow their pictures, so the owner's words are never left on a
    record that's gone: one a scan found gone goes to a picture the same scan found new (a move
    or a rename in File Explorer is one gone and one found at once) with the same size and file
    time and no words of the owner's, of the same name first, then in the same folder, as a heart
    does (mado/favourites.py); onto the caption reading wrote for the new record if it came
    first, else with Mado's, as the file is the same. The owner's words kept when a picture's
    record went (its folder taken out) go back to a picture recorded again with the same name,
    size and time. Only the scans since the last time are looked at, by their order, as clocks
    can go back; one going on now has its turn when it ends. Says how many followed."""
    since = _followed(conn)
    scans = conn.execute(
        "SELECT id, started_at, state FROM scans WHERE id > ? ORDER BY id", (since,)
    ).fetchall()
    if scans and scans[-1]["state"] == "running":
        scans = scans[:-1]  # the scan going on now: its turn when it ends
    followed = _follow_moves(conn, scans) if scans else 0
    if conn.execute("SELECT 1 FROM kept_captions LIMIT 1").fetchone() is not None:
        for row in conn.execute(
            """SELECT DISTINCT p.id FROM pictures AS p JOIN kept_captions AS k
                 ON k.name = p.name AND k.size = p.size AND k.modified = p.modified
               WHERE p.gone_at IS NULL"""
        ).fetchall():
            followed += claim(conn, row["id"])
    return followed


# A caption moved from a record that's gone to the same file's new one: the whole row when the new
# record has none, else the owner's words onto the caption reading wrote for it first. Nothing for
# a new record that has words of the owner's, or that's gone itself.
_MOVE = """INSERT INTO captions (picture_id, size, modified, short, small, read_at,
                                 own, own_size, own_modified, own_at)
           SELECT p.id, c.size, c.modified, c.short, c.small, c.read_at,
                  c.own, c.own_size, c.own_modified, c.own_at
           FROM captions AS c JOIN pictures AS p ON p.id = ?
           WHERE c.picture_id = ?
           ON CONFLICT (picture_id) DO UPDATE SET own = excluded.own,
               own_size = excluded.own_size, own_modified = excluded.own_modified,
               own_at = excluded.own_at
           WHERE captions.own IS NULL AND excluded.own IS NOT NULL"""


def _follow_moves(conn: sqlite3.Connection, scans: list[sqlite3.Row]) -> int:
    """The captions of pictures these scans found gone, onto those they found new in their
    place, in one transaction. Says how many followed."""
    stamps = json.dumps([str(each["started_at"]) for each in scans])
    gone = conn.execute(
        """SELECT c.picture_id, c.own IS NOT NULL AS owned, p.name, p.path, p.size, p.modified,
                  p.gone_at
           FROM captions AS c JOIN pictures AS p ON p.id = c.picture_id
           WHERE p.gone_at IN (SELECT value FROM json_each(?))
             AND (c.own IS NOT NULL OR (c.size = p.size AND c.modified = p.modified))""",
        (stamps,),
    ).fetchall()
    found: dict[tuple[int, int, str], list[sqlite3.Row]] = {}
    if gone:
        for each in conn.execute(
            """SELECT p.id, p.name, p.path, p.size, p.modified, p.found_at,
                      c.picture_id IS NOT NULL AS captioned
               FROM pictures AS p LEFT JOIN captions AS c ON c.picture_id = p.id
               WHERE p.gone_at IS NULL AND p.found_at IN (SELECT value FROM json_each(?))
                 AND c.own IS NULL""",
            (stamps,),
        ):
            found.setdefault((each["size"], each["modified"], str(each["found_at"])), []).append(
                each
            )
    moves: list[tuple[int, int, bool]] = []
    taken: set[int] = set()
    for row in gone:
        key = (row["size"], row["modified"], str(row["gone_at"]))
        choices = [
            each
            for each in found.get(key, [])
            if each["id"] not in taken
            # Mado's caption alone only saves writing it again for a record that has none.
            and (row["owned"] or not each["captioned"])
        ]
        if not choices:
            continue
        name = str(row["name"]).casefold()
        folder = str(PureWindowsPath(row["path"]).parent).casefold()
        best = min(
            choices,
            key=lambda each: (
                str(each["name"]).casefold() != name,
                str(PureWindowsPath(each["path"]).parent).casefold() != folder,
                each["id"],
            ),
        )
        taken.add(best["id"])
        moves.append((row["picture_id"], best["id"], bool(row["owned"])))
    followed = 0
    with conn:
        for old, new, owned in moves:
            moved = conn.execute(_MOVE, (new, old)).rowcount
            if owned and not moved:
                continue  # the new record has words of the owner's: these stay where they are
            conn.execute("DELETE FROM captions WHERE picture_id = ?", (old,))
            _index(conn, new)
            followed += 1
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (_FOLLOWED, json.dumps(scans[-1]["id"])),
        )
    return followed


def _followed(conn: sqlite3.Connection) -> int:
    """The latest scan whose pictures gone followed (none at first)."""
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (_FOLLOWED,)).fetchone()
    try:
        value: object = json.loads(row["value"]) if row else 0
    except ValueError:
        return 0
    return value if isinstance(value, int) else 0


def claim(conn: sqlite3.Connection, picture_id: int) -> int:
    """The owner's words kept when a record of this picture's file went (by its name, size and
    time) taken back by this picture's, unless it has words of its own. Says whether it did."""
    row = conn.execute(
        """SELECT k.* FROM pictures AS p
           JOIN kept_captions AS k
             ON k.name = p.name AND k.size = p.size AND k.modified = p.modified
           WHERE p.id = ? AND NOT EXISTS (
               SELECT 1 FROM captions AS c WHERE c.picture_id = p.id AND c.own IS NOT NULL)
           ORDER BY k.kept_at DESC, k.id DESC LIMIT 1""",
        (picture_id,),
    ).fetchone()
    if row is None:
        return 0
    with conn:
        claimed = conn.execute(
            """INSERT INTO captions (picture_id, own, own_size, own_modified, own_at)
               SELECT id, ?, ?, ?, ? FROM pictures WHERE id = ?
               ON CONFLICT (picture_id) DO UPDATE SET own = excluded.own,
                   own_size = excluded.own_size, own_modified = excluded.own_modified,
                   own_at = excluded.own_at""",
            (row["own"], row["own_size"], row["own_modified"], row["own_at"], picture_id),
        ).rowcount
        if not claimed:
            return 0  # its record went meanwhile: the words stay kept
        conn.execute("DELETE FROM kept_captions WHERE id = ?", (row["id"],))
        _index(conn, picture_id)
    return 1


def _index(conn: sqlite3.Connection, picture_id: int) -> None:
    """A picture's captions in the words index, as its row now has them."""
    conn.execute("DELETE FROM caption_words WHERE rowid = ?", (picture_id,))
    row = conn.execute(
        "SELECT own, short FROM captions WHERE picture_id = ?", (picture_id,)
    ).fetchone()
    if row is not None and (row["own"] or row["short"]):
        conn.execute(
            "INSERT INTO caption_words (rowid, own, short) VALUES (?, ?, ?)",
            (picture_id, own_index(row["own"] or ""), row["short"] or ""),
        )


def thumbnail_of(previews: Previews, row: sqlite3.Row) -> Image.Image | None:
    """A picture's thumbnail, made now if the cache lost it; None when it can't be made."""
    source = Source.of(row)
    try:
        path = previews.kept_thumbnail(source) or previews.thumbnail(source)
        with Image.open(path) as opened:
            opened.load()
            return opened.copy()
    except (
        PictureGoneError,
        UnreadableError,
        NeedsFfmpegError,
        NeedsReaderError,
        OSError,
        ValueError,
    ) as error:
        log.info("Mado couldn't read %s for a caption now: %s", row["path"], error)
        return None


def in_a_quarantine(path: str) -> bool:
    folded = QUARANTINE.casefold()
    return any(part.casefold() == folded for part in PureWindowsPath(path).parts)
