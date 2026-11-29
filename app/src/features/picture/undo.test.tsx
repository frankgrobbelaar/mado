import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EngineProvider, type PictureDetails, type Recipe } from "@/lib/engine";
import {
  FOLDERS,
  fakeEngine,
  LOOKS,
  PICTURES,
  plan,
  READY,
  SETTINGS,
  SIZES,
  STYLES,
} from "@/test/engine";
import { PicturePage } from "./picture-page";

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));

vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));

const DUSK = PICTURES[0] as (typeof PICTURES)[number];
const SAIL = PICTURES[1] as (typeof PICTURES)[number];

/** A made-up picture's page, as the engine gives it. */
function details(item: typeof DUSK): PictureDetails {
  return {
    ...item,
    folderId: 1,
    folder: "D:\\Pictures\\Phone",
    dir: "",
    modifiedAt: item.takenAt,
    takenFrom: "camera",
    camera: "Testcam T7 Pro",
    orientation: 1,
    located: true,
    problem: null,
    damaged: false,
    outside: false,
    pasted: false,
    aside: false,
    savesTo: null,
    gainMap: null,
  };
}

const blob = () => new Response(new Blob(["made-up picture"], { type: "image/webp" }));

type Fetch = ReturnType<typeof fakeEngine>;

/** The plan for what's asked: the picture's own pixels, with the look's words when a look is. */
function planned(init: RequestInit | undefined) {
  const recipe = JSON.parse(String(init?.body)) as Recipe;
  return plan({
    width: 4032,
    height: 3024,
    label: recipe.size ? "TV 8K" : "",
    sides: "none",
    kept: { x: 0, y: 0, width: 1, height: 1 },
    canvas: { x: 0, y: 0, width: 1, height: 1 },
    method: "keep",
    model: null,
    how: "",
    note: "",
    look: recipe.look ? "Warm film" : null,
    seconds: 0.4,
  });
}

function engine(answers: Record<string, unknown> = {}): Fetch {
  const each = (item: typeof DUSK) => ({
    [`/pictures/${item.id}`]: details(item),
    [`/pictures/${item.id}/view`]: blob,
    [`/pictures/${item.id}/thumbnail`]: blob,
    [`POST /pictures/${item.id}/plan`]: planned,
    [`POST /pictures/${item.id}/preview`]: () =>
      new Response(new Blob(["preview"], { type: "image/webp" }), {
        headers: { "X-Made-In": "0.1" },
      }),
    ...Object.fromEntries(
      [...LOOKS.looks, ...LOOKS.yours].map((look) => [
        `/pictures/${item.id}/looks/${look.id}`,
        blob,
      ]),
    ),
  });
  return fakeEngine({
    "/folders": FOLDERS,
    "/settings": SETTINGS,
    ...each(DUSK),
    ...each(SAIL),
    "/pictures/11/neighbours": { before: [], after: [SAIL] },
    "/pictures/12/neighbours": { before: [DUSK], after: [] },
    "/sizes": SIZES,
    "POST /screens": [],
    "/looks": LOOKS,
    "/styles": STYLES,
    "/jobs": [],
    "/tools": [],
    "POST /pictures/11/saving": {
      name: "Harbour at dusk (Warm film).jpg",
      folder: "D:\\Pictures\\Phone",
      taken: null,
      takenAt: null,
      bytes: 3_000_000,
      colour: "Display P3",
    },
    ...answers,
  });
}

function renderPage() {
  shell.invoke.mockImplementation(async (command: string) => {
    if (command === "engine_status") return READY;
    if (command === "screens") return [];
    return undefined;
  });
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queries}>
      <EngineProvider>
        <MemoryRouter initialEntries={["/library/pictures/11?folder=1"]}>
          <Routes>
            <Route path="/library/pictures/:id" element={<PicturePage />} />
          </Routes>
        </MemoryRouter>
      </EngineProvider>
    </QueryClientProvider>,
  );
}

function sent(fetch: Fetch, method: string, path: string): Recipe[] {
  return fetch.mock.calls
    .filter(
      ([input, init]) =>
        (init?.method ?? "GET") === method && new URL(String(input)).pathname === path,
    )
    .map(([, init]) => JSON.parse(String(init?.body ?? "null")) as Recipe);
}

