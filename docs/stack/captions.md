# Captions (a sentence for every picture)

How Mado writes a caption for each library picture, a sentence saying what it shows: shown on its
page, changed or written by the owner, and found by search. It's written in the background by
search's own reader ([search.md](search.md)) once search has read the library; nothing in a
picture changes, and nothing leaves the PC. No board draws captions: they're drawn in the picture
page's own facts and Graphite's patterns, Settings' panels and search's notes.

| File | Does |
| --- | --- |
| `mado/core/captions.py` | Pure: a picture as Florence-2 takes it, the prompt padded to 16 tokens, the decoder's next token (the first forced, no three tokens repeated, the end at the last place), the caption's words cleaned; a search's words in captions, and how much a caption raises SigLIP's score |
| `mado/florence.py` | Florence-2's five files: the picture read, its caption written, the decoder's caches |
| `mado/captions.py` | Writing on search's thread, the owner's own words (kept when a record goes, following a picture moved), a picture from outside the library on asking, what a search's words find |
| `mado/api/captions.py` | `/pictures/{id}/caption` and keeping the owner's words, still right, writing it now |
| `mado/api/search.py` | Captions' progress in `/search/state`; captions in what `/search` finds |
| `app/src/features/picture/caption.tsx` | The caption under a picture's name, edited in place; why there's none yet; the caption as a picture's description for screen readers |
| `app/src/features/settings/search-panel.tsx` | Settings › General › Search: captions' switch, how far they've got, Florence-2's download with Get it and Try again |
| `app/src/features/library/search-results.tsx` | Captions' note above the results; a picture found by what it shows with its caption under it |

## The model

| Model | For | Files | Licence | Where it runs |
| --- | --- | --- | --- | --- |
| Florence-2 base ft (onnx-community's conversion of Microsoft's model) | A short caption saying what a picture shows | vision encoder q4 81 MB, token embeddings int8 39 MB, encoder int8 44 MB, merged decoder int8 98 MB, tokenizer 2.3 MB (265 MB) | MIT (Microsoft; its LICENSE kept as `LICENSE-Florence-2.txt`) | the vision encoder and encoder on the card when it has room, else the processor; the decoder on the processor |

The download is Mado's `models-4` release, listed in `downloads.json` with every file's size and
SHA-256 and the licence file. Round four measured every precision (report-4): no Fast and Best,
as no precision read better than another on the 330 made-up scenes and none is quicker on the
processor; the card decides only where the vision encoder and encoder run. Florence-2 writes
English.

**Its pieces** (report-4's "Know before plugging in", ported from its reference code):

1. The picture: RGB, see-through parts on white, squashed to 768 × 768 with Pillow's bicubic,
   less ImageNet's mean over its deviation, into the vision encoder: 577 picture tokens.
2. The prompt: "What does the image describe?", tokenized with its tokenizer.json (`<s>` and
   `</s>` added), padded with `<pad>` to 16 tokens and those masked, as report-4's chosen set read
   it, so the encoder has one length (593), pinned on the card.
3. The encoder over the picture tokens and the prompt's.
4. The merged decoder from token 2, `<s>` forced first, then greedy with no three tokens in a row
   written twice, the end forced at the 256th token, stopping at `</s>`; the first step with
   `use_cache_branch` false and empty caches, each step after with the decoder's own caches a
   token longer and the cross-attention's as the first step made them. Always on the processor:
   on DirectML its cached steps come back as garbage unless the caches stay on the card through
   I/O binding, and the processor is quicker for it anyway (8 ms a step).
5. The text: decoded with its special tokens, then `<s>`, `</s>` and `<pad>` taken out and the
   spaces made single.

**On the card or the processor**: the vision encoder and encoder keep 812 MB of the card for good
(`ai.HELD` holds 2.5 GB for them: theirs and the queue's heaviest model beside them, as PP-OCRv6's
entry does), so they go on the card only while DirectX says this process has room, else on the
processor, on two of its six cores (as SigLIP reads the library; six were only a tenth
quicker, and would take the whole processor from the owner and the queue).

**Only the short caption.** Florence-2 can write a paragraph too, from the same picture tokens,
and the brief offered it for search alone. Measured with real captions on the made-up library, its
words found no picture the short caption and SigLIP didn't (the round-three scenes' right pictures
past the cut, 823 of 900, with it or without it, at any weight), and let in others (4 more at its
gentlest, 12 at the weight first chosen), as it invents something in a third of pictures and names
generic things ("shapes", "a tree") everywhere; on the round-four scenes' colour searches, at its
gentlest, it put no more right scenes first and let in 73 others. It also took 0.73 s of a caption's 1.19
s on the card. So it isn't written: a caption takes 0.46 s, and the library is captioned in less
than half the time.

