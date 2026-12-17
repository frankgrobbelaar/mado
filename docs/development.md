# Development

How to set up a Windows PC for Mado, run it, check it and keep it current.

## Set up once

| Tool | Why | Get it |
| --- | --- | --- |
| Visual Studio Build Tools 2022, "Desktop development with C++" | Rust's linker and the Windows SDK | `winget install Microsoft.VisualStudio.2022.BuildTools` |
| Rust (stable) | The shell | [rustup.rs](https://rustup.rs), then `rustup component add clippy rustfmt` |
| Node.js LTS | The UI's tooling | `winget install OpenJS.NodeJS.LTS` |
| pnpm 12 | UI packages | `npm install -g pnpm@latest` |
| uv | Python and the engine's packages | `winget install astral-sh.uv` (uv installs Python 3.14 itself) |
| GitHub CLI, signed in | Pushing, releases and watching CI | `winget install GitHub.cli`, then `gh auth login` |

Then, from the repo:

```powershell
cd engine; uv sync          # Python 3.14, the engine and its dev tools
cd ../app; pnpm install     # the UI, Tauri's CLI and Biome
```

WebView2, which draws the window, is part of Windows 11.

## Run Mado

```powershell
cd app; pnpm tauri dev
```

This starts Vite (the UI with hot reload), builds and opens the shell, and the shell starts the
engine from source with `uv run`. Engine data goes to `engine/.dev-data`, never to the real
`%LOCALAPPDATA%\Mado`. Rust and Python changes need a restart; UI changes appear as you save.

To work on the engine alone:

```powershell
cd engine
$env:MADO_TOKEN = "dev"; $env:MADO_DATA_DIR = ".dev-data"
uv run mado serve --port 8765        # then call http://127.0.0.1:8765/health with "Authorization: Bearer dev"
uv run mado --help                   # every command
```

## Check your work

CI runs exactly these; run them before every push.

```powershell
cd engine; uv run ruff format --check; uv run ruff check; uv run pyright; uv run pytest
cd app; pnpm check; pnpm build
cd app/src-tauri; cargo fmt --check; cargo clippy --all-targets -- -D warnings; cargo test
node --test "scripts/*.test.mjs"
cd app; pnpm build:engine; pnpm build:notices
```

`pnpm check` runs Biome, the TypeScript compiler and Vitest. The last line builds the engine as
the installer bundles it and checks every bundled part's licence (it needs `pnpm build` first);
CI then also starts the bundled engine once (`tests/test_cli.py` with `MADO_ENGINE_EXE` set). To fix formatting:
`uv run ruff format` and `uv run ruff check --fix` in `engine/`, `pnpm fix` in `app/`, `cargo fmt` in
`app/src-tauri/`.

## Common changes

**A new API endpoint.** Add a router module in `engine/src/mado/api/` (see `health.py`) and include
it in `api/__init__.py`. Test it in `engine/tests/`. Run `uv run mado openapi openapi.json`, then add
the matching type and hook to `app/src/lib/engine.tsx`. Commit both sides together.

**A schema change.** Append a migration to `engine/src/mado/migrations.py`; never edit one that has
shipped. Add a test, and include the new data in `export.py`.

**A new screen.** Build it in `app/src/features/<area>/` to its board in [design/](design/), using
the tokens and existing components. Add the route in `app/src/app.tsx`. Give it its empty, loading
and error states. Draw it and its states in a screens test (a piece's own, or
`app/src/test/pages-screens.test.tsx`) and run the check for what's cut off (below) till it finds
nothing.

**A new tool or library.** Use its latest stable version and add a page (or a section) in
[stack/](stack/) saying how Mado uses it.

## Taking the README's pictures again

The README's pictures (`docs/readme/`) are Mado's own screens. Take them again whenever a screen
one shows changes, from the repo's root:

```powershell
node scripts/readme-pictures.mjs              # every picture, into docs/readme/
node scripts/readme-pictures.mjs home size    # just these
```

It builds the UI (for its CSS and fonts), then runs `app/src/test/readme-screens.test.tsx` with
`MADO_SHOTS` set: the test draws each screen with Mado's own components and made-up data, and
writes out its DOM (without `MADO_SHOTS` it's skipped, so `pnpm check` and CI never run it). Each
screen is wrapped with the built CSS, its pictures drawn as the boards' made-up scenes
(`scripts/readme-scenes.mjs`), shot at twice its size in headless Edge, and framed as the README
shows it: 1280 × 883, the window with rounded corners and a soft shadow on a see-through
background, Home cut diagonally between Graphite and Aluminium. A stage that fits a picture to its
space is measured where Edge lays it out, and the screens are drawn again with what it measured, as
jsdom lays nothing out. Edge runs on the processor alone, its words in plain greys, in a throwaway
profile kept signed out, without sync or extensions, its own temporary files in the folder the
script deletes.

- A screen's data is in the test. Keep each picture true to itself and to the others: the folder
  list's counts are the page's own, the status bar's batch is the queue's, the owner's screens are
  the studio's monitors, and every name is made up.
- A scene is drawn by code in `readme-scenes.mjs`, never a real photo; a new one goes there.
- The script stops if any words on a screen come out in another font than Mado's (a character
  IBM Plex as Mado bundles it hasn't got, such as a typed "→", which `components/arrow.tsx`
  draws instead).
- Look at every picture before committing it: the scenes, nothing cut off or overlapping. When
  Home changes, look at where the cut falls (`split` in `PICTURES`).
- `--no-build` reuses `app/dist` as it is; `--keep` keeps the pages it shot, and says where.
- `--screens <test> --out <folder>` shoots any test's screens, each dark and light, never into
  `docs/readme/`: see [app/AGENTS.md](../app/AGENTS.md), "Pictures of a screen".

## Finding what's cut off

A card, a dashed placeholder, a tile's outline or a focus ring with a side missing is easy to miss
by eye (the owner found the Library's "No favourites yet" without its top line, under the page's
title). `scripts/cut-off.mjs` looks for every one, from the repo's root:

```powershell
node scripts/cut-off.mjs                       # every screen, 1440 × 960 and 1280 × 800, dark and light
node scripts/cut-off.mjs --screens app/src/features/x/x-screens.test.tsx   # one test's screens
node scripts/cut-off.mjs --screens app/src/test/pages-screens.test.tsx --only library --size 1280x800 --scheme dark
```

The last is quicker while fixing: one test's screens drawn, those whose names have "library" in
them looked at, at one size in one scheme.

It draws every screen the screens tests draw (each `*screens.test.tsx` in `app/src`;
`app/src/test/pages-screens.test.tsx` has every page and state the others don't), as the README's
pictures are taken: Mado's own components and made-up data, opened in headless Edge with the built
CSS, at both sizes and in both schemes, each stage measured where Edge lays it out. It follows each
line that should be whole: every side of every border that shows (cards, panels, tiles,
placeholders, fields, buttons), every outline (a ticked or chosen tile's), and every focus ring as
the keyboard shows it (after a Tab, each element Tab or the arrow keys reach, focused in turn). A
line is cut off where:

- **an ancestor clips it**: overflow hidden, paint containment (`content-visibility` too), the
  window's own edge, or a strip, list, column or card that scrolls but can't bring the line into
  sight. An outline isn't part of what a box scrolls through, so a ring at the edge of a strip or a
  list kept to a height is lost unless there's room for it inside;
- **something is painted over it**, by CSS's own painting order: a sticky page top's band, a sticky
  foot, a sibling placed after it. That's looked at with every page at its top, then with each page
  and column that scrolls stepped through all it scrolls, a view at a time, to its end. What's stuck
  there while something scrolls under it covers as meant, as does a card over the page; a fade
  counts where it's at least half opaque.

It lists each cut once: which side of what, by what, how deep, and every screen, scheme and size it
was seen on, then ends with 1 (0 when it finds nothing). `--no-build` reuses `app/dist`; `--keep`
keeps the pages it opened. A run over every screen takes about a quarter of an hour. Run it
whenever a piece adds or changes a screen, and fix what it finds at its cause;
`scripts/cut-off.test.mjs`, which CI runs, checks its parts, and its look at a page of made-up cases
in Edge. What a page top needs below it is in [app/AGENTS.md](../app/AGENTS.md).

## Updating dependencies

Mado stays on the latest versions of everything it uses, packages and AI models alike, wherever
possible (the owner, 2026-10-15). There is no Dependabot (it would open branches), so update on
`main`, ideally every couple of weeks, and look for a newer release whenever you add or touch
something:

```powershell
uv self update; cd engine; uv lock --upgrade; uv sync    # Python packages
cd ../app; pnpm update --latest                          # npm packages
cd src-tauri; rustup update; cargo update                # Rust and crates
```

Raise the minimum versions in `pyproject.toml`, `package.json` and `Cargo.toml` to match, run every
check, skim the changelogs of anything that jumped a major version, and update the versions table in
[docs/README.md](README.md). Pinned GitHub Actions are updated the same way: look up each action's
latest release and change the SHA and the version comment. pnpm refuses packages younger than a day
(a supply-chain safeguard); if the newest release is that fresh, take the one before it.

Held back on purpose (look again at each update): jsdom stays at 31.2.0, pinned exactly, since
Vitest 5.1's jsdom environment can't read the Blobs jsdom 31.3 makes, so `URL.createObjectURL`
fails in the tests and their pictures never show (2026-12-17). Take the newest jsdom once a
stable Vitest reads them (5.2 was in beta then).

### AI models and downloads

The programs Mado downloads, and the AI models its tools will use, are pinned (a release or
commit, a size and a SHA-256), so a file never changes under Mado, and so they never update by
themselves. At each update, look for the newest release of each:

| What | Pinned in | Where releases come from |
| --- | --- | --- |
| ffmpeg (an LGPL build) | `engine/src/mado/downloads.json` | the source it names (BtbN's FFmpeg-Builds) |
| ONNX Runtime with DirectML | `engine/pyproject.toml` (`onnxruntime-directml`) | PyPI; its DirectML builds lag plain ONNX Runtime's |
| Real-ESRGAN general and anime 6B models (shipped) | `engine/src/mado/assets` (README.md has their SHA-256) | exported from [Real-ESRGAN's releases](https://github.com/xinntao/Real-ESRGAN/releases) |
| RealESRGAN x4plus, LaMa (downloaded) | `engine/src/mado/downloads.json` | Mado's prerelease `models-1`, made from Real-ESRGAN's weights and Carve's LaMa ONNX |

WebView2 is Microsoft's and keeps itself current. Each AI model joins the table as its tool is
built. A newer model or build is measured before it's taken: its speed on the owner's PC, and its
quality on the same pictures its stack page measured it with. Take it when it's at least as good
and fits the time the owner accepted; then update its pin (version, addresses, sizes, SHA-256), its
licence in the notices (`engine/tools/third_party_notices.py`), its page in [stack/](stack/), the
versions table in [README.md](README.md), "The AI inside" in the [project's README](../README.md),
and the changelog. When the newest doesn't fit, the one in use stays, and its stack page says what
was tried and why, so the next update doesn't measure it again for nothing.

Other people's PCs count too: a newer model never raises what a PC needs ("What your PC needs" on
the downloads page and in the README). One that wants more memory or a stronger card than the one
it replaces comes as a choice beside the lighter one, as Best beside Fast.

## Troubleshooting

**"Are you sure you have RC.EXE in your $PATH" when building the shell.** Rust finds the Windows
SDK's resource compiler through the registry, and on some PCs that entry points at the wrong
folder. Set the user variable `RC` to rc.exe, then open a new terminal:

```powershell
[Environment]::SetEnvironmentVariable('RC', 'C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64\rc.exe', 'User')
```

**The window says "Mado's engine isn't running".** "Copy details" (when shown) has the engine's last error lines.
In development, run `uv sync` in `engine/`; the engine's own log is `engine/.dev-data/logs/engine.log`.

**Port 1420 is busy.** A previous `pnpm tauri dev` left Vite running; close it or end the `node`
process using that port.
