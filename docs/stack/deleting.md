# Deleting pictures

How Mado deletes pictures: asked first, each picture checked, then set aside into its drive's
quarantine with the files beside it, the library forgetting it till History puts it back. Only
the 30-day clear-out, or the owner emptying a quarantine (asked twice), deletes anything for good.
It's the second checked change, on renaming's runner (see [renaming.md](renaming.md)). All of it
is Mado's own code: no new dependency. No board draws it; it's drawn in Graphite's patterns (a
card over the page, the duplicates review's Set aside, a note at the window's foot).

| File | Does |
| --- | --- |
| `mado/core/deleting.py` | Pure: what goes together (a picture with the files beside it, a RAW and its JPEG asked for together), the checks' sentences |
| `mado/deleting.py` | The plan the dialog asks from, kept in memory; deleting a unit at a time under History's `MOVES` and the library's `CHANGING` |
| `mado/changes.py` | The runner it shares with renaming: one change at a time, progress, Stop after the unit it's on, cut short by Mado closing |
| `mado/moves.py` | `move_together`: a unit's files moved as one, never over another, copied across when a library folder is a drive of its own mounted in a folder |
| `mado/history.py` | `deleting` (the lines, written before the files move), putting a unit back (`_put_deleted_back`), the library knowing it again (`_known_again`), `settle` |
| `mado/quarantine.py` | `place` (a free name in today's folder, none two files of a unit share), the clear-out and emptying taking a deleted picture's files beside it, `waiting` (what a drive's quarantine holds, by kind) |
| `mado/api/deleting.py` | `POST /deleting` (the plan), `POST /deleting/{id}` (deleting it, 202) |
| `app/src/features/deleting/` | The dialog that asks (`delete-dialog.tsx`), the change followed and the note with Undo (`deleting.tsx`) |

## Asking

The dialog sends each picture as it was shown (its number and version) and gets a plan:

- **What goes**: the pictures, what they hold with the files beside them, the first few shown, the
  drives whose quarantine they'd wait in.
- **The files beside them**: the sidecars renaming knows (`.xmp`, `.aae`, a Live Photo's `.mov`,
  `.pp3`, `.dop`, `core/renaming.py`'s `SIDECARS`), found the same way: one named after a
  picture's whole name (`IMG_4821.JPG.xmp`) is that picture's; one named after the name before the
  extension (`IMG_4821.xmp`) goes only when every picture of that name in the folder goes.
- **A camera's RAW and its JPEG** of one moment (one folder, one name before the extension, their
  clocks within 2 s or one without a clock) are two pictures, as the Library shows them. Deleting
  one asks about the other, unticked: "Also delete IMG_4821.CR3". Unticked it stays, with what they
  share. Ticked, or both asked for, they go and come back as one.
- **Favourites, the wallpaper, unsaved choices**: a favourite keeps its heart (it's kept by the
  picture's number, which comes back with it); one Mado's wallpaper on the desktop was made from
  stays on the desktop (the wallpaper is Mado's own PNG copy) and the daily change skips it while
  it's gone; a picture's page says what it chose and didn't save goes with it.
- **What stays, and why**: changed since it was shown (its version), pasted (Mado's own copy, let
  go by itself after a month), in a quarantine already, waiting in the queue, on a drive that isn't
  connected, in a folder Mado couldn't look in, not in the library any more.

The plan is kept in memory (the last four, let go when a deleting ends), so what's deleted is what
the dialog showed.

## Deleting

A unit at a time (a picture, or a RAW and its JPEG going together, with their sidecars), each under
`MOVES` then `CHANGING`, so a scan never sees a file gone whose record hasn't followed:

1. **Checked**: its drive connected; its record there, at the path shown, its size and time as
   shown, and its file the same; not in the queue; not open in another app (Windows' sharing rules,
   `quarantine.movable`), nor any file beside it. A drive found away, or a folder Windows won't let
   Mado move pictures out of, leaves the rest there at once.
2. **Placed**: each file a free name in today's folder of its drive's quarantine (`(2)` when one
   of that name was set aside today), never one another file of the unit took.
3. **Written down**: a `deleted` line for each picture, `moving` `forth`, naming where it waits and
   each file beside it (`sidecars`: its name, where it waits), its record's number and its size
   and time.
4. **Moved as one** (`move_together`): all or none; the lines go if nothing moved. The lines
   of a unit share its first line's number (`unit_id`), so it's put back, and settled, as it went.
5. **Forgotten**: in one transaction, its record's `gone_at` and the lines' `moving` cleared. The
   record stays, so its favourite, its History, search's words and vectors (kept while it waits:
   `Search._tidy`), its prints for duplicates and the edits' masks in the cache stay its own.

A picture from outside the library is deleted the same way: "Open in Mado" and Open with make
Mado a viewer for any picture, and the quarantine keeps it as safe as a library picture (its
record kept while its line waits, as `outside.forget` keeps any picture History still needs).

## Putting back

History's Put back (a picture, its unit with it) or Put back for a whole deleting, and the note's
Undo (the same, for the deleting just done): each line of the unit checked first (its drive there,
its picture waiting in quarantine, every place free, the picture's and each file's beside it), and
nothing goes back over a file that has taken a place since: "Another file named Harbour at
dusk.jpg is in its place now, so Mado left the one you deleted in quarantine." All or none. A
folder emptied and removed since is made again. The record comes back by its number, as it was,
when it's still the one deleted (gone, at that path, with that size and time); otherwise (its
folder taken out of the library and added again, say) a scan finds it. A line whose picture never
left (Mado stopped between the line and the move) is simply undone, but only when the file in its
place is that picture by its size and time: gone from quarantine with another file in its place,
it says it isn't in quarantine any more.

## A stop halfway

`settle`, as the engine starts and before each scan, settles each `deleted` line still `moving`
by what's on the disk: a picture in quarantine and not in its place has gone, and the files beside
it follow (where their places are free), the record forgotten; one still in its place didn't go,
what went comes back and its line is forgotten. A file in both places (a copy onto another drive
finished, its original not yet removed) loses the copy in quarantine first, the same size, and
only from a day's folder of a Mado quarantine. A RAW and its JPEG deleted together of which one
went go together. A put back likewise, the other way. A drive away waits for it.

## Deleting for good

Only two ways, both Mado's own quarantine alone (`quarantine.holds`: a day's folder of a `Mado
quarantine`), whatever its records say:

- the daily clear-out, after 30 days, taking a deleted picture's files beside it with it (a
  file that won't go keeps its line, so it's tried again the next day);
