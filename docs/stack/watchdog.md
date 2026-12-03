# watchdog (noticing changes in the library's folders)

[watchdog](https://github.com/gorakhargosh/watchdog) 7.1 (Apache-2.0) tells Mado when a file in a
library folder is added, removed, renamed or written, the moment Windows knows
(`ReadDirectoryChangesW`), without walking the folders on a timer. Walking every few minutes would
keep sleeping disks awake; being told costs nothing.

## How Mado uses it

[mado/watch.py](../../engine/src/mado/watch.py) runs inside `mado serve` (`create_app(...,
watch=True)`; tests leave it off):

- **As Mado starts** it watches the folders first, then catches up: a scan of every library folder
  for whatever changed while Mado was closed, once setup is done and there are folders. Watching
  first means a picture that arrives as Windows starts (a phone syncing) is never between the two.
- **Watching**: one watchdog observer per library folder that's there (`recursive=True`). A folder
  added or taken out is followed at once (the API wakes the watcher), so a picture saved into a
  new folder straight away is noticed. Windows stops telling about a folder once it goes (deleted,
  or its drive unplugged), so its observer is dropped then; a new one starts when it's back, with
  a scan of all of that folder for what changed meanwhile.
- **Where it happened**: each change says where a scan should look (`Scope`): a picture added,
  gone, changed or renamed, the folder it's in (not the folders inside it); a folder added, gone
  or renamed, all of it, where it was and where it went; what Windows couldn't tell (its buffer
  overflowed, watchdog's `EventsLostEvent`), all of the library folder. Something written inside a
  folder doesn't count: the files tell for themselves. Nor do the events watchdog makes up for
  each file of a folder renamed or moved in (`is_synthetic`): the folder's own event covers all
  of it, and a folder of a thousand pictures would otherwise be a thousand places to narrow down.
  The scan looks only there (`Scanner.request(scopes)`, narrowed by `core.library.narrowed`, in
  one pass), never through a link or a junction (as a whole scan never follows one), and sees to
  what it didn't find once it has looked everywhere it was asked, so a picture moved from one
  folder to another is matched to itself (below). A folder it can't look in (no permission, a
  network drive away a moment) leaves its pictures as they were, as a whole scan does.
- **What Windows is asked to tell of** (`TOLD`): names, sizes and times written, and when a file was
  made. Not a file's last access, attributes or permissions: reading a picture in another app,
  or Mado reading it, would otherwise look like a change (this PC updates last-access times).
  watchdog calls a write whose time was set back (how a copy in File Explorer ends, the copy
  given its original's time) `attrib`: that counts as a change, as a write does.
- **When a scan starts**: once the changes have been quiet for half a second (`QUIET`), the watcher
  waking exactly then rather than at its next look round; changes asked for while a scan runs are
  scanned straight after it. A picture another app is still writing (a card's pictures copying, a
  big file over the network) isn't read half there: the scan asks Windows whether anyone has the
  file open to write (`moves.being_written`: it opens the file to read, letting others read,
  rename or delete it but not write, so an app saving by putting a new file in its place is never
  stopped by Mado's asking), leaves it as it was if so, and looks at the file
  again every second (opening it, not scanning), scanning its folder once it's written, or taking
  it as it is if it's still being written two minutes on. Without that, a scan read such a picture
  with its folder's listing saying its size was 0, and listed it as one that won't open till a
  later scan read it again. Only a file made or changed in the last hour, or empty so far, is
  asked about (`WRITING_WITHIN`): asking opens the file (160 µs each on this PC's SSD, 3.1 s for
  20,000 pictures, and a round trip each on a network drive), and a scan that finds a library new
  would otherwise open every picture in it once more.
- **After a scan**: the window is told when it changed what the library holds (`mado/feed.py`),
  and what follows a scan (duplicates found again, readers tried again, hearts following moves)
  runs only after one that found, changed, moved or read something, or looked through every folder
  (Scan now, Mado starting): scans of where something changed come with every change now. A scan
  still going after a second is told of too (`SHOWN_AFTER`), so one the engine started by itself
  (a folder back, a big one moved in) shows as it finds rather than once it's done.
- **watchdog's own gathering** (`GATHER`): watchdog holds what Windows tells for its observer's
  timeout before passing it on. Its default, a second, would be most of the time a change takes to
  show; Mado's observers gather for a tenth of a second (heard in 103 ms, at most 132, measured;
  four idle observers cost 0.16% of one core, against nothing at a second).
- **Pictures from outside the library on screen**: their folders are watched too (`show`, from a
  picture's page and from Many at once), not the folders inside them, a few at most (`SHOWN_MOST`,
  the latest shown first), and only while they're shown (asked again within `SHOWN_FOR`, ten
  minutes; the window asks every five while it shows one). A change to one of those pictures
  (not another file there: a download coming in) tells every screen (`mado/feed.py`) a fifth of a
  second after it goes quiet. Never a folder in the library (watched already) nor Mado's own.

