"""The database schema, as an append-only list of migrations.

Migration N upgrades the database from version N-1 to N; the version lives in
SQLite's `PRAGMA user_version`. Never edit a migration once it has shipped in a
release: add a new one at the end instead.
"""

from typing import Final

MIGRATIONS: Final[tuple[str, ...]] = (
    # 1. Settings: Mado's preferences, and what the engine notes for itself (how the last
    # restore went), one JSON value per key.
    """
    CREATE TABLE settings (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL  -- JSON
    ) STRICT;
    """,
    # 2. The library: the folders the owner added, every picture found in them with what Mado
    # read of it, and the scans that keep it current.
    """
    CREATE TABLE folders (
        id        INTEGER PRIMARY KEY,
        path      TEXT NOT NULL UNIQUE COLLATE NOCASE,
        added_at  TEXT NOT NULL,
        walked_at TEXT  -- when a scan last looked all through it; NULL until one has
    ) STRICT;

    CREATE TABLE pictures (
        id          INTEGER PRIMARY KEY,
        folder_id   INTEGER NOT NULL REFERENCES folders (id) ON DELETE CASCADE,
        path        TEXT NOT NULL UNIQUE COLLATE NOCASE,
        dir         TEXT NOT NULL,     -- the folders between its library folder and it: "2026/Trip"
        name        TEXT NOT NULL,     -- the file's name
        size        INTEGER NOT NULL,  -- bytes
        modified    INTEGER NOT NULL,  -- nanoseconds since 1970, as Windows reports it
        found_at    TEXT NOT NULL,
        seen_at     TEXT NOT NULL,     -- the last scan that found it
        gone_at     TEXT,              -- a later scan didn't find it
        read_at     TEXT,              -- when Mado read it; NULL while it's still to read
        problem     TEXT,              -- why it won't open, in words
        raw         INTEGER NOT NULL DEFAULT 0 CHECK (raw IN (0, 1)),  -- camera RAW: not read yet
        format      TEXT,              -- "JPEG", "HEIC"…; a RAW file's own ("CR3")
        width       INTEGER,           -- as it's shown, turned the way its orientation says
        height      INTEGER,
        taken_at    TEXT NOT NULL,     -- local time, by the camera's clock, else the file's time
        taken_from  TEXT NOT NULL CHECK (taken_from IN ('camera', 'file')),
        camera      TEXT,
        orientation INTEGER,           -- EXIF's 1 to 8
        located     INTEGER NOT NULL DEFAULT 0 CHECK (located IN (0, 1))  -- it carries a place
    ) STRICT;
    CREATE INDEX pictures_by_taken ON pictures (taken_at, id);
    CREATE INDEX pictures_by_folder ON pictures (folder_id, taken_at, id);

    CREATE TABLE scans (
        id          INTEGER PRIMARY KEY,
        started_at  TEXT NOT NULL,
        finished_at TEXT,
        state       TEXT NOT NULL CHECK (state IN ('running', 'done', 'failed')),
        stage       TEXT NOT NULL CHECK (stage IN ('finding', 'reading', 'done')),
        problem     TEXT,
        added       INTEGER,  -- pictures it found that weren't there before
        gone        INTEGER   -- pictures it found gone
    ) STRICT;
    """,
    # 3. Making pictures: the jobs that make one (the queue of many builds on it), and History,
    # what Mado did that can be undone or put back, with what waits in quarantine.
    """
    CREATE TABLE jobs (
        id          INTEGER PRIMARY KEY,
        kind        TEXT NOT NULL CHECK (kind IN ('make')),
        picture_id  INTEGER REFERENCES pictures (id) ON DELETE SET NULL,
        source      TEXT NOT NULL,     -- the picture's file, when it was asked for
        recipe      TEXT NOT NULL,     -- JSON: what to make and how to save it
        state       TEXT NOT NULL
                    CHECK (state IN ('queued', 'running', 'done', 'failed', 'cancelled')),
        stage       TEXT,              -- reading, shaping, making, saving
        progress    REAL NOT NULL DEFAULT 0,  -- 0 to 1
        attempts    INTEGER NOT NULL DEFAULT 0,  -- started, counting a start Mado cut short
        queued_at   TEXT NOT NULL,
        started_at  TEXT,
        finished_at TEXT,
        result      TEXT,              -- the picture saved, or the file it's written to till then
        problem     TEXT               -- why it didn't work, in words
    ) STRICT;
    CREATE INDEX jobs_by_state ON jobs (state, id);

    CREATE TABLE history (
        id          INTEGER PRIMARY KEY,
        at          TEXT NOT NULL,     -- local time, with its offset
        kind        TEXT NOT NULL CHECK (kind IN ('made', 'replaced', 'emptied')),
        job_id      INTEGER REFERENCES jobs (id) ON DELETE SET NULL,
        name        TEXT NOT NULL,     -- the original's file name; for 'emptied', the drive
        made_for    TEXT,              -- what the picture was made for: "TV 8K"
        original    TEXT,              -- where the original is ('made') or was ('replaced')
        result      TEXT,              -- the picture Mado made, where it was put
        aside       TEXT,              -- what waits in quarantine for it now, if anything
        aside_at    TEXT,              -- since when: the clear-out's days count from it
        cleared_at  TEXT,              -- what was aside went for good then
        cleared_by  TEXT CHECK (cleared_by IN ('days', 'owner')),  -- the clear-out, or emptied
        undone_at   TEXT,              -- taken away ('made') or put back ('replaced')
        bytes       INTEGER            -- 'emptied': how much went
    ) STRICT;
    CREATE INDEX history_by_time ON history (at, id);
    """,
    # 4. Looks: the owner's own, a .cube file imported or a mix kept from the Looks tab, each a
    # table of colours packed small (mado/core/grids.py); and the look a picture was made with,
    # for History.
    """
    CREATE TABLE looks (
        id        INTEGER PRIMARY KEY AUTOINCREMENT,  -- never given again, as jobs name it
        name      TEXT NOT NULL UNIQUE COLLATE NOCASE,
        kind      TEXT NOT NULL CHECK (kind IN ('cube', 'mix')),
        points    INTEGER NOT NULL CHECK (points BETWEEN 2 AND 65),  -- the table's points a side
        grid      BLOB NOT NULL,     -- the table: 16-bit steps along red, zlib-packed
        touches   TEXT,              -- JSON: a kept mix's finishing touches
        source    TEXT NOT NULL,     -- the .cube file's name, or the look mixed: "Warm film at 60%"
        added_at  TEXT NOT NULL
    ) STRICT;

    ALTER TABLE history ADD COLUMN look TEXT;  -- what it was made with: "Warm film at 60%"
    """,
    # 5. Many at once: recipes (steps kept by name), watch folders (a folder, its recipe and where
    # results go, with what each has taken), and batches, each a picture's job in the queue,
    # which takes them in its own order.
    """
    CREATE TABLE recipes (
        id        INTEGER PRIMARY KEY AUTOINCREMENT,  -- never given again, as batches name it
        name      TEXT NOT NULL UNIQUE COLLATE NOCASE,
        steps     TEXT NOT NULL,     -- JSON: the steps in order, each a kind and its choices
        saving    TEXT NOT NULL,     -- JSON: how it saves
        used      INTEGER NOT NULL DEFAULT 0,  -- batches made from it
        used_at   TEXT,              -- the latest
        added_at  TEXT NOT NULL
    ) STRICT;

    CREATE TABLE watch_folders (
        id         INTEGER PRIMARY KEY,
        path       TEXT NOT NULL UNIQUE COLLATE NOCASE,
        recipe_id  INTEGER NOT NULL REFERENCES recipes (id) ON DELETE CASCADE,
        results    TEXT NOT NULL,    -- where its new pictures go
        watching   INTEGER NOT NULL DEFAULT 1 CHECK (watching IN (0, 1)),
        added_at   TEXT NOT NULL,
        since      TEXT NOT NULL,    -- it takes what arrives after this (it was turned on)
        problem    TEXT              -- why it couldn't put its pictures in the queue, lately
    ) STRICT;

    CREATE TABLE watched (           -- what a watch folder took, or found there as it began
        watch_id  INTEGER NOT NULL REFERENCES watch_folders (id) ON DELETE CASCADE,
        path      TEXT NOT NULL COLLATE NOCASE,
        size      INTEGER NOT NULL,
        modified  INTEGER NOT NULL,  -- nanoseconds since 1970
        taken     INTEGER NOT NULL CHECK (taken IN (0, 1)),  -- 0: there before, left alone
        at        TEXT NOT NULL,
        PRIMARY KEY (watch_id, path)
    ) STRICT;

    CREATE TABLE batches (
        id          INTEGER PRIMARY KEY,
        name        TEXT NOT NULL,     -- what it's called: its recipe's name, or where it's from
        source      TEXT NOT NULL,     -- where its pictures came from: "Holiday"
        shared      TEXT,              -- the folder its pictures share, when they do
        recipe_id   INTEGER REFERENCES recipes (id) ON DELETE SET NULL,
        watch_id    INTEGER REFERENCES watch_folders (id) ON DELETE SET NULL,
        steps       TEXT NOT NULL,     -- JSON: its steps and how it saves
        seen_first  INTEGER NOT NULL DEFAULT 0 CHECK (seen_first IN (0, 1)),
        starts      TEXT NOT NULL CHECK (starts IN ('now', 'tonight', 'after')),
        added_at    TEXT NOT NULL,
        started_at  TEXT,              -- its first picture began
        finished_at TEXT,              -- nothing of it waits any more
        seen_at     TEXT,              -- Home's card for it was seen
        cleared_at  TEXT               -- what didn't work of it was cleared from the Queue
    ) STRICT;

    ALTER TABLE jobs ADD COLUMN batch_id INTEGER REFERENCES batches (id) ON DELETE CASCADE;
    ALTER TABLE jobs ADD COLUMN position INTEGER NOT NULL DEFAULT 0;  -- its place in the queue
    ALTER TABLE jobs ADD COLUMN bytes INTEGER;  -- the picture it's made from, as it was asked
    ALTER TABLE jobs ADD COLUMN made_bytes INTEGER;  -- the picture it saved
    UPDATE jobs SET position = id;
    CREATE INDEX jobs_by_batch ON jobs (batch_id, state, position);
    """,
    # 6. Looking after the library: what Mado sees of each picture to tell one from another, the
    # owner's choices in the review of duplicates and bursts (which to keep, pictures that aren't
    # the same), each setting aside, pictures marked as damaged, and jobs waiting while a
    # picture is open in another app. History learns 'aside', a picture set aside from its
    # group with the one kept beside it; SQLite can't change a CHECK, so its table is made again.
    """
    CREATE TABLE prints (
        picture_id INTEGER PRIMARY KEY REFERENCES pictures (id) ON DELETE CASCADE,
        size       INTEGER NOT NULL,  -- its file as it was looked at
        modified   INTEGER NOT NULL,
        hash       INTEGER,           -- its fingerprint: 64 bits, signed (mado/core/likeness.py)
        fine       BLOB,              -- its finer fingerprint, 256 bits: a copy from a crop
        sharpness  REAL,              -- the Laplacian's variance, once it's in a burst
        digest     TEXT,              -- its bytes' blake2b, once another file shares its size
        at         TEXT NOT NULL
    ) STRICT;

    CREATE TABLE choices (            -- whether the owner keeps a picture of its group
        picture_id INTEGER PRIMARY KEY REFERENCES pictures (id) ON DELETE CASCADE,
        keep       INTEGER NOT NULL CHECK (keep IN (0, 1)),
        size       INTEGER NOT NULL,  -- its file as it was then: once it changes, Mado asks again
        modified   INTEGER NOT NULL,
        at         TEXT NOT NULL
    ) STRICT;

    CREATE TABLE not_same (           -- two pictures the owner said aren't the same
        first      INTEGER NOT NULL REFERENCES pictures (id) ON DELETE CASCADE,
        second     INTEGER NOT NULL REFERENCES pictures (id) ON DELETE CASCADE,
        versions   TEXT NOT NULL,     -- both files as they were then: once one changes, it's asked
        at         TEXT NOT NULL,
        PRIMARY KEY (first, second),
        CHECK (first < second)
    ) STRICT;

    CREATE TABLE reviews (            -- one setting aside of duplicates and bursts
        id         INTEGER PRIMARY KEY,
        at         TEXT NOT NULL,
        duplicates INTEGER NOT NULL,  -- the groups of duplicates whose rest it set aside
        bursts     INTEGER NOT NULL   -- and the bursts
    ) STRICT;

    -- The owner marked it as damaged: it isn't asked about again till its file changes.
    ALTER TABLE pictures ADD COLUMN damaged INTEGER NOT NULL DEFAULT 0 CHECK (damaged IN (0, 1));
    ALTER TABLE jobs ADD COLUMN held_since TEXT;  -- its picture has been open in another app since
    ALTER TABLE jobs ADD COLUMN held_until TEXT;  -- it tries again then
    ALTER TABLE jobs ADD COLUMN held_why TEXT CHECK (held_why IN ('read', 'replace'));

    CREATE TABLE history_6 (
        id          INTEGER PRIMARY KEY,
        at          TEXT NOT NULL,
        kind        TEXT NOT NULL CHECK (kind IN ('made', 'replaced', 'emptied', 'aside')),
        job_id      INTEGER REFERENCES jobs (id) ON DELETE SET NULL,
        name        TEXT NOT NULL,
        made_for    TEXT,
        original    TEXT,              -- 'aside': where it was, which Put back moves it back to
        result      TEXT,
        aside       TEXT,
        aside_at    TEXT,
        cleared_at  TEXT,
        cleared_by  TEXT CHECK (cleared_by IN ('days', 'owner')),
        undone_at   TEXT,              -- 'aside': put back
        bytes       INTEGER,           -- 'emptied': how much went; 'aside': its size
        look        TEXT,
        kept        TEXT,              -- 'aside': the picture of its group that was kept
        review_id   INTEGER REFERENCES reviews (id) ON DELETE SET NULL
    ) STRICT;
    INSERT INTO history_6 (id, at, kind, job_id, name, made_for, original, result, aside,
                           aside_at, cleared_at, cleared_by, undone_at, bytes, look)
        SELECT id, at, kind, job_id, name, made_for, original, result, aside, aside_at,
               cleared_at, cleared_by, undone_at, bytes, look
        FROM history;
    DROP TABLE history;
    ALTER TABLE history_6 RENAME TO history;
    CREATE INDEX history_by_time ON history (at, id);
    CREATE INDEX history_by_review ON history (review_id) WHERE review_id IS NOT NULL;
    """,
    # 7. Editing by clicking: History says what was edited first ("erased a part, cut out the
    # subject"), kept apart from the size and the look; a saved edit is still 'made' or
    # 'replaced', so it stays in its original's family. Its masks are kept in the cache.
    """
    ALTER TABLE history ADD COLUMN edit TEXT;  -- what was edited: "erased a part"
    """,
    # 8. Pictures from anywhere: a picture opened from outside the library (dropped, picked,
    # pasted, opened from File Explorer or the command line) is known by its path, with no
    # library folder, and when it was last opened, so it's forgotten once it hasn't been for a
    # while. A pasted one waits in Mado's data folder till it's saved. SQLite can't let a column
    # be NULL once it's NOT NULL, so the table is made again (the migrations run with foreign keys
    # off, so the tables that refer to it keep their rows, and they're checked before it commits).
    """
    CREATE TABLE pictures_8 (
        id          INTEGER PRIMARY KEY,
        folder_id   INTEGER REFERENCES folders (id) ON DELETE CASCADE,  -- NULL: outside the library
        path        TEXT NOT NULL UNIQUE COLLATE NOCASE,
        dir         TEXT NOT NULL,     -- the folders between its library folder and it; '' outside
        name        TEXT NOT NULL,
        size        INTEGER NOT NULL,
        modified    INTEGER NOT NULL,
        found_at    TEXT NOT NULL,
        seen_at     TEXT NOT NULL,
        gone_at     TEXT,
        read_at     TEXT,
        problem     TEXT,
        raw         INTEGER NOT NULL DEFAULT 0 CHECK (raw IN (0, 1)),
        format      TEXT,
        width       INTEGER,
        height      INTEGER,
        taken_at    TEXT NOT NULL,
        taken_from  TEXT NOT NULL CHECK (taken_from IN ('camera', 'file')),
        camera      TEXT,
        orientation INTEGER,
        located     INTEGER NOT NULL DEFAULT 0 CHECK (located IN (0, 1)),
        damaged     INTEGER NOT NULL DEFAULT 0 CHECK (damaged IN (0, 1)),
        opened_at   TEXT,              -- outside the library: when it was last opened
        pasted      INTEGER NOT NULL DEFAULT 0 CHECK (pasted IN (0, 1))  -- in Mado's data folder
    ) STRICT;
    INSERT INTO pictures_8 (id, folder_id, path, dir, name, size, modified, found_at, seen_at,
                            gone_at, read_at, problem, raw, format, width, height, taken_at,
                            taken_from, camera, orientation, located, damaged)
        SELECT id, folder_id, path, dir, name, size, modified, found_at, seen_at, gone_at,
               read_at, problem, raw, format, width, height, taken_at, taken_from, camera,
               orientation, located, damaged
        FROM pictures;
    DROP TABLE pictures;
    ALTER TABLE pictures_8 RENAME TO pictures;
    CREATE INDEX pictures_by_taken ON pictures (taken_at, id);
    CREATE INDEX pictures_by_folder ON pictures (folder_id, taken_at, id);
    CREATE INDEX pictures_outside ON pictures (opened_at) WHERE folder_id IS NULL;
    """,
    # 9. The wallpaper studio: favourites (a picture given a heart, by its number, so it stays
    # one as its file moves or is renamed); the studio as the owner left it (its layout, the gap
    # for the bezels, each monitor's picture and where it's cut, and the daily change); the
    # wallpapers Mado makes into its data folder and sets (the daily change's kept, as what it
    # showed which day); and Mado's record of the owner's own wallpaper, from before Mado set one.
    """
    CREATE TABLE favourites (
        picture_id INTEGER PRIMARY KEY REFERENCES pictures (id) ON DELETE CASCADE,
        at         TEXT NOT NULL      -- when it was given its heart
    ) STRICT;

    CREATE TABLE studio (             -- the studio's choices: one row
        id           INTEGER PRIMARY KEY CHECK (id = 1),
        layout       TEXT NOT NULL DEFAULT 'each' CHECK (layout IN ('each', 'across')),
        gap          INTEGER NOT NULL DEFAULT 0 CHECK (gap BETWEEN 0 AND 200),  -- pixels, bezels
        daily        INTEGER NOT NULL DEFAULT 0 CHECK (daily IN (0, 1)),
        daily_at     TEXT NOT NULL DEFAULT '07:00',
        daily_since  TEXT,            -- turned on, or its time set, then: a change comes after it
        daily_layout TEXT NOT NULL DEFAULT 'each' CHECK (daily_layout IN ('each', 'across')),
        daily_from   TEXT NOT NULL DEFAULT 'favourites'
                     CHECK (daily_from IN ('favourites', 'folder')),
        daily_folder INTEGER REFERENCES folders (id) ON DELETE SET NULL,  -- NULL: taken out
        changed_on   TEXT,            -- the day the daily change last made its change, or gave up
        problem      TEXT             -- why it couldn't, that day
    ) STRICT;
    INSERT INTO studio (id) VALUES (1);

    CREATE TABLE studio_pictures (    -- the picture the studio has for a monitor, or for all
        monitor    TEXT PRIMARY KEY COLLATE NOCASE,  -- Windows' name for it; '*': one across all
        picture_id INTEGER NOT NULL REFERENCES pictures (id) ON DELETE CASCADE,
        shape      TEXT NOT NULL DEFAULT 'crop' CHECK (shape IN ('crop', 'extend')),
        x          REAL,              -- the part's middle, as fractions; NULL: around its subject
        y          REAL,
        zoom       REAL NOT NULL DEFAULT 1,
        quality    TEXT CHECK (quality IN ('fast', 'best')),  -- NULL: as this PC suits
        at         TEXT NOT NULL
    ) STRICT;

    CREATE TABLE wallpapers (         -- a wallpaper Mado makes: its parts, in its data folder
        id          INTEGER PRIMARY KEY AUTOINCREMENT,  -- never given again: its folder's name
        asked_at    TEXT NOT NULL,
        purpose     TEXT NOT NULL CHECK (purpose IN ('set', 'save', 'daily')),
        day         TEXT,             -- 'daily': the day it's for
        arrangement TEXT NOT NULL,    -- the monitors it's made for: made again once they change
        plan        TEXT NOT NULL,    -- JSON: the monitors, the layout and each picture's cut
        state       TEXT NOT NULL CHECK (state IN ('waiting', 'making', 'ready', 'set', 'saved',
                                                   'failed', 'cancelled')),
        made_at     TEXT,
        set_at      TEXT,             -- set on the desktop then
        problem     TEXT              -- why it didn't work, in words
    ) STRICT;
    CREATE INDEX wallpapers_by_state ON wallpapers (state, id);

    CREATE TABLE desktop_yours (      -- the owner's own wallpaper on each monitor
        monitor TEXT PRIMARY KEY COLLATE NOCASE,
        name    TEXT NOT NULL,        -- the monitor's name then
        path    TEXT,                 -- the file Windows showed there; NULL: a colour, no picture
        kept    TEXT,                 -- Mado's copy of it, in its data folder
        at      TEXT NOT NULL
    ) STRICT;

    CREATE TABLE desktop_before (     -- how Windows showed the owner's own wallpaper: one row
        id        INTEGER PRIMARY KEY CHECK (id = 1),
        position  INTEGER,            -- Windows' fit: centre 0, tile 1, stretch 2, fit 3, fill 4,
                                      -- span 5
        slideshow TEXT,               -- JSON: its folder, interval and shuffle, when one was on
        spotlight INTEGER NOT NULL DEFAULT 0 CHECK (spotlight IN (0, 1)),
        at        TEXT NOT NULL
    ) STRICT;
    """,
    # 10. Search: the words an OCR reader read in each library picture, by its file as it was
    # read (a picture that shows none has its row and no words), kept for searching through
    # SQLite's FTS5: `text` as read, `terms` folded with each Chinese and Japanese letter apart
    # (mado/core/search.py's index_terms), which is what's matched. What SigLIP read each
    # picture into, 768 numbers, is kept beside the database in search.db: it can always be read
    # again, and would make every backup and export a third of a gigabyte bigger at 100,000
    # pictures.
    """
    CREATE TABLE words_read (
        picture_id INTEGER PRIMARY KEY REFERENCES pictures (id) ON DELETE CASCADE,
        size       INTEGER NOT NULL,  -- its file as it was read
        modified   INTEGER NOT NULL,
        reader     TEXT NOT NULL CHECK (reader IN ('fast', 'best')),  -- Windows' own, or PP-OCRv6
        language   TEXT,              -- Fast: the Windows language it read with ("en-GB")
        lines      INTEGER NOT NULL,  -- lines of words found: 0 when it shows none
        at         TEXT NOT NULL
    ) STRICT;
    CREATE VIRTUAL TABLE words USING fts5 (
        text UNINDEXED, terms, tokenize = 'unicode61 remove_diacritics 2'
    );
    -- A picture's words go with it, however its row goes (its folder taken out, say).
    CREATE TRIGGER words_go AFTER DELETE ON words_read BEGIN
        DELETE FROM words WHERE rowid = old.picture_id;
    END;
    """,
    # 11. The quick fixes: what History says they did, apart from the edits.
    """
    ALTER TABLE history ADD COLUMN fix TEXT;  -- what the fixes did: "took out noise"
    """,
    # 12. Painting styles: the owner's own, each a picture's style as MicroAST read it (512
    # numbers) with a small copy of the picture to know it by, never the picture itself.
    """
    CREATE TABLE styles (
        id        INTEGER PRIMARY KEY AUTOINCREMENT,  -- never given again, as jobs name it
        name      TEXT NOT NULL UNIQUE COLLATE NOCASE,
        code      BLOB NOT NULL,     -- the 512 numbers, 32-bit floats, little-endian
        thumbnail BLOB NOT NULL,     -- a small copy of the picture, WebP, 160 pixels at most
        source    TEXT NOT NULL,     -- the picture it came from, by its name: "Night market.jpg"
        added_at  TEXT NOT NULL
    ) STRICT;
    """,
    # 13. Depth: what History says the depth tools did, and a 3D photo made.
    """
    ALTER TABLE history ADD COLUMN depth TEXT;  -- "portrait blur at f/2.8", "into a 3D photo"
    """,
    # 14. Restoring old photos: what History says restoring did, apart from the edits and fixes.
    """
    ALTER TABLE history ADD COLUMN restore TEXT;  -- "filled its scratches and dust"
    """,
    # 15. HDR photos: whether a picture carries a gain map (a recent phone's HDR photo), read
    # from its headers as it's read: 0 none, 1 one Mado reads, 2 one it can't (a version it
    # doesn't know); NULL for a picture read before Mado looked, which the next scan looks at.
    """
    ALTER TABLE pictures ADD COLUMN hdr INTEGER CHECK (hdr IN (0, 1, 2));
    """,
    # 16. Renaming by date taken, the first of the checked changes (deleting pictures and
    # shrinking the library are to follow): a change the owner approved, made a picture at a time
    # (`changes`), each picture's line of History under it. History learns 'renamed' (a picture
    # given a new name, with the files beside it that went with it), the change a line is part
    # of, and `moving`: its files are moving now, so a stop between a file's move and its record
    # is settled by what's on the disk as the engine next starts. SQLite can't change a CHECK, so
    # History's table is made again; the lines naming a file are found by it at once, as a
    # renamed picture's lines follow it, as are what the watch folders took.
    """
    CREATE TABLE changes (
        id          INTEGER PRIMARY KEY,
        kind        TEXT NOT NULL CHECK (kind IN ('rename', 'delete', 'shrink')),
        at          TEXT NOT NULL,     -- when the owner approved it
        how         TEXT,              -- JSON: what they chose ('rename': the pattern, guesses)
        asked       INTEGER NOT NULL,  -- pictures it was to change
        state       TEXT NOT NULL CHECK (state IN ('running', 'done', 'stopped', 'cut')),
        finished_at TEXT,              -- 'stopped' by the owner, 'cut' short by Mado closing
        left        TEXT               -- JSON: [name, why] of each picture it left as it was
    ) STRICT;

    CREATE TABLE history_16 (
        id          INTEGER PRIMARY KEY,
        at          TEXT NOT NULL,
        kind        TEXT NOT NULL
                    CHECK (kind IN ('made', 'replaced', 'emptied', 'aside', 'renamed')),
        job_id      INTEGER REFERENCES jobs (id) ON DELETE SET NULL,
        name        TEXT NOT NULL,     -- 'renamed': its name before
        made_for    TEXT,
        original    TEXT,              -- 'renamed': where it was, by its name before
        result      TEXT,              -- 'renamed': where it went, by its new name
        aside       TEXT,
        aside_at    TEXT,
        cleared_at  TEXT,
        cleared_by  TEXT CHECK (cleared_by IN ('days', 'owner')),
        undone_at   TEXT,              -- 'renamed': its name put back
        bytes       INTEGER,
        look        TEXT,
        kept        TEXT,
        review_id   INTEGER REFERENCES reviews (id) ON DELETE SET NULL,
        edit        TEXT,
        fix         TEXT,
        depth       TEXT,
        restore     TEXT,
        change_id   INTEGER REFERENCES changes (id) ON DELETE SET NULL,
        sidecars    TEXT,              -- 'renamed': JSON, the files beside it renamed with it
        moving      TEXT CHECK (moving IN ('forth', 'back')),  -- its files moving, put back or not
        picture_id  INTEGER,           -- 'renamed': the picture, by its number (no reference: the
                                       -- line outlives its record)
        size        INTEGER,           -- 'renamed': its file's size and last-written time (ns)
        modified    INTEGER            -- as it was renamed: its name goes back only to that file
    ) STRICT;
    INSERT INTO history_16 (id, at, kind, job_id, name, made_for, original, result, aside,
                            aside_at, cleared_at, cleared_by, undone_at, bytes, look, kept,
                            review_id, edit, fix, depth, restore)
        SELECT id, at, kind, job_id, name, made_for, original, result, aside, aside_at,
               cleared_at, cleared_by, undone_at, bytes, look, kept, review_id, edit, fix, depth,
               restore
        FROM history;
    DROP TABLE history;
    ALTER TABLE history_16 RENAME TO history;
    CREATE INDEX history_by_time ON history (at, id);
    CREATE INDEX history_by_review ON history (review_id) WHERE review_id IS NOT NULL;
    CREATE INDEX history_by_change ON history (change_id) WHERE change_id IS NOT NULL;
    CREATE INDEX history_moving ON history (moving) WHERE moving IS NOT NULL;
    CREATE INDEX history_by_original ON history (original COLLATE NOCASE)
        WHERE original IS NOT NULL;
    CREATE INDEX history_by_result ON history (result COLLATE NOCASE) WHERE result IS NOT NULL;
    CREATE INDEX history_by_kept ON history (kept COLLATE NOCASE) WHERE kept IS NOT NULL;
    CREATE INDEX watched_by_path ON watched (path);
    """,
    # 17. Deleting pictures, the second checked change: History learns 'deleted', a picture the
    # owner deleted, set aside into its drive's quarantine with the files beside it (`sidecars`:
    # each one's name and where it waits; `unit_id`, the pictures deleted with it), put back from
    # there till the clear-out. SQLite can't change a CHECK, so History's table is made again, as
    # 16 made it, with its indexes; a deleted picture's lines are found by its number, as putting
    # it back finds its record.
    """
    CREATE TABLE history_17 (
        id          INTEGER PRIMARY KEY,
        at          TEXT NOT NULL,
        kind        TEXT NOT NULL
                    CHECK (kind IN ('made', 'replaced', 'emptied', 'aside', 'renamed', 'deleted')),
        job_id      INTEGER REFERENCES jobs (id) ON DELETE SET NULL,
        name        TEXT NOT NULL,     -- 'renamed': its name before; 'deleted': its name
        made_for    TEXT,
        original    TEXT,              -- 'deleted': where it was
        result      TEXT,
        aside       TEXT,              -- 'deleted': where it waits in quarantine
        aside_at    TEXT,
        cleared_at  TEXT,
        cleared_by  TEXT CHECK (cleared_by IN ('days', 'owner')),
        undone_at   TEXT,              -- 'deleted': put back
        bytes       INTEGER,           -- 'deleted': its file's and the files' beside it
        look        TEXT,
        kept        TEXT,
        review_id   INTEGER REFERENCES reviews (id) ON DELETE SET NULL,
        edit        TEXT,
        fix         TEXT,
        depth       TEXT,
        restore     TEXT,
        change_id   INTEGER REFERENCES changes (id) ON DELETE SET NULL,
        sidecars    TEXT,              -- JSON: 'renamed', each file's names before and after;
                                       -- 'deleted', each file's name and where it waits
        moving      TEXT CHECK (moving IN ('forth', 'back')),
        picture_id  INTEGER,
        size        INTEGER,
        modified    INTEGER,
        unit_id     INTEGER            -- 'deleted': the first line of the pictures deleted with it
                                       -- (a RAW and its JPEG), which go back together
    ) STRICT;
    INSERT INTO history_17 (id, at, kind, job_id, name, made_for, original, result, aside,
                            aside_at, cleared_at, cleared_by, undone_at, bytes, look, kept,
                            review_id, edit, fix, depth, restore, change_id, sidecars, moving,
                            picture_id, size, modified)
        SELECT id, at, kind, job_id, name, made_for, original, result, aside, aside_at,
               cleared_at, cleared_by, undone_at, bytes, look, kept, review_id, edit, fix, depth,
               restore, change_id, sidecars, moving, picture_id, size, modified
        FROM history;
    DROP TABLE history;
    ALTER TABLE history_17 RENAME TO history;
    CREATE INDEX history_by_time ON history (at, id);
    CREATE INDEX history_by_review ON history (review_id) WHERE review_id IS NOT NULL;
    CREATE INDEX history_by_change ON history (change_id) WHERE change_id IS NOT NULL;
    CREATE INDEX history_moving ON history (moving) WHERE moving IS NOT NULL;
    CREATE INDEX history_by_original ON history (original COLLATE NOCASE)
        WHERE original IS NOT NULL;
    CREATE INDEX history_by_result ON history (result COLLATE NOCASE) WHERE result IS NOT NULL;
    CREATE INDEX history_by_kept ON history (kept COLLATE NOCASE) WHERE kept IS NOT NULL;
    CREATE INDEX history_by_picture ON history (picture_id) WHERE picture_id IS NOT NULL;
    """,
    # 18. Shrinking the library, the third checked change: History learns 'shrunk', a picture made
    # a smaller file that looks the same (or is exactly the same), its original set aside into its
    # drive's quarantine and the new file in its place under the name it had before its extension;
    # `result_size` and `result_modified` say the new file as Mado wrote it (putting back takes it
    # away only while it's still that file), and `note` what putting back left as it was (a new
    # file changed since stays beside its original), `result_aside` where the new file goes as it's
    # put back (a stop halfway is finished from it). SQLite can't change a CHECK, so History's
    # table is made again, as 17 made it, with its indexes.
    """
    CREATE TABLE history_18 (
        id              INTEGER PRIMARY KEY,
        at              TEXT NOT NULL,
        kind            TEXT NOT NULL CHECK (kind IN ('made', 'replaced', 'emptied', 'aside',
                                                      'renamed', 'deleted', 'shrunk')),
        job_id          INTEGER REFERENCES jobs (id) ON DELETE SET NULL,
        name            TEXT NOT NULL,     -- 'shrunk': the original's name
        made_for        TEXT,
        original        TEXT,              -- 'shrunk': where the original was, and goes back to
        result          TEXT,              -- 'shrunk': the new file, in its place
        aside           TEXT,              -- 'shrunk': where the original waits in quarantine;
                                           -- once put back, where the new file waits
        aside_at        TEXT,
        cleared_at      TEXT,
        cleared_by      TEXT CHECK (cleared_by IN ('days', 'owner')),
        undone_at       TEXT,              -- 'shrunk': the original put back
        bytes           INTEGER,           -- 'shrunk': what the new file freed
        look            TEXT,
        kept            TEXT,
        review_id       INTEGER REFERENCES reviews (id) ON DELETE SET NULL,
        edit            TEXT,
        fix             TEXT,
        depth           TEXT,
        restore         TEXT,
        change_id       INTEGER REFERENCES changes (id) ON DELETE SET NULL,
        sidecars        TEXT,              -- JSON: 'renamed' and 'shrunk', each file's names
                                           -- before and after; 'deleted', its name and where it
                                           -- waits
        moving          TEXT CHECK (moving IN ('forth', 'back')),
        picture_id      INTEGER,
        size            INTEGER,           -- 'shrunk': the original's size and time (ns)
        modified        INTEGER,
        unit_id         INTEGER,
        result_size     INTEGER,           -- 'shrunk': the new file's size and time (ns) as Mado
        result_modified INTEGER,           -- wrote it
        note            TEXT,              -- 'shrunk': what putting it back left, in a sentence
        result_aside    TEXT               -- 'shrunk': where the new file goes as it's put back
    ) STRICT;
    INSERT INTO history_18 (id, at, kind, job_id, name, made_for, original, result, aside,
                            aside_at, cleared_at, cleared_by, undone_at, bytes, look, kept,
                            review_id, edit, fix, depth, restore, change_id, sidecars, moving,
                            picture_id, size, modified, unit_id)
        SELECT id, at, kind, job_id, name, made_for, original, result, aside, aside_at,
               cleared_at, cleared_by, undone_at, bytes, look, kept, review_id, edit, fix, depth,
               restore, change_id, sidecars, moving, picture_id, size, modified, unit_id
        FROM history;
    DROP TABLE history;
    ALTER TABLE history_18 RENAME TO history;
    CREATE INDEX history_by_time ON history (at, id);
    CREATE INDEX history_by_review ON history (review_id) WHERE review_id IS NOT NULL;
    CREATE INDEX history_by_change ON history (change_id) WHERE change_id IS NOT NULL;
    CREATE INDEX history_moving ON history (moving) WHERE moving IS NOT NULL;
    CREATE INDEX history_by_original ON history (original COLLATE NOCASE)
        WHERE original IS NOT NULL;
    CREATE INDEX history_by_result ON history (result COLLATE NOCASE) WHERE result IS NOT NULL;
    CREATE INDEX history_by_kept ON history (kept COLLATE NOCASE) WHERE kept IS NOT NULL;
    CREATE INDEX history_by_picture ON history (picture_id) WHERE picture_id IS NOT NULL;
    """,
    # 19. Captions: what Florence-2 wrote of each library picture (its short caption, shown on its
    # page), by its file as it was read, and the owner's own words, which Mado never writes over,
    # with the file as it was when they wrote them (a picture that changed since says so). Both
    # are matched by search through FTS5, stemmed as English is (Florence-2 writes English); the
    # row goes with its picture. The owner's words never go with
    # it: a picture's record deleted (its folder taken out of the library, one from outside it
    # forgotten) keeps them in `kept_captions`, by the file's name, size and time, for the same
    # file to take back when Mado records it again.
    """
    CREATE TABLE captions (
        picture_id   INTEGER PRIMARY KEY REFERENCES pictures (id) ON DELETE CASCADE,
        size         INTEGER,          -- the file as Mado read it; NULL while Mado hasn't
        modified     INTEGER,
        short        TEXT,             -- Mado's caption: '' when it found nothing to say
        small        INTEGER NOT NULL DEFAULT 0 CHECK (small IN (0, 1)),  -- too small to read
        read_at      TEXT,
        own          TEXT,             -- the owner's own words, shown in place of Mado's
        own_size     INTEGER,          -- the file as it was when they wrote them
        own_modified INTEGER,
        own_at       TEXT
    ) STRICT;
    CREATE VIRTUAL TABLE caption_words USING fts5 (
        own, short, tokenize = 'porter unicode61 remove_diacritics 2'
    );
    CREATE TRIGGER caption_words_go AFTER DELETE ON captions BEGIN
        DELETE FROM caption_words WHERE rowid = old.picture_id;
    END;
    CREATE TABLE kept_captions (
        id           INTEGER PRIMARY KEY,
        path         TEXT NOT NULL,    -- where the picture was, as its record last had it
        name         TEXT NOT NULL COLLATE NOCASE,  -- its file's name: what it's found by again
        size         INTEGER NOT NULL, -- and its size and last-written time (ns)
        modified     INTEGER NOT NULL,
        own          TEXT NOT NULL,
        own_size     INTEGER,
        own_modified INTEGER,
        own_at       TEXT,
        kept_at      TEXT NOT NULL
    ) STRICT;
    CREATE INDEX kept_captions_by_file ON kept_captions (name, size, modified);
    -- Before any picture's record goes (a cascade from its folder too), its owner's words are kept.
    CREATE TRIGGER captions_kept BEFORE DELETE ON pictures BEGIN
        INSERT INTO kept_captions (path, name, size, modified, own, own_size, own_modified,
                                   own_at, kept_at)
            SELECT old.path, old.name, old.size, old.modified, c.own, c.own_size, c.own_modified,
                   c.own_at, strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')
            FROM captions AS c WHERE c.picture_id = old.id AND c.own IS NOT NULL;
    END;
    """,
    # 20. People: the faces Mado finds in the library's pictures once the owner says yes, and the
    # people they're grouped into (mado/people.py). A face is its box and five points, as shares
    # of the picture as shown, how sure YuNet was of it, and its person (none for one on its
    # own); its 128 numbers are kept beside the database in faces.db by its `key`, never in a
    # backup or the export: they're a face as numbers, and reading makes them again. A person is
    # the owner's name for them (or none) and whether they hid them. `refused` is what the owner
    # said a face isn't ("Not Ana"), which grouping never undoes. `faces_read` says which file
    # each picture was read from for faces, and how many it had too small, cut off or turned away
    # to tell who they are.
    """
    CREATE TABLE people (
        id      INTEGER PRIMARY KEY,
        name    TEXT,              -- the owner's; NULL till they give one
        hidden  INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1)),
        made_at TEXT NOT NULL
    ) STRICT;
    CREATE UNIQUE INDEX people_by_name ON people (name COLLATE NOCASE) WHERE name IS NOT NULL;

    CREATE TABLE faces (
        id         INTEGER PRIMARY KEY,
        key        INTEGER NOT NULL UNIQUE,  -- its numbers' in faces.db
        picture_id INTEGER NOT NULL REFERENCES pictures (id) ON DELETE CASCADE,
        x          REAL NOT NULL,            -- its box, as shares of the picture as shown
        y          REAL NOT NULL,
        w          REAL NOT NULL,
        h          REAL NOT NULL,
        points     TEXT NOT NULL,            -- JSON: its five points' x and y, as shares too
        score      REAL NOT NULL,
        person_id  INTEGER REFERENCES people (id) ON DELETE SET NULL,
        placed     INTEGER NOT NULL DEFAULT 0 CHECK (placed IN (0, 1))  -- grouping looked at it
    ) STRICT;
    CREATE INDEX faces_by_picture ON faces (picture_id);
    -- What the People page counts, read from the index alone.
    CREATE INDEX faces_by_person ON faces (person_id, picture_id, w, h, key)
        WHERE person_id IS NOT NULL;
    CREATE INDEX faces_to_place ON faces (id) WHERE placed = 0;

    CREATE TABLE refused (
        face_id   INTEGER NOT NULL REFERENCES faces (id) ON DELETE CASCADE,
        person_id INTEGER NOT NULL REFERENCES people (id) ON DELETE CASCADE,
        PRIMARY KEY (face_id, person_id)
    ) STRICT, WITHOUT ROWID;

    CREATE TABLE faces_read (
        picture_id INTEGER PRIMARY KEY REFERENCES pictures (id) ON DELETE CASCADE,
        size       INTEGER NOT NULL,  -- its file as it was read
        modified   INTEGER NOT NULL,
        small      INTEGER NOT NULL,  -- faces too small to tell who they are
        edge       INTEGER NOT NULL,  -- cut off by the picture's edge
        turned     INTEGER NOT NULL,  -- turned well away
        at         TEXT NOT NULL
    ) STRICT;
    """,
)