/** A click as a person makes one: the pointer down and up, then the click; and the moment after
 * it, so the next is a step of its own. */
async function press(target: HTMLElement) {
  fireEvent.pointerDown(target);
  fireEvent.pointerUp(target);
  fireEvent.click(target);
  await act(async () => undefined);
}

async function openTab(name: string) {
  await press(await screen.findByRole("tab", { name }));
}

const undo = () => screen.getByRole("button", { name: "Undo" });
const redo = () => screen.getByRole("button", { name: "Redo" });
const ctrl = async (key: string, shift = false) => {
  fireEvent.keyDown(document.body, { key, ctrlKey: true, shiftKey: shift });
  fireEvent.keyUp(document.body, { key, ctrlKey: true, shiftKey: shift });
  await act(async () => undefined);
};

/** Warm film picked on the Looks tab, and its strength taken down to 60% with the keys. */
async function warmFilmAt60() {
  await openTab("Looks");
  const grid = await screen.findByRole("radiogroup", { name: "Looks" });
  await press(within(grid).getByRole("radio", { name: "Warm film" }));
  const strength = screen.getByRole("slider", { name: "Strength" });
  for (let at = 0; at < 4; at += 1) fireEvent.keyDown(strength, { key: "PageDown" });
  fireEvent.keyUp(strength, { key: "PageDown" });
  await act(async () => undefined);
}

