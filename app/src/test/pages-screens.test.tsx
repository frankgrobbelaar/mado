/**
 * Every page of Mado and its states, as Mado draws them, written out for scripts/cut-off.mjs to
 * look over (docs/development.md, "Finding what's cut off"), or to be shot in dark and light:
 *
 *   node scripts/readme-pictures.mjs --screens app/src/test/pages-screens.test.tsx --out <folder>
 *
 * The screens the other screens tests don't draw: Home with nothing that needs the owner, empty,
 * while a library is first read, with everything that needs the owner (drives short of room
 * among it), and its card of the pictures that won't open; the Library empty, with no favourites
 * yet and with some, being read, a folder with nothing in it yet or not connected, all of it, and
 * a folder's card; a picture from outside the library, pasted, in a quarantine and one that won't
 * open, the Edit tab before a click, the Size tab at 100%, and one gone; Many at once with nothing
 * picked and a step's card; the Queue working, waiting for room, done with some that didn't work,
 * empty, and when the engine fails; Recipes and watch folders, empty and a recipe's card; History
 * and History empty; duplicates and bursts, empty, and a picture big beside the one kept; the
 * wallpaper studio with nothing chosen, Every day, One across all, no monitors, and the picking
 * card with pictures and with no favourites; files dragged over the window; Settings' sections;
 * Setup's two steps; and damaged records. Skipped unless MADO_SHOTS names a folder. Every picture
 * is a scene the shoot draws by code, every name made up.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, it, vi } from "vitest";
import { AppShell } from "@/components/shell/app-shell";
import { BatchPage } from "@/features/batch/batch-page";
import { DuplicatesPage } from "@/features/duplicates/duplicates-page";
import { HistoryPage } from "@/features/history/history-page";
import { HomePage } from "@/features/home/home-page";
import { LibraryPage } from "@/features/library/library-page";
import { PicturePage } from "@/features/picture/picture-page";
import { QueuePage } from "@/features/queue/queue-page";
import { RecipesPage } from "@/features/recipes/recipes-page";
import { SettingsPage } from "@/features/settings/settings-page";
import { SetupPage } from "@/features/setup/setup-page";
import { WallpaperPage } from "@/features/wallpaper/wallpaper-page";
import { EngineProvider, type PictureItem, type Tool } from "@/lib/engine";
import {
  batch,
  captionModel,
  choice,
  DATA,
  duplicates,
  entry,
  FOLDERS,
  faceModels,
  fakeEngine,
  jpegXlLibrary,
  LIBRARY,
  LOOKS,
  monitor,
  outsidePicture,
  PC,
  PICKED,
  page,
  part,
  picture,
  pictureDetails,
  plan,
  queue,
  READY,
  RECIPE,
  rawReader,
  SAMPLES,
  SETTINGS,
  SIZES,
  STYLES,
  scanDone,
  searchModel,
  studio,
  styleTool,
  takes,
  WATCH_FOLDERS,
} from "./engine";
import { drawScenes, dump, measuredBoxes, SHOTS, scene } from "./shots";

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));
vi.mock("@tauri-apps/api/window", () => ({
  getCurrentWindow: () => ({ minimize() {}, toggleMaximize() {}, close() {} }),
}));
/** Files dragged over the window, as Tauri tells of them: `drag.over()` brings them over it. */
const drag = vi.hoisted(() => ({
  told: null as null | ((event: { payload: { type: string; paths: string[] } }) => void),
  over() {
    this.told?.({ payload: { type: "enter", paths: [] } });
  },
}));
vi.mock("@tauri-apps/api/webview", () => ({
  getCurrentWebview: () => ({
    onDragDropEvent: async (told: typeof drag.told) => {
      drag.told = told;
      return () => {};
    },
  }),
}));

