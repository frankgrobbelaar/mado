/**
 * Renaming by date taken, as Mado draws it, written out to be shot in dark and light:
 *
 *   node scripts/readme-pictures.mjs --screens app/src/features/rename/rename-screens.test.tsx --out <folder>
 *
 * No board draws it, so it's drawn in Graphite's own patterns, as the review of duplicates was:
 * the review (a folder's new names, a RAW and its JPEG with their sidecar, shots of one second by
 * two cameras, a name another file has, the pictures without a date taken), the same with those
 * named by their files' times, the renaming going on, what it left as it was and why, nothing to
 * rename, the Library's ways in (the ticked bar, a folder's menu), and History's line for a
 * renaming. Skipped unless MADO_SHOTS names a folder. Every picture is a scene the shoot draws by
 * code, every name and camera made up.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "@/components/shell/app-shell";
import { HistoryPage } from "@/features/history/history-page";
import { LibraryPage } from "@/features/library/library-page";
import { EngineProvider } from "@/lib/engine";
import {
  change,
  changeLine,
  entry,
  FOLDERS,
  fakeEngine,
  LIBRARY,
  PC,
  page,
  picture,
  READY,
  renameFile,
  renameProposal,
  renameRow,
  SETTINGS,
  SIZES,
  scanDone,
  searchState,
} from "@/test/engine";
import { drawScenes, dump, SHOTS, scene } from "@/test/shots";
import { RenamePage } from "./rename-page";

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));

vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));
vi.mock("@tauri-apps/api/window", () => ({
  getCurrentWindow: () => ({ minimize() {}, toggleMaximize() {}, close() {} }),
}));

const TRIP = "D:\\Pictures\\Camera\\Trip";
const SCENES: Record<number, string> = {
  51: "harbour",
  52: "little-sail",
  54: "low-tide",
  55: "low-tide/flip",
  56: "night-market",
  57: "still-lake",
  58: "spring-meadow",
};

/** A folder's new names: a picture alone, a RAW and its JPEG with Lightroom's sidecar, two
 * cameras' shots of one second, a name another file has, and a picture in a folder inside. */
const ROWS = [
  renameRow(51, {
    folder: TRIP,
    pictures: [renameFile("IMG_4819.JPG", "2026-11-14 07.58.12.jpg", 51)],
    takenAt: "2026-11-14T07:58:12",
  }),
  renameRow(52, {
    folder: TRIP,
    pictures: [
      renameFile("IMG_4821.CR3", "2026-11-14 18.42.07.cr3", 52),
      renameFile("IMG_4821.JPG", "2026-11-14 18.42.07.jpg", 53),
    ],
    sidecars: [renameFile("IMG_4821.xmp", "2026-11-14 18.42.07.xmp", null)],
    subsec: "05",
    offset: "+02:00",
    second: 2,
    cameras: ["Lumen X100", "Pixelworks PW-7 Pro"],
  }),
  renameRow(54, {
    folder: TRIP,
    pictures: [renameFile("DSC_5002.JPG", "2026-11-14 18.42.07-2.jpg", 54)],
    subsec: "62",
    offset: "+02:00",
    second: 2,
    cameras: ["Lumen X100", "Pixelworks PW-7 Pro"],
  }),
  renameRow(55, {
    folder: TRIP,
    pictures: [renameFile("IMG_4830.JPG", "2026-11-15 09.10.44-2.jpg", 55)],
    takenAt: "2026-11-15T09:10:44",
    held: "2026-11-15 09.10.44.mp4",
  }),
  renameRow(56, {
    folder: `${TRIP}\\Night`,
    pictures: [renameFile("IMG_4902.JPG", "2026-11-16 21.40.03.jpg", 56)],
    takenAt: "2026-11-16T21:40:03",
  }),
];

const GUESSED = renameRow(57, {
  folder: `${TRIP}\\Night`,
  pictures: [renameFile("Screenshot 14.png", "2026-11-17 22.05.31.png", 57)],
  takenAt: "2026-11-17T22:05:31",
  guess: true,
});

const PROPOSAL = renameProposal({
  pictures: 6,
  rows: 5,
  keys: [51, 52, 54, 55, 56],
  sizes: { "52": 2 },
  sidecars: 1,
  folders: 2,
  named: 112,
  left: [
    { why: "undated", count: 1, names: ["Screenshot 14.png"] },
    { why: "queued", count: 2, names: ["IMG_4840.JPG", "IMG_4841.JPG"] },
  ],
  examples: {
    date: "2026-11-14 07.58.12.jpg",
    "date-name": "2026-11-14 07.58.12 IMG_4819.jpg",
    compact: "20261114_075812.jpg",
  },
});

