/**
 * Shrinking the library, as Mado draws it, written out to be shot in dark and light:
 *
 *   node scripts/readme-pictures.mjs --screens app/src/features/shrink/shrink-screens.test.tsx --out <folder>
 *
 * No board draws it, so it's drawn in Graphite's own patterns, as renaming's review was: the
 * review (Exact, folders with what they free, what stays as it is), Smaller with what opens AVIF,
 * the JPEG XL library on its way, the shrinking going on (paused too), what it left as it was and
 * why, nothing to shrink, the Library's ways in, History's line for a shrinking with a picture put
 * back after it was edited elsewhere, and Settings' quarantine saying what shrinking left there.
 * Skipped unless MADO_SHOTS names a folder. Every picture is a scene the shoot draws by code,
 * every name made up.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "@/components/shell/app-shell";
import { HistoryPage } from "@/features/history/history-page";
import { LibraryPage } from "@/features/library/library-page";
import { SettingsPage } from "@/features/settings/settings-page";
import { EngineProvider } from "@/lib/engine";
import {
  change,
  changeLine,
  DATA,
  driveAside,
  entry,
  FOLDERS,
  fakeEngine,
  jpegXlLibrary,
  LIBRARY,
  PC,
  page,
  picture,
  READY,
  SETTINGS,
  SIZES,
  scanDone,
  searchState,
  shrinkFolder,
  shrinkReview,
  shrinkWay,
} from "@/test/engine";
import { drawScenes, dump, SHOTS, scene } from "@/test/shots";
import { ShrinkPage } from "./shrink-page";

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));

vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));
vi.mock("@tauri-apps/api/window", () => ({
  getCurrentWindow: () => ({ minimize() {}, toggleMaximize() {}, close() {} }),
}));

const CAMERA = "D:\\Pictures\\Camera";
const SCENES: Record<number, string> = {
  21: "harbour",
  22: "little-sail",
  23: "low-tide",
  24: "night-market",
  31: "still-lake",
  32: "spring-meadow",
  41: "harbour/flip",
};

const FOLDERS_EXACT = [
  shrinkFolder({
    path: `${CAMERA}\\Trip`,
    pictures: 1_284,
    bytes: 6_480_000_000,
    freed: 1_090_000_000,
    jpegXl: 1_284,
    webp: 0,
    shown: [21, 22, 23, 24].map((id) => ({ id, version: `v${id}` })),
  }),
  shrinkFolder({
    path: `${CAMERA}\\Garden`,
    pictures: 412,
    bytes: 1_920_000_000,
    freed: 330_000_000,
    jpegXl: 400,
    webp: 12,
    shown: [31, 32].map((id) => ({ id, version: `v${id}` })),
  }),
  shrinkFolder({
    path: "D:\\Pictures\\Screenshots",
    pictures: 236,
    bytes: 410_000_000,
    freed: 120_000_000,
    jpegXl: 0,
    webp: 236,
    shown: [{ id: 41, version: "v41" }],
  }),
];

const STAYS = [
  {
    why: "raw" as const,
    label: "Camera RAW: the camera's own data, kept as it is",
    count: 318,
    names: ["IMG_4821.CR3", "IMG_4822.CR3"],
  },
  {
    why: "heif" as const,
    label: "HEIC: a phone's own format, small already",
    count: 96,
    names: ["IMG_0412.HEIC"],
  },
  {
    why: "compact" as const,
    label: "AVIF, WebP or JPEG XL already",
    count: 14,
    names: ["Harbour at dusk (TV 8K).webp"],
  },
  {
    why: "taken" as const,
    label: "Another picture has the same new name, beside it or deleted and waiting in quarantine",
    count: 1,
    names: ["IMG_4821.JPG"],
  },
];

const EXACT = shrinkWay({
  pictures: 1_932,
  bytes: 8_810_000_000,
  freed: 1_540_000_000,
  sampled: 18,
  folders: FOLDERS_EXACT,
  stays: STAYS,
});

const SMALLER = shrinkWay({
  way: "smaller",
  pictures: 1_928,
  bytes: 8_790_000_000,
  freed: 4_620_000_000,
  sampled: 18,
  folders: FOLDERS_EXACT.map((each, at) =>
    at === 2
      ? each
      : {
          ...each,
          avif: each.jpegXl - (at === 0 ? 4 : 0),
          jpegXl: 0,
          pictures: each.pictures - (at === 0 ? 4 : 0),
          freed: at === 0 ? 3_410_000_000 : 1_090_000_000,
        },
  ),
  stays: [
    ...STAYS,
    {
      why: "hdr",
      label: "HDR photos: Smaller would make their gain map again, so Exact keeps them",
      count: 4,
      names: ["PXL_1104_0812.jpg"],
    },
  ],
});

const REVIEW = shrinkReview({ exact: EXACT, smaller: SMALLER });

const EVERYWHERE: Record<string, unknown> = {
  "/health": { status: "ok", version: "0.18.0", dataDir: "", schemaVersion: 18 },
  "/settings": SETTINGS,
  "/library": LIBRARY,
  "/folders": FOLDERS,
  "/scan": scanDone(),
  "/records": null,
  "/pc": PC,
  "/jobs": [],
  "/jobs/held": [],
  "/tools": [jpegXlLibrary("ready")],
  "/sizes": SIZES,
  "/looks": { looks: [], yours: [] },
  "POST /screens": [],
  "/search/state": searchState(),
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

function engine(answers: Record<string, unknown>) {
  const fetch = fakeEngine({ ...EVERYWHERE, ...answers });
  const answer = fetch.getMockImplementation();
  fetch.mockImplementation(async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    const copy = url.pathname.match(/^\/pictures\/(\d+)\/(thumbnail|view|full)$/);
    if (copy) return scene(SCENES[Number(copy[1])] ?? "harbour");
    return answer ? answer(input, init) : Response.json({ detail: "Not found" }, { status: 404 });
  });
}

function draw(route: string, at: string, shown: ReactNode) {
  shell.invoke.mockImplementation(async (command: string) =>
    command === "engine_status" ? READY : command === "screens" ? [] : undefined,
  );
  const [pathname = at, search] = at.split("?");
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queries}>
      <EngineProvider>
        <MemoryRouter initialEntries={[{ pathname, search: search ? `?${search}` : "" }]}>
          <Routes>
            <Route element={<AppShell />}>
              <Route path={route} element={shown} />
            </Route>
          </Routes>
        </MemoryRouter>
      </EngineProvider>
    </QueryClientProvider>,
  );
}

async function settle(ms = 1500) {
  for (let waited = 0; waited < ms; waited += 100) {
    await act(async () => {
      await new Promise((done) => setTimeout(done, 100));
    });
  }
}

describe.runIf(SHOTS)("Shrinking the library's screens", () => {
  beforeEach(() => drawScenes());
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("shrink-review", async () => {
    engine({ "POST /shrinks": REVIEW, "/shrinks/sh12": REVIEW });
    draw("/shrink", "/shrink", <ShrinkPage />);
    await screen.findByRole("region", { name: "Trip" });
    await settle();
    await dump("shrink-review");
  });

  it("shrink-smaller", async () => {
    engine({ "POST /shrinks": REVIEW, "/shrinks/sh12": REVIEW });
    draw("/shrink", "/shrink", <ShrinkPage />);
    fireEvent.click(await screen.findByRole("radio", { name: "Smaller" }));
    await screen.findByText(/JPEGs become AVIF files that look the same/);
    fireEvent.click(screen.getAllByRole("button", { name: "Show which" })[4] as HTMLElement);
    await settle();
    await dump("shrink-smaller");
  });

  it("shrink-library-coming", async () => {
    const waiting = shrinkReview({
      exact: shrinkWay({
        ...EXACT,
        freed: null,
        sampled: 0,
        folders: FOLDERS_EXACT.map((each) => ({ ...each, freed: null })),
      }),
      smaller: SMALLER,
      libraryReady: false,
      waitingForLibrary: true,
    });
    engine({
      "POST /shrinks": waiting,
      "/shrinks/sh12": waiting,
      "/tools": [jpegXlLibrary("downloading", 9_930_000)],
    });
    draw("/shrink", "/shrink", <ShrinkPage />);
    await screen.findByText(/Exact needs libjxl/);
    await settle();
    await dump("shrink-library-coming");
  });

  it("shrink-running", async () => {
    engine({
      "POST /shrinks": REVIEW,
      "/shrinks/sh12": REVIEW,
      "POST /shrinks/sh12/shrink": change({
        kind: "shrink",
        state: "running",
        done: 0,
        asked: 1_932,
      }),
      "/changes/7": change({
        kind: "shrink",
        state: "running",
        done: 642,
        asked: 1_932,
        current: "IMG_5206.JPG",
      }),
    });
    draw("/shrink", "/shrink", <ShrinkPage />);
    await shrinkWhenReady();
    await screen.findByRole("region", { name: "Shrinking" });
    await settle(800);
    await dump("shrink-running");
  });

  it("shrink-paused", async () => {
    engine({
      "POST /shrinks": REVIEW,
      "/shrinks/sh12": REVIEW,
      "POST /shrinks/sh12/shrink": change({ kind: "shrink", state: "running", asked: 1_932 }),
      "/changes/7": change({
        kind: "shrink",
        state: "running",
        done: 642,
        asked: 1_932,
        paused: true,
      }),
    });
    draw("/shrink", "/shrink", <ShrinkPage />);
    await shrinkWhenReady();
    await screen.findByRole("button", { name: "Go on" });
    await settle(800);
    await dump("shrink-paused");
  });

  it("shrink-done", async () => {
    const left = [
      {
        name: "IMG_5310.JPG",
        why: "IMG_5310.JPG is open in another app, so Mado left it as it is. Close it there, then shrink it again.",
      },
      {
        name: "IMG_5402.JPG",
        why: "Mado left IMG_5402.JPG as it is: as JPEG XL it would be 3.9 MB against 4.2 MB, not enough smaller to be worth it.",
      },
      {
        name: "Plan.png",
        why: "Mado left Plan.png as it is: it holds words from the app that made it (parameters), which a WebP can't keep.",
      },
    ];
    engine({
      "POST /shrinks": REVIEW,
      "/shrinks/sh12": REVIEW,
      "POST /shrinks/sh12/shrink": change({ kind: "shrink", state: "running", asked: 1_932 }),
      "/changes/7": change({ kind: "shrink", state: "done", done: 1_929, asked: 1_932, left }),
    });
    draw("/shrink", "/shrink", <ShrinkPage />);
    await shrinkWhenReady();
    await screen.findByText("3 stayed as they were:");
    await settle();
    await dump("shrink-done");
  });

  it("shrink-nothing", async () => {
    const nothing = shrinkWay({ pictures: 0, bytes: 0, freed: 0, folders: [], stays: STAYS });
    const review = shrinkReview({ exact: nothing, smaller: { ...nothing, way: "smaller" } });
    engine({ "POST /shrinks": review, "/shrinks/sh12": review });
    draw("/shrink", "/shrink?folder=3", <ShrinkPage />);
    await screen.findByRole("heading", { name: "Nothing to shrink" });
    await settle(600);
    await dump("shrink-nothing");
  });

  it("shrink-library", async () => {
    const trip = [
      picture(21, "IMG_4819.JPG", "2026-11-14T07:58:12", { path: `${CAMERA}\\Trip\\IMG_4819.JPG` }),
      picture(22, "IMG_4821.JPG", "2026-11-14T18:42:07", { path: `${CAMERA}\\Trip\\IMG_4821.JPG` }),
      picture(23, "IMG_4830.JPG", "2026-11-15T09:10:44", { path: `${CAMERA}\\Trip\\IMG_4830.JPG` }),
    ];
    engine({ "/pictures": page(trip) });
    draw("/library", "/library?folder=2&dir=Trip", <LibraryPage />);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Tick IMG_4819" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Tick IMG_4821" }));
    await screen.findByRole("button", { name: "Shrink…" });
    await settle();
    await dump("shrink-library");
  });

  it("shrink-history", async () => {
    const today = new Date();
    today.setHours(10, 4, 0, 0);
    const lines = [
      ["IMG_4819.JPG", "IMG_4819.jxl", 21, 812_000],
      ["IMG_4821.JPG", "IMG_4821.jxl", 22, 790_000],
      ["Screenshot 14.png", "Screenshot 14.webp", 41, 1_140_000],
    ] as const;
    const entries = lines.map(([name, made, id, freed], at) =>
      entry({
        id: 70 + at,
        at: today.toISOString(),
        kind: "shrunk",
        name,
        madeFor: null,
        original: `${CAMERA}\\Trip\\${name}`,
        result: `${CAMERA}\\Trip\\${made}`,
        resultName: made,
        aside: `D:\\Mado quarantine\\2026-12-02\\${name}`,
        asideUntil: "2027-01-01",
        bytes: freed,
        change: 8,
        picture: { id, version: `v${id}` },
        ...(at === 1
          ? {
              undoneAt: today.toISOString(),
              canUndo: false,
              aside: null,
              asideUntil: null,
              note: "IMG_4821.jxl changed since Mado made it, so it stays beside IMG_4821.JPG, which came back as a picture of its own.",
            }
          : {}),
      }),
    );
    engine({
      "/history": {
        entries,
        older: null,
        batches: [],
        reviews: [],
        changes: [
          changeLine({
            id: 8,
            kind: "shrink",
            at: today.toISOString(),
            pictures: 3,
            asked: 3,
            back: 1,
            folders: 1,
            bytes: 2_742_000,
            drives: ["D:"],
            asideUntil: "2027-01-01",
            picture: { id: 21, version: "v21" },
          }),
        ],
      },
    });
    draw("/history", "/history", <HistoryPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Show the 3 pictures" }));
    await settle();
    await dump("shrink-history");
  });
});

describe.runIf(SHOTS)("Shrinking the library's screens in Settings", () => {
  beforeEach(() => drawScenes());
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("shrink-empty-ask", async () => {
    engine({
      "/data": DATA,
      "/backups": { backups: [], restored: null },
      "/quarantine": [
        driveAside({ pictures: 1_330, deleted: 30, duplicates: 12, originals: 0, shrunk: 1_288 }),
      ],
    });
    draw("/settings/:section", "/settings/data", <SettingsPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Empty now…" }));
    const asked = await screen.findByRole("dialog", { name: "Empty D:'s quarantine?" });
    await within(asked).findByText("1,288 originals of pictures Mado shrank");
    await settle();
    await dump("shrink-empty-ask");
  });
});

/** Clicks the primary action once it can be. */
async function shrinkWhenReady() {
  const primary = await screen.findByRole("button", { name: /^Shrink 1,932 pictures/ });
  await waitFor(() => expect(primary).toBeEnabled());
  fireEvent.click(primary);
}
