/**
 * Undo before applying, as Mado draws it, written out to be shot in dark and light:
 *
 *   node scripts/readme-pictures.mjs --screens app/src/test/undo-screens.test.tsx --out <folder>
 *
 * A picture's page with Undo and Redo on every tab (nothing to undo yet on the Size tab; a look
 * to undo on the Looks tab; an erase to undo, and then a step to redo, on the Edit tab), Many at
 * once started from a recipe, a recipe's card with a step taken out, the review of duplicates and
 * bursts with a choice to undo, and the renaming review with a picture left out. Skipped unless
 * MADO_SHOTS names a folder. Every picture is a scene the shoot draws by code, every name made up.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, it, vi } from "vitest";
import { AppShell } from "@/components/shell/app-shell";
import { BatchPage } from "@/features/batch/batch-page";
import { DuplicatesPage } from "@/features/duplicates/duplicates-page";
import { PicturePage } from "@/features/picture/picture-page";
import { RecipesPage } from "@/features/recipes/recipes-page";
import { RenamePage } from "@/features/rename/rename-page";
import { EngineProvider, type PictureItem, type Recipe } from "@/lib/engine";
import {
  burstGroup,
  duplicates,
  FOLDERS,
  fakeEngine,
  LIBRARY,
  LOOKS,
  PC,
  PICKED,
  picture,
  pictureDetails,
  plan,
  READY,
  RECIPE,
  renameFile,
  renameProposal,
  renameRow,
  SETTINGS,
  SIZES,
  STYLES,
  scanDone,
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

const PHONE: [PictureItem, string][] = [
  [picture(11, "Harbour at dusk.heic", "2026-11-14T18:42:07"), "harbour"],
  [picture(12, "Little sail.jpg", "2026-11-14T16:05:00", { size: 4_400_000 }), "little-sail"],
  [picture(13, "Low tide.jpg", "2026-11-14T14:20:00"), "low-tide"],
  [picture(14, "Spring meadow.heic", "2026-11-14T11:31:00"), "spring-meadow"],
];
const SCENES = new Map(PHONE.map(([item, drawn]) => [item.id, drawn]));
const ITEMS = PHONE.map(([item]) => item);

/** The little boat, sails and hull, picked with one click on its sail. */
const BOAT = {
  parts: [{ name: "Part 1", clicks: [{ x: 0.655, y: 0.5, keep: true }], choice: 1, choices: 3 }],
  outline: "M655 393L665 420L725 540L743 543L723 583L593 583L568 543L578 540Z",
  read: 0.9,
  place: "card",
  seconds: 0.05,
  waited: 0,
  missed: false,
};

const EVERYWHERE: Record<string, unknown> = {
  "/health": { status: "ok", version: "0.14.0", dataDir: "", schemaVersion: 15 },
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
  "/looks": LOOKS,
  "/styles": STYLES,
  "/recipes": [RECIPE],
  "/watch-folders": WATCH_FOLDERS,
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

/** Each picture's scene, as the screen asks for it, its look in the preview. */
function pictureFor(url: URL, init: RequestInit | undefined): Response | undefined {
  const path = url.pathname;
  const copy = path.match(/^\/pictures\/(\d+)\/(thumbnail|view|full)$/);
  if (copy) return scene(SCENES.get(Number(copy[1])) ?? "harbour");
  const look = path.match(/^\/pictures\/(\d+)\/looks\/([\w-]+)$/);
  if (look) {
    const drawn = SCENES.get(Number(look[1])) ?? "harbour";
    return scene(look[2] === "original" ? drawn : `${drawn}/look=${look[2]}`);
  }
  const style = path.match(/^\/pictures\/(\d+)\/styles\/([\w-]+)$/);
  if (style) return scene(`${SCENES.get(Number(style[1])) ?? "harbour"}/style=${style[2]}`);
  if (/^\/styles\/yours-\d+\/thumbnail$/.test(path)) return scene("night-market");
  const preview = path.match(/^\/pictures\/(\d+)\/preview$/);
  if (preview) {
    const { recipe } = JSON.parse(String(init?.body)) as { recipe: Recipe };
    const drawn = SCENES.get(Number(preview[1])) ?? "harbour";
    const words = [
      recipe.look && recipe.look.look !== "original" ? `look=${recipe.look.look}` : "",
      recipe.look && recipe.look.strength < 1 ? `strength=${recipe.look.strength}` : "",
    ].filter(Boolean);
    return scene([drawn, ...words].join("/"), { "X-Made-In": "0.9" });
  }
  if (/^\/batches\/samples\/\w+\/\d\/(before|after|full)$/.test(path)) return scene("warm-dunes");
  return undefined;
}

function engine(answers: Record<string, unknown>) {
  const fetch = fakeEngine({ ...EVERYWHERE, ...answers });
  const answer = fetch.getMockImplementation();
  fetch.mockImplementation(async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    if (answer && `${init?.method ?? "GET"} ${url.pathname}` in answers) return answer(input, init);
    return (
      pictureFor(url, init) ??
      (answer ? answer(input, init) : Response.json({ detail: "Not found" }, { status: 404 }))
    );
  });
}