/** Phone's pictures, newest first, each with the scene drawn for it. */
const PHONE: [PictureItem, string][] = [
  [picture(10, "Night market.jpg", "2026-11-14T21:10:00"), "night-market"],
  [picture(11, "Harbour at dusk.heic", "2026-11-14T18:42:07", { favourite: true }), "harbour"],
  [picture(12, "Little sail.jpg", "2026-11-14T16:05:00"), "little-sail"],
  [picture(13, "Low tide.jpg", "2026-11-14T14:20:00"), "low-tide"],
  [picture(14, "Spring meadow.heic", "2026-11-14T11:31:00"), "spring-meadow"],
  [picture(20, "Warm dunes.jpg", "2026-11-13T17:20:00", { favourite: true }), "warm-dunes"],
  [picture(21, "Garden rose.jpg", "2026-11-13T15:47:00", { favourite: true }), "garden-rose"],
  [picture(22, "Red canyon.jpg", "2026-11-13T12:30:00"), "red-canyon"],
  [picture(24, "Snowfield.jpg", "2026-11-13T10:02:00"), "snowfield"],
  [picture(25, "Misty pines.jpg", "2026-11-13T09:12:00"), "misty-pines"],
];
const SCENES = new Map(PHONE.map(([item, drawn]) => [item.id, drawn]));
const ITEMS = PHONE.map(([item]) => item);
const LOVED = ITEMS.filter((each) => each.favourite);

const FFMPEG: Tool = {
  id: "ffmpeg",
  name: "ffmpeg",
  version: "9.0.2",
  purpose: "Reads and writes picture formats.",
  comes: "Comes down when Mado first starts.",
  licence: "LGPL-2.1-or-later",
  home: "https://ffmpeg.org",
  group: "tools",
  size: 76_972_461,
  when: "setup",
  state: "ready",
  done: 76_972_461,
  problem: null,
};

/** Settings › AI and tools' list: one of each group, here, coming, not here yet and not come. */
const AI_AND_TOOLS: Tool[] = [
  {
    ...FFMPEG,
    id: "realesr-general-x4v3",
    name: "Real-ESRGAN general",
    version: "0.2.5.0",
    purpose:
      "The Fast model for photos and drawings: makes a picture four times bigger in moments.",
    comes: "Comes with Mado.",
    licence: "BSD-3-Clause",
    home: "https://github.com/xinntao/Real-ESRGAN",
    group: "bigger",
    size: 4_868_045,
    when: "shipped",
    done: 4_868_045,
  },
  {
    ...FFMPEG,
    id: "lama",
    name: "LaMa",
    version: "models-1",
    purpose: "Draws more of a picture at its edges, to extend it to a screen's shape.",
    comes: "Comes down the first time any of these is asked for.",
    licence: "Apache-2.0",
    home: "https://github.com/advimman/lama",
    group: "editing",
    size: 209_176_178,
    when: "asked",
    state: "downloading",
    done: 87_854_000,
  },
  {
    ...FFMPEG,
    id: "nafnet",
    name: "NAFNet",
    version: "models-3",
    purpose: "Mends the blur of a shaking camera or a moving subject.",
    comes: "Comes down the first time the blur fix is asked for.",
    licence: "MIT",
    home: "https://github.com/megvii-research/NAFNet",
    group: "fixing",
    size: 68_940_956,
    when: "asked",
    state: "failed",
    done: 0,
    problem: "The download was cut off. Mado tries again the next time it's needed.",
  },
  styleTool("style-van-gogh-starry-night", "After Van Gogh"),
  styleTool("style-hokusai-great-wave", "After Hokusai", "missing"),
  searchModel("siglip-base-patch16-224"),
  captionModel({ state: "missing", done: 0 }),
  ...faceModels("missing"),
  FFMPEG,
  rawReader("ready"),
  jpegXlLibrary("missing"),
  {
    ...FFMPEG,
    id: "webview2",
    name: "Microsoft Edge WebView2",
    version: "",
    purpose: "Draws Mado's window.",
    comes: "Part of Windows 11.",
    licence: "Microsoft's WebView2 Runtime terms",
    home: "https://developer.microsoft.com/microsoft-edge/webview2/",
    size: 0,
    when: "windows",
    done: 0,
  },
];