describe("Undo before applying, on a picture's page", () => {
  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => "blob:made-up");
    URL.revokeObjectURL = vi.fn();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(private told: ResizeObserverCallback) {}
        observe(target: Element) {
          this.told(
            [{ target, contentRect: { width: 1000, height: 600 } } as ResizeObserverEntry],
            this as unknown as ResizeObserver,
          );
        }
        unobserve() {}
        disconnect() {}
      },
    );
    Element.prototype.setPointerCapture = vi.fn();
    Element.prototype.releasePointerCapture = vi.fn();
    Element.prototype.hasPointerCapture = vi.fn(() => false);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("has Undo and Redo on every tab, quiet till a choice is made", async () => {
    engine();
    renderPage();
    for (const tab of ["Size", "Looks", "Edit", "Fix", "Depth"]) {
      await openTab(tab);
      expect(undo()).toBeDisabled();
      expect(undo()).toHaveAttribute("title", "Nothing to undo");
      expect(redo()).toBeDisabled();
      expect(redo()).toHaveAttribute("title", "Nothing to redo");
    }
  });

  it("takes back a look and its strength a step at a time, saying what each would undo", async () => {
    const fetch = engine();
    renderPage();
    await warmFilmAt60();
    // Four presses of the key held down are one step, as a drag of the slider is.
    expect(undo()).toHaveAttribute("title", "Undo: Warm film at 60%");

    await ctrl("z");
    expect(screen.getByText("100%")).toBeInTheDocument();
    expect(undo()).toHaveAttribute("title", "Undo: Warm film at 100%");
    expect(redo()).toHaveAttribute("title", "Redo: Warm film at 60%");
    await waitFor(() =>
      expect(sent(fetch, "POST", "/pictures/11/plan").at(-1)?.look).toMatchObject({
        look: "warm-film",
        strength: 1,
      }),
    );

    await ctrl("y");
    expect(screen.getByText("60%")).toBeInTheDocument();
    await ctrl("z");
    await ctrl("z");
    expect(
      within(screen.getByRole("radiogroup", { name: "Looks" })).getByRole("radio", {
        name: "Original",
      }),
    ).toHaveAttribute("aria-checked", "true");
    expect(undo()).toBeDisabled();
    await ctrl("Z", true);
    expect(undo()).toHaveAttribute("title", "Undo: Warm film at 100%");
  });

  it("lets the steps undone go once something else is chosen", async () => {
    engine();
    renderPage();
    await warmFilmAt60();
    await press(undo());
    expect(redo()).toBeEnabled();
    await press(
      within(screen.getByRole("radiogroup", { name: "Looks" })).getByRole("radio", {
        name: "Silver",
      }),
    );
    expect(redo()).toBeDisabled();
    expect(undo()).toHaveAttribute("title", "Undo: Silver at 100%");
  });

  it("shows the tab a step was made on when it's undone from another", async () => {
    const fetch = engine();
    renderPage();
    await warmFilmAt60();
    await openTab("Size");
    expect(undo()).toHaveAttribute("title", "Undo: Warm film at 60%");

    await press(undo());

    expect(screen.getByRole("tab", { name: "Looks" })).toHaveAttribute("aria-selected", "true");
    await waitFor(() =>
      expect(sent(fetch, "POST", "/pictures/11/plan").at(-1)?.look).toMatchObject({ strength: 1 }),
    );
  });

  it("quiets Save again once everything is undone, the picture as it was", async () => {
    engine();
    renderPage();
    await warmFilmAt60();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Save…" })).toHaveClass("bg-accent"),
    );

    await press(undo());
    await press(undo());

    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Save…" })).not.toHaveClass("bg-accent"),
    );
    expect(undo()).toBeDisabled();
  });

  it("leaves a text field its own Ctrl+Z", async () => {
    engine();
    renderPage();
    await warmFilmAt60();
    await openTab("Size");
    await press(await screen.findByRole("button", { name: "Other size" }));
    const width = screen.getByLabelText("Width");
    width.focus();
    fireEvent.keyDown(width, { key: "z", ctrlKey: true });
    await act(async () => undefined);
    expect(undo()).toHaveAttribute("title", "Undo: Warm film at 60%");
  });

  it("leaves the choices alone while a card is open over the page", async () => {
    engine();
    renderPage();
    await warmFilmAt60();
    await waitFor(() => expect(screen.getByRole("button", { name: "Save…" })).toBeEnabled());
    await press(screen.getByRole("button", { name: "Save…" }));
    const card = await screen.findByRole("dialog");
    fireEvent.keyDown(card, { key: "z", ctrlKey: true });
    await act(async () => undefined);
    // The page behind the card is hidden from the keyboard and screen readers while it's open.
    expect(screen.getByRole("button", { name: "Undo", hidden: true })).toHaveAttribute(
      "title",
      "Undo: Warm film at 60%",
    );
  });

  it("starts another picture's history afresh, with the size and look carried over", async () => {
    engine();
    renderPage();
    await openTab("Size");
    await press(await screen.findByRole("button", { name: /TV 8K/ }));
    await warmFilmAt60();
    await openTab("Size");
    await waitFor(() => expect(screen.getByRole("button", { name: "Next picture" })).toBeEnabled());

    await press(screen.getByRole("button", { name: "Next picture" }));

    expect(await screen.findByRole("heading", { name: "Little sail" })).toBeInTheDocument();
    expect(undo()).toBeDisabled();
    expect(screen.getByRole("button", { name: /TV 8K/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("can't bring back one of your looks once it's deleted: Undo goes past it", async () => {
    let looks = LOOKS;
    const fetch = engine({
      "/looks": () => looks,
      "DELETE /looks/yours-1": () => {
        looks = { ...LOOKS, yours: [] };
        return null;
      },
    });
    renderPage();
    await warmFilmAt60();
    await press(screen.getByRole("button", { name: "Holiday warm" }));
    expect(undo()).toHaveAttribute("title", "Undo: Holiday warm at 100%");

    await press(screen.getByRole("button", { name: "Delete…" }));
    await press(within(await screen.findByRole("dialog")).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(sent(fetch, "DELETE", "/looks/yours-1")).toHaveLength(1));

    // Every step that named it has the picture without it, its touches kept, said as it is now.
    await waitFor(() => expect(undo()).toHaveAttribute("title", "Undo: No look"));
    expect(redo()).toBeDisabled();
    await press(undo());
    await waitFor(() =>
      expect(sent(fetch, "POST", "/pictures/11/plan").at(-1)?.look).toMatchObject({
        look: "warm-film",
        strength: 0.6,
      }),
    );
    await press(redo());
    await waitFor(() =>
      expect(sent(fetch, "POST", "/pictures/11/plan").at(-1)?.look).toMatchObject({
        look: "original",
        touches: { grain: 20, vignette: 35 },
      }),
    );
  });
});
