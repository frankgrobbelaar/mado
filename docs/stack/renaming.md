# Renaming by date taken

How Mado proposes a clear name for each picture from the moment it was taken
(`2026-11-14 18.42.07.jpg` in place of `IMG_4821.JPG`), how the owner reviews the names, and how
Mado renames the files with the library following each one. All of it is Mado's own code: no new
dependency. The review has no board; it's drawn in the duplicates review's patterns.

| File | Does |
| --- | --- |
| `mado/core/renaming.py` | Pure: the patterns, a picture named so already, the pictures that rename together and their sidecars, names for shots of one second, a path too long for Windows, checking a picture just before it's renamed, and the words for why one wasn't |
| `mado/renaming.py` | The proposals (gathered from the library and the folders, kept in memory for the review) and renaming a unit: checked, its History lines first, its files renamed together, its records following |
| `mado/changes.py` | The checked changes the owner approves, one at a time on a thread of their own, with progress, Stop and Mado closing halfway: renaming, deleting pictures ([deleting.md](deleting.md)), and shrinking the library to come |
| `mado/moves.py` | Renaming files as one: never over another file, all of them or none |
| `mado/history.py` | The `renamed` line, its Put back, the lines naming a renamed file following it, and settling a rename a stop caught halfway |
| `mado/library.py` | `CHANGING`, which the scan holds a folder at a time, and `follow_file`, a renamed file's records following it |
| `mado/api/renames.py`, `mado/api/changes.py` | `/renames` and `/changes` (see [architecture.md](../architecture.md#the-engines-api)) |
| `app/src/features/rename/` | The review: the folders and their rows, the notes on what keeps its name, the renaming going on and what it left |

## The moment

The name comes from what the scan already read, in this order:

1. **EXIF's DateTimeOriginal**, as the camera's clock had it (a JPEG's, a PNG's, a WebP's, a TIFF's
   through Pillow; a HEIC's from its own Exif item, as `mado/core/heif.py` finds it).
2. **A camera RAW's** as Mado's RAW reader reads it (LibRaw's timestamp, turned back to local
   time); a RAW and its JPEG of one moment take the JPEG's, as EXIF wrote it.
3. **Its sub-seconds and offset** (EXIF's SubSecTimeOriginal and OffsetTimeOriginal), read from the
   file when the review is made, only for pictures sharing a second with another in their folder:
   they put shots of one second in the order taken, nothing else. LibRaw says neither.

Times are as the camera wrote them: a name is never moved to another time zone, and the offset only
orders two cameras' shots of one second (the same reading on a clock further east came first).

**A picture without a date taken** (a screenshot, a scan, a picture saved from the web) keeps its
name. The review offers "Name them by their files' times", and rows named so are marked with a
hollow dot and "File's time, a guess": a screenshot's file time is when it was taken, but a scan's
is the day it was scanned and a download's the day it was saved, and some apps write a file's time
again as they edit it, so a name from it could look as sure as a camera's while being wrong. The
file's time is its last-written time (copying in File Explorer keeps it), to the second; its
fraction orders a guess's second.

## The names

| Pattern | Name | When |
| --- | --- | --- |
| Date and time (the default) | `2026-11-14 18.42.07` | Sorts by time anywhere, reads at a glance |
| With the old name kept | `2026-11-14 18.42.07 IMG_4821` | The camera's number stays findable, and a second's shots are told apart without numbers |
| Compact | `20261114_184207` | The shape many phones and cameras use for their own names |

Dots stand where a time's colons would, as Windows takes no colon in a name; nothing else in them
is a character Windows refuses. Each picture keeps its own extension, in lower case.

- **The same second.** Shots of one second get `-2`, `-3`, … in the order taken: by their clocks'
  offsets (when every shot has one and they differ), then their sub-seconds (when every shot has
  them), else their old names as the camera counted them (`IMG_9` before `IMG_10`). Never "(2)":
  that's how Windows names a copy, and Mado's duplicates take a "(2)" for one (`copy_base`), so a
  burst named that way would stop being a burst. The review says when a row's second is shared,
  and by which cameras when there's more than one.
- **Never a name that's taken.** A name is taken by any file in the folder that has it or starts
  with it and a dot (`2026-11-14 18.42.07.mp4`, a sidecar `2026-11-14 18.42.07.cr3.xmp`), by a name
  Mado's records keep in the folder (a picture set aside from its duplicates comes back to it, and
  one gone keeps its record's name), and by a name given to another row; the next number is taken
  instead and the row says which file held it.
  A file being renamed in the same review keeps its old name taken too: simpler than chains, and
  never a clash. Windows itself refuses a rename onto a name that's taken (`MoveFileEx` without
  replacing), so even a file arriving in the moment between the check and the rename is never
  written over.
- **Kept together.** Pictures in one folder with one name before the extension and one moment (by
  their clocks, within 2 s; or a clock on one of them only, a JPEG exported without its EXIF
  going with its RAW) rename together: one name, each its own extension. A camera's counter going
  round (`IMG_0001` two years apart) gives two moments, renamed apart. Ticking one of a pair in the
  Library takes the other with it, and when one of them can't be renamed yet (not read, waiting in
  the queue) the other waits too, so the two never part.
- **Sidecars** go with their picture: XMP (Lightroom, Bridge, darktable, digiKam), AAE (Apple's
  edits), MOV (a Live Photo's video), PP3 (RawTherapee) and DOP (DxO), named after the picture's
  stem (`IMG_4821.xmp`, which goes in the RAW's line of History) or its whole name
  (`IMG_4821.CR3.pp3`, its own picture's). A sidecar two units could claim (two pictures of one
  name, years apart) stays where it is. Google Takeout's JSON is left alone: its names are cut short
  in ways that can't be matched safely. Mado never changes what's inside a sidecar (an XMP may still
  name the old file inside it; the apps that write them find them by their names).
- **Named so already** (the pattern's name for its moment, numbered or not; with the old name kept,
  any name starting with its date) is left out of the review and counted.
- **A path too long for Windows** (longer than 259 letters, MAX_PATH less its closing nought, and
  longer than it was) keeps its name: Windows' own apps can't open such a file.
- **Where: the names only, in the same folder.** Moving pictures into folders by year or month is
  left out: the owner's folders are their own way of keeping pictures (a trip, a person), the
  Library already shows pictures by the day they were taken, and putting folders back would have to
  make and remove folders the owner may have filled since.

## Proposed, reviewed, renamed

- **Asked for** from the Library, in its menus so it still reads simply: a folder's ⋮ menu ("Rename
  by date taken…", the folder and those inside it), All pictures' own ⋮ ("More for your library",
  the whole library), and the ticked bar (the pictures ticked); never from a menu while a search
  narrows the Library (the folder's would rename more than the search shows: tick them instead).
  The review opens at `/rename`
  (`?folder=&dir=`, `?ticked` with the numbers in the navigation's state, or the whole library),
  the Library's place lit.
- **The review** (`POST /renames`): gathered from the database (the library's pictures alone: one
  from outside it is never renamed by this) and each folder listed once; kept in memory, four at a
  time, made again from what was gathered (up to 5 minutes old) when the pattern or guesses change;
  what was gathered is let go when a scan ends or a name is put back, and the reviews too once a
  renaming ends. The review says each row's key and how many pictures a row of more than one holds,
  so the primary action's count is exact whichever rows are shown, and Rename waits till the rows
  of the review it renames have come. Its rows come 30 at a time, folders by their paths, each folder's
  oldest first: the picture, its old name and new one, and the moment (a solid dot for a camera's
  clock, the sub-seconds and offset when its second is shared). A tick leaves a row out. The one
  primary action names what happens ("Rename 1,284 pictures"). Left out, each said with a count
  and its names on asking: no date taken, not read yet, won't open, waiting in the queue (renamed
  once it's made), on a drive not connected, in a folder Mado couldn't look in, from outside the
  library, a path too long; and those named so already.
- **The choices** (the pattern, guesses, the rows ticked off) are one plain value on the page, so a
  shared Undo can wrap them.
- **Renaming** (`POST /renames/{id}/rename`) runs through `mado/changes.py`: one change at a time,
  a unit at a time, `GET /changes/{id}` saying how far it's got and which picture it's on, Stop after
  the one it's on. Each unit, under History's `MOVES` and the library's `CHANGING`:
  1. **Checked**: its record still where the review showed it, its file there, its size and time as
     they were, its drive connected, not waiting in the queue, not open in another app (Windows'
     sharing rules, asked before anything moves), every new name free of files and of Mado's
     records (one set aside since, or gone, keeps its name). One that fails is left with
     a sentence saying what Mado did; a drive found away, or a folder Windows won't let Mado change,
     leaves the rest there at once, with the same sentence, nothing tried.
  2. **Its History lines written**, one a picture, each saying its files are `moving`.
  3. **Its files renamed together** (pictures, then sidecars): all of them, or none, those renamed
     before a refusal put back.
  4. **Its records following**, in one transaction: the picture's row (same number, new path and
     name), the History lines naming the file, what a watch folder took of it, the owner's own
     wallpaper should it be it; then the lines stop `moving`. Should the database refuse it, the
     unit is said as renamed but not yet noted, and its lines, still `moving`, are settled from the
     disk at the next scan.
- **The library follows.** A picture keeps its number, so everything Mado keeps by number stays its
  own: favourites, search's words and vectors, its prints, choices and "not the same" in duplicates
  (regrouped once the renaming ends, so the review sets aside by the new names), the studio's
  pictures. History's lines follow the file: a made picture is still taken away, an original's
  family still found (duplicates never group a picture with one made from it), a picture kept from
  its duplicates still named; a renamed line keeps its own (a picture's names are put back newest
  first). The caches keyed by a picture's path (the edits' masks, depth, restoring's mask) are made
  again when next needed, as when the cache is emptied: a picture with work waiting in the queue
  is never renamed, so nothing waits on them. A scan holds `CHANGING` while it lists a folder and
  records what's there, and the read stage looks up each picture's path as it comes to it, so a
  scan never sees a renamed file before its record follows: never one picture gone and another
  found.
- **Mado closing halfway.** A clean stop finishes the unit it's on; the change says it was cut
  short. A crash or a power cut between a file's move and its record leaves a line still `moving`:
  as the engine starts, and before every scan, `history.settle` looks at the disk. A unit whose
  picture went is finished (its sidecars following where their names are free, its record
  following, its line keeping exactly the files that went); one whose picture didn't is forgotten,
  any sidecar that went coming back. A put back likewise. One on a drive that isn't connected
  waits for it. What's done is in History, and the rest was never touched.

## History

A renaming is one line ("Renamed 1,284 pictures by date taken", "In 12 folders", "2 kept their
names"), cut short or stopped said so, with Put back for all of it; under it, when asked, the
sentence for each picture it left as it was (kept with the change, `changes.left`, so it's still
there once the review and the engine that ran it are gone), then each picture's line ("Renamed
IMG_4821.JPG", "It's 2026-11-14 18.42.07.jpg now, with the file beside it"), 30 at a time, each
picture's thumbnail fetched as it nears, with its own Put back. A camera's RAW and its JPEG are one
line ("Renamed IMG_4821.CR3 and IMG_4821.JPG") and go back together, as they were renamed: all or
none, so a pair is never split (a whole renaming put back goes a unit at a time too).

Putting a name back checks first too: the drive connected, the picture where its line says
(renamed again since: that's put back first) and the same picture (the file itself, by its size and
last-written time as it was renamed, kept on the line; else, as an app may have written it since,
its record's number, `picture_id`, found before the rename: a file that took the new name since is
another), not waiting in the queue, not open in another app, and every old name free, its
sidecars' too. A picture set aside and put back since, or one whose folder left the library and
came back, is still known by its file. A file that has taken an old name since is never written
over: the line stays, saying which file to move. A record still keeping an old name is another
picture's: one gone is forgotten as the name goes back (its file isn't there), one set aside
waiting to come back keeps the line where it is. There's no "rename again": the review lists the
picture again. Clearing History never forgets a line whose files are moving, and a scan never
records the files of a line still moving as new pictures, nor their records as gone: they wait to
be settled.

## Watch folders and recipes

A watch folder never renames what arrives in it, and renaming isn't a recipe's step: arrivals come
from a phone or a card while the app copying them may still track them by name (one that copies
"what's new" would copy a renamed picture again), and a standing choice to rename unseen pictures
is what the ground rule says no to. What a watch folder took follows a picture the owner renames,
so it isn't taken again as newly arrived.

## The small things

| What | What Mado does |
| --- | --- |
| A picture with no date taken | Keeps its name; "Name them by their files' times" names them by the file's time, marked as a guess |
| Two cameras' shots of one second | Numbered in the order taken (offsets, sub-seconds, else old names), the row naming both cameras |
| A name taken by a file that isn't a picture | The next number, the row naming the file that holds the name |
| A picture open in another app while it's renamed | Left with "… is open in another app, so Mado left it as it is"; the rest go on |
| A drive unplugged halfway | The picture it's on is left (or settled once the drive is back, if Windows was halfway), and the rest on that drive at once, "… isn't connected" |
| A folder Mado can't write to | "Windows doesn't let Mado change names in …", the rest there left at once |
| A RAW with its JPEG, and sidecars | One name, each its own extension; sidecars by name or whole name go with them |
| A path too long for Windows | Keeps its name, said |
| A picture renamed outside Mado while the review is open | "… isn't there any more: it was renamed, moved or deleted since the review opened" |
| Putting back after another file took the old name | "A file named … is there now", nothing moved, the line kept to put back later |
| A name Mado's records keep for a picture set aside | Never proposed; one that took it since the review is left, "Mado keeps the name … for a picture that was there" |
| A RAW whose JPEG isn't read yet | Both wait (the one read "waits for the picture it shares its name with"), and rename together once read |
| A RAW's JPEG deleted, then the RAW edited (an XMP) | The XMP goes with the RAW: sidecars go by the pictures there, Mado's records of gone ones only keeping their names taken |
| Putting back one of a RAW and its JPEG | Both go back, as one line; if either can't, neither does, and the line says why |
| A scan ending while a review is made | The review is kept; what it was made from is let go for the next |

## Measured

On the owner's PC (i5-9600K, the library and the pictures on its SSD), 2026-11-29, with made-up
pictures (tiny JPEGs written with a date taken, a tenth of the seconds shared by a burst of three
with sub-seconds, every twentieth a RAW beside its JPEG with an XMP), through Mado's own code
(`Renames`, `Changes`, `history.undo_change`) and History holding 20,000 other lines:

| What | Time |
| --- | --- |
| Proposing names for 10,501 pictures in 21 folders (10,001 rows, the RAWs with their JPEGs): gathered from the database and the folders, and named | 2.2 s (2.21, 2.27, 2.23) |
| The same review in another pattern (from what was gathered) | 1.1 s |
| Renaming 1,052 pictures and their 50 XMPs, each checked first, its History line written, its files renamed, its records following | 6.3 s: 6 ms a picture |
| Of that, the records following (the picture's row and the History lines naming it) | 0.13 s: 0.12 ms a picture |
| The scan the watcher starts after | 0.9 s, nothing found new or gone |
| Putting all 1,052 names back from History (each checked first) | 6.4 s: 6 ms a picture |

So a review of a large library opens in a couple of seconds, and renaming goes at about 10,000
pictures a minute on a local drive: most of a picture's time is Windows' own (checking the file
isn't open elsewhere, the renames). A drive over USB or a network is slower by what its renames
take.

## Gotchas

- Renamed lines' paths are History's own (original, result); a renamed line is never followed by
  another rename, so `_not_there` can tell "renamed again since" from "moved outside Mado".
- `CHANGING` is taken after History's `MOVES`, never before it; the scan takes `CHANGING` alone.
- `pictures.path` is unique: a record must follow its file before anything lists the folder, which
  is why the walk holds the lock from listing a folder to committing what it recorded.
- The changes table's kinds include `delete` and `shrink`, so the pieces to come need no migration
  for it; their lines' kinds are their own.
- History keeps whole seconds and the scan's `found_at` doesn't: a put back compares the record's
  time cut to its second, or a picture found in the rename's own second would look new.
- A put back of a whole renaming (and History's page) works in one request: about 6 s for 1,000
  pictures (see Measured), so a minute for 10,000, the window waiting on it.