function draw(route: string, at: string, page: ReactNode, state?: unknown) {
  shell.invoke.mockImplementation(async (command: string) =>
    command === "engine_status" ? READY : command === "screens" ? [] : undefined,
  );
  const [pathname = at, search] = at.split("?");
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queries}>
      <EngineProvider>
        <MemoryRouter initialEntries={[{ pathname, search: search ? `?${search}` : "", state }]}>
          <Routes>
            <Route element={<AppShell />}>
              <Route path={route} element={page} />
            </Route>
          </Routes>
        </MemoryRouter>
      </EngineProvider>
    </QueryClientProvider>,
  );
}

/** Lets the page settle; each wait is a moment of its own, so each action is its own step. */
async function settle(ms = 1500) {
  for (let waited = 0; waited < ms; waited += 100) {
    await act(async () => {
      await new Promise((done) => setTimeout(done, 100));
    });
  }
}

/** A click as a person makes one, the pointer down and up first. */
async function press(target: HTMLElement) {
  fireEvent.pointerDown(target);
  fireEvent.pointerUp(target);
  fireEvent.click(target);
  await settle(200);
}

class PointerEventLike extends MouseEvent {
  pointerId: number;
  constructor(type: string, init: PointerEventInit = {}) {
    super(type, init);
    this.pointerId = init.pointerId ?? 1;
  }
}

function opened(id: number) {
  const at = ITEMS.findIndex((each) => each.id === id);
  const shown = ITEMS[at] as PictureItem;
  return {
    [`/pictures/${id}`]: pictureDetails(shown, { camera: null }),
    [`/pictures/${id}/neighbours`]: {
      before: ITEMS.slice(Math.max(at - 1, 0), at),
      after: ITEMS.slice(at + 1),
    },
    [`POST /pictures/${id}/plan`]: (init: RequestInit | undefined) => {
      const recipe = JSON.parse(String(init?.body)) as Recipe;
      return plan({
        width: 4032,
        height: 3024,
        label: "",
        sides: "none",
        kept: { x: 0, y: 0, width: 1, height: 1 },
        canvas: { x: 0, y: 0, width: 1, height: 1 },
        method: "keep",
        model: null,
        how: "",
        note: "",
        look: recipe.look ? `Warm film at ${Math.round(recipe.look.strength * 100)}%` : null,
        edit: recipe.edit?.edits.length ? "erased a part" : null,
        colour: "Display P3",
        seconds: 1,
      });
    },
  };
}

