import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EngineProvider } from "@/lib/engine";
import { change, fakeEngine, jpegXlLibrary, READY, shrinkReview, shrinkWay } from "@/test/engine";
import { ShrinkPage, shrinkSaid } from "./shrink-page";

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));

vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));

const picture = () => new Response(new Blob(["made-up picture"], { type: "image/webp" }));

function renderPage(at: string | { pathname: string; search?: string; state?: unknown }) {
  shell.invoke.mockImplementation(async (command: string) =>
    command === "engine_status" ? READY : undefined,
  );
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queries}>
      <EngineProvider>
        <MemoryRouter initialEntries={[at]}>
          <Routes>
            <Route path="/shrink" element={<ShrinkPage />} />
            <Route path="/history" element={<p>History</p>} />
            <Route path="/library" element={<p>The Library</p>} />
          </Routes>
        </MemoryRouter>
      </EngineProvider>
    </QueryClientProvider>,
  );
}

function sent(fetch: ReturnType<typeof fakeEngine>, method: string, path: string) {
  return fetch.mock.calls.filter(
    ([input, init]) =>
      (init?.method ?? "GET") === method && new URL(String(input)).pathname === path,
  );
}

function body(fetch: ReturnType<typeof fakeEngine>, method: string, path: string): unknown {
  const [call] = sent(fetch, method, path).slice(-1);
  return call ? JSON.parse(String(call[1]?.body)) : undefined;
}

function engine(answers: Record<string, unknown> = {}) {
  return fakeEngine({
    "POST /shrinks": shrinkReview(),
    "/shrinks/sh12": shrinkReview(),
    "/tools": [],
    "/pictures/21/thumbnail": picture,
    "/pictures/22/thumbnail": picture,
    "/pictures/31/thumbnail": picture,
    ...answers,
  });
}

