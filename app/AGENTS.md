# App UI: guide for coding agents

The UI lives in `app/src`: React 19, TypeScript 7, Tailwind 4, built by Vite. The Rust shell in
`app/src-tauri` has [its own guide](src-tauri/AGENTS.md). Start with [../AGENTS.md](../AGENTS.md)
and [../CLAUDE.md](../CLAUDE.md).

## Where it stands

The window's frame (the title bar, the nav rail with Home, the Library, the Queue with its badge,
History and Settings, the status bar with what the page in view says of itself
(`components/shell/status-note.tsx`), and pictures from anywhere: dropped on it, pasted with Ctrl+V,
or handed over by Windows (`components/shell/opening.tsx`, `features/batch/open.ts`, with its notes
at the window's foot)), Setup (Tools, which can be left while ffmpeg downloads, with This PC; then
Your folders), Home (`features/home/`: the library in one line with Add a folder; the one way in,
Drop or paste pictures here, with Pick pictures and Pick a folder; Needs you only while something
needs the owner, a line each, `needs-you.tsx`: a drive short of room, a batch done, duplicates and
bursts to review, the pictures that won't open in a card; and the owner's own pictures in rows that
line up, the newest and Made today, `pictures-row.tsx`), the wallpaper studio
(`features/wallpaper/`: the monitors drawn as Windows arranges them, a picture for each or one
across all, cut by dragging and zooming, This wallpaper and Every day, picking, saving as pictures,
putting back; it takes what's dropped or pasted through `components/shell/claim.tsx`), favourites
(the heart, `components/heart.tsx`, on a picture's page and its tile; the Library's Favourites),
people (`features/people/`: the People place in the Library, under Favourites, its invitation
first; each person round with their name or "Add a name"; a person's pictures with their top,
named in place, the same person as someone, hidden, "Not Ana" on the ticked; who's in a picture
under its name, a face's card; `features/settings/people-panel.tsx`), the review of duplicates and bursts
(`features/duplicates/`: the groups, keeping another or more than one, Not the same, setting the
rest aside, a picture big beside the one kept), renaming by date taken (`features/rename/`: the review of new names a folder at a
time, opened from a folder's menu, the ticked bar or All pictures' menu, its choices one plain
value a shared Undo can wrap; the renaming going on, Stop, what kept its name and why), deleting
pictures (`features/deleting/`: the card that asks first, from a picture's page, the ticked bar
or the Delete key, then shows the deleting going on; the note with Undo at the window's foot,
`DeletingProvider` wrapping the window), shrinking the library (`features/shrink/`: the review of
what would become smaller files and what stays and why, Exact or Smaller with what opens the new
files, the folders with what each frees (an estimate, said), libjxl on its way, the shrinking going
on with Pause and Stop, and what it left), the Library (the folders as a tree, the pictures by
the day they were taken, ticks, and Many at once from the ticks, a folder's menu or a search; a
search's results in groups, by the words in the pictures, what they show and their names, with
what search is doing above them, and More like this: `features/library/search-results.tsx`), Many
at once (`features/batch/`: the steps with Change, See it first, When, Saving, What it takes), the
Queue (`features/queue/`), Recipes and watch folders (`features/recipes/`), a picture's page, in the
library or from outside it (`/pictures/:id`: where it lives in place of the breadcrumb, with "Add
its folder to the library"; pasted; or in a quarantine, to look at only:
`features/picture/outside.tsx`), its caption under its name (`caption.tsx`: Mado's, marked
"Mado's guess", or the owner's own words, edited in place with Enter and Esc; why there's none
yet; the caption as each stage's picture's `aria-description`), the picture large at Fit, 100% or
400%, its neighbours, and its tools column: the Size tab, with the shape over the picture, before and after at full detail when
zoomed; the Looks tab, every look as a small copy of the picture, its strength, the painting
styles (`styles-section.tsx`, `painting.ts`: Mado's painters, the classic means and the owner's
own styles as small copies, a picture of the owner's as the style and "Keep as a style", strength,
the picture's own colours, a classic one's setting, each model downloaded the first time), the
finishing touches, "Only on a part", the owner's own looks, and "Hold to see the original"; the Edit tab
(`edit-tab.tsx`, `edit-stage.tsx`, `editing.ts`: Select, Erase and Cut out, what's picked and what
to do with it, the brush and Start again, each model downloaded the first time); the Fix tab
(`fix-tab.tsx`, `fix-stage.tsx`, `fixes.ts`: noise, blur, JPEG blocks and dark photos, each with its
one setting, what Mado suggests, before and after fitted or at full detail, each model downloaded
the first time; restoring an old photo at its top, `restore-section.tsx`, `scratch-stage.tsx`,
`restore.ts`: the scratches' mask shown on the stage and checked with the brush before they're
filled, colour or faded colours with a strength); the Depth tab (`depth-tab.tsx`, `depth-stage.tsx`, `depth.ts`, `motion.ts`:
portrait blur in focus where the picture is clicked, fog, tilt-shift's band dragged on the picture,
and the 3D photo, made, played on the stage and saved); one Save for all five (a 3D photo has its
own), which with nothing chosen saves the picture as it is, always as a new picture (the plan's
`asIs`: a tab's own plan state ignores it), the save dialog keeping an HDR photo's gain map ("Its
HDR (the gain map)", greyed with why where the format or the recipe can't keep it), and the job
making it; an HDR photo's "HDR" tag on its tile and in its page's facts, as "RAW" is), History
(a week at a time, a batch, a review or a renaming as one line (a renaming's pictures 30 at a
time, a RAW and its JPEG one line, what it left and why) with
Take them away or Put them back, take away and put back, replace again), Settings (General with
Saving and Search, captions' switch and progress among it; AI and tools, `ai-and-tools.tsx`: every
AI model and tool Mado uses in its group, what each does and when it comes, where it stands by
shape, its size, Download, Remove from this PC and its official page, with what's on this PC and
what isn't and All, On this PC and Not downloaded; Your data with Set aside and emptying it asked
twice, Updates, About with This PC), Undo and Redo before anything's applied (a picture's page on every tab,
Many at once, a recipe's card, the duplicates review, the renaming review and the shrinking
review: `lib/history.ts`,
`components/undo.tsx`), the
update card, the notes at the window's foot (a picture open in another app among them,
`components/shell/in-use.tsx`), and the way back from damaged records. Mado's own screens come from
its design canvas.

## Build to the design

- Every screen has a board on Mado's design canvas, snapshotted in `docs/design/`. Match it:
  layout, spacing, copy, states. Its inline values map one to one to the tokens in
  `src/styles/tokens.css`.
- `src/styles/tokens.css` is Graphite, the owner's pick, value for value from the Tokens board
  of the Mado Screens canvas (docs/design/screens/), with Aluminium for light. Never change a
  value unasked; build every screen to its board.
- Light and dark come from the same classes: every colour token holds both (`light-dark()`), and
  the page follows the window's theme. So no `white/…` or `black/…` on the interface (`bg-tint/6`,
  `border-rule`, `bg-field`, `bg-well` instead); white and black only on pictures, and in a part
  that stays dark, which carries `scheme-dark`. Check a new screen in both: `color-scheme: light`
  on `<html>` shows it light.