/** What every screen's engine answers: the made-up library, nothing in the queue. */
const EVERYWHERE: Record<string, unknown> = {
  "/health": { status: "ok", version: "0.14.0", dataDir: DATA.folder, schemaVersion: 9 },
  "/settings": SETTINGS,
  "/library": { ...LIBRARY, favourites: LOVED.length },
  "/folders": FOLDERS,
  "/scan": scanDone(),
  "/records": null,
  "/pc": PC,
  "/jobs": [],
  "/jobs/held": [],
  "/tools": [FFMPEG],
  "/sizes": SIZES,
  "/looks": LOOKS,
  "/styles": STYLES,
  "/recipes": [RECIPE],
  "/watch-folders": WATCH_FOLDERS,
  "/data": DATA,
  "/backups": { backups: [], restored: null },
  "/quarantine": [],
  "/batches/done": [],
  "/history/today": [],
  "/pictures/newest": ITEMS.slice(0, 6),
  "/space": [],
  "/duplicates": duplicates({ groups: [], duplicates: 0, bursts: 0, pictures: 0, bytes: 0 }),
  "POST /screens": [],
  "/queue/now": {
    working: false,
    paused: false,
    batch: null,
    over: 0,
    total: 0,
    progress: 0,
    waiting: 0,
  },
};

/** Pictures made today, by their line of History, and the scene each is drawn as. */
const MADE_SCENES: Record<number, string> = {
  61: "harbour",
  62: "snowfield",
  63: "misty-pines/look=warm-film/strength=.6",
};

/** The made-up pictures the engine sends: each picture's scene, as the screen asks for it. */
function pictureFor(url: URL): Response | undefined {
  const copy = url.pathname.match(/^\/pictures\/(\d+)\/(thumbnail|view|full)$/);
  if (copy) return scene(SCENES.get(Number(copy[1])) ?? "harbour");
  const made = url.pathname.match(/^\/history\/(\d+)\/thumbnail$/);
  if (made) return scene(MADE_SCENES[Number(made[1])] ?? "harbour");
  if (/^\/wallpaper\/monitors\/[\w-]+\/wallpaper$/.test(url.pathname)) return scene("still-lake");
  if (/^\/batches\/samples\/\w+\/\d\/(before|after|full)$/.test(url.pathname))
    return scene("warm-dunes");
  return undefined;
}

/** The engine for a screen: what every screen has, `answers`, and the pictures. */
function engine(answers: Record<string, unknown>) {
  const fetch = fakeEngine({ ...EVERYWHERE, ...answers });
  const answer = fetch.getMockImplementation();
  fetch.mockImplementation(async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    return (
      pictureFor(url) ??
      (answer ? answer(input, init) : Response.json({ detail: "Not found" }, { status: 404 }))
    );
  });
}

/** A page in the window as Mado draws it: `route` as app.tsx routes it, opened at `at`, in the
 * shell unless it's Setup, which has its own frame. */
function draw(route: string, at: string, element: ReactNode, state?: unknown) {
  shell.invoke.mockImplementation(async (command: string) => {
    if (command === "engine_status") return READY;
    if (command === "screens") return [{ width: 2560, height: 1440, main: true }];
    return undefined;
  });
  const [pathname = at, search] = at.split("?");
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queries}>
      <EngineProvider>
        <MemoryRouter initialEntries={[{ pathname, search: search ? `?${search}` : "", state }]}>
          <Routes>
            {route === "/setup" ? (
              <Route path={route} element={element} />
            ) : (
              <Route element={<AppShell />}>
                <Route path={route} element={element} />
              </Route>
            )}
          </Routes>
        </MemoryRouter>
      </EngineProvider>
    </QueryClientProvider>,
  );
}

/** Lets the page settle: the engine's answers in, the pictures asked for and shown. */
async function settle(ms = 1200) {
  for (let waited = 0; waited < ms; waited += 100) {
    await act(async () => {
      await new Promise((done) => setTimeout(done, 100));
    });
  }
}

/** A screen drawn and written out once it shows `shows`. */
async function shot(
  name: string,
  shows: string | RegExp,
  drawIt: () => void,
  then?: () => Promise<void>,
) {
  await measuredBoxes(name);
  drawIt();
  await screen.findAllByText(shows, {}, { timeout: 4000 });
  await then?.();
  await settle();
  await dump(name);
}

