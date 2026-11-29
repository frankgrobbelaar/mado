/**
 * Deleting pictures, as Mado draws it, written out to be shot in dark and light:
 *
 *   node scripts/readme-pictures.mjs --screens app/src/features/deleting/delete-screens.test.tsx --out <folder>
 *
 * No board draws it, so it's drawn in Graphite's own patterns (the duplicates review's Set aside,
 * a card over the page, a note at the window's foot): a picture's page with Delete… among its own
 * actions, asked about one picture (a favourite on the desktop, its XMP, its edits unsaved), the
 * Library's ticks with Delete… last and apart, asked about three (a camera's RAW of one of them,
 * one waiting in the queue), a thousand going, the note with Undo once it's over (one open in
 * another app stayed), nothing that can go, a picture's page once it's deleted, History's line with
 * putting back refused where a file took a picture's place, and emptying a quarantine asked twice.
 * Skipped unless MADO_SHOTS names a folder. Every picture is a scene the shoot draws by code,
 * every name made up.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, it, vi } from "vitest";
import { AppShell } from "@/components/shell/app-shell";
import { HistoryPage } from "@/features/history/history-page";
import { LibraryPage } from "@/features/library/library-page";
import { PicturePage } from "@/features/picture/picture-page";
import { SettingsPage } from "@/features/settings/settings-page";
import type { PictureItem } from "@/lib/engine";
import { EngineProvider } from "@/lib/engine";
import {
  change,
  changeLine,
  DATA,
  deletingPlan,
  driveAside,
  entry,
  FOLDERS,
  fakeEngine,
  LIBRARY,
  PC,
  page,
  picture,
  pictureDetails,
  plan,
  READY,
  SETTINGS,
  SIZES,
  scanDone,
  searchState,
} from "@/test/engine";
import { drawScenes, dump, measuredBoxes, SHOTS, scene } from "@/test/shots";

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));
vi.mock("@tauri-apps/api/window", () => ({
  getCurrentWindow: () => ({ minimize() {}, toggleMaximize() {}, close() {} }),
}));

/** The pictures in Phone, newest first, each with the scene drawn for it. */
const PHONE: [PictureItem, string][] = [
  [picture(10, "Night market.jpg", "2026-11-14T21:10:00"), "night-market"],
  [picture(11, "Harbour at dusk.jpg", "2026-11-14T18:42:07"), "harbour"],
  [picture(12, "Little sail.jpg", "2026-11-14T16:05:00"), "little-sail"],
  [picture(13, "Low tide.jpg", "2026-11-14T14:20:00"), "low-tide"],
  [picture(14, "Spring meadow.heic", "2026-11-14T11:31:00"), "spring-meadow"],
  [picture(15, "Still lake.jpg", "2026-11-14T07:58:00"), "still-lake"],
  [picture(20, "Warm dunes.jpg", "2026-11-13T17:20:00"), "warm-dunes"],
  [picture(21, "Garden rose.jpg", "2026-11-13T15:47:00"), "garden-rose"],
  [picture(22, "Red canyon.jpg", "2026-11-13T12:30:00"), "red-canyon"],
  [picture(24, "Snowfield.jpg", "2026-11-13T10:02:00"), "snowfield"],
];
const SCENES = new Map(PHONE.map(([item, drawn]) => [item.id, drawn]));
const ITEMS = PHONE.map(([item]) => item);
const item = (id: number) => ITEMS.find((each) => each.id === id) as PictureItem;
const ref = (id: number) => ({ id, version: item(id).version });

const EVERYWHERE: Record<string, unknown> = {
  "/health": { status: "ok", version: "0.15.0", dataDir: "", schemaVersion: 17 },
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
  "/recipes": [],
  "POST /screens": [],
  "/search/state": searchState(),
  "/pictures": page(ITEMS),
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
    if (answer && `${init?.method ?? "GET"} ${url.pathname}` in answers) return answer(input, init);
    const copy = url.pathname.match(/^\/pictures\/(\d+)\/(thumbnail|view|full)$/);
    if (copy) return scene(SCENES.get(Number(copy[1])) ?? "harbour");
    const made = url.pathname.match(/^\/history\/(\d+)\/thumbnail$/);
    if (made) return scene(Number(made[1]) % 2 ? "snowfield" : "warm-dunes");
    return answer ? answer(input, init) : Response.json({ detail: "Not found" }, { status: 404 });
  });
}