describe.runIf(SHOTS)("Undo before applying, its screens", () => {
  beforeEach(() => {
    drawScenes();
    vi.stubGlobal("PointerEvent", PointerEventLike);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("undo-size-quiet", async () => {
    engine(opened(11));
    await measuredBoxes("undo-size-quiet");
    draw("/library/pictures/:id", "/library/pictures/11?folder=1", <PicturePage />);
    await screen.findByRole("button", { name: "Undo" });
    await settle();
    await dump("undo-size-quiet");
  });

  it("undo-looks", async () => {
    engine(opened(11));
    await measuredBoxes("undo-looks");
    draw("/library/pictures/:id", "/library/pictures/11?folder=1", <PicturePage />);
    await press(await screen.findByRole("tab", { name: "Looks" }));
    await press(await screen.findByRole("radio", { name: "Warm film" }));
    const strength = screen.getByRole("slider", { name: "Strength" });
    for (let step = 0; step < 4; step++) fireEvent.keyDown(strength, { key: "PageDown" });
    fireEvent.keyUp(strength, { key: "PageDown" });
    await settle(2000);
    await dump("undo-looks");
  });

  it("undo-edit", async () => {
    engine({
      ...opened(12),
      "POST /pictures/12/select": BOAT,
      "POST /pictures/12/edit": { seconds: 0.4, place: "card", waited: 0, smeared: false },
    });
    await measuredBoxes("undo-edit");
    draw("/library/pictures/:id", "/library/pictures/12?folder=1", <PicturePage />);
    await press(await screen.findByRole("tab", { name: "Edit" }));
    const stage = (await screen.findByRole("img", { name: "Little sail" }))
      .parentElement as HTMLElement;
    fireEvent.pointerDown(stage, { clientX: 500, clientY: 300, button: 0, pointerId: 1 });
    fireEvent.pointerUp(window);
    await screen.findByText(/picked with one click/);
    await press(screen.getByRole("button", { name: "Erase" }));
    await settle(2000);
    await dump("undo-edit");
    // Undone: the part it was made from is picked again, and Redo would erase it again.
    await press(screen.getByRole("button", { name: "Undo" }));
    await screen.findByText(/picked with one click/);
    await settle(2000);
    await dump("undo-edit-undone");
  });

  it("undo-batch", async () => {
    engine({
      "POST /batches/takes": takes(),
      "POST /batches/samples": { id: "abc123", round: 0, samples: [] },
      "/batches/samples/abc123": { id: "abc123", round: 0, samples: [] },
      "DELETE /batches/samples/abc123": null,
    });
    await measuredBoxes("undo-batch");
    draw("/batch", "/batch", <BatchPage />, {
      pick: { how: "ticked", ids: [1, 2, 3] },
      picked: PICKED,
    });
    await press(await screen.findByRole("button", { name: "Holiday prints" }));
    await settle(2000);
    await dump("undo-batch");
  });

  it("undo-recipe", async () => {
    engine({});
    await measuredBoxes("undo-recipe");
    draw("/recipes", "/recipes", <RecipesPage />);
    await press(await screen.findByRole("button", { name: "Edit" }));
    const card = await screen.findByRole("dialog", { name: "Edit Holiday prints" });
    await press(within(card).getByRole("button", { name: /^Change make it for a screen/ }));
    const sizes = await screen.findByRole("dialog", { name: "Make them for a screen" });
    await press(within(sizes).getByRole("button", { name: "Take this step out" }));
    await settle();
    await dump("undo-recipe");
  });

  it("undo-rename", async () => {
    engine({
      "POST /renames": renameProposal({ pictures: 3, keys: [11, 12, 13] }),
      "/renames/ab12": {
        rows: [
          renameRow(11, { pictures: [renameFile("IMG_4821.JPG", "2026-11-14 18.42.07.jpg", 11)] }),
          renameRow(12, {
            pictures: [renameFile("IMG_4822.JPG", "2026-11-14 16.05.00.jpg", 12)],
            takenAt: "2026-11-14T16:05:00",
          }),
          renameRow(13, {
            pictures: [renameFile("IMG_4823.JPG", "2026-11-14 14.20.00.jpg", 13)],
            takenAt: "2026-11-14T14:20:00",
          }),
        ],
        next: null,
      },
    });
    await measuredBoxes("undo-rename");
    draw("/rename", "/rename", <RenamePage />);
    await press(await screen.findByRole("checkbox", { name: "Rename IMG_4822.JPG" }));
    await settle();
    await dump("undo-rename");
  });

  it("undo-duplicates", async () => {
    engine({
      "/duplicates": duplicates(),
      "PUT /duplicates/41/keep": burstGroup({
        chosen: true,
        pictures: burstGroup().pictures.map((each) => ({ ...each, keep: each.id === 43 })),
      }),
    });
    await measuredBoxes("undo-duplicates");
    draw("/duplicates", "/duplicates", <DuplicatesPage />);
    const burst = await screen.findByRole("region", { name: "Burst · 3 shots" });
    await press(within(burst).getByRole("button", { name: "Keep IMG_2043.jpg instead" }));
    await settle();
    await dump("undo-duplicates");
  });
});