const EVERYWHERE: Record<string, unknown> = {
  "/health": { status: "ok", version: "0.14.0", dataDir: "", schemaVersion: 16 },
  "/settings": SETTINGS,
  "/library": LIBRARY,
  "/folders": FOLDERS,
  "/scan": scanDone(),
  "/records": null,
  "/pc": PC,
  "/jobs": [],
  "/jobs/held": [],
  "/tools": [],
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

describe.runIf(SHOTS)("Renaming by date taken's screens", () => {
  beforeEach(() => drawScenes());
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("rename-review", async () => {
    engine({ "POST /renames": PROPOSAL, "/renames/ab12": { rows: ROWS, next: null } });
    draw("/rename", "/rename?folder=2&dir=Trip", <RenamePage />);
    await screen.findByRole("region", { name: "Trip" });
    await settle();
    await dump("rename-review");
  });

  it("rename-guesses", async () => {
    engine({
      "POST /renames": (init: RequestInit | undefined) =>
        JSON.parse(String(init?.body)).guesses
          ? renameProposal({
              ...PROPOSAL,
              guesses: true,
              guessed: 1,
              pictures: 7,
              rows: 6,
              keys: [...PROPOSAL.keys, 57],
              left: PROPOSAL.left.slice(1),
            })
          : PROPOSAL,
      "/renames/ab12": { rows: [...ROWS, GUESSED], next: null },
    });
    draw("/rename", "/rename?folder=2&dir=Trip", <RenamePage />);
    fireEvent.click(await screen.findByRole("button", { name: "Name it by its file's time" }));
    await screen.findByText(/named by its file's time, a guess/);
    await settle();
    await dump("rename-guesses");
  });

  it("rename-running", async () => {
    engine({
      "POST /renames": PROPOSAL,
      "/renames/ab12": { rows: ROWS, next: null },
      "POST /renames/ab12/rename": change({ state: "running", done: 0, asked: 6 }),
      "/changes/7": change({ state: "running", done: 4, asked: 6, current: "DSC_5002.JPG" }),
    });
    draw("/rename", "/rename?folder=2&dir=Trip", <RenamePage />);
    await renameWhenReady("Rename 6 pictures");
    await screen.findByRole("region", { name: "Renaming" });
    await settle(800);
    await dump("rename-running");
  });

  it("rename-done", async () => {
    const left = [
      {
        name: "IMG_4830.JPG",
        why: "IMG_4830.JPG is open in another app, so Mado left it as it is. Close it there, then rename it again.",
      },
      {
        name: "IMG_4902.JPG",
        why: "A file named 2026-11-16 21.40.03.jpg is there now, so Mado left IMG_4902.JPG as it is.",
      },
    ];
    engine({
      "POST /renames": PROPOSAL,
      "/renames/ab12": { rows: ROWS, next: null },
      "POST /renames/ab12/rename": change({ state: "running", done: 0, asked: 6 }),
      "/changes/7": change({ state: "done", done: 4, asked: 6, left }),
    });
    draw("/rename", "/rename?folder=2&dir=Trip", <RenamePage />);
    await renameWhenReady("Rename 6 pictures");
    await screen.findByText("2 kept their names:");
    await settle();
    await dump("rename-done");
  });

  it("rename-nothing", async () => {
    engine({
      "POST /renames": renameProposal({ pictures: 0, rows: 0, folders: 0, named: 286 }),
    });
    draw("/rename", "/rename?folder=3", <RenamePage />);
    await screen.findByRole("heading", { name: "Nothing to rename" });
    await settle(600);
    await dump("rename-nothing");
  });

  it("rename-library", async () => {
    const trip = [
      picture(51, "IMG_4819.JPG", "2026-11-14T07:58:12", { path: `${TRIP}\\IMG_4819.JPG` }),
      picture(52, "IMG_4821.CR3", "2026-11-14T18:42:07", {
        path: `${TRIP}\\IMG_4821.CR3`,
        format: "CR3",
        raw: true,
      }),
      picture(54, "DSC_5002.JPG", "2026-11-14T18:42:07", { path: `${TRIP}\\DSC_5002.JPG` }),
      picture(55, "IMG_4830.JPG", "2026-11-15T09:10:44", { path: `${TRIP}\\IMG_4830.JPG` }),
    ];
    engine({ "/pictures": page(trip) });
    draw("/library", "/library?folder=2&dir=Trip", <LibraryPage />);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Tick IMG_4819" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Tick DSC_5002" }));
    // The ticked bar's way in (a menu drawn here would sit at the window's corner: jsdom places
    // nothing, and the folder's ⋮ menu is tested in the Library's own tests).
    await screen.findByRole("button", { name: "Rename by date taken…" });
    await settle();
    await dump("rename-library");
  });

  it("rename-history", async () => {
    const lines = [
      ["IMG_4821.CR3", "2026-11-14 18.42.07.cr3", ["IMG_4821.xmp"], 52],
      ["IMG_4821.JPG", "2026-11-14 18.42.07.jpg", [], 53],
      ["IMG_4819.JPG", "2026-11-14 07.58.12.jpg", [], 51],
    ] as const;
    const today = new Date();
    today.setHours(10, 4, 0, 0);
    const entries = lines.map(([name, renamed, sidecars, id], at) =>
      entry({
        id: 60 + at,
        at: today.toISOString(),
        kind: "renamed",
        name,
        madeFor: null,
        original: `${TRIP}\\${name}`,
        result: `${TRIP}\\${renamed}`,
        resultName: renamed,
        change: 7,
        sidecars: [...sidecars],
        picture: { id, version: `v${id}` },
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
            at: today.toISOString(),
            pictures: 3,
            asked: 4,
            folders: 1,
            picture: { id: 51, version: "v51" },
            left: [
              {
                name: "IMG_4830.JPG",
                why: "IMG_4830.JPG is open in another app, so Mado left it as it is. Close it there, then rename it again.",
              },
            ],
          }),
        ],
      },
    });
    draw("/history", "/history", <HistoryPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Show the 3 pictures" }));
    await settle();
    await dump("rename-history");
  });
});

/** Clicks the primary action once the review's rows have come (it waits for them). */
async function renameWhenReady(name: string) {
  const primary = await screen.findByRole("button", { name });
  await waitFor(() => expect(primary).toBeEnabled());
  fireEvent.click(primary);
}
