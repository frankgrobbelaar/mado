# Changelog

Every change to Mado you'd notice, newest first. Versions follow
[semantic versioning](https://semver.org): a new major number means something you have to act on,
a new minor number brings features, a new patch number fixes things. Every version can be
downloaded from the [downloads page](https://frankgrobbelaar.github.io/mado/), and an installed Mado
shows these notes when it offers the update.

## Unreleased

## 0.24.2 - 2026-12-23

### Fixed
- Setup, Settings and the installer give ffmpeg's licence as its build has it: LGPL 3.0 or
  later, not 2.1.

## 0.24.1 - 2026-12-17

### Fixed
- Mado could close by itself a moment after it started, on some PCs: when it asked Windows which
  languages its own text reader knows at the very moment it was reading your wallpapers. It now
  keeps Windows' part of that open for as long as it runs. Should Mado ever close like that again,
  its logs folder has a crash.log saying where it was.

## 0.24.0 - 2026-12-17

### Changed
- Mado is built with the newest versions of the libraries it uses: FastAPI 0.168 and Uvicorn
  0.58, which answer the window, tokenizers 1.0, which reads your searches and the words of
  captions, and Vite 8.4.4, Lucide's icons 1.93 and React Router 8.5.4.

## 0.23.0 - 2026-12-09

### Added
- Settings › AI and tools: every AI model and tool Mado uses in one place, in groups by what
  they're for (making pictures bigger, editing by clicking, fixing and restoring, depth and
  painting styles, search and People, and tools), each saying what it does and when it comes,
  whether it's on this PC, its size, and its official page, opened in your browser. It counts
  what's on this PC and what isn't yet, with the room each takes and the folder they're kept in,
  and shows all of them, only those on this PC or only those not downloaded. Download fetches one
  now; Remove from this PC takes one you downloaded off again, to come back the next time you ask
  for what it does, and says why when Mado keeps it for now: a picture in the queue uses it, or
  People or captions are on. ffmpeg, the models that come with Mado and WebView2 always stay. It
  takes the place of the downloads in Settings › About.
- The installer's first page says when each download comes, as Settings › AI and tools does.

### Changed
- Mado is built with the newest versions of the libraries it uses: FastAPI 0.166 and Uvicorn
  0.56, which answer the window, Tauri 2.13, the window itself, and Vite 8.4, Lucide's icons
  1.89, TanStack Query 5.108 and React Router 8.5.3.

## 0.22.0 - 2026-12-03

### Changed
- Home is simpler: Pick pictures at the top (or drop or paste them, said once), what needs you
  only while something does, a line each with its one action, and your own pictures under it, big
  and with their names: the newest your folders brought, each opening its page, with the way to
  the Library, and what was made today. The cards of numbers and of space are gone; Home's line
  says how many camera RAWs wait for their reader, how far search and captions have read your
  library is in Settings and the Library's search, and how far faces have, in the Library's
  People.
- A drive short of room is said in Home's Needs you, and only then: one the queue paused itself
  for, with Open the queue; or one the queue wants more of than is free, or your library is on
  with less than 2 GB free, with what's set aside there to empty, or the drive in File Explorer.
- The Library's Add a folder is as wide as the folders above it.

### Fixed
- What you change in File Explorer shows in Mado within a second or two, where it took eight to
  ten: a picture added, deleted, renamed, moved or edited, or a folder added, renamed or deleted,
  in a library folder. Mado looks only where something changed, half a second after it goes
  quiet, and every screen catches up, those you aren't looking at too; coming back to Mado's
  window asks again for what it shows.
- A picture renamed or moved in File Explorer, or in a folder you renamed, stays the same picture:
  its heart, its caption and your own words, the people in it, its History, your choices among
  duplicates, what a watch folder took of it and your own wallpaper stay with it, and nothing
  about it is read or made again. A copy is never taken for it.
- A picture still being copied in (a card's pictures, a big file over the network) is read once
  it's all there, rather than half copied and listed as one that won't open.
- A picture opened from outside the library keeps up with its file: edited elsewhere, its page
  shows it anew; renamed in its own folder, its page follows it; moved away or deleted, its page
  says so at once. Many at once does the same for its pictures, the library's and those dropped,
  leaving out what went and saying so.
- A picture's page whose file goes while it's open says so straight away and offers no tool for
  it; History says when a picture Mado made was moved or deleted outside Mado, or is in quarantine
  because you deleted it in Mado, rather than offer to take away what isn't there; the Library
  lets go of the tick of a picture that went, so it never comes back ticked; and the review of
  duplicates and bursts lets a group whose picture went go from its Undo, rather than say
  something went wrong.
- A library folder away for a while (its drive unplugged) is looked through again once it's
  back, for what changed meanwhile.

## 0.21.1 - 2026-12-03

### Fixed
- Saving a shrunk JPEG XL picture as it is, as a JPEG, gives back the very JPEG it keeps, byte for
  byte, just as it was before it shrank, rather than making it again: as long as you keep its date
  and camera, its colours, its HDR and where it was taken (when it says), don't pick a lower
  quality, and no one is named in it (another app's face tags with names, which Save never puts
  in a copy). A JPEG XL that isn't a photo starts as a JPEG in Save too, rather than a PNG.
- Shrinking's review counts exactly what Shrink shrinks: a picture whose new name is another
  picture's (one beside it, ticked or not, or one deleted and waiting in quarantine), or that
  another takes first (IMG_1.JPG beside IMG_1.JPEG, both IMG_1.jxl), is listed among those that
  stay as they are, saying why, rather than counted and then left.
- Search's progress, which the Library, Home and Settings ask for every few seconds while your
  library is read, comes much more quickly from a big library: at 20,000 pictures in 83 ms, where
  it took 0.45 s, or 1.2 s once some pictures couldn't be read.

## 0.21.0 - 2026-12-02

### Added
- People, on this PC alone. The Library has a People place under Favourites: Mado asks first,
  saying plainly what it does, and once you say yes it finds the faces in your library's pictures
  in the background, puts each person's together, and shows everyone in three pictures or more,
  round, those in the most pictures first. Give someone a name where their name goes, or on a
  picture's page, which now says who's in it; then a search finds their pictures by it, with other
  words too ("Ana beach"). Two people who are one join with The same person, a face that isn't
  someone comes out with "Not Ana" (on a picture's page, or the pictures ticked on theirs) and is
  never put back, and anyone can be hidden. Mado never guesses who anyone is, and nothing about a
  face leaves your PC. Settings › General › People turns it off with one switch, keeping what was
  found, and Forget the faces removes every face, number and name, from Mado's backups too,
  leaving your pictures as they are; Settings › Your data shows the room the faces take. It needs
  two small AI models, YuNet and SFace (39 MB), fetched the first time you turn it on.

## 0.20.0 - 2026-12-02

### Added
- Captions: Mado writes a sentence for every picture in your library saying what it shows, on the
  PC with Florence-2 (a 265 MB download, fetched the first time you search your library), once
  search has read the library, the picture you're looking at first. It's on the picture's page
  under its name, marked "Mado's guess", as it can be wrong; click it to change it or write your
  own (Enter keeps it, Esc leaves it as it was), and Mado never writes over your words, saying
  when the picture changed since you wrote them; they're kept when you take a folder out of the
  library, and follow a picture you move or rename. A search finds a picture whose caption says
  what you typed (your own words in any language), beside what it looks like, and a picture found
  by what it shows has its caption under it. A picture from outside the library is described when
  you ask. Captions are on in Settings › General › Search, with how far writing has got; off, Mado
  writes no more and keeps those it wrote. Nothing is written into your pictures, and screen
  readers read a picture's caption as its description.

## 0.19.0 - 2026-12-02

### Added
- Shrinking the library: Shrink pictures… in a folder's menu, Shrink the library… in All
  pictures' menu, and Shrink… for the pictures ticked in the Library. Mado shows first what would
  get smaller and what wouldn't, and why, and about how much room each folder would free,
  worked out from a few of your pictures. Exact, the first choice, makes each JPEG a JPEG XL that
  keeps every bit of it (usually a sixth to a third smaller, and the very JPEG can be made again from it);
  Smaller makes it an AVIF that looks the same, often half the size or less. PNGs, TIFFs and BMPs
  become lossless WebP either way. Each new file is checked before its original goes into
  quarantine for 30 days, keeping the date taken, the camera, the place, the colour profile, the
  way it's turned and the file's times; a check that fails leaves the picture as it was. History
  puts each original back, and the room comes back once the quarantine is cleared. Shrinking
  pauses, stops after the picture it's on, and carries on safely if Mado closes halfway. Camera
  RAW, HEIC and pictures small already stay as they are. Exact needs libjxl, JPEG XL's own
  library, which Mado downloads the first time (listed on the installer's first page).
- Mado reads JPEG XL files made from JPEGs, as the JPEGs they keep, everywhere it reads pictures.

### Changed
- Settings › Your data says when what's in quarantine includes the originals of pictures Mado
  shrank, and emptying a drive's quarantine says so too.

## 0.18.0 - 2026-11-29

### Added
- Deleting pictures: Delete… on a picture's page, or on the pictures ticked in the Library, its
  search results or Favourites (the Delete key does it too). Mado always asks first, naming what
  goes and how much room it holds; the pictures, with the files beside them (XMP, AAE, a Live
  Photo's MOV), wait in quarantine for 30 days and History puts them back as they were, their
  hearts, what search read of them and all. Deleting one of a camera's RAW and its JPEG asks
  about the other, which stays unless you tick it. A picture open in another app, changed since
  you chose it, waiting in the queue or on a drive pulled out stays, with a sentence saying why.
  A note at the window's foot says what went, with Undo; a picture's page moves on to the next
  picture. Putting back never writes over a file that has taken a picture's place since.

### Changed
- Emptying a drive's quarantine in Settings › Your data now asks twice: first saying what's in it
  (pictures you deleted, duplicates set aside, replaced originals), then that it can't be undone.

## 0.17.0 - 2026-11-29

### Fixed
- Nothing is cut off any more. The Library's "No favourites yet", an empty folder's and an empty
  library's cards had lost their top line under the page's title, as had the buttons in search's
  notes; a ticked picture at either end of a row in the Library lost a side of its outline, the lit
  picture in the strip under a picture the top of its outline, and the wallpaper studio's chosen
  monitor its outline's sides under the monitors beside it; and focus rings were cut short on the
  window's own buttons, in that strip, in the studio's list of pictures to choose from and on a
  picture among duplicates. The Size tab's words over the picture sit clear of the crop's dashed
  line.

## 0.16.0 - 2026-11-29

### Added
- Undo and Redo before you save: a picture's page has Undo and Redo in its header on every tab,
  with Ctrl+Z, and Ctrl+Y or Ctrl+Shift+Z. Every choice that changes what Save makes is a step
  you can take back: a size and its point, a look, its strength and touches and the parts it's on,
  a painting style, each part picked, stroke of the brush and edit, each fix, restoring and the
  scratches you paint, and the depth tools. A slider's drag is one step, pointing at a button says
  what it would undo ("Undo: Warm film at 60%"), and undoing a step made on another tab shows that
  tab. The Edit tab's own Undo is now this one, so Start again can be undone too. Text fields keep
  their own Ctrl+Z, and what's saved is History's to put back, as before.
- Undo and Redo while setting up many at once and editing a recipe: each step added, taken out or
  changed, how they're saved and when, till it goes to the queue or is kept. Ctrl+Z works in a
  step's card too.
- Undo and Redo in the review of duplicates and bursts: which to keep, the ticks and Not the same
  can be taken back before you set the rest aside, and Mado writes the choice back as it was. The
  renaming review has them too: the pictures left out, the pattern and naming by files' times.

### Fixed
- Opening the next picture straight after editing one no longer says that picture's edits were let
  go when you had been to it before.

## 0.15.0 - 2026-11-29

### Added
- Renaming by date taken: Mado proposes a clear name for each picture from the moment its camera
  took it ("2026-11-14 18.42.07.jpg" in place of "IMG_4821.JPG"), for a folder (its menu), the
  pictures ticked in the Library, or the whole library (All pictures' menu). The review shows
  each old name and its new one with the moment it came from, a folder at a time; a tick leaves a
  picture out, and two other patterns are a click away (with the old name kept, or compact). Shots
  of one second are numbered "-2", "-3" in the order taken, a camera's RAW and its JPEG keep one
  name, and the files beside a picture (XMP, AAE, a Live Photo's MOV) go with it. A picture
  without a date taken keeps its name, unless you ask for its file's time, marked as a guess.
  Nothing changes till you rename them; then Mado renames them in the background, checking each
  first, and one open in another app, renamed since, or on a drive pulled out keeps its name with
  a sentence saying why. Each picture keeps all that's its own (its heart, its History, what
  search read of it, its duplicates), and History puts every name back, all at once or a picture
  at a time (a RAW with its JPEG), never over a file that has taken a name since, and says which
  pictures kept their names and why.

## 0.14.0 - 2026-11-24

### Added
- HDR photos: a recent phone's HDR photo (an Ultra HDR JPEG, a HEIC with its gain map, or an AVIF
  with one) wears an "HDR" tag in the Library and on its page, and shows in HDR on a screen where
  Windows has HDR on. Mado keeps its HDR through every tool (sizes, edits, restoring, fixes, depth,
  painting styles and looks), in many at once, recipes and watch folders, and saves it again in JPEG
  and AVIF. "Keep from the original" has "Its HDR (the gain map)", on unless you turn it off, and a
  format that can't keep it (PNG, WebP) says so before you save. A gain map Mado can't read yet is
  said under the picture's name, and the picture is shown and saved as an ordinary one.
- Saving a picture as it is: Save, with nothing chosen, saves the picture at its own size in the
  format and quality you pick, keeping what you tick to keep: a camera RAW developed at full size,
  a HEIC as a JPEG, an HDR photo with its HDR. It's always a new picture beside the original, never
  in its place. A batch, a recipe or a watch folder can be just Save too, to change many pictures'
  format at once, and History says "Saved Harbour as JPEG".

### Changed
- The wallpaper studio and 3D photos say that an HDR photo's extra brightness isn't kept in them:
  Windows shows a wallpaper as an ordinary picture, and a 3D photo is an ordinary video.

## 0.13.0 - 2026-11-24

### Added
- Restoring old photos, at the top of the Fix tab: Mado finds a scanned print's scratches,
  creases and dust and shows them on the picture first. Paint over any it missed (dark scratches
  are the ones it misses most), hold Alt to take away a line that belongs in the picture, then
  "Fill them in", and they're filled from what's round them. A mask over most of a picture isn't
  filled.
- Colour, on the same tab: a black-and-white or sepia print coloured, its colours put onto the
  picture's own light so every detail stays its own, with a strength and a plain line that the
  colours are guesses; or a colour photo's faded colours brought back from its own darkest and
  brightest parts, which takes out a tint too. Mado tells black and white, a toned print and a
  colour photo apart, and suggests colouring for the first two. Faces are left as they are.
- Restoring is a step for many at once, recipes and watch folders: each picture coloured or its
  faded colours brought back, as it needs. Scratches are filled one picture at a time, where you
  check what Mado found. History names what restoring did, and a new picture is named "Coloured"
  or "Restored".
- The old-photo scratch detector (75 MB) and DDColor tiny (270 MB) come the first time each is
  needed, with their size and progress, as the installer's first page lists them. Faded colours
  need no download.

## 0.12.0 - 2026-11-24

### Added
- The Depth tab, after Fix: Mado reads how far away each part of a picture is, then blurs it as a
  lens would (portrait blur, in focus at its subject or where you click, at an aperture from f/1.4
  to f/16, bright places turning to round discs and the subject's edges kept sharp), hazes it
  with distance (fog, in the picture's own haze or a colour), or keeps a band in focus with blur
  growing up and down from it, as a miniature looks (tilt-shift, the band dragged into place on
  the picture). Each shows on the picture as it's chosen, and at 100% and 400% before and after;
  Save names the new picture after them ("Harbour at dusk (Portrait blur).jpg").
- 3D photos, on the Depth tab: a short video of a picture with the view moving gently through it
  by its depth, a slow push in, a sway or a circle, 3, 5 or 8 seconds, looping. What the moving
  view uncovers behind near things is stretched from beside it at Fast or drawn by LaMa at Best.
  It plays on the page first, then saves as an MP4 (or an animated WebP) beside the picture or
  into a folder, with its line in History.
- Portrait blur, fog and tilt-shift are a step for many at once, recipes and watch folders, each
  picture in focus at its own subject, and History names each. They're made after the size and
  before a painting style and a look, as a lens and the air come before a painter.
- Depth Anything V2 Small (99 MB) comes the first time depth is asked for, with its size and
  progress, as the installer's first page lists it. Tilt-shift goes by place, so it works without
  it, and on a flat picture: a scan or a screenshot, which the tab says has little depth.

## 0.11.0 - 2026-11-24

### Added
- Painting styles, on the Looks tab: After Van Gogh, After Hokusai, After Monet and After Seurat,
  each shown as a small copy of the picture and on the picture itself as you go through them, with
  its strength. "Keep the picture's colours" paints with a style's brushwork in the picture's own
  colours. Mado trained the four itself on public-domain paintings, and the paintings never ship.
- Any picture as the style: "A picture of yours…" takes the style of this picture, one from the
  library, or one dropped on the window or pasted, from its colours and textures, never what it
  shows. "Keep as a style" keeps it among your styles to use again, rename or delete: Mado keeps
  its style and a small copy to know it by, never the picture itself, and your styles go in the
  export.
- Pencil sketch, coloured pencil, oil paint and cartoon, drawn by code with nothing to download,
  each with its strength and one setting of its own: the pencil's darkness, the brush's size, the
  cartoon's colours.
- A style goes with a look and the finishing touches: it's painted first, then the look and the
  touches go on top, and like a look it can go on just a part. Each is painted at about
  1600 × 1200 and then made the picture's size, so its strokes look the same in the preview as in
  the picture saved, and a picture made far bigger than that says its strokes will be soft.
- A painting style is a step for many at once, recipes and watch folders, and History names it.
- Each style's model comes the first time it's asked for, with its size and progress, as the
  installer's first page lists them: 6.9 MB a painter, and MicroAST (2 MB) for a picture's own
  style.

## 0.10.0 - 2026-11-23

### Added
- The Fix tab, beside Size, Looks and Edit, takes out what's wrong with a picture: noise, blur
  from a shaking camera or a moving subject, JPEG blocks and darkness. Each fix is turned on with
  its one setting and shown before and after, the line between them dragged: the brightening over
  the whole picture, every fix on a part at 100% and 400%. Mado suggests a fix only where it can
  measure the need, a JPEG's own quality and how dark a picture is, and says when it found
  nothing it can measure. The fixes are made before a picture grows, so noise and blocks come out
  first, and Save names the new picture after them ("Harbour at dusk (Brightened).jpg").
- A dark photo is brightened from its brightest parts, so a night stays a night, through a tone
  curve that keeps the highlights, then the noise that brings out is taken out; local contrast is
  a slider after it. A smooth dark sky brightened a lot doesn't band, and a picture that isn't
  dark is left as it is.
- Fix is a step for many at once, recipes and watch folders, made before the size, and History
  says what the fixes did. Each JPEG's blocks come out as hard as it was squeezed, and a picture
  with nothing for the fixes to do is left as it is, its line saying why.
- The fixes' models come the first time each is needed, with its size and progress, as the
  installer's first page lists them: SCUNet (73 MB) for noise, and JPEG blocks at Fast; FBCNN
  (288 MB) for JPEG blocks at Best; NAFNet (69 MB) for blur.

### Changed
- A picture the fixes cleaned isn't cleaned again as it's made bigger: the Size tab, and a batch's
  Size card, say so where they offered "Clean noise and blocks first".

### Fixed
- The Queue said a picture whose subject was being cut out was at its save step: it says "Cut out
  the subject 1/3".
- Many at once called any model it waited for "Best for photos" (BiRefNet lite, which cuts out at
  Best, say) and offered Fast for it: it says what each model is for, and offers Fast only for the
  photo model.

## 0.9.0 - 2026-11-23

### Added
- Search by describing a picture: the Library's search box finds pictures by what they show
  ("a red boat on the sea", "snowy mountain"), the closest first, as well as by their names. A
  search for something that isn't there finds nothing, rather than the least bad pictures.
- Search by the words in a picture: a sign, a page or a screenshot is found by the words it shows,
  however they're written (capitals and accents don't matter, and a Chinese or Japanese word is
  found anywhere in a line), with the matching words shown under each picture.
- More like this, on a picture's page: the library's pictures most like it, the most alike first.
- The results come in groups, by the words in the pictures, by what they show and by their names,
  each picture once. Many at once starts from them, and a picture opened from them goes along the
  results with the arrow keys.
- Mado reads the library for search in the background, as it looks for duplicates: it says how far
  it has got ("Read 2,340 of 18,200 so far: search covers those") in the Library, on Home and in
  Settings › General › Search, can be paused, and takes turns with the queue on the graphics card.
  A picture changed is read again; a drive that isn't connected keeps what was read of its
  pictures, and they're found, shown as away. Pictures from outside the library, in a quarantine
  or marked as damaged are never read. A picture that couldn't be read is counted and tried again
  after the next scan, and a reader that can't run says so, with Try again.
- Its reader of pictures, SigLIP (208 MB), and its reader of words at Best, PP-OCRv6 (31 MB), come
  the first time you search, each checked before it's used, as the installer's first page lists
  them; till then, a search finds pictures by name. Fast reads words with Windows' own reader, with
  nothing to download, in the languages Windows has. As this PC suits, Best where the graphics card
  makes it quick; Settings › General › Search changes it.
- A search in another language says that describing works in English, and one in a writing the
  words reader can't read (Greek, say, where Windows reads only English) says so.

### Changed
- The Library's search shows what it finds in groups, the first 500 of each, saying how many more
  there are; Many at once from a search takes every one.
- Settings › Your data shows what search keeps (search.db) once there's some, and the export holds
  the words read in each picture (words.csv).

## 0.8.0 - 2026-11-23

### Added
- Camera RAW is read, where it was only listed: CR3, NEF, ARW, DNG and the rest show by the day
  they were taken, with their camera and their size as shown, and every tool works on them as on
  any picture: Size, Looks, Edit, Many at once, recipes and watch folders, the wallpaper studio
  and favourites. The grid's tile comes from the preview the camera kept inside the RAW; the
  picture's page, its tabs and Save develop the RAW itself, with the camera's white balance, its
  own crop and turn, into Display P3, so a camera's wide colours stay wide. A RAW is never
  written: Save makes a new picture beside it, and says why Replace isn't offered.
- Mado's RAW reader, LibRaw, comes the first time Mado reads a camera RAW: a 3.5 MB download from
  LibRaw's own site, checked before it's used, as the installer's first page lists it. While it
  comes, a RAW's tile, its page, a batch and a watch folder say so, with its progress, and why if
  it didn't come (offline, or not the file the list names), with Try again. Settings › About says
  whether it's there.
- Duplicates and bursts look at camera RAW too: copies of a RAW, and bursts of RAWs, are grouped
  and reviewed as any are. A camera's RAW and its JPEG of the same moment are never taken for
  copies of each other.
- A RAW that won't develop (half copied, say) joins the pictures that won't open, and one from a
  camera Mado's RAW reader doesn't know yet says so.

### Changed
- Pick pictures offers camera RAW, and Home's drop zone lists it.
- ffmpeg's licence now comes with it, kept beside it in Mado's tools folder, and
  THIRD-PARTY-NOTICES.txt names what Mado downloads to the PC, apart from what ships inside it.

### Fixed
- Home's Made today says what an edit alone made of a picture (Cut out, Erased, Blurred or Edited)
  beside its name, where it said nothing.
- Many at once's Saving said "Into ." till a step was picked: it says only that the originals stay
  as they are till it knows where the new pictures go.
- The arrows in See it first's sizes, a recipe's steps and a watch folder's line are drawn in
  Mado's own look, where they came in another font.

## 0.7.0 - 2026-11-23

### Added
- The wallpaper studio, a new place in the rail: your monitors drawn as Windows arranges them,
  each with its name, its size and the wallpaper on it now. Pick a picture for each (from your
  favourites or the library, dropped on the window, pasted, or sent from a picture's page with
  "Make it a wallpaper"), or one laid across them all with a gap for the bezels. Each monitor's
  part is made at exactly its pixels, as the Size tab makes a picture: cropped around the subject
  (drag it to move where it's cut, zoom with the wheel, the keys or the slider) or its edges
  extended, made bigger with Fast or Best where it needs it, and honest when it's too small to
  look real. Set it as Windows' own wallpaper, or save the parts, or one picture of them all, as
  new pictures in a folder you pick. While it's made, the studio says how long it has left, and
  Stop stops it.
- Favourites: a heart on a picture's page, and on its tile in the grid (shown as you point at it,
  and always once given). The Library has Favourites of its own, searched and ordered like the
  rest, with Many at once from them. A favourite stays one when its file is moved or renamed, and
  a picture from outside your library can be one too.
- The wallpaper can change every day, once you turn it on: at 07:00 or a time you pick, a favourite
  (or a picture from one library folder) that suits each monitor, its way round and big enough,
  none again till every one has been. It's made the evening before, so the change is instant;
  closed at the time, Mado changes it as it next starts.
- Before it first sets one, Mado keeps a copy of your own wallpaper, and "Put back your own
  wallpaper" brings it back on each monitor, Windows' slideshow included. Mado's wallpapers stay
  in its own folder (those showing and the last 3 days' kept), and Settings › Your data shows
  them.

## 0.6.0 - 2026-11-23

### Added
- Pictures from anywhere: one picture from outside your library opens on its own page, with Size,
  Looks, Edit and Save as for one in it. Where the library's breadcrumb would be, it shows the
  folder it's in (a click shows it there) and "Add its folder to the library". It's never listed
  in the Library, counted or looked at for duplicates; add its folder later and it's the
  library's, its History intact. Its page follows its file: changed elsewhere (or by a Save in
  its place) it's read again, and gone it says so, or that its drive isn't connected. Several
  pictures, or a folder, open Many at once as before.
- Paste with Ctrl+V anywhere in the window (a text field still pastes words). Files copied in File
  Explorer open as if dropped; a screenshot, or a picture copied from a browser or another app,
  opens on its page, kept in Mado's own folder till you save it (as a new picture, as it is or
  made for a screen, PNG or the format you choose, into Pictures or a folder you pick); a path
  copied as words opens what it names.
- "Open in Mado" in File Explorer's right-click menu, on pictures in every format Mado reads (HEIC,
  AVIF and camera RAW too) and on folders: on Windows 11 it's under Show more options. Several
  selected open Many at once with them chosen, up to 100 at once (Windows opens nothing past that:
  open their folder instead). Mado is in Open with for its pictures too, without
  ever becoming what opens them: which app does stays yours. Settings › General turns it off, and
  uninstalling takes it away.
- `mado.exe` opens the pictures and folders named after it, quoted or not, long paths, network
  paths and any alphabet included. A Mado already running, or waiting in the tray, comes forward
  with them; one only just starting opens them once it's ready.
- A picture from outside the library not opened for a month is let go, with its copies, unless
  the queue or History still needs it; an unsaved paste goes then too. Settings › Your data shows
  what's pasted, once there is some.
- The Library tags a picture kept from a group, as its board draws it: "burst of 5", "2 copies".
  A click opens the review at that group.
- The small things: a file Mado can't read (it says the formats it reads), a path gone or a drive
  not connected, a picture too big to paste (over 67 megapixels, all Windows' clipboard hands the
  window), pictures among other files (it takes the pictures and says what it left out), a picture
  waiting in quarantine (opened to look at only), camera RAW from outside (shown as the library
  shows it), and the same picture opened twice (one page).

### Fixed
- A library folder holding Mado's own data folder no longer reads Mado's cache as pictures, and
  what Mado writes there no longer starts scans.
- A picture copied into a library folder while a scan was under way is no longer taken for gone.
- Mado no longer stops as it starts when Windows hands it a name it can't put in letters.

## 0.5.0 - 2026-11-23

### Added
- Edit by clicking: a picture's Edit tab picks a part with a click (Select), and every click after
  the first is instant. Click again to add a part, Alt-click to take some of one away, and step
  through Mado's three answers with Bigger, Smaller or the mouse wheel; Esc lets go. Parts get
  plain names, Part 1 and Part 2, never a guess at what they are.
- With what you picked: erase it (Fast, or Best for big parts and busy places), cut it out onto
  nothing (PNG or WebP), a colour or the rest of the picture blurred, blur what's behind it like a
  big camera lens, or give just that part a look.
- Erase's brush paints what clicking can't pick, such as a wire, a scratch or a sign, Alt taking
  away. Cut out finds the picture's subject without a click (Fast, or Best with the finest edges).
- Undo the last edit or start again, and hold \ to see the original. Edits are a step of the
  picture's one recipe with its size and look, made again at full size by the same Save, as a new
  picture or in the original's place with the original in quarantine. History says what was
  edited.
- Looks on just a part: the Looks tab's "Only on a part" puts a look and its touches only where you
  click, with a soft edge; Whole picture goes back. The looks' small copies show the picture as
  you've edited it.
- Cut out the subject is a step for many at once and for recipes, such as "Cut out the subject,
  then PNG into Cut-outs", with See it first, what it takes and the queue as for any step.
- The AI models for editing come the first time they're needed, each with its size and progress:
  SAM 2.1 to pick parts (156 MB), MI-GAN to erase at Fast (28 MB) and BiRefNet lite to cut out at
  Best (224 MB); LaMa erases at Best. Cutting out at Fast comes with Mado, so it works offline.
- The small things: a model to download first, and what to do offline; the graphics card busy with
  the queue; an erase that came out smooth where the picture has detail, offering Best; a picture
  changed since Mado read it; a picture too big to edit (over 100 megapixels); and Save waiting
  for a model still downloading.

## 0.4.0 - 2026-11-23

### Added
- Duplicates and bursts: Mado looks at every picture as it's read, and finds the ones saved more
  than once (the same file twice, or saved again at another size, quality or format) and bursts
  (shots a second or two apart). Home's Needs you says how many there are, and how far Mado has
  got while it's still looking.
- Review shows each group with the one Mado keeps: a burst's sharpest, otherwise the copy with the
  most pixels. Click another to keep it instead, tick to keep more than one, open one big beside
  the one kept at Fit or 100%, or say they're not the same, which Mado remembers unless a file
  changes. Duplicates and bursts can be shown apart.
- Set aside the rest of every group at once ("Set aside 212, freeing 1.4 GB"), or one group at a
  time. Each picture waits in quarantine for 30 days; History shows the whole review as one line,
  and puts back one picture or all of them. A picture that changed since Mado compared it, is open
  in another app, or is on a drive that isn't connected is left exactly as it is, and Mado says
  so.
- Won't open: Home lists the pictures whose files are damaged or were only half copied. See which
  shows each with why, to show in its folder, try again, or mark as damaged, so it isn't asked
  about again unless its file changes. A picture's own page offers Mark as damaged too.
- Space: Home shows the room on the drive most of your library is on (what's free, what your
  pictures use, what quarantine holds and what the queue needs), with a line for each other drive
  the library uses.

### Changed
- A picture open in another app no longer stops its job. The queue, or a Save, waits and tries
  again by itself every 30 seconds for 10 minutes while the others go on, and a note at the
  window's foot says so, with Try again now and Skip it. A Save that would replace it waits before
  making the picture, not after.
- A picture another app had open while Mado read it is read again a minute later, rather than
  listed as one that won't open; Try again on such a picture says it's open elsewhere and leaves
  it as it was.

## 0.3.0 - 2026-11-22

### Added
- Many at once: tick pictures in the Library and choose Many at once, or choose it from a folder's
  menu or beside a search, and make them all for a screen or a print, give them a look, or both,
  then save them as new pictures (into a folder of your choosing, "Holiday (TV 8K).jpg", "(2)"
  when a name is taken) or in place of their originals, each original waiting in quarantine for
  30 days.
- Drop pictures on Mado's window, anywhere, or pick them or a folder on Home: one picture from
  your library opens its page, and anything else opens Many at once, pictures outside your
  library too.
- See it first: three of a batch's pictures are made in full before you start, timed and sized,
  each shown before and after; open one to look closely at 100% or 400%, or try three others. The
  batch keeps them rather than making them again.
- What it takes: how long a batch will take on your PC, how much space it needs, and what's free
  on the drive, before you put it in the queue.
- The Queue, in the rail: one picture at a time on the graphics card, now, after what's waiting,
  or tonight from 23:00 till 07:00, with the PC kept awake while it works. See how far it's got
  and how long is left, pause it, cancel it all (Mado asks first), move ticked pictures next or to
  the end or take them out, and try again a picture that didn't work, with why it didn't in a
  sentence. Once a batch is done, the pictures that didn't work stay in the Queue, with Try
  again, till you clear them. The rail's badge says how far it's got, or how many wait.
- When a drive fills up, the queue pauses and says how much it needs: make the pictures that fit
  now, empty that drive's quarantine first (Mado asks once more), or wait, and it carries on by
  itself once there's room. A picture on a drive that isn't connected waits for it while the
  others go, even one whose drive is unplugged while it's being made, and a picture open in
  another app is passed over with a sentence, to try again.
- Recipes: keep a batch's steps by name, "TV 8K, then Warm film at 60%, then JPEG 95 into
  Edited", and start any batch from one; see how often and when each was used. One of your own
  looks that a recipe uses isn't deleted from under it: Mado says which recipe to change first.
- Watch folders: every new picture put in a folder is made to its recipe once it has finished
  copying, and saved as a new picture where you say, its original left as it is. What arrived
  while Mado was closed is made as it opens, and a watch folder never takes its own results or
  anything else Mado made, however its folders are named. When its new pictures can't go in the
  queue (a model to download first, say), its row says why, and it tries again a few minutes
  later. Settings can have big batches wait for the night.
- A Windows notification when a batch is done, and on Home, "Holiday is ready for the TV" with its
  folder to open, and what was made today.
- History shows a batch as one line, "Made 47 pictures for the TV overnight", with Take them away
  (or Put the originals back) for all of it, once it's all made; each picture's own line is
  still there under it. A batch made overnight stays one line, on the day it finished.

### Fixed
- A picture open in another app says so, rather than that it's damaged.
- The window's colour under the page is Graphite's, and Aluminium's in light, not another app's.

## 0.2.0 - 2026-11-22

### Added
- Give a picture a look: on its page, the Looks tab shows every look as a small copy of your
  picture (Original, Warm film, Cool film, Faded, Teal and orange, Silver, Golden hour, Night
  neon, Duotone, and Mado's own Bold colour, Sepia print, Moody blue, Cross-processed and Soft
  pastel), and the one you pick, or rest the pointer on, on the picture itself. The arrow keys go
  through them, and Strength sets how much of the look you want.
- Finishing touches: grain, a vignette, glow, fade, a light leak and dust, each with its own
  amount, drawn by Mado and the same on the preview as on the picture you save.
- Hold to see the original, or hold the \ key, to compare the picture with and without its look.
- Your own looks: import a .cube file (the kind Adobe's apps and DaVinci Resolve export), or keep
  the mix you've made, its look, strength and touches, under a name; rename them and delete them,
  Mado asking first. Backups and the export carry them, and the export holds each as a .cube file
  other apps open.
- One picture, one recipe: what you set on the Size and Looks tabs is made by one Save, so a
  picture can be made for a TV 8K and given Warm film at once ("Harbour at dusk (TV 8K, Warm
  film).jpg"), or given a look alone at its own size ("Harbour at dusk (Warm film).jpg"). History
  says what each picture was made with.
- Save stays at the foot of a picture's tools however long the column grows.

### Changed
- Open it, on a picture Mado has just made, shows the new picture as it is, without the size or
  look that made it chosen again.

### Fixed
- Previews of a picture with wide colours (a phone's Display P3) show its colours as they are.
- The export's History spreadsheet put when a picture was cleared out under the wrong heading.

## 0.1.0 - 2026-11-22

### Added
- Make a picture right for a screen or a print: on its page, the Size tab offers a phone, a
  tablet, a laptop, a 4K monitor, an ultrawide and an 8K TV, your own screens (remembered), and
  prints at 300 dpi (10 × 15 cm, A4, A3 or any size). Mado crops it around its subject, with a
  point you can drag, or draws more at its edges, and makes it exactly the size with an AI model
  on your graphics card, the photo or the drawing model as suits the picture (pixel art stays
  blocky, screenshots keep their letters), saying about how long it takes on your PC.
- Before and after at full detail: zoom to 100% or 400% on the Size tab and drag the line
  between them, or the picture, to look anywhere.
- Fast and Best: the Fast models come with Mado; Best for photos (67 MB) and LaMa, which draws
  more of a picture at its edges (209 MB), are downloaded the first time they're asked for, each
  listed in the installer and checked.
- Save as a new picture beside the original ("Harbour at dusk (TV 8K).jpg", "(2)" when that's
  taken) or in a folder you choose, or replace the original, which waits 30 days in quarantine;
  in JPEG, PNG, WebP or AVIF, keeping the date taken, the camera and the colours (a phone's wide
  colours too), and leaving out where it was taken unless you keep it. The format stays as it
  was unless you choose another (a HEIC photo, which Mado can't write, becomes JPEG); a picture
  with see-through parts keeps them, never JPEG unless you ask, and then they turn white.
- Cancel stops a picture being made at once, up to the moment it's saved; and if Mado is closed
  while it saves, the picture is finished or the original put back the next time Mado opens.
- When something goes wrong inside Mado, the window says so in plain words, not that Mado's
  engine didn't answer.
- History, in the rail: what Mado made, a week at a time; take a new picture away, put it back,
  put a replaced original back, or replace it again. A picture changed twice is put back newest
  first. What waits in quarantine is cleared out after 30 days, or emptied by hand in Settings ›
  Your data; a drive that isn't plugged in keeps its quarantine till it is.
- Settings › General has Saving: what Save offers first, where new pictures go, and whether they
  keep where a picture was taken.
- Settings › About shows This PC: its graphics card, whether the AI models run on it, how long a
  picture takes each way, which way each kind starts on, and Test again; and every download, with
  Download it again for one that's gone missing.
- Setup carries on to your folders while ffmpeg downloads, and says what your PC can do.
- Your library: add the folders your pictures live in, in Setup or later from Home or the
  Library, and Mado reads every picture in them where it is (JPEG, HEIC, PNG, WebP, AVIF, TIFF,
  BMP and GIF; camera RAW is listed, to be read later), changing nothing.
- The Library shows your pictures by the day they were taken, newest or oldest first, with your
  folders down its side as a tree; search a folder by name, and tick pictures to show them in
  their folders or copy their paths.
- A picture's page shows it large, fitted or at 100% or 400%, with when it was taken, its camera,
  its size and whether it carries a location, the pictures either side of it (the arrow keys go
  along them), and Show in folder.
- Mado keeps watching your folders: pictures you add, change or delete show within seconds, and
  what changed while Mado was closed shows as it opens.
- Home shows your library in numbers, and when Mado last read it.
- Pictures that won't open (damaged or half copied) are listed as they are, with why, and can be
  tried again once mended.
- The export now holds your library's folders, and every picture with what Mado read of it, as a
  spreadsheet.
- Mado's first window, on the foundations Kura and Maku share: Setup fetches ffmpeg, the one tool
  Mado downloads, from the list the installer shows; Settings has light or dark, Start with
  Windows, keeping Mado running when its window closes, updates, nightly backups you can restore,
  and an export of your data; and records damaged past use are offered the newest backup that
  opens.
- Mado's own mark, a round window lit in green with a hill seen through it, on its icon, in its
  window and on the downloads page.
- Mado's own look, Graphite: a mid-grey window that never tints your pictures, one green accent,
  IBM Plex type, the rail down the side and a line of facts at the foot. Its light, Aluminium,
  follows Windows, or choose it in Settings › General, where each choice shows a little picture of
  the window.

