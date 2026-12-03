# Shrinking the library

How Mado makes pictures smaller files that look the same, or are exactly the same, to give the
owner room back without losing anything they'd see: proposed first and reviewed, each new file
checked before its original moves into quarantine for 30 days, History putting each original
back. It's the third checked change, on renaming's runner ([renaming.md](renaming.md)). No board
draws it; it's drawn in the renaming review's patterns.

| File | Does |
| --- | --- |
| `mado/core/shrinking.py` | Pure: what each picture becomes or why it stays, its new name, worth it, the estimate's rates, how close an AVIF's pixels are, the facts a new file kept, what a file's parts say, the words |
| `mado/shrinking.py` | The review (the pictures picked, as the scan read them), its estimate on a thread of its own, making a new file in memory, writing and checking it, shrinking a unit under History's `MOVES` and the library's `CHANGING` |
| `mado/jpegxl.py` | libjxl's DLL: a JPEG made into a JPEG XL and back, byte for byte; Pillow reading a JPEG XL as the JPEG inside it ([jpegxl.md](jpegxl.md)) |
| `mado/history.py` | `shrunk` lines, written before the new file is; putting the original back (`_put_shrunk_back`); `settle` |
| `mado/library.py` | `follow_shrunk`: the picture's record following its new file, by its number, with what search and duplicates read of it |
| `mado/changes.py` | The runner: one change at a time, progress, Pause and Stop after the picture it's on, cut short by Mado closing |
| `mado/api/shrinks.py` | `POST /shrinks` (the review), `GET /shrinks/{id}` (its estimate as it comes), `POST /shrinks/{id}/shrink` (202) |
| `app/src/features/shrink/` | The review (`shrink-page.tsx`), its folders, what stays, libjxl on its way |

## How a picture shrinks

| A picture | Exact (the default) | Smaller |
| --- | --- | --- |
| JPEG | JPEG XL, keeping every bit: the very JPEG rebuilds from it, byte for byte | AVIF at quality 85, its JPEG's own chroma, measured to look the same |
| PNG, TIFF, BMP | WebP, lossless: exactly its pixels | the same |
| An HDR photo (a JPEG with a gain map) | JPEG XL: its gain map kept bit for bit, as the rest is | stays as it is |
| Camera RAW, HEIC, AVIF, WebP, JPEG XL, GIF, anything else | stays as it is | stays as it is |

- **Exact is the default** because it can't lose anything: what comes back is the very JPEG, and
  the check proves it before the original moves. It frees a sixth to a third (14 to 18% of JPEGs
  saved with optimised tables, 26 to 41% of ones saved with a camera's standard tables at 85 to
  98, below), quickly. Its cost is where the files open: Windows' Photos needs Microsoft's free
  JPEG XL Image Extension, and Edge, Chrome and most phones don't show JPEG XL yet. The review
  says so plainly, beside the choice.
- **Smaller** is offered because it frees far more where a camera saved its JPEGs generously: a
  half to four fifths of a JPEG saved at 92 to 98. But it isn't exact (a second generation of
  compression), so it's the owner's choice, and each AVIF is checked against its JPEG's pixels.
  AVIF opens nearly everywhere: Photos (with the AV1 Video Extension Windows 11 usually has),
  Edge, Chrome, Firefox, iPhones, Android. Quality 85 kept every made-up JPEG at 41.8 to 48.0 dB
  (PSNR over all three channels), and the check asks 40 dB; 80 saved a little more and came as
  close as 40.8, too near the line. A JPEG saved at 75 to 85 often gains too little to be worth it
  and stays, said.