- One primary action per view; the rest are secondary or ghost buttons.
- Every screen designs its loading, empty and error states: name the problem, say what Mado did,
  offer the next step.
- Motion: `ease-mado`, 120 / 200 / 320 ms, `animate-fade-up` for entrances. Reduced motion is
  handled globally; don't work around it.
- Accessible as built: real `<button>` and `<a>`, labels on icon-only buttons, visible focus, a
  keyboard path for everything, `role="alert"` or `role="status"` for messages that appear.
- Only the page scrolls. A page starts with its top, its header or a breadcrumb, carrying
  `page-top`, so it stays put while the rest scrolls under it. Below itself it paints a band
  0.625rem deep in the window's colour, so what scrolls up disappears a little below the title. At
  rest the band must cover nothing, so what follows a page top starts at least 0.875rem below it
  (the band, then a focus ring's 4px): the page's own `gap-6`, or the Library's `gap-3.5`.
- Nothing is cut off. A focus ring reaches 4px outside its element (2px off its edge, 2px wide) and
  a chosen tile's outline 3px, and neither is part of what a box scrolls through: leave them that
  room inside anything that clips (a strip or list that scrolls, a tile with overflow hidden, a box
  with `content-visibility` as the Library's days have, the window's own edge), or draw the ring
  inside (`outline-offset-[-2px]`, as a link over a whole tile does). Among tiles that touch, an
  outline drawn with its own tile lies under the next one: draw the outlines in a layer over all of
  them (the wallpaper studio's chosen monitors: `z-3`, `pointer-events-none`, the tiles' own
  `scheme-dark`), and lift a focused tile over the rest (`focus-visible:z-2`). `node
  scripts/cut-off.mjs` finds every card, outline and focus ring cut off on the screens the screens
  tests draw ([docs/development.md](../docs/development.md), "Finding what's cut off"): run it on a
  screen you add or change.
- More about one thing opens in a card over the page (`components/ui/dialog.tsx`): below the
  title bar, the page dimming behind it, closed by Escape, its cross or a click beside it, with a
  header (`DialogHeader`). The card itself takes the focus as it opens, not its first button. A
  long card scrolls inside its body, its foot (`DialogFooter`) staying put. Panels with a heading
  are `components/panel.tsx` (`features/settings/panel.tsx` in Settings).
- While Mado's records are damaged, the way back (`features/records/`) stands in for every page
  (`components/shell/app-shell.tsx`): the engine answers nothing else.
- Until setup is done, Home leads to it (`features/setup/`); its Tools step fetches what the
  engine's downloads list marks `setup`, then saves `setUp`.
- The window can't open addresses itself: the shell opens the downloads page and any other web
  page for it (`lib/links.ts`: `openDownloadsPage`, and `openLink`, http and https only), and
  folders and files in Explorer (`lib/explorer.ts`).

## Where things go

| What | Where |
| --- | --- |
| A screen and its parts | `src/features/<area>/` (`home/`, `settings/`, `setup/`, …) |
| Shared primitives (buttons, switches, dialogs…) | `src/components/ui/` |
| The window frame (title bar, nav rail, update card, the notes at its foot) | `src/components/shell/` |
| Talking to the engine and the shell | `src/lib/engine.tsx`, `src/lib/updates.ts`, `src/lib/screens.ts` |
| Tokens and global styles | `src/styles/` |
| Routes | `src/app.tsx`; nav items, and the one a new page lights (`sectionOf`), in `src/components/shell/sections.ts` |

## Data

- Engine data comes only through `src/lib/engine.tsx`: add a typed hook per endpoint
  (`export const useTools = () => useEngineQuery<Tool[]>("/tools")`), with its type mirroring
  `engine/openapi.json`. Changes use `useEngineAction` and refresh the queries they affect.
- No `fetch` or `invoke` outside `src/lib/`.
- What changes on disk (in File Explorer) reaches every screen through `useKeepingUp` in
  `AppShell`: the engine's count of changes (`/changed`), asked every second, asks again for
  every query a change on disk can change (`changedOnDisk` in `lib/engine.tsx`: add a new one
  there), shown or not; and the window's focus asks again for what's shown (`lib/focus.ts`,
  TanStack's `focusManager` told by Tauri's focus event). A query whose answer only follows a
  picture's version (a tool's plan) stays out of it, and one that mustn't be asked again on focus
  says `refetchOnWindowFocus: false`.
