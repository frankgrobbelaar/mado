# People (faces found and grouped, on this PC alone)

How Mado finds the faces in the library's pictures, puts each person's together, and lets the owner
name them, see their pictures and find them by name: all on the PC, once the owner says yes. No
face, crop, number or name is uploaded, synced or shared, and nothing is looked up online. No board
draws people: the People place is drawn in the Library's patterns (its places, its grid, the
dashed panel an empty place has), a person's page is the Library's grid, and the cards are
Mado's own.

| File | Does |
| --- | --- |
| `mado/core/faces.py` | Pure: YuNet's input and its answer decoded, overlapping finds taken as one, a picture looked at twice and the finds joined, a face laid on SFace's template (Umeyama's similarity), SFace's input, which faces can be read, the square a face is shown in. Ported from OpenCV's FaceDetectorYN and FaceRecognizerSF (Apache-2.0, `LICENSE-OpenCV.txt` beside it); no OpenCV |
| `mado/core/people.py` | Pure: faces found again in a changed picture matched by their boxes, new faces placed (grouping), who the People page shows, a person's name in a search |
| `mado/faces.py` | YuNet and SFace on the processor, two threads |
| `mado/people.py` | Reading (by search's background reader), what's kept, grouping's copy in memory, what the owner says, following a picture moved, tidying, Forget the faces |
| `mado/api/people.py` | `/people`, `/people/state`, `/people/{id}/…`, `/faces/{id}/…`, `/pictures/{id}/faces` (see [architecture.md](../architecture.md#the-engines-api)) |
| `app/src/features/people/` | The People place, a person's top, who's in a picture, the name field |
| `app/src/features/settings/people-panel.tsx` | Settings › General › People: the switch, how far reading has got, Forget the faces |

## The models

| Model | For | File | Licence | Where it runs |
| --- | --- | --- | --- | --- |
| YuNet 2026may | Finds each face, its box and five points (eyes, nose tip, mouth's corners), at any size | `face-detection-yunet-2026may.onnx`, 0.2 MB | MIT (Shiqi Yu) | the processor |
| SFace 2021dec | Reads a face laid on its 112 × 112 template into 128 numbers | `face-recognition-sface-2021dec.onnx`, 39 MB | Apache-2.0 | the processor |

Both are OpenCV Zoo's own files, byte for byte (at `48b10fa`), in Mado's `models-4` release with
their licences (`LICENSE-YuNet.txt`, whose copyright line has its author's address: his notice,
kept as he wrote it; `LICENSE-SFace.txt`), listed in `downloads.json` with their sizes and
SHA-256s. They're fetched the first time the owner turns people on, never in Setup, and used only
once they match the list. Round four (report-4) measured them; InsightFace's models were left out
as non-commercial. YuNet was trained on WIDER Face; the SFace paper trains on CASIA-WebFace,
VGGFace2 and MS-Celeb-1M, and OpenCV Zoo doesn't say which this model saw.

**On the processor, never the card.** A 12-megapixel picture takes 0.09 to 0.34 s on two of the
processor's threads, and YuNet goes no faster on six. The card would save at most a tenth of a
second a picture, of work that's in the background anyway, and cost more than that: a DirectML
session keeps its share of the card's memory for good (0.27 GB for the two), YuNet takes every
picture's own shape where a card session is pinned to one size (a session a shape, each kept),
and the card's one lock would make the queue and edits wait for faces. SigLIP reads the library
on two threads for the same reasons.

## Asking first

Nothing reads a face till the owner says yes. The People place (in the Library, under
Favourites) invites them first, saying plainly what Mado does, that it all happens on this PC,
that Mado never guesses who anyone is, and what it fetches. The `people` setting is absent till
they answer: on, or off since.

- **Off** (Settings › General › People's switch, one click) stops reading and leaves people out of
  the Library, search and every picture's page; what was found is kept, so on again brings it all
  back and reading carries on where it stopped. A read caught mid-picture by turning off keeps
  nothing. The engine keeps to it too: a person, their name, the faces' cards and squares answer
  409 while it's off, and a person's pictures (`/pictures?person=`, a search with `person`) find
  none; a person's page opened then says people is off, with the way back on.
- **Forget the faces** (Settings, asked once, saying what goes and that the pictures stay as they
  are) removes every face, number, name, grouping and "not them". People goes off first and a read
  in flight keeps nothing: it sees the faces were forgotten and lets faces.db go after the picture
  it's on, and Forget waits for that (30 s at most) and deletes the file; held by something else,
  faces.db is emptied where it is instead (`secure_delete`, then vacuumed and its log
  checkpointed), and Settings says so. The database's people tables are emptied with SQLite's
  `secure_delete` and its log checkpointed, the squares in the cache deleted (a square asked for
  as it happens isn't kept), and the same tables and the `people` setting emptied in every backup
  in Mado's backups folder (one being written too) and every copy of the records set aside as
  damaged beside the database, each vacuumed after: a restore can't bring the faces back, nor turn
  people on unasked. A copy that won't open is left as it is, never deleted, and Settings names it.
  People is off again, the invitation showing; Settings says how many faces and people went, and
  anything it couldn't forget. Exports the owner made before are their own files.
- **Uninstalling** with "Delete the application data" takes faces.db and the cache with the rest.

## Reading

Search's background reader (`mado/search.py`) gives people a turn after each of its own, a few
pictures at a time, on its thread: it pauses with search's Pause, rests with nothing to read, and
wakes when a scan ends or a model arrives. Once people finds nothing to read, it isn't asked again
till the next wake (a scan ended, people turned on, a model come, Try again) or 30 seconds on
(pictures a long scan reads meanwhile), as search's own reading isn't, so captions' turns don't
look through the library for faces every four pictures. Each library picture that opens is read
once the scan has read it, newest file first, and again once its file changes; never a picture
from outside the library, in a quarantine, that won't open or is marked as damaged, nor one on a
drive that isn't connected.

1. The picture decoded upright at 2048 px at most on its longer side, made smaller with a box
   filter, a third of Lanczos's time and as smooth as halving needs (a HEIC by ffmpeg, a RAW by
   Mado's RAW reader).
2. **YuNet looks twice**, its longer side at 1280 and at 320 (it sees faces of about 10 to 300
   pixels), each side padded with black to a multiple of 32, blue-green-red 0 to 255; finds of
   0.9 and more kept (OpenCV Zoo's bar), boxes overlapping by more than 0.3 one face, the two
   looks joined in the picture's pixels.
3. **What can be read**: a face with a point outside the picture, or more than a quarter of its box,
   is cut off by the edge; one whose eyes are under 16 px apart (in the 2048 copy: about 31 px in a
   12 MP photo) is too small; one whose nose lies more than 0.4 of the eye gap from the eyes'
   middle, along them, is turned well away. Each is counted for its picture ("3 faces too small or
   turned away: Mado can't tell who they are"), never read. In a crowd the 50 biggest are read and
   the rest counted as too small.
4. **Each face laid on SFace's template** by its five points (Umeyama's least-squares similarity),
   112 × 112, bilinear, pixel centres shifted a half to Pillow's; a face more than twice the
   template's size first cut out and made smaller with Lanczos (a plain warp aliases).
5. **SFace reads it** (red-green-blue 0 to 255) into 128 numbers, made one long.
6. **Kept**: the box and points as shares of the picture as shown, and YuNet's score, in the
   database; the numbers in faces.db; a 192 px square round the face (1.6 times the box, WebP) in
   `cache/faces`, made there while the picture is decoded.

The square is kept, not made when shown: a People page of fifty people, or a crowd's picture, would
otherwise decode a 12-megapixel picture for each face (0.1 to 0.15 s each), seconds a page. It's a
few kilobytes, in the cache (anything there can go: it's made again from the picture when asked
for), and forgotten with its face.

Mado's port gives OpenCV's results: on 49 pictures of faces drawn by code (53 faces), the same
faces, boxes, points and scores to the last bit, the same aligned squares, and the same numbers
(cosine 1.000) as the round-four reference, which itself matched OpenCV 5.1.0 to 0.0001 px.

## What's kept, and why there

| What | Where | Why |
| --- | --- | --- |
| Each face's box, points, score and person; each picture's read (its file, what couldn't be read); people (the owner's name, hidden); `refused` ("Not Ana") | the database: `faces`, `faces_read`, `people`, `refused` (migration 20) | Small; backed up; the export has names and groupings |
| Each face's 128 numbers, by its random `key` | `faces.db` beside the database | A face as numbers: never in a backup or the export. Read again when lost (a picture with a face whose numbers are gone is read again, its faces matched by their boxes, so nothing the owner said is lost) |
| A square of each face | `cache/faces/<key>.webp` | Shown on the People page and a picture's page; made again from the picture when gone |

**The export** has `people.json` (each person's name, hidden or not, and the pictures they're in
with their face's box) and the database's tables: names and groupings only. A face's numbers are
a template anyone with SFace could match faces against, and an export travels (a stick, a cloud
folder); Mado reads them again from the pictures anyway.

**Never written into a file.** Names and faces stay in Mado's records. Save doesn't write people's
names into the saved copy (XMP's face regions), not even as a choice: a saved copy is the one that
gets shared and uploaded, photo services read those regions and would tag the people in it, so
names would leave the PC by a road the owner may not think of; the original never changes either
way. For the same reason a JPEG XL saved as it is, which otherwise gives back the very JPEG it
keeps, is made again when another app's face tags are in it ([jpegxl.md](jpegxl.md)).

## Grouping

SFace's numbers for the same person have a cosine of 0.363 or more (OpenCV Zoo, its balance of
errors on LFW). Joining any two faces past that bar runs people together on a big library: a chain
of faces each a little like the next joins strangers end to end. So (`core/people.py`):

- **A face joins the person whose middle it's likest** (their faces' numbers added up, made one
  long), from **0.45**, stricter than SFace's bar, as a wrong join costs the owner more
  than a face left over. A person's middle is steadier than any face of theirs: to their middle,
  one of their faces is likelier than to another of their faces, and a stranger isn't. Never a
  person the owner said it isn't, nor one already in its picture (one face a picture each).
- **A person starts** only when a new face has **3** faces waiting on their own (itself among them)
  each at least **0.50** like it, in pictures of their own: a star round one face, never a chain.
  Then the faces waiting that are 0.45 like their middle join them.
- **New faces join the people already there** without grouping anything again: a pass costs each
  new face a comparison with each person's middle and each face waiting, so it grows with the
  library, never with its square. Reading places what it read after each few pictures; grouping's
  copy (the middles, the faces waiting, what the owner refused) is kept in memory, made from the
  records once and kept up to date as faces come, change and go.
- **What the owner says always wins**, and grouping never undoes it: it only places faces with no
  person; it never moves a face from one, joins two people, renames or shows one hidden. A name is
  the owner's alone (Mado never guesses who anyone is, and never takes a person from a caption);
  "The same person" joins two (the name either had stays; a name typed that someone else has offers
  it); "Not Ana" takes faces out and `refused` keeps them from her for good (they may join
  someone else, or start a person of their own); hiding leaves a person out of People, search and
  their pictures' pages. Naming a face waiting on its own makes a person of it, and the faces
  waiting that are like it join them. A name is one person's however it's written: "Zoe" and
  "Zoë", "ana" and "Ana " are one name, told apart as a search tells names apart, so a search
  never finds two people as one; the window asks "The same person" for a name it knows someone
  has, and for one it didn't know of (the engine's 409) it asks afresh and offers them, or says
  the engine's words when they're in no picture now. Joined, the person picked keeps their name
  (or takes the other's when they have none), and stays hidden if either was.
- **Shown**: the People page shows a person once they're in **3** pictures, or once the owner names
  them (a person with one picture shows then). The rest, faces seen once or twice (a crowd's), are
  said in a line under the people and named from their picture's page, which lists every face.

A picture read again keeps its faces where their boxes overlap the ones before by half or more:
their numbers, person and what the owner said stay. A picture set aside keeps its faces, left out
of every screen, and they come back when it's put back; one gone a month (the quarantine's) takes
them with it; one renamed by Mado keeps its number and its faces; one Mado shrinks, or whose
original it puts back, keeps its faces without being read again (the same pixels, or the same look
at the same size: its `faces_read` follows its file in `library.follow_shrunk`, within the change,
as search's words and captions do); one moved or renamed in File Explorer is followed to where it
went by its size and file time, as favourites are (one query for every picture gone: on 50,000
pictures with 2,000 gone, 0.05 s, where asking for each took 8.25 s); its folder taken out of the
library takes its faces, and grouping's copy is made again without them. A person left with no face
goes.

## Search

A person's name (people on, not hidden) finds the pictures they're in: every word of their name, as
whole words however they're written ("ana", "Zoe" for "Zoë", "Ana's"), the longest names first.
The rest of the search narrows those as it would the library ("Ana beach": Ana's pictures that
look like a beach, have "beach" in their words or their name); two names find the pictures with
both. A search of nothing but names is one group, "Pictures of Ana", in the list's order. A
person's page searches their pictures. Neighbours and Many at once from a search go by the same.

## Measured on the owner's PC

GTX 1660 Super 6 GB, i5-9600K, onnxruntime-directml 1.24.4, 2026-11-29, made-up data only.

**Reading 1,000 made-up pictures** (4000 × 3000 JPEGs at quality 90, a third with no face, a
third with one face 650 to 700 px tall, a third with ten faces 220 to 420 px tall, faces drawn by
code; through Mado's own engine, YuNet and SFace on two of the processor's threads, the scan
first, which took 46 s): 252 s, 0.25 s a picture with placing what it read; a picture alone took
(median, 90th percentile):

| Faces in the picture | Read in |
| --- | --- |
| None | 0.16 s (0.19) |
| One | 0.19 s (0.22) |
| Ten | 0.35 s (0.41) |

Decoding at 2048 is most of a picture's time: a 12 MP JPEG made smaller with Pillow's Lanczos took
192 ms of it, so faces ask for a box filter (77 ms), which halving needs no more than; the first
run, with Lanczos, took 346 s (0.27, 0.30 and 0.46 s). YuNet's two looks take 50 to 70 ms, SFace
about 15 ms a face on two threads. Of the 3,663 faces drawn, 2,332 were read: the rest were cut off
by the picture's edge or under YuNet's 0.9 (it finds 8 of 10 drawn faces in the round-four scenes
at 0.9). The drawn faces all look alike to SFace, so the
seven "people" found are copies grouping, not a measure of grouping.

**Grouping 50,000 made-up faces** (1,500 made-up people of 4 to 50 faces, 40,056 faces, and
10,000 faces seen once; `tests/people_vectors.py`; through `core/people.py`, placed 20 at a time as
reading places them, then all at once):

| The made-up people | Groups | Their faces grouped | Faces in another's group | Groups holding two people | Faces seen once grouped |
| --- | --- | --- | --- | --- | --- |
| None alike | 1,495 | 99.8% | 2 | 0 | 2 |
| A fifth alike (middles 0.4) | 1,496 | 99.8% | 5 | 0 | 2 |
| A fifth very alike (middles 0.55, past SFace's own bar for many of their faces) | 1,418 | 99.3% | 1,561 | 76 | 2 |

Placed as reading places them, the 50,000 took 17.5 s of placing in all (60 s with the measuring
script's own bookkeeping), the last passes 5.8 ms each for 20 faces against 1,495 people and 10,000
faces waiting; all at once, 7.2 s; through Mado's engine (the database, faces.db and grouping's
copy), all at once, 11.6 s. The join bar was chosen on 20,000 of them: at 0.40, a fifth alike at
0.4 made 14 groups of two people (118 faces) and the very alike 172; at 0.45, none and 77; at 0.50
(starting at 0.55), none and 10, but 94% of faces grouped against 97%.

**The pages, on a big library** (20,000 pictures, the 50,000 faces grouped by Mado into 1,496
people, 10,095 faces not shown; through the API, medians of five):

| Asked | Time |
| --- | --- |
| The People page (`/people`) | 79 ms |
| People's state (`/people/state`, asked every 2 s while reading) | 89 ms |
| A person (`/people/{id}`) | 22 ms |
| A person's pictures, the first page (`/pictures?person=`, 50 pictures) | 11 ms |
| Who's in a picture (`/pictures/{id}/faces`) | 22 ms |
| A search by a name (`/search?q=Ana`) | 194 ms |

The People page first took 994 ms and people's state 646: each person's pictures were counted by
looking up every face's picture. They're counted from the faces' own index now (`faces_by_person`
holds the picture, the box's size and the key), the few pictures not there left out by number,
and progress reads the pictures table through rather than by the folders' index, which looked up
every row it counted.

## Reviewed

A fresh agent read the piece before it landed. It found, in the engine: Forget leaving faces.db
whole while the background reader held it open, and the `people` setting in the backups (a restore
would have turned people on unasked), and backups being written and damaged copies set aside left
as they were; a face's square made again as the faces were forgotten; a folder taken out of the
library leaving grouping's copy with its people, which then stopped every face after from being
placed; faces whose numbers were lost counted twice in grouping's copy once read again; people,
their names and squares still answered while people was off; pictures in a quarantine read, or
counted as ones that couldn't be; and names told apart by their accents ("Zoe", "Zoë") though a
search finds them as one. In the window: a person's page while people was off, a person who isn't
there any more, "Not Ana" failing unseen, Forget's error hidden behind its card, the joining
card's words promising a name it might not keep, and tests that passed for the wrong reason.
Each was mended, test first.

## What can't be checked here

Mado's rule is made-up pictures only, and SFace calls every face drawn by code alike (99% of pairs
of different made-up people pass 0.363, report-4): so how well real faces group was never seen.
The tests check the pipeline with drawn faces (YuNet finds them, their points where they were
drawn) and grouping with made-up numbers spread as SFace's are (`tests/people_vectors.py`). The
bars (0.45 to join, 0.50 and three faces to start, a nose 0.4 of the eye gap off for turned away,
16 px between the eyes) are reasoned from SFace's published spread and the reference code, not
measured on real faces: the owner sees them on their own pictures. Look-alikes (siblings, twins)
and children growing up are the likeliest to be joined or split.

## Upgrading

A newer YuNet or SFace is measured the same way (the same faces found as OpenCV's own classes
find, on drawn faces; its time here) before it's taken; a new export goes in a new `models-N`
release, with `downloads.json`, the notices, this page and the README's "The AI inside" in the same
commit. A new SFace's numbers aren't comparable with the old: faces.db's version moves on, the
library is read again, and the faces are matched to their boxes, so names stay.
