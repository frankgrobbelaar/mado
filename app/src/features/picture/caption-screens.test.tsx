/**
 * Captions' screens, as Mado draws them, written out to be shot in dark and light:
 *
 *   node scripts/readme-pictures.mjs --screens app/src/features/picture/caption-screens.test.tsx --out <folder>
 *
 * No board draws them, so they're drawn in Graphite's own patterns: a picture's page with Mado's
 * caption under its name ("Mado's guess"), a long one on one line, being edited, the owner's own
 * words written before the picture changed; the small things (Mado writing it, its model coming
 * and not come, a picture from outside the library described when asked and before the model is
 * here, captions off, one too small, nothing to say, the writer that couldn't run); the Library's
 * results with the captions of those found by what they show, and writing's progress; Home while
 * captions are written; Settings › General › Search with captions' switch and how far they've got,
 * and its Try again for a download that didn't finish. Skipped unless MADO_SHOTS names a folder.
 * Every picture is a scene the shoot draws by code, every name made up.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, it, vi } from "vitest";
import { AppShell } from "@/components/shell/app-shell";
import { HomePage } from "@/features/home/home-page";
import { LibraryPage } from "@/features/library/library-page";
import { SettingsPage } from "@/features/settings/settings-page";
import { type Caption, EngineProvider, type PictureItem } from "@/lib/engine";
import {
  caption,
  captionModel,
  captionsState,
  duplicates,
  FOLDERS,
  fakeEngine,
  hit,
  LIBRARY,
  outsidePicture,
  PC,
  picture,
  pictureDetails,
  plan,
  READY,
  SETTINGS,
  SIZES,
  scanDone,
  searchResults,
  searchState,
} from "@/test/engine";
import { drawScenes, dump, measuredBoxes, SHOTS, scene } from "@/test/shots";
import { PicturePage } from "./picture-page";

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));
vi.mock("@tauri-apps/api/window", () => ({
  getCurrentWindow: () => ({ minimize() {}, toggleMaximize() {}, close() {} }),
}));

/** Phone's pictures, each with the scene drawn for it. */
const PHONE: [PictureItem, string][] = [
  [picture(72, "Little sail.jpg", "2026-11-14T16:05:00"), "little-sail"],
  [picture(73, "Low tide.jpg", "2026-11-14T14:20:00"), "low-tide"],
  [picture(74, "Open water.jpg", "2026-11-13T11:03:00"), "little-sail/flip"],
  [picture(75, "Harbour at dusk.heic", "2026-11-14T18:42:07"), "harbour"],
  [picture(76, "Still lake.jpg", "2026-11-14T07:58:00"), "still-lake"],
  [picture(77, "IMG_2041.jpg", "2026-11-11T13:22:00"), "low-tide/flip"],
  [picture(78, "Icon.png", "2026-10-02T10:00:00", { width: 24, height: 24 }), "warm-dunes"],
];
const SCENES = new Map(PHONE.map(([item, drawn]) => [item.id, drawn]));
const item = (id: number) => PHONE.find(([each]) => each.id === id)?.[0] as PictureItem;

const WRITING = searchState({
  captions: captionsState({ written: 1240, of: 4812, reading: true, each: 1.07 }),
});

const EVERYWHERE: Record<string, unknown> = {
  "/health": { status: "ok", version: "0.17.0", dataDir: "", schemaVersion: 18 },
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

function pictureFor(url: URL): Response | undefined {
  const copy = url.pathname.match(/^\/pictures\/(\d+)\/(thumbnail|view|full|preview)$/);
  if (copy) return scene(SCENES.get(Number(copy[1])) ?? "harbour");
  return undefined;
}

function engine(answers: Record<string, unknown>) {
  const fetch = fakeEngine({ ...EVERYWHERE, ...answers });
  const answer = fetch.getMockImplementation();
  fetch.mockImplementation(async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    if (answer && `${init?.method ?? "GET"} ${url.pathname}` in answers) return answer(input, init);
    return (
      pictureFor(url) ??
      (answer ? answer(input, init) : Response.json({ detail: "Not found" }, { status: 404 }))
    );
  });
}

