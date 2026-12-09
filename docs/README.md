# Mado docs

Short pages, one subject each. Start with the architecture, then the page for what you're touching.
Coding agents start at [AGENTS.md](../AGENTS.md); each area (`engine/`, `app/`, `app/src-tauri/`,
`docs/`) has its own `AGENTS.md` with the direction for working there.

| Page | What it covers |
| --- | --- |
| [architecture.md](architecture.md) | The three parts (shell, UI, engine), how they talk, where data lives |
| [development.md](development.md) | Setting up this PC, running Mado, checks, the README's pictures, updating dependencies |
| [conventions.md](conventions.md) | How we write code: Python, TypeScript, Rust, tests, commits |
| [design.md](design.md) | UI and UX rules, Mado's look and its tokens, patterns |
| [releasing.md](releasing.md) | Versions, the installer, updates, third-party notices, the signing key |
| [design/](design/) | Every screen from the design canvases, as pages you can open |
| [readme/](readme/) | The README's pictures: Mado's own screens, taken from its tests with every picture in them drawn by code ([development.md](development.md#taking-the-readmes-pictures-again)) |

## The stack

Every tool Mado uses, its version on 2026-12-09, and the page that explains how Mado uses it.

| Tool | Version | Job | Page |
| --- | --- | --- | --- |
| Tauri | 2.12 | Desktop shell, window, installer, updater | [tauri.md](stack/tauri.md) |
| Rust | stable 1.99, edition 2024 | The shell's language | [tauri.md](stack/tauri.md) |
| windows-registry, windows-sys | 0.100, 0.61 | File Explorer's "Open in Mado" and Open with under HKCU; the files copied in File Explorer; a second start finding the first | [tauri.md](stack/tauri.md) |
| React | 19.3 | UI components | [react.md](stack/react.md) |
| TypeScript | 7.0 | Typed UI code (the native compiler) | [react.md](stack/react.md) |
| Vite | 8.4 | Dev server and bundler for the UI | [react.md](stack/react.md) |
| React Router | 8.5 | Navigation between sections | [react.md](stack/react.md) |
| TanStack Query | 5.108 | Fetching and caching engine data | [react.md](stack/react.md) |
| Biome | 2.6 | Lint and format for the UI | [react.md](stack/react.md) |
| Tailwind CSS | 4.3 | Styling, fed by the design tokens | [tailwind.md](stack/tailwind.md) |
| shadcn/ui, Radix | shadcn 4.21, radix-ui 1.8 | Accessible component starting points | [tailwind.md](stack/tailwind.md) |
| Lucide | 1.89 | Icons | [tailwind.md](stack/tailwind.md) |
| Fontsource | 5.3 | IBM Plex Sans and IBM Plex Mono, bundled for offline use | [tailwind.md](stack/tailwind.md) |
| Python | 3.14 | The engine's language | [python.md](stack/python.md) |
| uv | 0.13 | Python, packages, lockfile, running tools | [python.md](stack/python.md) |
| Ruff, Pyright | 0.17, 1.1.414 | Python lint, format and strict types | [python.md](stack/python.md) |
| FastAPI, Uvicorn, Pydantic | 0.166, 0.56, 2.14 | The engine's local API | [fastapi.md](stack/fastapi.md) |
| Typer | 0.29 | The engine's command line | [fastapi.md](stack/fastapi.md) |
| SQLite | bundled with Python | Mado's one database file | [sqlite.md](stack/sqlite.md) |
| Pillow | 13.0 | Reading pictures: their facts and EXIF, and the copies the window shows | [pillow.md](stack/pillow.md) |
| HDR photos | Mado's own code, on Pillow and NumPy | Gain maps (Ultra HDR, ISO 21496-1, Apple's) read, kept through every tool and written again in JPEG and AVIF; saving a picture as it is | [hdr.md](stack/hdr.md) |
| Looks | Pillow's Color3DLUT, Mado's own code | Looks as tables of colours (Mado's, `.cube` files, mixes kept), finishing touches drawn by code | [looks.md](stack/looks.md) |
| watchdog | 7.1 | Noticing new, changed and removed pictures in the library's folders | [watchdog.md](stack/watchdog.md) |
| ffmpeg | 9.0.2 (downloaded on first run) | Decoding a phone's HEIC and its gain map; making a 3D photo's video | [ffmpeg.md](stack/ffmpeg.md) |
| LibRaw | 0.22.3 (downloaded the first time a camera RAW is read) | Reading camera RAW: its facts, its camera's preview, the picture developed into Display P3 | [libraw.md](stack/libraw.md) |
| libjxl | 0.13.0 (downloaded the first time pictures are shrunk exactly) | A JPEG made into a JPEG XL that keeps every bit of it, and back; reading those JPEG XL files everywhere | [jpegxl.md](stack/jpegxl.md) |
| ONNX Runtime (DirectML) | 1.24.4 | Running the AI models on the graphics card, or the processor | [upscaling.md](stack/upscaling.md) |
| NumPy | 2.5 | The pictures' pixels as the models take them | [upscaling.md](stack/upscaling.md) |
| Real-ESRGAN models | general x4v3 and its twin, x4plus anime 6B (shipped); x4plus (downloaded) | Making pictures bigger, Fast and Best | [upscaling.md](stack/upscaling.md) |
| LaMa | big-lama, reshaped for DirectML (downloaded) | Extending a picture's edges; erasing at Best | [upscaling.md](stack/upscaling.md), [editing.md](stack/editing.md) |
| Editing models | SAM 2.1 tiny, MI-GAN v2 pipeline, BiRefNet lite (downloaded); U²-Net small (shipped) | Picking parts with a click, erasing, cutting out | [editing.md](stack/editing.md) |
| The quick fixes | SCUNet, FBCNN, NAFNet (downloaded); Mado's own code for dark photos | Noise, JPEG blocks, blur from a shaking camera or a moving subject, dark photos | [fixes.md](stack/fixes.md) |
| Painting styles | Mado's four painters and MicroAST (downloaded); Mado's own code for pencil, oil paint and cartoon | Painting a picture after a painter, in the style of any picture, or by classic means | [styles.md](stack/styles.md) |
| Depth | Depth Anything V2 Small (downloaded); Mado's own code for the lens, fog, tilt-shift and 3D photos | How far away each part is; portrait blur, fog, tilt-shift; 3D photos made with ffmpeg's H.264 | [depth.md](stack/depth.md) |
| Restoring | Microsoft's old-photo scratch detector and DDColor tiny (downloaded), LaMa; Mado's own code for faded colours | Scratches and dust found, checked and filled; a black-and-white or sepia print coloured; faded colours brought back | [restoring.md](stack/restoring.md) |
| This PC | | What the graphics card can do, tested and timed | [hardware.md](stack/hardware.md) |
| The queue | Mado's own code | Many at once: batches made one at a time, nights, room on a drive, See it first, recipes and watch folders | [queue.md](stack/queue.md) |
| Duplicates and bursts | Mado's own code, on NumPy and Pillow | Fingerprints from the thumbnails, groups, which to keep, setting the rest aside | [duplicates.md](stack/duplicates.md) |
| People | YuNet 2026may and SFace 2021dec (downloaded the first time people is turned on); Mado's own code for grouping | The faces in the library's pictures found and read on the processor, each person's grouped, named by the owner, found by name; all on the PC | [people.md](stack/people.md) |
| Renaming by date taken | Mado's own code | Names from the moment each picture was taken, reviewed, then renamed a picture at a time in the background with the library following; the checked changes deleting and shrinking use too | [renaming.md](stack/renaming.md) |
| Deleting pictures | Mado's own code | Asked first, each picture checked, set aside into its drive's quarantine with the files beside it, put back as it was; emptying a quarantine asked twice | [deleting.md](stack/deleting.md) |
| Shrinking the library | libjxl, Pillow's AVIF and WebP; Mado's own code | Pictures made smaller files that look the same, or are exactly the same, reviewed first with an estimate, each new file checked before its original goes into quarantine | [shrinking.md](stack/shrinking.md) |
| Search models | SigLIP base (int8), PP-OCRv6 small (downloaded); Windows.Media.Ocr | What a picture shows, the words in it, More like this | [search.md](stack/search.md) |
| Captions | Florence-2 base ft (q4 vision, int8 rest; downloaded) | A sentence for every picture, shown on its page and found by search | [captions.md](stack/captions.md) |
| tokenizers, pyclipper, pywinrt | 0.23, 1.4, 4.2 | SigLIP's and Florence-2's tokens; growing a line of text (DB's unclip); Windows' own reader of words | [search.md](stack/search.md) |
| Windows' desktop | IDesktopWallpaper, the display APIs and DisplayConfig, by ctypes | The wallpaper studio: the monitors, Windows' own wallpaper set, the owner's own put back, every day's change | [wallpaper.md](stack/wallpaper.md) |
| PyInstaller | 6.22 | Bundles the engine with its own Python | [pyinstaller.md](stack/pyinstaller.md) |
| Vitest, Testing Library, pytest | 5.1, 16.3, 9.2 | Tests | [testing.md](stack/testing.md) |
| GitHub Actions | | CI and releases | [github-actions.md](stack/github-actions.md) |
| NSIS | via Tauri | The Windows installer | [tauri.md](stack/tauri.md#installer) |

Tools still to come (the models for captions, and for faces once one may ship) get a page, or a
section, when they're first used.