/** Harbour at dusk opened from Phone, between Night market and Little sail. */
function opened(id = 11) {
  return {
    [`/pictures/${id}`]: pictureDetails(item(id), { favourite: true }),
    [`/pictures/${id}/neighbours`]: { before: [item(10)], after: [item(12), item(13)] },
    [`POST /pictures/${id}/plan`]: plan({ width: 4032, height: 3024, format: "JPEG" }),
  };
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

/** The Library's Phone, three pictures ticked. */
async function threeTicked() {
  draw("/library", "/library?folder=1", <LibraryPage />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Tick Harbour at dusk" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Tick Little sail" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Tick Low tide" }));
}

const ONE = deletingPlan({
  names: ["Harbour at dusk.jpg"],
  shown: [ref(11)],
  bytes: 3_160_000,
  sidecars: 1,
  sidecarNames: ["Harbour at dusk.xmp"],
  favourites: 1,
  favouritesWith: 1,
  favouriteNames: ["Harbour at dusk.jpg"],
  wallpaper: ["Harbour at dusk.jpg"],
  daily: true,
});

const THREE = deletingPlan({
  pictures: 2,
  bytes: 6_300_000,
  names: ["Harbour at dusk.jpg", "Little sail.jpg"],
  shown: [ref(11), ref(12)],
  partners: 1,
  partnerRaws: 1,
  partnerNames: ["Harbour at dusk.CR3"],
  partnerBytes: 24_100_000,
  left: [{ why: "queued", count: 1, names: ["Low tide.jpg"] }],
});

describe.runIf(SHOTS)("Deleting pictures' screens", () => {
  beforeEach(() => drawScenes());
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("delete-page", async () => {
    engine(opened());
    await measuredBoxes("delete-page");
    draw("/library/pictures/:id", "/library/pictures/11?folder=1", <PicturePage />);
    await screen.findByRole("button", { name: "Delete…" });
    await settle();
    await dump("delete-page");
  });

  it("delete-ask-one", async () => {
    engine({ ...opened(), "POST /deleting": ONE });
    await measuredBoxes("delete-ask-one");
    draw("/library/pictures/:id", "/library/pictures/11?folder=1", <PicturePage />);
    fireEvent.click(await screen.findByRole("button", { name: "Delete…" }));
    await screen.findByRole("dialog", { name: "Delete Harbour at dusk.jpg?" });
    await settle();
    await dump("delete-ask-one");
  });

  it("delete-library", async () => {
    engine({});
    await threeTicked();
    await screen.findByRole("button", { name: "Delete…" });
    await settle();
    await dump("delete-library");
  });

  it("delete-ask-many", async () => {
    engine({ "POST /deleting": THREE });
    await threeTicked();
    fireEvent.click(await screen.findByRole("button", { name: "Delete…" }));
    await screen.findByRole("dialog", { name: "Delete 2 pictures?" });
    await settle();
    await dump("delete-ask-many");
  });

  it("delete-running", async () => {
    const thousand = deletingPlan({
      pictures: 1000,
      bytes: 3_420_000_000,
      names: ITEMS.map((each) => each.name),
      shown: ITEMS.slice(0, 6).map((each) => ref(each.id)),
      sidecars: 104,
      sidecarNames: ["Night market.xmp", "Harbour at dusk.xmp"],
    });
    engine({
      "POST /deleting": thousand,
      "POST /deleting/del1": change({ id: 9, kind: "delete", state: "running", asked: 1000 }),
      "/changes/9": change({
        id: 9,
        kind: "delete",
        state: "running",
        asked: 1000,
        done: 340,
        current: "IMG_4512.JPG",
      }),
    });
    await threeTicked();
    fireEvent.click(await screen.findByRole("button", { name: "Delete…" }));
    const card = await screen.findByRole("dialog", { name: "Delete 1,000 pictures?" });
    fireEvent.click(within(card).getByRole("button", { name: "Delete 1,000 pictures" }));
    await screen.findByText(/into quarantine…/);
    await settle(800);
    await dump("delete-running");
  });

  it("delete-done", async () => {
    engine({
      "POST /deleting": deletingPlan({
        pictures: 3,
        names: ["Harbour at dusk.jpg", "Little sail.jpg", "Low tide.jpg"],
        shown: [ref(11), ref(12), ref(13)],
      }),
      "POST /deleting/del1": change({ id: 9, kind: "delete", state: "running", asked: 3 }),
      "/changes/9": change({
        id: 9,
        kind: "delete",
        state: "done",
        asked: 3,
        done: 2,
        left: [
          {
            name: "Low tide.jpg",
            why: "Low tide.jpg is open in another app, so Mado left it as it is. Close it there, then delete it again.",
          },
        ],
      }),
    });
    await threeTicked();
    fireEvent.click(await screen.findByRole("button", { name: "Delete…" }));
    const card = await screen.findByRole("dialog", { name: "Delete 3 pictures?" });
    fireEvent.click(within(card).getByRole("button", { name: "Delete 3 pictures" }));
    await screen.findByText("Deleted 2 pictures");
    await settle(800);
    await dump("delete-done");
  });

  it("delete-nothing", async () => {
    engine({
      "POST /deleting": deletingPlan({
        pictures: 0,
        bytes: 0,
        names: [],
        shown: [],
        left: [
          { why: "away", count: 2, names: ["Harbour at dusk.jpg", "Little sail.jpg"] },
          { why: "changed", count: 1, names: ["Low tide.jpg"] },
        ],
      }),
    });
    await threeTicked();
    fireEvent.click(await screen.findByRole("button", { name: "Delete…" }));
    await screen.findByRole("dialog", { name: "Nothing can be deleted now" });
    await settle();
    await dump("delete-nothing");
  });

  it("delete-gone", async () => {
    engine({
      "/pictures/11": () =>
        Response.json(
          {
            detail:
              "You deleted that picture: it waits in quarantine for 30 days, and History puts it back.",
          },
          { status: 404 },
        ),
      "/pictures/11/neighbours": { before: [], after: [] },
    });
    draw("/library/pictures/:id", "/library/pictures/11?folder=1", <PicturePage />);
    await screen.findByRole("heading", { name: "You deleted this picture" });
    await settle();
    await dump("delete-gone");
  });

  it("delete-history", async () => {
    const today = new Date();
    today.setHours(10, 4, 0, 0);
    const names = ["Harbour at dusk.jpg", "Little sail.jpg", "Night market.jpg"];
    const entries = names.map((name, at) =>
      entry({
        id: 71 + at,
        at: today.toISOString(),
        kind: "deleted",
        name,
        madeFor: null,
        original: `D:\\Pictures\\Phone\\${name}`,
        result: null,
        resultName: null,
        aside: `D:\\Mado quarantine\\2026-11-29\\${name}`,
        asideUntil: "2026-12-29",
        picture: null,
        change: 9,
        sidecars: at === 0 ? ["Harbour at dusk.xmp"] : [],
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
            id: 9,
            kind: "delete",
            asked: 3,
            pictures: 3,
            bytes: 9_400_000,
            drives: ["D:"],
            asideUntil: "2026-12-29",
          }),
        ],
      },
      "POST /history/71/undo": () =>
        Response.json(
          {
            detail:
              "Another file named Harbour at dusk.jpg is in its place now, so Mado left the one you deleted in quarantine. Move or rename that one, then put it back.",
          },
          { status: 409 },
        ),
    });
    draw("/history", "/history", <HistoryPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Show the 3 pictures" }));
    const [first] = screen.getAllByRole("button", { name: "Put back" });
    if (first) fireEvent.click(first);
    await screen.findByText(/is in its place now/);
    await settle();
    await dump("delete-history");
  });

  it("delete-empty-ask", async () => {
    engine({
      "/data": DATA,
      "/backups": { backups: [], restored: null },
      "/quarantine": [driveAside()],
    });
    draw("/settings/:section", "/settings/data", <SettingsPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Empty now…" }));
    await screen.findByRole("dialog", { name: "Empty D:'s quarantine?" });
    await settle();
    await dump("delete-empty-ask");
  });

  it("delete-empty-sure", async () => {
    engine({
      "/data": DATA,
      "/backups": { backups: [], restored: null },
      "/quarantine": [driveAside()],
    });
    draw("/settings/:section", "/settings/data", <SettingsPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Empty now…" }));
    const first = await screen.findByRole("dialog", { name: "Empty D:'s quarantine?" });
    fireEvent.click(within(first).getByRole("button", { name: "Empty it…" }));
    await screen.findByRole("dialog", { name: "Delete 48 pictures for good?" });
    await settle();
    await dump("delete-empty-sure");
  });
});