/** A picture in Phone, opened as its page asks for it: its details and its neighbours. */
function opened(id: number, overrides: Partial<ReturnType<typeof pictureDetails>> = {}) {
  const item = ITEMS.find((each) => each.id === id) as PictureItem;
  const at = ITEMS.indexOf(item);
  return {
    [`/pictures/${id}`]: pictureDetails(item, { camera: null, ...overrides }),
    [`/pictures/${id}/neighbours`]: {
      before: ITEMS.slice(Math.max(at - 1, 0), at),
      after: ITEMS.slice(at + 1, at + 9),
    },
    [`POST /pictures/${id}/plan`]: plan({ width: 4032, height: 3024, label: "", sides: "none" }),
  };
}

describe.runIf(SHOTS)("Every page and its states", () => {
  beforeEach(() => drawScenes());
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("home-empty", async () => {
    engine({ "/library": { ...LIBRARY, folders: 0, pictures: 0, parts: [] }, "/folders": [] });
    await shot("home-empty", /Add a folder/, () => draw("/", "/", <HomePage />));
  });

  it("home", async () => {
    // Nothing needs the owner: the way in, then their own pictures.
    engine({
      "/library": { ...LIBRARY, broken: 0, favourites: 3 },
      "/history/today": [
        { id: 61, name: "Harbour at dusk", madeFor: "TV 8K", look: null, edit: null },
        { id: 62, name: "Snowfield", madeFor: "A3 print", look: null, edit: null },
        { id: 63, name: "Misty pines", madeFor: null, look: "Warm film at 60%", edit: null },
      ],
    });
    await shot("home", "Made today", () => draw("/", "/", <HomePage />));
  });

  it("home-reading", async () => {
    // The first read of a library, nothing read yet: the newest pictures' places wait.
    engine({
      "/library": { ...LIBRARY, pictures: 0, size: 0, broken: 0, parts: [] },
      "/scan": scanDone({ state: "running", stage: "reading", read: 0, toRead: 4812 }),
      "/pictures/newest": [],
    });
    await shot("home-reading", /as Mado reads your folders/, () => draw("/", "/", <HomePage />));
  });

  it("home-needs", async () => {
    engine({
      "/library": { ...LIBRARY, broken: 2, damaged: 1, favourites: 3 },
      "/library/wont-open": {
        pictures: [
          {
            id: 32,
            name: "Old pier.tif",
            path: "E:\\Scans\\1990\\Old pier.tif",
            folder: "E:\\Scans\\1990",
            format: "TIF",
            size: 61_000_000,
            problem: "The file is damaged or was only half copied: image file is truncated.",
            version: "v32",
          },
          {
            id: 33,
            name: "Postcard.jpg",
            path: "E:\\Scans\\Postcard.jpg",
            folder: "E:\\Scans",
            format: "JPEG",
            size: 900_000,
            problem: "Mado can't tell what kind of picture it is.",
            version: "v33",
          },
        ],
        damaged: 1,
      },
      "/duplicates": duplicates({ duplicates: 120, bursts: 92, pictures: 212 }),
      "/batches/done": [batch({ done: 47, failed: 1, waiting: 0, progress: 1, finishedAt: null })],
      "/space": [
        {
          drive: "D:",
          why: "paused",
          free: 3_400_000_000,
          queue: 4_600_000_000,
          quarantine: 1_400_000_000,
        },
        { drive: "E:", why: "low", free: 1_500_000_000, queue: 0, quarantine: 0 },
      ],
      "/history/today": [
        { id: 61, name: "Harbour at dusk", madeFor: "TV 8K", look: null, edit: null },
        { id: 62, name: "Snowfield", madeFor: "A3 print", look: null, edit: null },
      ],
    });
    await shot("home-needs", "Needs you", () => draw("/", "/", <HomePage />));
  });

  it("home-wont-open", async () => {
    engine({
      "/library": { ...LIBRARY, broken: 1 },
      "/library/wont-open": {
        pictures: [
          {
            id: 32,
            name: "Old pier.tif",
            path: "E:\\Scans\\1990\\Old pier.tif",
            folder: "E:\\Scans\\1990",
            format: "TIF",
            size: 61_000_000,
            problem: "The file is damaged or was only half copied: image file is truncated.",
            version: "v32",
          },
        ],
        damaged: 0,
      },
    });
    await shot(
      "home-wont-open",
      "Needs you",
      () => draw("/", "/", <HomePage />),
      async () => {
        fireEvent.click(await screen.findByRole("button", { name: "See which" }));
        await within(await screen.findByRole("dialog")).findByText("Old pier.tif");
      },
    );
  });

  it("library-empty", async () => {
    engine({ "/folders": [], "/library": { ...LIBRARY, folders: 0, pictures: 0, parts: [] } });
    await shot("library-empty", /Add a folder/, () =>
      draw("/library", "/library", <LibraryPage />),
    );
  });

  it("library-favourites-empty", async () => {
    engine({ "/library": { ...LIBRARY, favourites: 0 }, "/pictures": page([]) });
    await shot("library-favourites-empty", "No favourites yet", () =>
      draw("/library", "/library?favourites=1", <LibraryPage />),
    );
  });

  it("library-favourites", async () => {
    engine({ "/pictures": page(LOVED) });
    await shot("library-favourites", /Garden rose/, () =>
      draw("/library", "/library?favourites=1", <LibraryPage />),
    );
  });

  it("library-all", async () => {
    engine({ "/pictures": page(ITEMS, "page-2", 4812) });
    await shot("library-all", /Night market/, () => draw("/library", "/library", <LibraryPage />));
  });

  it("library-reading", async () => {
    engine({
      "/pictures": page([]),
      "/scan": scanDone({
        state: "running",
        stage: "reading",
        read: 212,
        toRead: 3104,
        secondsLeft: 185,
      }),
    });
    await shot("library-reading", /Mado is reading/, () =>
      draw("/library", "/library?folder=1", <LibraryPage />),
    );
  });

  it("library-folder-empty", async () => {
    engine({ "/pictures": page([]) });
    await shot("library-folder-empty", /No pictures in Scans yet/, () =>
      draw("/library", "/library?folder=3", <LibraryPage />),
    );
  });

  it("library-not-connected", async () => {
    engine({
      "/folders": FOLDERS.map((each) => (each.id === 3 ? { ...each, available: false } : each)),
      "/pictures": page(ITEMS.slice(0, 4)),
    });
    await shot("library-not-connected", /isn't connected/, () =>
      draw("/library", "/library?folder=3", <LibraryPage />),
    );
  });

  it("library-take-out", async () => {
    engine({ "/pictures": page(ITEMS) });
    await shot(
      "library-take-out",
      /Night market/,
      () => draw("/library", "/library?folder=1", <LibraryPage />),
      async () => {
        const more = await screen.findByRole("button", { name: "More for Phone" });
        fireEvent.pointerDown(more, { button: 0, ctrlKey: false });
        fireEvent.click(await screen.findByRole("menuitem", { name: /Take out of your library/ }));
        await screen.findByRole("dialog");
      },
    );
  });

  it("picture-outside", async () => {
    engine({
      "/pictures/42": outsidePicture(),
      "POST /pictures/42/plan": plan({ width: 4032, height: 3024, label: "", sides: "none" }),
    });
    await shot("picture-outside", "Pier at dawn", () =>
      draw("/pictures/:id", "/pictures/42", <PicturePage />),
    );
  });

  it("picture-pasted", async () => {
    engine({
      "/pictures/42": outsidePicture({
        name: "Pasted 2026-11-23 14.05.png",
        path: `${DATA.folder}\\pasted\\Pasted 2026-11-23 14.05.png`,
        folder: `${DATA.folder}\\pasted`,
        format: "PNG",
        pasted: true,
        savesTo: "C:\\Users\\owner\\Pictures",
      }),
      "POST /pictures/42/plan": plan({ width: 4032, height: 3024, label: "", sides: "none" }),
    });
    await shot("picture-pasted", /not saved yet/, () =>
      draw("/pictures/:id", "/pictures/42", <PicturePage />),
    );
  });

  it("picture-aside", async () => {
    engine({
      "/pictures/42": outsidePicture({
        path: "D:\\Mado quarantine\\2026-11-22\\Pier at dawn.jpg",
        folder: "D:\\Mado quarantine\\2026-11-22",
        aside: true,
      }),
    });
    await shot("picture-aside", /quarantine/i, () =>
      draw("/pictures/:id", "/pictures/42", <PicturePage />),
    );
  });

  it("picture-wont-open", async () => {
    engine(
      opened(13, {
        state: "broken",
        problem: "The file is damaged or was only half copied: image file is truncated.",
      }),
    );
    await shot("picture-wont-open", /half copied/, () =>
      draw("/library/pictures/:id", "/library/pictures/13?folder=1", <PicturePage />),
    );
  });

  it("picture-edit-start", async () => {
    engine(opened(12));
    await shot(
      "picture-edit-start",
      "Little sail",
      () => draw("/library/pictures/:id", "/library/pictures/12?folder=1", <PicturePage />),
      async () => {
        fireEvent.click(await screen.findByRole("tab", { name: "Edit" }));
      },
    );
  });

  it("picture-size-100", async () => {
    engine(opened(11));
    await shot(
      "picture-size-100",
      "Harbour at dusk",
      () => draw("/library/pictures/:id", "/library/pictures/11?folder=1", <PicturePage />),
      async () => {
        fireEvent.click(await screen.findByRole("radio", { name: "100%" }));
      },
    );
  });

  it("batch-nothing", async () => {
    engine({});
    await shot("batch-nothing", "Pick the pictures first", () =>
      draw("/batch", "/batch", <BatchPage />),
    );
  });

  it("batch-change", async () => {
    engine({
      "POST /batches/pictures": PICKED,
      "POST /batches/takes": takes(),
      "POST /batches/samples": SAMPLES,
      [`/batches/samples/${SAMPLES.id}`]: SAMPLES,
    });
    await shot(
      "batch-change",
      "Many at once",
      () =>
        draw("/batch", "/batch", <BatchPage />, {
          pick: { how: "ticked", ids: [1, 2, 3] },
          picked: PICKED,
          recipe: 1,
        }),
      async () => {
        await settle(800);
        const change = screen.getAllByRole("button", {
          name: /^Change (?!which)/,
        })[0] as HTMLElement;
        fireEvent.click(change);
        await screen.findByRole("dialog");
      },
    );
  });

  it("queue", async () => {
    engine({ "/queue": queue() });
    await shot("queue", /Holiday prints/, () => draw("/queue", "/queue", <QueuePage />));
  });

  it("queue-room", async () => {
    engine({
      "/queue": queue({
        paused: true,
        working: false,
        room: {
          drive: "D:",
          fit: false,
          free: 1_200_000_000,
          needed: 9_800_000_000,
          more: 8_900_000_000,
          fitting: 11,
          aside: 3_400_000_000,
          batch: "Holiday prints",
        },
      }),
    });
    await shot("queue-room", /D:/, () => draw("/queue", "/queue", <QueuePage />));
  });

  it("queue-done-some-failed", async () => {
    engine({
      "/queue": queue({
        working: false,
        finished: true,
        batch: batch({
          done: 46,
          failed: 2,
          waiting: 0,
          progress: 1,
          finishedAt: "2026-11-23T03:10:00",
        }),
        rows: queue().rows.filter((row) => row.state !== "queued" && row.state !== "running"),
        waitingMore: 0,
      }),
    });
    await shot("queue-done-some-failed", /Holiday prints/, () =>
      draw("/queue", "/queue", <QueuePage />),
    );
  });

  it("queue-empty", async () => {
    engine({
      "/queue": queue({ working: false, batch: null, rows: [], waitingMore: 0, doneMore: 0 }),
    });
    await shot("queue-empty", "Queue", () => draw("/queue", "/queue", <QueuePage />));
  });

  it("recipes", async () => {
    engine({});
    await shot("recipes", "Holiday prints", () => draw("/recipes", "/recipes", <RecipesPage />));
  });

  it("recipes-empty", async () => {
    engine({ "/recipes": [], "/watch-folders": [] });
    await shot("recipes-empty", "Recipes and watch folders", () =>
      draw("/recipes", "/recipes", <RecipesPage />),
    );
  });

  it("recipe-card", async () => {
    engine({});
    await shot(
      "recipe-card",
      "Holiday prints",
      () => draw("/recipes", "/recipes", <RecipesPage />),
      async () => {
        await settle(500);
        fireEvent.click(screen.getByRole("button", { name: "New recipe" }));
        await screen.findByRole("dialog");
      },
    );
  });

  it("history", async () => {
    // Yesterday at 18:30, whenever it's drawn: the screen comes out the same every time.
    const yesterday = new Date();
    yesterday.setDate(yesterday.getDate() - 1);
    yesterday.setHours(18, 30, 0, 0);
    engine({
      "/history": {
        entries: [
          entry(),
          entry({
            id: 2,
            name: "Snowfield.jpg",
            madeFor: "A3 print",
            resultName: "Snowfield (A3 print).jpg",
          }),
          entry({
            id: 3,
            kind: "replaced",
            name: "Little sail.jpg",
            madeFor: null,
            look: "Warm film at 60%",
            aside: "D:\\Mado quarantine\\2026-11-23\\Little sail.jpg",
            asideUntil: "2026-12-23",
            at: yesterday.toISOString(),
          }),
        ],
        older: "2026-11-15",
        batches: [],
        reviews: [],
      },
    });
    await shot("history", /Harbour at dusk/, () => draw("/history", "/history", <HistoryPage />));
  });

  it("history-empty", async () => {
    engine({ "/history": { entries: [], older: null, batches: [], reviews: [] } });
    await shot("history-empty", "History", () => draw("/history", "/history", <HistoryPage />));
  });

  it("duplicates", async () => {
    engine({ "/duplicates": duplicates() });
    await shot("duplicates", "IMG_2042.jpg", () =>
      draw("/duplicates", "/duplicates", <DuplicatesPage />),
    );
  });

  it("duplicates-big", async () => {
    engine({ "/duplicates": duplicates() });
    await shot(
      "duplicates-big",
      "IMG_2042.jpg",
      () => draw("/duplicates", "/duplicates", <DuplicatesPage />),
      async () => {
        fireEvent.click(
          await screen.findByRole("button", { name: "See IMG_2041.jpg big beside the one kept" }),
        );
        await screen.findByRole("dialog");
      },
    );
  });

  it("duplicates-empty", async () => {
    await shot("duplicates-empty", "Duplicates and bursts", () => {
      engine({});
      draw("/duplicates", "/duplicates", <DuplicatesPage />);
    });
  });

  it("wallpaper-nothing", async () => {
    engine({ "/wallpaper": studio(), "/pictures": page(ITEMS) });
    await shot("wallpaper-nothing", /as Windows arranges them/, () =>
      draw("/wallpaper", "/wallpaper", <WallpaperPage />),
    );
  });

  it("wallpaper-every-day", async () => {
    engine({
      "/wallpaper": studio({
        choices: [choice({ monitor: monitor().key })],
        parts: [part({ monitor: monitor().key })],
        daily: {
          on: true,
          at: "07:00",
          layout: "each",
          folder: null,
          next: null,
          ready: true,
          candidates: 3,
          skipped: 0,
          changedOn: null,
          problem: null,
        },
      }),
    });
    await shot(
      "wallpaper-every-day",
      /as Windows arranges them/,
      () => draw("/wallpaper", "/wallpaper", <WallpaperPage />),
      async () => {
        fireEvent.click(await screen.findByRole("tab", { name: "Every day" }));
      },
    );
  });

  it("wallpaper-pick", async () => {
    engine({ "/wallpaper": studio(), "/pictures": page(ITEMS) });
    await shot(
      "wallpaper-pick",
      /as Windows arranges them/,
      () => draw("/wallpaper", "/wallpaper", <WallpaperPage />),
      async () => {
        const pick = await screen.findAllByRole("button", {
          name: /Pick a picture|Choose a picture|Pick one/,
        });
        fireEvent.click(pick[0] as HTMLElement);
        const card = await screen.findByRole("dialog");
        await within(card).findByRole("button", { name: "Night market" });
      },
    );
  });

  it("wallpaper-pick-no-favourites", async () => {
    engine({
      "/wallpaper": studio(),
      "/library": { ...LIBRARY, favourites: 0 },
      "/pictures": page([]),
    });
    await shot(
      "wallpaper-pick-no-favourites",
      /as Windows arranges them/,
      () => draw("/wallpaper", "/wallpaper", <WallpaperPage />),
      async () => {
        const pick = await screen.findAllByRole("button", {
          name: /Pick a picture|Choose a picture|Pick one/,
        });
        fireEvent.click(pick[0] as HTMLElement);
        const card = await screen.findByRole("dialog");
        await within(card).findByText("No favourites yet");
      },
    );
  });

  it("wallpaper-no-monitors", async () => {
    engine({ "/wallpaper": studio({ monitors: [], width: 0, height: 0 }) });
    await shot("wallpaper-no-monitors", /monitors there are/, () =>
      draw("/wallpaper", "/wallpaper", <WallpaperPage />),
    );
  });

  it("wallpaper-across", async () => {
    engine({
      "/wallpaper": studio({
        layout: "across",
        choices: [choice({ monitor: null })],
        parts: [
          part({ area: { x: 0, y: 0.1, width: 0.571, height: 0.75 } }),
          part({ monitor: "side24", width: 1920, height: 1080 }),
        ],
      }),
    });
    await shot("wallpaper-across", /All monitors/, () =>
      draw("/wallpaper", "/wallpaper", <WallpaperPage />),
    );
  });

  it("picture-gone", async () => {
    engine({
      ...opened(13),
      "/pictures/13": () =>
        Response.json({ detail: "That picture isn't in your library any more." }, { status: 404 }),
    });
    await shot("picture-gone", /any more/, () =>
      draw("/library/pictures/:id", "/library/pictures/13?folder=1", <PicturePage />),
    );
  });

  it("drop-over", async () => {
    engine({});
    await shot(
      "drop-over",
      "Home",
      () => draw("/", "/", <HomePage />),
      async () => {
        await settle(300);
        act(() => drag.over());
        await screen.findByText("Drop them here");
      },
    );
  });

  it("queue-problem", async () => {
    engine({ "/queue": () => Response.json({ detail: "database is locked" }, { status: 500 }) });
    await shot("queue-problem", /database is locked/, () =>
      draw("/queue", "/queue", <QueuePage />),
    );
  });

  for (const section of ["general", "data", "updates", "about"])
    it(`settings-${section}`, async () => {
      engine({});
      await shot(`settings-${section}`, "Settings", () =>
        draw("/settings/:section", `/settings/${section}`, <SettingsPage />),
      );
    });

  it("settings-ai", async () => {
    engine({ "/tools": AI_AND_TOOLS });
    await shot("settings-ai", "What Mado uses", () =>
      draw("/settings/:section", "/settings/ai", <SettingsPage />),
    );
  });

  it("settings-ai-problem", async () => {
    engine({ "/tools": () => Response.json({ detail: "database is locked" }, { status: 500 }) });
    await shot("settings-ai-problem", /database is locked/, () =>
      draw("/settings/:section", "/settings/ai", <SettingsPage />),
    );
  });

  it("setup-tools", async () => {
    engine({
      "/settings": { ...SETTINGS, setUp: false },
      "/tools": [{ ...FFMPEG, state: "downloading", done: 38_486_230 }],
      "/folders": [],
      "/scan": scanDone({ state: "idle", startedAt: null, finishedAt: null }),
    });
    await shot("setup-tools", "Welcome to Mado", () => draw("/setup", "/setup", <SetupPage />));
  });

  it("setup-folders", async () => {
    engine({
      "/settings": { ...SETTINGS, setUp: false },
      "/scan": scanDone({
        state: "running",
        stage: "reading",
        read: 212,
        toRead: 4812,
        secondsLeft: 185,
      }),
    });
    await shot(
      "setup-folders",
      "Welcome to Mado",
      () => draw("/setup", "/setup", <SetupPage />),
      async () => {
        await settle(600); // the tools in, so Next can be pressed
        fireEvent.click(await screen.findByRole("button", { name: "Next: your folders" }));
        await screen.findByText("Where do your pictures live?");
      },
    );
  });

  it("damaged-records", async () => {
    engine({
      "/records": {
        problem: "file is not a database",
        badRead: false,
        backup: "mado 2026-11-22 0300.db",
        made: "2026-11-22T03:00:00",
      },
    });
    await shot("damaged-records", "Mado's records are damaged", () => draw("/", "/", <HomePage />));
  });
});