It looks around every 15 seconds besides. Anything that goes wrong in one look is logged, and the
next look carries on.

## A picture moved or renamed

A move or a rename in File Explorer is one picture gone and one found in the same scan. Before
anything is marked gone, `library.settle` matches what the scan found new to what it didn't find
(`core.library.moves`): by the size and the file's time to the nanosecond, which a move or a rename
keeps, and the name when only the folder changed; one to one, copies sharing a size and a time told
apart by their names or not at all. A copy leaves its original where it is, so it's never among
those gone. The record then follows its file as Mado's own renames make it follow (`follow_file`,
`follow_lines`, with its library folder, the folders between and a picture waiting in the queue):
the same number, so everything that's its own stays, and nothing about it is read or made again.
The halves of a move can fall in two scans (the second of two quick moves coming while the first's
scan runs, or a move while Mado's scan at start goes on), so a scan also matches what the scans of
the last minute found gone, and the records they made for files new to the library (`LATELY`); a
picture gone longer ago than that stays gone, and a file like it that turns up later is new. A
record found before the picture gone was last seen, or by the very scan that first found it, is
never its other half: the two were there side by side then, two files however alike (copies, a
camera's uncompressed frames of one second, or pictures written in the same tick, the same size:
two of the tests' made-up pictures were, on GitHub's runner, and the first build of this took one
for the other). A file copied in and moved during the scan that first finds it is gone and new,
then: a record that new holds nothing of the owner's.

## Measured

On the owner's PC, with a made-up library of 20,000 small JPEGs in 192 folders, the engine run from
source with no background care, through the API as the window asks it; each change three times,
from the moment it's made to the API answering with it (asked every 50 ms), and to a window that
asks as Mado's does having it, starting its own asking at a random moment:

| Change | Before: API | Before: window | After: API | After: window |
| --- | --- | --- | --- | --- |
| A picture added | 8.60 s (8.64 at worst) | 8.73 s (9.58) | 0.79 s (0.81) | 0.78 s (1.71) |
| A picture deleted | 8.54 s (8.54) | 9.19 s (9.43) | 0.67 s (0.83) | 1.37 s (1.42) |
| A picture renamed | 8.56 s (8.63) | 8.82 s (9.38) | 0.71 s (0.72) | 1.09 s (1.49) |
| A picture moved to another folder | 8.65 s (8.66) | 9.50 s (9.51) | 0.83 s (0.87) | 1.19 s (1.20) |
| A picture edited | 8.59 s (8.61) | 9.00 s (9.01) | 0.78 s (0.79) | 1.42 s (1.70) |
| A folder of 3 added | 8.60 s (8.68) | 8.78 s (9.10) | 0.86 s (0.90) | 1.47 s (1.54) |
| A folder of 105 renamed | 9.48 s (9.51) | 10.20 s (10.50) | 0.84 s (0.93) | 1.22 s (1.56) |
| A folder deleted | 8.59 s (8.65) | 9.37 s (9.41) | 0.78 s (0.79) | 1.00 s (1.01) |

Before, a change waited for watchdog's second, five quiet seconds, the watcher's next look a second
at a time, then a scan of the whole library (2.5 s with nothing changed, 3.5 to 3.9 s as Mado
starts, the same after); and the window heard of it by asking for the latest scan every three
seconds. After, a scan of just where it happened takes 0.10 to 0.29 s (the folder of 105 renamed,
every picture matched to itself, the longest), and the window asks the engine's change count every
second. A renamed picture, or the 105 in the folder renamed, came back as new records before; after,
each kept its number. A picture from outside the library on screen: renamed, edited or deleted, the
engine tells in 0.33 s and its page asked then has it at 0.35 s (before, only once it was opened
again).

## Notes

- Windows takes a moment after an observer starts before it reports changes; the catch-up scan at
  start covers anything that happens in that moment.
- A file write raises "created" and then "modified": both count as the same change, and the quiet
  period runs from the last one.
- A folder moved out of a watched folder, or deleted, comes as a "deleted" event that says it's a
  file (the folder is gone, so Windows can't tell); Mado asks its database whether it held
  pictures there. A picture moved from one folder to another within a library folder comes as one
  gone and one created; a folder renamed as one moved, with each picture in it moved too.
- watchdog 7 closes a folder's handle once, in the thread that reads the folder, whether the
  folder goes or the observer is stopped. watchdog 6 closed it twice, and by the second time
  Windows could have given that number to another file (the database's): in Kura, closing it
  crashed the engine. `tests/test_watch.py` checks the handle is closed once.
- PyInstaller bundles watchdog without help; `tests/test_cli.py` (with `MADO_ENGINE_EXE`) starts
  the bundled engine, which imports it.