- Pictures the engine serves (thumbnails, views, a picture at full size) come through
  `usePictureImage(pictureAddress(picture, "thumbnail"))`: fetched with the token and shown as an
  object URL, let go when the address goes null. A long grid fetches thumbnails only as they near
  the view (`features/library/near.ts`).
- A list's place (its folder, search and order) lives in its address (`shownFrom`,
  `shownQuery`), so a picture opened from it, its neighbours and Back keep it.
- Local state stays in components. Add a global store only when two distant screens truly share
  client-side state.

## Components

- Reuse what exists (`Button`, `Toggle`, `EmptyState`, and `EngineProblem` for a screen whose data
  didn't come) before adding anything. Mado's camera RAW reader on its way is
  `components/raw-reader.tsx` (`useRawReader`, `RawReaderNote`, `useWhenReaderComes`): a RAW
  waiting for it (`state: "waiting"`) says so on its tile, its page, a batch and Home; a picture's
  `raw` is never offered Replace.
- New primitives start from shadcn/ui (`pnpm dlx shadcn@latest add <name>`) and are restyled to
  the tokens. They live in `src/components/ui/` and open with a comment naming shadcn/ui and
  `LICENSE-shadcn.txt`.
- A new npm package needs a licence on the allowed list in
  `engine/tools/third_party_notices.py`; `pnpm build:installer` stops otherwise.
- Merge classes with `cn()`. New font sizes or radii also go in `fontSizes` and `radii` in
  `src/lib/utils.ts` (a test checks).
- Icons from `lucide-react`; decorative ones get `aria-hidden="true"`.
- Words only in characters the bundled IBM Plex has (Latin and its punctuation, no arrows): an
  arrow between words is `<Arrow said="to" />` (`components/arrow.tsx`), never a typed "→", which
  comes in another font.
- No real pictures, titles or people in the UI, its tests or its examples: made-up names, and
  pictures drawn by code.

## Undo before applying

A page whose choices wait for an action that applies them (Save, "Put 48 in the queue", Keep it,
Set aside, Rename) has Undo and Redo, all of them one way, so a new page gets them by doing the same:

- Hold the choices in `useHistory` (`lib/history.ts`) instead of `useState`: one snapshot of
  everything the action would apply, `history.value`. A choice is `history.set(next)`; a change
  that isn't the owner's (an outline drawn again, a card closing on a step that does nothing) is
  `history.quietly(next)`; what can't come back (a version that's gone, a look deleted) is
  `history.rewrite(each)`, taking it out of every step; another subject (another picture) is
  `history.reset(start)`. Keep what's only how the page is used (a tab, the zoom, a brush's size)
  out of it.