- Settings › Your data › Set aside, "Empty now…", asked twice: first what's in that drive's
  quarantine, kind by kind ("30 pictures you deleted", "12 duplicates and bursts set aside", "6
  originals made pictures replaced"), then "Delete 48 pictures for good?", saying it can't be
  undone. It sends the count it showed: more waiting there now (a deleting going on) answers 409
  and deletes nothing. History keeps a line saying it was emptied. The queue's "Empty D:'s
  quarantine first…" asks once more as before.

Both run under History's `MOVES` and skip lines still `moving`, so nothing is emptied out from
under a picture on its way in or out.

## Measured

On the owner's PC (i5-9600K), 2026-11-29, through the engine's own API, 1,000 made-up pictures
(640 × 480 JPEGs, 100 with an XMP beside them) in one folder, a quarantine in a temporary folder on
the same drive:

| Step | Time |
| --- | --- |
| Asking (the dialog's plan for 1,000) | 0.47 s |
| Deleting 1,000, with their 100 XMPs | 8.8 to 9.8 s (about 9 ms a picture) |
| History's page after | 0.08 s |
| Putting all 1,000 back | 6.4 s (6.4 ms a picture), every picture back under its own number |

The first build put a deleting back in 48 s: each picture looked up the whole deleting's lines to
find the pictures deleted with it. Now they're grouped once.

## Gotchas

- `deleted` lines keep `sidecars` as `[name, where it waits]`, where `renamed` lines keep names
  before and after; read them by the line's kind.
- A put back sets `aside` to NULL, so what waits in quarantine is never counted twice.
- Units are put back by `unit_id`, not by name: two pictures of one name deleted apart (a
  camera's counter gone round) go back apart.
- A file put at a deleted picture's path while it waits is taken by the next scan as that record
  (as for a duplicate set aside); putting back then says the place is taken.