## Writing the library's

Search's thread (`mado/search.py`) writes captions once search has read the library: each turn,
first the captions the owner waits for (a picture from outside the library asked about, then the
library's pictures whose page is open, the page opened last first), then search's own reading, and
only when that has nothing to read, four captions, newest file first. So the search box covers the
whole library first (finding by what a picture shows, 0.30 s a picture against a caption's 0.44 s),
and a picture search hasn't read yet, newly added, always comes before a caption; the picture the
owner is looking at comes before either, and a page opened while four are written waits for the
one being written, not the four. Search's own work, once it has none, isn't asked for again till
the next wake (a scan ended, a model came, the owner's choice) or 30 seconds on (pictures a long
scan reads meanwhile), so writing captions doesn't look through the whole library for it every
four pictures, nor for people's faces once they're all read ([people.md](people.md)); a page
waiting for its caption only nudges the thread (`Search.nudge`), as nothing
new came for search to read. Whatever goes wrong with one picture never stops the thread: one
asked about that hits a problem nobody foresaw is let go (its page offers Describe it again), and
one whose record goes while its caption is written (its folder taken out) is let go too.

It reads the thumbnail the scan made, as search does, so nothing is decoded twice (see "From the
thumbnail"), whatever the picture is (a JPEG XL as the JPEG inside it, a HEIC through ffmpeg, a
camera RAW once its reader is here), and writes again once a picture's file changes (by its size
and time). It never
writes for a picture from outside the library by itself, one in a quarantine, one that won't open
or is marked as damaged, a camera RAW waiting for its reader, nor one on a drive that isn't
connected (whose captions stay). A picture deleted and put back from History (or set aside among
duplicates) is the same record and the same file, so it keeps its caption and the owner's words.
A picture under 32 pixels on its shorter side is kept as too small to say what it shows, never
given to the model.

It pauses with search's reading (one Pause for both), rests while Florence-2 can't run (said with
Try again, which is search's Go on; a picture waiting for its caption keeps its place through it),
counts a picture that couldn't be read now apart and tries it again after the next scan, and
takes turns at the card's lock with the queue and edits: while the queue makes a picture it rests
nine times as long as its turn on the card took. Turned off, it stops after the picture it's on.
Search's reader minds neither a scan going on (a scan's end wakes it) nor a PC on battery, so
neither does writing captions.

**On or off**: on till the owner turns it off (Settings › General › Search, "Captions"), as the
owner asked for every picture to get one, the download is on the installer's first page, and the
reading is background work that pauses and gives the card to the queue. Off, nothing more is
written, and what was written stays, shown and found: writing it again would take the same hours,
and a caption is a few hundred bytes. The switch says so, and a picture's page says captions are
off, and where, beside "Write one".

**The model's download** comes by itself the first time the library is searched while captions
are on, as SigLIP's does, and as the owner asks, even after a download that didn't match the list
(as any tool's Try again does): turning captions on, "Get it" and "Try again" on a picture's page,
and Settings' own Get it and Try again, which says why the last download didn't finish. Never in
Setup, and never by a page shown.

**A picture from outside the library** is described when asked ("Describe it" on its page), there
and then: no reading reads one, as search never does, but its page is a picture's page like any
other, and a caption is the quickest way to know what's in a picture someone sent, and what a
screen reader reads. Before Florence-2 is here, the page says so ("Mado can describe it once its
caption writer is here (265 MB)", Get it, or Write one), and the ask is kept: the caption is
written the moment the model comes, while Mado runs, even while reading is paused. It's kept with
the picture while Mado remembers it (a month unopened), is never searched, and stays the
picture's if its folder joins the library.

## Keeping

| What | Where | Why |
| --- | --- | --- |
| Mado's caption, by the file as Florence-2 read it; too small to read; the owner's own words with the file as it was when they wrote them | `captions` in mado.db (migration 19) | Small; in backups and the export (`captions.csv`) |
| The captions' words, stemmed as English is; the owner's as the words index keeps a picture's words (each Chinese and Japanese letter a word of its own) | `caption_words` (FTS5, `porter unicode61 remove_diacritics 2`; columns own, short) | What a search matches |
| The owner's words of a picture whose record went (its folder taken out, a picture from outside forgotten), by its file's name, size and time | `kept_captions`, filled by a trigger before any picture's record is deleted | Never lost: the same file takes them back when Mado records it again |

A picture's captions go with its record (a trigger takes its words), but the owner's words never
do: a folder taken out of the library keeps them, and added again its pictures take them back
(after its scan, or as soon as a picture's page asks). A picture moved or renamed in File Explorer
is one gone and one found by the same scan: its captions go with it, as a heart does (the same
size and file time, the same name first, then the same folder), Mado's with the owner's, as the
file is the same, so nothing is written again; if reading wrote a caption for the new record
first (a long scan, a page opened meanwhile), the owner's words go onto it. A picture Mado
shrinks, or puts back from History, keeps its captions as they are, as it looks the same
(`library.follow_shrunk`): Mado's isn't written again, and the owner's words aren't said to be from
before it changed. The scans since the
last time are looked at by their order, not their clocks, which can go back an hour; a scan still
going has its turn when it ends; and every move of a scan is made in one transaction. The export
has every picture's captions, and the
owner's words of pictures not in the library now, marked so. Reading never writes to a picture:
no file is opened for writing, and Save doesn't offer to write the caption into the picture saved
(see "Not written into files").

## The owner's own words

The caption on a picture's page is the owner's own words when they wrote some, else Mado's. A
click on it (or Enter) edits it in place: the shared field (`components/ui/input.tsx`) in the
caption's own type, Enter keeping it, Escape leaving it as it was and leaving the field keeping
it, its own Ctrl+Z as any text field has (the page's Undo is for choices before Save; a caption is
kept at once, so it isn't one of them), the focus back on the caption after, and on the field
after a keep that failed, its words as they were typed; leaving from "Mado's caption" beside the
field keeps it too. "Mado's caption" puts Mado's back in the
field, typed in as if by hand so Ctrl+Z takes it out again; kept, or kept empty, Mado's is shown
again and follows Mado's later readings. Mado never writes over the owner's words: a picture that
changes is read again into Mado's caption alone, and the page says "You wrote this before the
picture changed", with Still right and Edit. 500 letters at most. The page's keys (Delete, the
arrows, the \ key) never act on what's typed in the field.

Mado's caption is marked "Mado's guess": the fewest words that say Mado wrote it and it can be
wrong (it invents something in about one picture in six).

**Screen readers**: wherever a picture is shown alone (a picture's page on every tab, a picture
big beside the one kept among duplicates), its caption is its `aria-description`; its name stays
its alt.

## Finding

A search's words that say what's in a picture (the little words, and "photo", "picture", "image",
left out) are matched against the captions' words, stemmed as English is, every word wanted: the
owner's own words, in any language (kept as the words index keeps a picture's words, each Chinese
and Japanese letter a word of its own, so "夕日" finds a line that has it), and Mado's caption,
in English as Florence-2 writes it, for a search in English (only as the file is now). A picture
whose captions say it is put among those that look like what was described ("Looks like"), its
caption raising SigLIP's own score as odds (added to its logit):

| Where the words are | Raises SigLIP's logit by | So |
| --- | --- | --- |
| The owner's own words | 60 | always found, first |
| Mado's caption | 2 | a picture SigLIP nearly found (a score of 0.0014 and up, against its cut of 0.01) is found, and one SigLIP is sure isn't it isn't |

Mado's caption names the subject in 84% of pictures but invents something in 17%, and a person in
3%: measured (below), a weight of 2 found the most right pictures with the fewest others, from 3 to
4 as many with more others, and from 5 a search for "a person" found pictures of none (12 at 8, the
weight first chosen). Mado's caption only ever tips SigLIP's score: a picture SigLIP hasn't read,
or any picture while SigLIP isn't here or can't run, is found by the owner's words alone, as
Mado's guess alone would let in what it invents. A search in another language looks in the
owner's words, not in Mado's (they're in English). A picture found by what it shows has its
caption under its tile, as a picture found by its words has them.

**No people from captions**: "a man", "a woman", "a person" in a caption never makes a person or a
face; the people piece finds people from faces. Captions don't name anyone, and the owner's words
are theirs.

## Not written into files

Save doesn't offer to write the caption into the saved copy's description (XMP dc:description,
EXIF ImageDescription). Mado's caption is a guess that's wrong about one time in six, and words in
a file read as fact to every app and person the picture goes to; the original never changes, and
a caption's home is Mado's records, where it's searched and edited. The owner's own words could
one day go in, as a choice among "Keep from the original" that starts off; it isn't built.

## Measured on the owner's PC

GTX 1660 Super 6 GB, i5-9600K, onnxruntime-directml 1.24.4, 2026-11-29 and 2026-12-02, made-up
pictures drawn by code, through Mado's own code, under the shared measuring lock once the processor
read under 20%. Card memory is this process's own (DirectX's), not nvidia-smi's.

**Mado's port against report-4's reference code** (`florence.py`, the 330 made-up scenes, each read
from the picture as the reference read them, the card's parts on the card): the same short caption
in 330 of 330; the paragraph, while it was written, the same in 329 of 330 (Mado's spaces made
single), the other parting at a near-tie late in the paragraph.

**A caption's time** (the ten round-four scenes, medians of 30 on the card and 20 on the
processor, each configuration in a process of its own; "with a paragraph" is the short caption and
the paragraph from one reading, as first built):

| Where | First (sessions made) | A caption | With a paragraph | Of it on the card | Card memory kept |
| --- | --- | --- | --- | --- | --- |
| Card (vision and encoder), decoder on 2 cores | 5.2 s | 0.46 s | 1.19 s | 0.32 s | 812 MB |
| Processor alone, 2 cores | 7.8 s | 3.24 s | 4.26 s | | |
| Processor alone, 6 cores | 5.5 s | 2.91 s | 4.52 s | | |

So the processor parts run on two cores: six are no quicker with a paragraph and only a tenth
quicker without (2.91 s against 3.24 s; the decoder's steps are small), and two leave the rest of
the processor to the owner and the queue, as SigLIP's reading does.

**From the thumbnail.** Captions read the scan's thumbnail (512 pixels on its longer side, WebP at
80), as search does, rather than decode each picture again at 768: on the 330 scenes, the caption
from the thumbnail named the subject in 80.3% (from the picture 83.9%; 24 named only from the
picture, 12 only from the thumbnail, p = 0.07 by McNemar's test) and invented something in 17.9%
(17.0%, p = 0.78); it named a colour of the round-four scenes in 13 of 30 (16 from the picture).
Decoding again would cost each HEIC an ffmpeg run and each camera RAW a development (0.35 s at
half size), more than the caption itself on the card, for a difference these scenes don't show
past chance.

**The library read** (1,000 made-up pictures: 653 of the made-up landscapes, the 300 round-three
scenes and the 47 text pictures, through Mado's own engine with SigLIP on two cores, PP-OCRv6 at
Best on the card and Florence-2's parts on the card; scanned in 44 s):

| Reading | Time | A picture |
| --- | --- | --- |
| Search's own (SigLIP and the words) | 295 s | 0.30 s |
| Captions with a paragraph, as first built (an earlier run) | 1,078 s | 1.08 s |
| Captions, as built | 440 s | 0.44 s |

Search's readers and Florence-2 held 1,683 MB of the card together (Florence-2's parts 812 MB of
it). No picture failed.

**How far they've got**, which the window asks with search's every few seconds: 19 ms on a made-up
library of 20,000 pictures, where counting a folder at a time through the folders' index and
looking up each picture's caption apart took 159 ms, and 536 ms with 40 pictures that couldn't be
read (search.md, "Its progress on a big library").

**Search with captions against without** (the 300 round-three scenes among the 1,000, each kind
searched for by a description, a few words and a paraphrase, 900 searches; past SigLIP's cut, and
others let in; recall at 1, 5 and 10 among the scenes):

| Weight of Mado's caption | Right past the cut | Others let in | Recall at 1: description / few words / paraphrase | "A person" and other searches for people found |
| --- | --- | --- | --- | --- |
| none (search before captions) | 814 of 900 (294 / 281 / 239) | 13 | 1.000 / 1.000 / 0.983 | 0 |
| **2** | **823 of 900 (295 / 289 / 239)** | **17** | **1.000 / 1.000 / 0.983** | **0** |
| 3 | 823 | 18 | 1.000 / 1.000 / 0.983 | 0 |
| 4 | 823 | 26 | 1.000 / 0.987 / 0.983 | 0 |
| 5 | 823 | 29 | | 1 |
| 6 | 823 | 30 | | 6 |
| 8 (first chosen) | 823 | 31 (43 with the paragraph) | 1.000 / 0.923 / 0.983 | 12 |

The ten searches for what isn't in the library ("a giraffe", "a grand piano", "a cat sleeping on
a sofa", search.md's) found nothing at any weight, nor did "a man", "a woman", "people walking"
and "a child playing". On the
round-four scenes' 27 colour and subject searches beside the 1,000 ("a red kite", "a blue car",
"an orange tent"), SigLIP alone put the right scenes first in 24, and with captions at 2 in 25.

## Gotchas

- The merged decoder's output order is `logits`, then each layer's decoder key and value and
  encoder key and value (`present.{layer}.{decoder|encoder}.{key|value}`), the same order as its
  `past_key_values` inputs: `florence.PASTS` names them, and a decoder answering with another
  number of outputs is an error.
- The cross-attention's caches come back from the cached branch unchanged: they're made on the
  first step and handed back as they were (report-4 item 2).
- The vision encoder's free dimensions are `batch_size`, `height` and `width` (not Mado's
  `batch`), the encoder's `batch_size` and `encoder_sequence_length`: pinned by name.
- Florence-2's half-precision files break on the processor at the highest optimisation and their
  merged decoders don't load at all (report-4 item 5): Mado uses none.
- Tests stand Florence-2 in with `tests/fake_captions.py` (it writes a picture's colour), beside
  `tests/fake_search.py`'s SigLIP, which nearly finds a colour's pictures for a search naming it
  among other words; `tests/test_florence.py` runs the real one on a scene drawn by code, from
  Mado's own thumbnail, on the processor and on the card, where `MADO_FLORENCE_2_BASE_FT_DIR` names
  a copy (265 MB is too much to fetch for every run).

## Upgrading

A newer Florence-2 export (or another captioner) is measured on the same 330 made-up scenes
(names the subject, invents something, invents a person, through report-4's truth, from Mado's
thumbnails), timed on the card and the processor, and searched on the made-up library (recall
with captions against without, the searches for what isn't there and for people) before it's
taken; a new export goes in a new `models-N` release, with `downloads.json`, the notices, this page
and the README's "The AI inside" in the same commit. Captions written by the old model stay till
their pictures change.