- Give it `describe(before, after)`: the step in plain words for the buttons ("Warm film at 60%",
  "Kept IMG_2043.jpg"), and a `merge` key for a drag or a held key, so a slider's drag is one
  step. Everything changed in one handler is one step by itself; a result that arrives on its own
  (an edit made, a part picked) is set with `merge: null`.
- Put `UndoButtons` (`components/undo.tsx`) in the page's header, before its primary action, and
  call `useUndoKeys(history, { disabled })`: Ctrl+Z, Ctrl+Y and Ctrl+Shift+Z, text fields keeping
  their own. Pass `dialogs: true` when the page's cards change its choices (a batch's step cards),
  and `disabled` while something on its way would land as a step of its own.
- Where a choice is written to the engine as it's made (the duplicates review), write the
  difference between the last snapshot written and the one shown, in an effect, so Undo and Redo
  write it back as a choice does (`features/duplicates/review.ts`'s `writes`).
- Never undo what's applied: once the action runs, take its subject out of the history (the review
  rewrites the groups set aside away) or let the page go.

## Pictures of a screen

To look at a screen as Mado draws it, light and dark, without running Mado (or to show it in the
README), shoot it from a test, as `src/test/readme-screens.test.tsx` shoots the README's:

- Draw it as the other tests do, in `AppShell` with made-up data, and call `dump("name")` from
  `src/test/shots.ts` once it has settled. Pictures come as `scene("harbour")` answers (the scenes
  in `scripts/readme-scenes.mjs`, drawn by code), after `drawScenes()`; call
  `measuredBoxes("name")` before drawing, for a stage that fits a picture to its space. An
  element marked `data-shot-top` as it's dumped is shot scrolled to the top of its column.
- Wrap it in `describe.runIf(SHOTS)`, so it runs only when asked: it can stay in the repo.
- From the repo's root:
  `node scripts/readme-pictures.mjs --screens app/src/features/<area>/<name>.test.tsx --out <folder>`
  shoots each screen at 1440 × 960, dark and light, with Mado's fonts, into that folder, and warns
  of any words that came out in another font.
- `src/test/pages-screens.test.tsx` draws every page and state no other screens test does (Home
  and its states, the Library's empty states, the Queue, Recipes, History, duplicates, the studio's cards,
  Settings' sections, Setup, damaged records): add a page's new state there, or to its piece's own
  screens test, and `node scripts/cut-off.mjs` looks it over with the rest.

## Commands

```powershell
pnpm tauri dev      # run Mado (UI with hot reload, shell, engine)
pnpm check          # Biome, TypeScript, Vitest
pnpm fix            # format and apply safe lint fixes
pnpm test:watch     # tests while you work
```

## Done means

`pnpm check` and `pnpm build` are green; the screen matches its board and works in the running app
with its loading, empty and error states; tests cover what a person sees and does.