describe("ShrinkPage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("reviews a folder first, saying what frees how much, and shrinks nothing till asked", async () => {
    const fetch = engine({
      "POST /shrinks/sh12/shrink": change({
        kind: "shrink",
        state: "running",
        done: 0,
        asked: 260,
      }),
      "/changes/7": change({ kind: "shrink", done: 260, asked: 260 }),
    });
    renderPage("/shrink?folder=3&dir=2026%2FTrip");

    const holiday = await screen.findByRole("region", { name: "Holiday" });
    expect(body(fetch, "POST", "/shrinks")).toEqual({
      pick: { how: "folder", folder: 3, dir: "2026/Trip" },
      way: "exact",
    });
    expect(within(holiday).getByText(/200 to JPEG XL · 12 to WebP/)).toBeInTheDocument();
    expect(within(holiday).getByText("260 MB")).toBeInTheDocument(); // about what it frees
    expect(screen.getByText(/estimated from 12 pictures shrunk in memory/)).toBeInTheDocument();
    expect(screen.getByText(/JPEGs become JPEG XL files that keep every bit/)).toBeInTheDocument();
    expect(screen.getByText(/JPEG XL Image Extension/)).toBeInTheDocument();
    expect(
      screen.getByText(/the space comes back once the quarantine is cleared/i),
    ).toBeInTheDocument();
    expect(sent(fetch, "POST", "/shrinks/sh12/shrink")).toHaveLength(0); // nothing till asked

    fireEvent.click(
      screen.getByRole("button", { name: "Shrink 260 pictures, freeing about 330 MB" }),
    );

    await waitFor(() =>
      expect(body(fetch, "POST", "/shrinks/sh12/shrink")).toEqual({ way: "exact", leaveOut: [] }),
    );
    expect(await screen.findByText(/Shrank 260 pictures/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "History" })).toBeInTheDocument();
  });

  it("chooses Smaller, says what opens AVIF, and Undo takes the choice back", async () => {
    const fetch = engine({
      "POST /shrinks/sh12/shrink": change({ kind: "shrink", state: "running" }),
    });
    renderPage("/shrink");

    await screen.findByRole("region", { name: "Holiday" });
    fireEvent.click(screen.getByRole("radio", { name: "Smaller" }));

    expect(screen.getByText(/JPEGs become AVIF files that look the same/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /freeing about 940 MB/ })).toBeInTheDocument();
    const undo = screen.getByRole("button", { name: "Undo" });
    expect(undo).toHaveAttribute("title", "Undo: Smaller");
    fireEvent.click(undo);
    expect(screen.getByText(/JPEGs become JPEG XL files/)).toBeInTheDocument();
    expect(fetch).toHaveBeenCalled();
  });

  it("leaves a folder out by its tick, the count and what it frees following", async () => {
    const fetch = engine({
      "POST /shrinks/sh12/shrink": change({ kind: "shrink", state: "running" }),
    });
    renderPage("/shrink");

    fireEvent.click(
      await screen.findByRole("checkbox", { name: "Shrink the pictures in Screens" }),
    );

    const primary = screen.getByRole("button", {
      name: /^Shrink 212 pictures, freeing about 260 MB$/,
    });
    fireEvent.click(primary);
    await waitFor(() =>
      expect(body(fetch, "POST", "/shrinks/sh12/shrink")).toEqual({
        way: "exact",
        leaveOut: ["D:\\Pictures\\Screens"],
      }),
    );
  });

  it("says what stays as it is, and why, the names when asked", async () => {
    engine();
    renderPage("/shrink");

    expect(await screen.findByText(/Camera RAW: the camera's own data/)).toBeInTheDocument();
    const [which] = screen.getAllByRole("button", { name: "Show which" });
    if (which) fireEvent.click(which);
    expect(screen.getByText(/IMG_4821\.CR3 and 17 more/)).toBeInTheDocument();
  });

  it("waits for Mado's JPEG XL library before shrinking exactly, saying so", async () => {
    engine({
      "POST /shrinks": shrinkReview({
        libraryReady: false,
        waitingForLibrary: true,
        exact: shrinkWay({
          freed: null,
          folders: shrinkWay().folders.map((each) => ({ ...each, freed: null })),
        }),
      }),
      "/shrinks/sh12": shrinkReview({
        libraryReady: false,
        waitingForLibrary: true,
        exact: shrinkWay({
          freed: null,
          folders: shrinkWay().folders.map((each) => ({ ...each, freed: null })),
        }),
      }),
      "/tools": [jpegXlLibrary("downloading", 11_820_966)],
    });
    renderPage("/shrink");

    expect(await screen.findByText(/Exact needs libjxl/)).toBeInTheDocument();
    expect(
      screen.getByRole("progressbar", { name: "Downloading Mado's JPEG XL library" }),
    ).toHaveAttribute("aria-valuenow", "50");
    expect(screen.getByText(/once its JPEG XL library is here/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Shrink 260 pictures" })).toBeDisabled();
  });

  it("pauses and goes on, and stops after the picture it's on", async () => {
    const fetch = engine({
      "POST /shrinks/sh12/shrink": change({
        kind: "shrink",
        state: "running",
        done: 3,
        asked: 260,
      }),
      "/changes/7": change({
        kind: "shrink",
        state: "running",
        done: 3,
        asked: 260,
        current: "IMG_4824.JPG",
      }),
      "POST /changes/7/pause": change({ kind: "shrink", state: "running", paused: true }),
      "POST /changes/7/stop": change({ kind: "shrink", state: "running" }),
    });
    renderPage("/shrink");

    fireEvent.click(await screen.findByRole("button", { name: /^Shrink 260 pictures/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Pause" }));
    await waitFor(() => expect(sent(fetch, "POST", "/changes/7/pause")).toHaveLength(1));
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    await waitFor(() => expect(sent(fetch, "POST", "/changes/7/stop")).toHaveLength(1));
    expect(screen.getByText("IMG_4824.JPG")).toBeInTheDocument();
  });

  it("says what each picture left as it was", async () => {
    engine({
      "POST /shrinks/sh12/shrink": change({ kind: "shrink", state: "running" }),
      "/changes/7": change({
        kind: "shrink",
        done: 258,
        asked: 260,
        left: [
          { name: "IMG_1.JPG", why: "IMG_1.JPG is open in another app, so Mado left it as it is." },
          {
            name: "Drawing.png",
            why: "The new file didn't pass Mado's check (its pixels aren't exactly the original's), so Mado deleted it and left Drawing.png as it is.",
          },
        ],
      }),
    });
    renderPage("/shrink");

    fireEvent.click(await screen.findByRole("button", { name: /^Shrink 260 pictures/ }));

    expect(await screen.findByText("2 stayed as they were:")).toBeInTheDocument();
    expect(screen.getByText(/open in another app/)).toBeInTheDocument();
    expect(screen.getByText(/didn't pass Mado's check/)).toBeInTheDocument();
  });
});

describe("ShrinkPage, a shrinking already going", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("goes on from here once paused, whoever started it", async () => {
    const paused = change({
      id: 9,
      kind: "shrink",
      state: "running",
      done: 40,
      asked: 260,
      paused: true,
    });
    const fetch = engine({
      "POST /shrinks": shrinkReview({ running: paused }),
      "/shrinks/sh12": shrinkReview({ running: paused }),
      "/changes/9": paused,
      "POST /changes/9/resume": { ...paused, paused: false },
    });
    renderPage("/shrink");

    fireEvent.click(await screen.findByRole("button", { name: "Go on" }));

    await waitFor(() => expect(sent(fetch, "POST", "/changes/9/resume")).toHaveLength(1));
    expect(screen.getByText("Paused")).toBeInTheDocument();
    expect(screen.queryByText(/This review waits for it/)).toBeNull();
  });

  it("counts every folder it shrinks, past those listed too", async () => {
    engine({
      "POST /shrinks": shrinkReview({ exact: shrinkWay({ pictures: 9_260, moreFolders: 400 }) }),
      "/shrinks/sh12": shrinkReview({ exact: shrinkWay({ pictures: 9_260, moreFolders: 400 }) }),
    });
    renderPage("/shrink");

    expect(
      await screen.findByRole("button", { name: "Shrink 9,260 pictures, freeing about 330 MB" }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: "Shrink the pictures in Screens" }));
    expect(
      screen.getByRole("button", { name: "Shrink 9,212 pictures, freeing about 260 MB" }),
    ).toBeInTheDocument();
  });
});

describe("shrinkSaid", () => {
  it("says each step in words", () => {
    const start = { way: "exact" as const, leftOut: [] };
    expect(shrinkSaid(start, { ...start, way: "smaller" }).label).toBe("Smaller");
    expect(shrinkSaid(start, { ...start, leftOut: ["D:\\Pictures\\Holiday"] }).label).toBe(
      "Left out Holiday",
    );
    expect(shrinkSaid({ ...start, leftOut: ["D:\\Pictures\\Holiday"] }, start).label).toBe(
      "Put back Holiday",
    );
  });
});