/** A picture in Phone opened, with its caption. */
function opened(id: number, said: Caption, details = pictureDetails(item(id))) {
  return {
    [`/pictures/${id}`]: details,
    [`/pictures/${id}/neighbours`]: { before: [], after: [] },
    [`/pictures/${id}/caption`]: said,
    [`POST /pictures/${id}/plan`]: plan({ width: details.width ?? 4032, height: 3024, label: "" }),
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

async function page(
  name: string,
  id: number,
  said: Caption,
  details?: ReturnType<typeof pictureDetails>,
) {
  engine(opened(id, said, details));
  await measuredBoxes(name);
  draw("/library/pictures/:id", `/library/pictures/${id}?folder=1`, <PicturePage />);
  await settle();
}

describe.runIf(SHOTS)("Captions' screens", () => {
  beforeEach(() => drawScenes());
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("caption-page", async () => {
    await page("caption-page", 72, caption());
    await screen.findByText("· Mado's guess");
    await dump("caption-page");
  });

  it("caption-long", async () => {
    const long =
      "A small white sailboat with two sails floating on a calm blue sea under a pale sky, with waves catching the light and a thin line of land far behind it.";
    await page("caption-long", 72, caption({ text: long, mado: long }));
    await screen.findByText("· Mado's guess");
    await dump("caption-long");
  });

  it("caption-editing", async () => {
    await page("caption-editing", 72, caption());
    fireEvent.click(await screen.findByRole("button", { name: /Edit the caption/ }));
    const field = await screen.findByRole("textbox", { name: "Caption" });
    fireEvent.change(field, { target: { value: "Our little boat, the day we bought it" } });
    await settle(300);
    await dump("caption-editing");
  });

  it("caption-yours-changed", async () => {
    await page(
      "caption-yours-changed",
      75,
      caption({
        text: "The harbour lights from the sea wall",
        by: "you",
        mado: "Boats moored in a harbour at dusk with the lights on.",
        changed: true,
      }),
    );
    await screen.findByText("You wrote this before the picture changed.");
    await dump("caption-yours-changed");
  });

  it("caption-writing", async () => {
    await page("caption-writing", 73, caption({ text: null, mado: null, state: "writing" }));
    await screen.findByText("Mado is writing its caption…");
    await dump("caption-writing");
  });

  it("caption-model-coming", async () => {
    await page(
      "caption-model-coming",
      73,
      caption({
        text: null,
        mado: null,
        state: "model",
        model: captionModel({ state: "downloading", done: 118_000_000 }),
      }),
    );
    await screen.findByText(/Getting Mado's caption writer/);
    await dump("caption-model-coming");
  });

  it("caption-model-missing", async () => {
    await page(
      "caption-model-missing",
      73,
      caption({
        text: null,
        mado: null,
        state: "model",
        model: captionModel({ state: "missing", done: 0 }),
      }),
    );
    await screen.findByRole("button", { name: "Get it" });
    await dump("caption-model-missing");
  });

  it("caption-model-offline", async () => {
    await page(
      "caption-model-offline",
      73,
      caption({
        text: null,
        mado: null,
        state: "model",
        model: captionModel({
          state: "failed",
          done: 0,
          problem:
            "Mado couldn't download Florence-2 base: no connection. Check the internet connection, then try again.",
        }),
      }),
    );
    await screen.findByRole("button", { name: "Try again" });
    await dump("caption-model-offline");
  });

  it("caption-outside", async () => {
    const outside = outsidePicture();
    SCENES.set(outside.id, "low-tide");
    engine({
      [`/pictures/${outside.id}`]: outside,
      [`/pictures/${outside.id}/caption`]: caption({ text: null, mado: null, state: "outside" }),
      [`POST /pictures/${outside.id}/plan`]: plan({ width: 4032, height: 3024, label: "" }),
    });
    await measuredBoxes("caption-outside");
    draw("/pictures/:id", `/pictures/${outside.id}`, <PicturePage />);
    await screen.findByRole("button", { name: "Describe it" });
    await settle();
    await dump("caption-outside");
  });

  it("caption-outside-model", async () => {
    const outside = outsidePicture();
    SCENES.set(outside.id, "low-tide");
    engine({
      [`/pictures/${outside.id}`]: outside,
      [`/pictures/${outside.id}/caption`]: caption({
        text: null,
        mado: null,
        state: "model",
        model: captionModel({ state: "missing", done: 0 }),
      }),
      [`POST /pictures/${outside.id}/plan`]: plan({ width: 4032, height: 3024, label: "" }),
    });
    await measuredBoxes("caption-outside-model");
    draw("/pictures/:id", `/pictures/${outside.id}`, <PicturePage />);
    await screen.findByText(/Mado can describe it once its caption writer is here/);
    await settle();
    await dump("caption-outside-model");
  });

  it("caption-off", async () => {
    await page("caption-off", 73, caption({ text: null, mado: null, state: "off" }));
    await screen.findByText(/Mado's captions are off in/);
    await dump("caption-off");
  });

  it("caption-small", async () => {
    await page(
      "caption-small",
      78,
      caption({ text: null, mado: null, state: "small" }),
      pictureDetails(item(78), { format: "PNG" }),
    );
    await screen.findByText("Too small for Mado to say what it shows.");
    await dump("caption-small");
  });

  it("caption-empty", async () => {
    await page("caption-empty", 77, caption({ text: null, mado: "", state: "empty" }));
    await screen.findByText("Mado couldn't say what it shows.");
    await dump("caption-empty");
  });

  it("caption-stuck", async () => {
    await page(
      "caption-stuck",
      73,
      caption({
        text: null,
        mado: null,
        state: "problem",
        said: "The graphics card couldn't run the AI model (it ran out of memory).",
      }),
    );
    await screen.findByText(/caption writer couldn't run/);
    await dump("caption-stuck");
  });

  it("caption-search", async () => {
    const said = {
      72: "A small sailboat floating on a calm sea.",
      74: "A white sailboat on the open water.",
      75: "Boats moored in a harbour at dusk.",
      73: "A beach at low tide with a boat on the sand.",
    } as Record<number, string>;
    engine({
      "/search": searchResults(
        "a boat on the water",
        [
          {
            kind: "described",
            pictures: [72, 74, 75, 73].map((id, at) =>
              hit(item(id), { score: 0.9 - at * 0.15, caption: said[id] ?? null }),
            ),
            total: 4,
          },
        ],
        { state: WRITING },
      ),
    });
    await measuredBoxes("caption-search");
    draw("/library", "/library?folder=1&q=a%20boat%20on%20the%20water", <LibraryPage />);
    await screen.findByText(/Looks like/);
    await settle();
    await dump("caption-search");
  });

  it("caption-home", async () => {
    engine({
      "/search/state": WRITING,
      "/duplicates": duplicates({ groups: [], duplicates: 0, bursts: 0, pictures: 0 }),
      "/batches/done": [],
      "/space": [],
      "/history/today": [],
    });
    await measuredBoxes("caption-home");
    draw("/", "/", <HomePage />);
    await screen.findByText("Captions written");
    await settle();
    await dump("caption-home");
  });

  it("caption-settings-offline", async () => {
    engine({
      "/search/state": searchState({
        captions: captionsState({
          written: 0,
          model: captionModel({
            state: "failed",
            done: 0,
            problem:
              "Mado couldn't download Florence-2 base: no connection. Check the internet connection, then try again.",
          }),
        }),
      }),
    });
    await measuredBoxes("caption-settings-offline");
    draw("/settings/:section", "/settings/general", <SettingsPage />);
    const panel = await screen.findByRole("region", { name: "Search" });
    await screen.findByRole("button", { name: "Try again" });
    await settle();
    for (const above of ["General", "Saving", "Many at once"])
      screen.getByRole("region", { name: above }).remove();
    panel.scrollIntoView?.();
    await dump("caption-settings-offline");
  });

  it("caption-settings", async () => {
    engine({ "/search/state": WRITING });
    await measuredBoxes("caption-settings");
    draw("/settings/:section", "/settings/general", <SettingsPage />);
    const panel = await screen.findByRole("region", { name: "Search" });
    await screen.findByText(/Wrote captions for/);
    await settle();
    // Only the page scrolls: the panels above it are left out, so it shows in the shot.
    for (const above of ["General", "Saving", "Many at once"])
      screen.getByRole("region", { name: above }).remove();
    panel.scrollIntoView?.();
    await dump("caption-settings");
  });
});