- **Lossless pictures stay lossless.** A PNG may be a screenshot or a drawing, where any loss
  shows, so either way it becomes a lossless WebP: exactly its pixels (`exact`, so what its
  see-through parts hide is kept too), 30% smaller for a made-up photo saved as PNG, 92% for a
  drawing. WebP was chosen over AVIF lossless (bigger for photos, and Pillow's AVIF writer has no
  lossless mode) and JPEG XL lossless (smaller still, but it would need libjxl's pixel encoder and
  a reader for files that hold no JPEG, and WebP opens everywhere, Mado's window included). WebP
  holds 16,383 pixels a side at most, and 8 bits a colour: a 16-bit PNG stays as it is.
- **What stays, and why**: camera RAW (the camera's own data, which Mado never writes over), HEIC
  (a phone's own, small already, and no HEVC encoder Mado may ship), a picture already AVIF, WebP
  or JPEG XL, a GIF (often animated, with little to gain), an animated picture, an HDR photo under
  Smaller (an AVIF would make its gain map again at its own quality, and how its HDR rendition
  looks isn't something Mado can measure), a picture past 100 megapixels under Smaller or as a
  WebP (the check decodes it whole), a picture whose new name another picture there has or takes
  first (see "The name"), and any picture the new file wouldn't make at least a tenth, and 16 KB,
  smaller. A WebP and an AVIF keep a picture's EXIF, XMP and colour profile and nothing else, so
  what holds more stays, as Pillow would read past it unseen:
  - a 16-bit PNG or TIFF (Pillow reads a 48-bit TIFF as 8 bits a colour, so its bits a sample,
    tag 258, are read from the file);
  - a PNG with words from the app that made it, a chunk a WebP can't keep (a provenance claim's
    `caBX`, anything not on the list of those a WebP keeps or needs nothing of), or its own gamma or
    primaries without a profile or sRGB said;
  - a TIFF with a tag a WebP can't keep (Photoshop's layers and paths, IPTC: any tag off the list
    of its layout, words, EXIF, GPS, profile and XMP);
  - a picture with a grey colour profile (a WebP's and an AVIF's colours can't take one);
  - under Smaller, a JPEG holding anything besides its picture, EXIF, XMP and profile: a comment,
    IPTC, extended XMP (a depth map), a second picture (MPF), another app's segment, CMYK colours,
    or data after its end (a motion photo's video). Exact keeps all of it, byte for byte.
- **The name**: the same name before the extension, the new format's after it (`IMG_4821.JPG`
  becomes `IMG_4821.jxl`), so a camera's RAW and its JPEG still share one, and a sidecar named
  after the name before the extension (`IMG_4821.xmp`) still matches. A sidecar named after the
  whole name (`IMG_4821.JPG.xmp`, darktable's way) is renamed with it (`IMG_4821.jxl.xmp`), and back
  when it's put back. A file with the new name already (or a name Mado's records keep) leaves the
  picture as it is: never "(2)", a copy's mark. The review sees it where the records say so: a
  picture before it, by their paths, heading for the same name (`IMG_1.JPEG` and `IMG_1.JPG` both
  become `IMG_1.jxl`, and `IMG_1.JPEG` shrinks), or a record keeping the new name, of another
  picture there (picked or not) or one deleted and waiting in quarantine to come back. It lists
  such a picture among what stays, "Another picture has the same new name, beside it or deleted
  and waiting in quarantine", names told apart as Windows tells them, whatever their case
  (`core/shrinking.py`'s `fates`), so Shrink's count is exact. It lists no folder (a big
  library's review would wait on every folder of a slow drive), so a file that isn't a picture
  Mado records (a sidecar left behind with the new file's sidecar's name, a new file left on its
  way) is found as the picture shrinks, and said then, as is a name taken after the review.

## Kept

- **Exact keeps everything**: the rebuilt JPEG is the original, byte for byte, so its EXIF (the
  date taken, the camera, the place, the turn), XMP, colour profile, gain map and every other part
  are kept, and Mado reads them from it. Saved as it is in JPEG, the very JPEG comes back
  ([jpegxl.md](jpegxl.md)).
- **Smaller and WebP keep** the EXIF (an AVIF's turn as `irot` and `imir`, which Windows and every
  browser follow; Pillow reads it back as EXIF's orientation), the XMP and the colour profile.
- **The file's times**: the new file takes the original's last-written, last-read and created
  times (the last through Windows' `SetFileTime`), so the Library's order, a scan and File
  Explorer see it where the original was.

## Proposed, checked, applied

- **Asked for** from the Library, as renaming is, so it still reads simply: a folder's ⋮ (Shrink
  pictures…, the folders in it too), All pictures' own ⋮ (Shrink the library…) and the ticked bar
  (Shrink…). Never while a search narrows the Library (tick the pictures instead). The review is
  `/shrink`, the Library's place lit.
- **The review** has both ways at once, so choosing Exact or Smaller changes nothing but what's
  shown: per folder, how many shrink and into what, what they hold, and about what they'd free;
  what stays as it is, a line a reason, the names when asked; what opens the new files. The one
  primary action names what happens ("Shrink 1,932 pictures, freeing about 1.5 GB"); a tick leaves
  a folder out. The choices (the way, the folders left out) are one plain value for the shared
  Undo. Exact waits for libjxl, fetched as the review opens, its progress shown.
- **The estimate**: each kind of picture (its format and what it becomes) sampled, six spread
  across it, each shrunk in memory (nothing written), 20 s a kind at most; JPEG XL and WebP by the
  share of its size a picture keeps, AVIF by the bytes a pixel its file takes (its size follows the
  picture, not its JPEG's quality, so a JPEG saved at 75 is reckoned as staying). The way asked for
  first, JPEG XL's last once libjxl is here, so Smaller's estimate never waits for it. The review
  says it's an estimate and from how many pictures.
- **Shrinking** (`POST /shrinks/{id}/shrink`) a picture at a time on the runner, each:
  1. **Checked**: its drive connected, its record where the review showed it with its size and
     time, its file the same, not waiting in the queue, not open in another app, the new name free
     (of files and of Mado's records), its sidecars' new names too.
  2. **Made** in memory from the file's bytes (a JPEG XL by libjxl, an AVIF or WebP by Pillow),
     then whether it's worth it, then whether its drive has room for it beside the original, 64 MB
     to spare (the original moves into quarantine on the same drive, so the room comes back only
     at the clear-out).
  3. Under History's `MOVES`: checked again, its **History line written** (`shrunk`, `moving`), the
     new file **written** beside it as `IMG_4821.jxl.mado-shrinking` (no picture extension, so
     nothing reads it meanwhile) and flushed to the disk (fsync: not only in Windows' memory, so a
     power cut can't leave a checked file that never reached the disk) with the original's times,
     then **checked**: a JPEG XL rebuilds the very JPEG; a WebP's pixels, upright and with their
     see-through channel, are exactly the original's, every one; an AVIF's are within 40 dB; its
     shown size, date taken, camera, place, colour profile and gain map are the original's. A check
     that fails deletes that new file (Mado's own, and nothing else) and forgets the line; one that
     passes notes the new file's size and time on the line.
  4. Under the library's `CHANGING` too: the original into its drive's quarantine and the new file
     to its name, its sidecars renamed, **as one** (`moves.move_together`, all or none), then its
     **record following** in one transaction: the same number, so favourites, History, search's
     words and vectors, prints for duplicates, edits, choices and captions stay its own; its path,
     name, size, time and format the new file's. What search read of it is kept for the new file
     (`Search.follow`), and its captions say they're of it (Mado's isn't written again, the owner's
     words aren't said to be from before it changed), and so are the faces people read of it: it
     looks the same.
- **Pause** waits after the picture it's on till Go on (from the review, whichever way it was
  opened); **Stop** ends after it. Mado closing stops after the picture it's on and says the change
  was cut short: what's done is in History, the rest untouched. A crash or power cut leaves a line
  `moving`, settled by what's on the disk as the engine starts and before each scan, each file
  known by its size and time as the line noted it: the original in quarantine and the new file the
  one written and checked (in place, or under its name on the way), the new file takes its place
  and the record follows; anything else (the original still in place, a new file not the one
  checked), the original comes back and Mado's own new file on its way goes, the line forgotten.
  A move that can't be made now (a file in use) waits for the next time: settling never stops the
  engine starting or a scan.

## History

A shrinking is one line ("Shrank 1,932 pictures, freeing 1.5 GB", "Their originals are in
quarantine on D: until 1 Jan: the space comes back then"), cut short or stopped said so, with Put
back for all of it; each picture's own line ("Shrank IMG_4821.JPG", "It's IMG_4821.jxl now, 812 KB
smaller; the original is in quarantine on D: until 1 Jan") with its own Put back. A picture shrinks
alone (a RAW stays as it is), so it goes back alone.

Putting back checks first, as renaming's put back does (its drive, the original waiting in
quarantine, its place free and no record of another picture keeping that name, the new file not
waiting in the queue, the sidecars' old names free), never writes over a file that took the
original's place since, and is all or none. Where the new file goes in quarantine is written on the
line before anything moves (`result_aside`), so a put back a stop cut short is finished by
`settle`; its line is undone before the lines naming the file follow it back, so it keeps naming
the new file. The new file goes into quarantine in its place (kept 30 days, as anything set aside;
nothing is deleted) while it's still the file Mado wrote, by its size and time; the record goes
back to the original, by its number. A new file changed since (another app wrote to it) stays
beside the original, keeping the record, and the original comes back as a picture of its own,
found by a scan; the line says so. A new file gone since: the original comes back by itself. There's
no "shrink again": the review lists the picture again.

## The room

Shrinking doesn't free room at once: the originals wait in quarantine on their drive for 30 days,
so for a while the drive holds both. The review, the done note and History say the space comes
back once the quarantine is cleared; Settings › Your data's "Empty now…" (asked twice) clears it
sooner, its card counting "originals of pictures Mado shrank".

## The small things

| What | What Mado does |
| --- | --- |
| Exact before libjxl is here | Fetched as the review opens, its progress shown, Shrink waiting; offline or failed, Try again |
| A picture that wouldn't get smaller | Left, "as JPEG XL it would be 3.9 MB against 4.2 MB, not enough smaller to be worth it" |
| A check that fails | Mado's own new file deleted, the original as it was, "The new file didn't pass Mado's check (…), so Mado deleted it and left … as it is" |
| A picture open in another app | Left, "… is open in another app, so Mado left it as it is. Close it there, then shrink it again" |
| A drive unplugged halfway | The picture it's on is left (or settled once the drive is back, if Windows was halfway), and the rest on that drive at once |
| Not enough room for the new file | That picture and the rest on its drive left, saying the originals in quarantine take room till they're cleared, and that emptying the drive's quarantine makes room sooner |
| An HDR photo | Exact keeps it whole, gain map and all; Smaller leaves it, said in the review |
| A RAW with its JPEG | The JPEG shrinks to the same name before the extension; the RAW stays; they still pair |
| A huge picture | Exact takes any size; Smaller and WebP leave one past 100 megapixels (and WebP one past 16,383 pixels a side) |
| A picture changed while the batch waited | Left, "… changed since you chose to shrink it": its size and time are checked twice, before it's made and before its line is written |
| Putting back after the shrunk file was edited elsewhere | The original back; the edited file stays beside it, the line saying so |
| A sidecar named after the picture's whole name | Renamed with it, and back |
| Two pictures heading for one new name (`IMG_1.JPG` and `IMG_1.JPEG`), or one whose new name another picture's record keeps (a JPEG XL not ticked, or deleted and waiting in quarantine) | The review shrinks the first by its path and lists the other among what stays, saying why, so Shrink's count is exact |
| Mado closing halfway | Cut short after the picture it's on; a stop between files settled by the disk |
| A power cut after a check | The new file was flushed to the disk before it was checked; `settle` takes a new file only by the size and time its line noted |
| A 16-bit TIFF, or one with Photoshop's layers | Left, saying why: Pillow would read it as 8 bits, and a WebP keeps no layers |
| A phone's motion photo (its video after the JPEG) under Smaller | Left, saying Exact keeps it; Exact does, byte for byte |
| A paused shrinking, the review left and opened again | Still Paused there, with Go on and Stop |

## Measured

On the owner's PC (i5-9600K, the pictures on its SSD), 2026-12-02, through Mado's own code
(`shrinking.make` and `shrinking.check`, the median of three at 12 MP, one at 48 MP), on made-up
scenes (`tests/drawn.py`'s `scene`, a camera's grain of 1.5) saved by Pillow with its standard
tables (as cameras write them), 4:2:0 under 95 and 4:4:4 from 95, with EXIF:

| At 12 MP | Before | Exact (JPEG XL) | Its time, its check | Smaller (AVIF 85) | Its time, its check |
| --- | --- | --- | --- | --- | --- |
| JPEG at 75 | 0.30 MB | 58% smaller | 0.10 s, 0.10 s | 23% | 0.73 s, 0.48 s |
| JPEG at 85 | 0.59 MB | 40% | 0.13 s, 0.11 s | 32% | 0.58 s, 0.48 s |
| JPEG at 92 | 1.15 MB | 32% | 0.18 s, 0.16 s | 52% | 0.59 s, 0.50 s |
| JPEG at 98 | 3.86 MB | 26% | 0.42 s, 0.44 s | 82% | 0.75 s, 0.52 s |
| HDR photo (Ultra HDR JPEG at 92) | 1.34 MB | 39%, gain map kept | 0.24 s, 0.24 s | stays | |

| Lossless, as WebP | Before | Smaller by | Its time, its check |
| --- | --- | --- | --- |
| A photo saved as PNG, 12 MP | 6.7 MB | 34% | 6.0 s, 0.52 s |
| A drawing saved as PNG, 12 MP | 46 KB | 92% | 0.18 s, 0.27 s |
| A photo saved as PNG, 48 MP | 26.8 MB | 34% | 22 s, 1.9 s |

At 48 MP everything takes about four times as long as at 12 MP: Exact 0.40 to 1.7 s and its check
as long, Smaller 2.4 to 3.2 s and its check 2.3 to 2.4 s, the HDR photo 0.85 s; the savings are the
same. The same JPEGs saved with optimised tables (`optimize=True`, as many apps save) gave Exact 14
to 18%: its gain is mostly the entropy coding a JPEG left on the table, so a camera's JPEG gains
most. Made-up scenes are smoother than most photos, so a real library's figures are likely a little
lower: libjxl's own figure for photos is about a fifth. A PNG photo is slow as WebP (method 4;
method 6 was no smaller): PNGs are mostly screenshots and drawings, which are quick.

A batch through the engine's API, as the owner would run it: 1,000 made-up JPEGs (1600 × 1200,
quality 90, 171 MB) in one folder, the quarantine on the same drive:

| Step | Time |
| --- | --- |
| The review (both ways) | 0.19 s |
| Its estimate, both ways (54 MB, within 1% of what shrinking freed) | 0.76 s |
| Shrinking all 1,000 exactly, each checked, its line written and its record following | 90 s: 90 ms a picture |
| Freed (once the originals leave quarantine) | 54 MB, 32% |
| History's page after | 0.11 s |
| Putting all 1,000 back | 10 s: every original back, the new files in quarantine |

The review of a made-up library of 20,000 picture records in 20 folders (2026-12-03, under the
shared measuring lock, `shrinking.gather` and both ways' choices, medians of seven): 0.68 s, where
it took 0.45 s before it saw new names taken; 0.14 s of it is looking for them in the records
(every record's path read once), the rest working out each picture's new name both ways.

## Gotchas

- `shrunk` lines keep the original's size and time in `size`, `modified` (its record comes back
  as it was) and the new file's in `result_size`, `result_modified` (put back takes it away only
  while it's that file); `bytes` is what the new file freed.
- After a put back, `aside` names the new file waiting in quarantine, so the clear-out takes it as
  it takes anything there; `note` says when the new file stayed instead.
- The scan leaves a line's files alone while it's `moving` (`library._moving` takes `shrunk` lines
  too), so a new file is never found as a picture of its own before its record follows.
- `history.MOVES` is held from the line to the record (the new file written and checked meanwhile),
  so `settle`, run before each scan, never settles a picture still being shrunk.
