import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EngineProvider } from "@/lib/engine";
import { change, fakeEngine, READY, renameFile, renameProposal, renameRow } from "@/test/engine";
import { pickFrom, RenamePage } from "./rename-page";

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
            <Route path="/rename" element={<RenamePage />} />
            <Route path="/history" element={<p>History</p>} />
            <Route path="/library" element={<p>The Library</p>} />
          </Routes>
        </MemoryRouter>
      </EngineProvider>
    </QueryClientProvider>,
  );
}

/** The requests sent to exactly this path, by this method. */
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

const ROWS = [
  renameRow(21),
  renameRow(22, {
    pictures: [
      renameFile("IMG_4822.CR3", "2026-11-14 18.42.07-2.cr3", 22),
      renameFile("IMG_4822.JPG", "2026-11-14 18.42.07-2.jpg", 23),
    ],
    sidecars: [renameFile("IMG_4822.xmp", "2026-11-14 18.42.07-2.xmp", null)],
    subsec: "40",
    second: 2,
    cameras: ["Lumen X100", "Pixelworks PW-7 Pro"],
  }),
  renameRow(24, {
    folder: "D:\\Pictures\\Holiday\\Beach",
    pictures: [renameFile("Screenshot.png", "2026-11-02 07.05.09.png", 24)],
    takenAt: "2026-11-02T07:05:09",
    guess: true,
  }),
];

function engine(answers: Record<string, unknown> = {}) {
  return fakeEngine({
    "POST /renames": renameProposal({ pictures: 4, keys: [21, 22, 24], sizes: { "22": 2 } }),
    "/renames/ab12": { rows: ROWS, next: null },
    "/pictures/21/thumbnail": picture,
    "/pictures/22/thumbnail": picture,
    "/pictures/24/thumbnail": picture,
    ...answers,
  });
}

describe("RenamePage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("proposes names for a folder by folder, and renames nothing till asked", async () => {
    const fetch = engine({
      "POST /renames/ab12/rename": change({ state: "running", done: 0, asked: 4 }),
      "/changes/7": change({ done: 4, asked: 4 }),
    });
    renderPage("/rename?folder=3&dir=2026%2FTrip");

    const holiday = await screen.findByRole("region", { name: "Holiday" });
    expect(body(fetch, "POST", "/renames")).toEqual({
      pick: { how: "folder", folder: 3, dir: "2026/Trip" },
      pattern: "date",
      guesses: false,
    });
    expect(within(holiday).getByText("IMG_4821.JPG")).toBeInTheDocument();
    expect(within(holiday).getAllByText("2026-11-14 18.42.07.jpg")).toHaveLength(1);
    expect(within(holiday).getByText("14 Nov 2026, 18:42:07")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Beach" })).toBeInTheDocument();
    expect(sent(fetch, "POST", "/renames/ab12/rename")).toHaveLength(0); // nothing till asked

    fireEvent.click(screen.getByRole("button", { name: "Rename 4 pictures" }));

    await waitFor(() =>
      expect(body(fetch, "POST", "/renames/ab12/rename")).toEqual({ leaveOut: [] }),
    );
    expect(
      await screen.findByText(/Renamed 4 pictures by the moment each was taken/),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "History" })).toBeInTheDocument();
  });

  it("leaves a row out by its tick, the count following", async () => {
    const fetch = engine({ "POST /renames/ab12/rename": change({ state: "running" }) });
    renderPage("/rename");

    const pair = await screen.findByRole("checkbox", {
      name: "Rename IMG_4822.CR3 and IMG_4822.JPG",
    });
    fireEvent.click(pair);
    fireEvent.click(screen.getByRole("button", { name: "Rename 2 pictures" }));

    await waitFor(() =>
      expect(body(fetch, "POST", "/renames/ab12/rename")).toEqual({ leaveOut: [22] }),
    );
    expect(body(fetch, "POST", "/renames")).toMatchObject({ pick: { how: "library" } });
  });

  it("keeps the ticks for another pattern, and renames only once its rows have come", async () => {
    let release = () => {};
    const rowsCame = new Promise<void>((resolve) => {
      release = resolve;
    });
    const fetch = engine({
      "POST /renames": (init: RequestInit | undefined) =>
        JSON.parse(String(init?.body)).pattern === "compact"
          ? renameProposal({ id: "cd34", pictures: 4, keys: [21, 22, 24], sizes: { "22": 2 } })
          : renameProposal({ pictures: 4, keys: [21, 22, 24], sizes: { "22": 2 } }),
      "/renames/cd34": async () => {
        await rowsCame;
        return { rows: ROWS, next: null };
      },
      "POST /renames/cd34/rename": change({ state: "running" }),
    });
    renderPage("/rename");

    fireEvent.click(
      await screen.findByRole("checkbox", { name: "Rename IMG_4822.CR3 and IMG_4822.JPG" }),
    );
    fireEvent.click(screen.getByRole("radio", { name: "20261114_184207.jpg" }));

    await waitFor(() => expect(sent(fetch, "GET", "/renames/cd34")).toHaveLength(1));
    const primary = screen.getByRole("button", { name: "Rename 2 pictures" });
    expect(primary).toBeDisabled(); // the rows shown are the review's before
    release();
    await waitFor(() => expect(primary).toBeEnabled());
    fireEvent.click(primary);
    await waitFor(() =>
      expect(body(fetch, "POST", "/renames/cd34/rename")).toEqual({ leaveOut: [22] }),
    );
  });

  it("says how many files go beside the pictures, and what waits for a picture it's kept with", async () => {
    engine({
      "POST /renames": renameProposal({
        pictures: 4,
        sidecars: 2,
        keys: [21, 22, 24],
        sizes: { "22": 2 },
        left: [
          { why: "unread", count: 1, names: ["IMG_4830.CR3"] },
          { why: "paired", count: 1, names: ["IMG_4830.JPG"] },
        ],
      }),
    });
    renderPage("/rename");

    expect(await screen.findByText(/files beside them/)).toHaveTextContent("· 2 files beside them");
    expect(screen.getByText(/1 isn't read yet/)).toBeInTheDocument();
    expect(
      screen.getByText(
        /1 waits for the picture it shares its name with: it joins once that one can/,
      ),
    ).toBeInTheDocument();
  });

  it("calls two pictures of one name a RAW and its JPEG only when one is a RAW", async () => {
    engine({
      "/renames/ab12": {
        rows: [
          renameRow(21, {
            pictures: [
              renameFile("IMG_4821.HEIC", "2026-11-14 18.42.07.heic", 21),
              renameFile("IMG_4821.JPG", "2026-11-14 18.42.07.jpg", 25),
            ],
          }),
        ],
        next: null,
      },
    });
    renderPage("/rename");

    expect(
      await screen.findByText("Two pictures of one moment, kept to one name."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/A RAW and its JPEG/)).not.toBeInTheDocument();
  });

  it("says a RAW and its JPEG keep one name, what goes with them, and their shared second", async () => {
    engine();
    renderPage("/rename");

    expect(
      await screen.findByText(
        "A RAW and its JPEG, kept to one name; with its XMP; taken in the same second as 1 other, by Lumen X100 and Pixelworks PW-7 Pro: numbered in the order taken.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("14 Nov 2026, 18:42:07.40")).toBeInTheDocument();
    expect(screen.getByText("File's time, a guess")).toBeInTheDocument();
    expect(screen.getAllByText("Date taken")).toHaveLength(2);
  });

  it("asks again in another pattern, the examples the owner's own picture", async () => {
    const fetch = engine();
    renderPage("/rename");

    fireEvent.click(await screen.findByRole("radio", { name: "20261114_184207.jpg" }));

    await waitFor(() =>
      expect(body(fetch, "POST", "/renames")).toMatchObject({ pattern: "compact" }),
    );
    expect(
      screen.getByRole("radio", { name: "2026-11-14 18.42.07 IMG_4821.jpg" }),
    ).toBeInTheDocument();
  });

  it("names pictures without a date taken by their files' times only when asked", async () => {
    const fetch = engine({
      "POST /renames": (init: RequestInit | undefined) =>
        JSON.parse(String(init?.body)).guesses
          ? renameProposal({ guesses: true, guessed: 2, pictures: 5 })
          : renameProposal({
              left: [{ why: "undated", count: 2, names: ["Screenshot.png", "Scan 1.png"] }],
            }),
    });
    renderPage("/rename");

    expect(
      await screen.findByText(/2 don't say when they were taken, so they keep their names/),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show which" }));
    expect(screen.getByText("Screenshot.png, Scan 1.png")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Name them by their files' times" }));

    await waitFor(() => expect(body(fetch, "POST", "/renames")).toMatchObject({ guesses: true }));
    expect(
      await screen.findByText(/2 are named by their files' times, a guess/),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Keep their names instead" }));
    await waitFor(() => expect(body(fetch, "POST", "/renames")).toMatchObject({ guesses: false }));
  });

  it("says why the pictures it leaves keep their names", async () => {
    engine({
      "POST /renames": renameProposal({
        named: 12,
        left: [
          { why: "queued", count: 1, names: ["Pier.jpg"] },
          { why: "away", count: 3, names: ["a.jpg", "b.jpg", "c.jpg"] },
          { why: "long", count: 1, names: ["Deep.jpg"] },
          { why: "outside", count: 1, names: ["Download.jpg"] },
        ],
      }),
    });
    renderPage("/rename");

    expect(
      await screen.findByText("12 are named by the moment they were taken already."),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/1 is waiting in the queue: rename it once it's made/),
    ).toBeInTheDocument();
    expect(screen.getByText(/3 are on a drive that isn't connected/)).toBeInTheDocument();
    expect(screen.getByText(/1 would make a path too long for Windows/)).toBeInTheDocument();
    expect(screen.getByText(/1 is from outside your library/)).toBeInTheDocument();
  });

  it("shows how far the renaming has got, with Stop, then what kept its name and why", async () => {
    let polls = 0;
    const fetch = engine({
      "POST /renames/ab12/rename": change({ state: "running", done: 0, asked: 4 }),
      "/changes/7": () => {
        polls += 1;
        return polls < 2
          ? change({ state: "running", done: 1, asked: 4, current: "IMG_4822.CR3" })
          : change({
              state: "done",
              done: 3,
              asked: 4,
              left: [
                {
                  name: "Screenshot.png",
                  why: "Screenshot.png is open in another app, so Mado left it as it is. Close it there, then rename it again.",
                },
              ],
            });
      },
      "POST /changes/7/stop": change({ state: "running" }),
    });
    renderPage("/rename");
    await renameWhenReady("Rename 4 pictures");

    const progress = await screen.findByRole("region", { name: "Renaming" }); // not read aloud
    expect(within(progress).getByText("IMG_4822.CR3")).toBeInTheDocument();
    fireEvent.click(within(progress).getByRole("button", { name: "Stop" }));
    await waitFor(() => expect(sent(fetch, "POST", "/changes/7/stop")).toHaveLength(1));
    expect(
      await screen.findByText(/Screenshot.png is open in another app, so Mado left it as it is/),
    ).toBeInTheDocument();
    expect(screen.getByText("One kept its name:")).toBeInTheDocument();
  });

  it("waits while Mado renames other pictures", async () => {
    engine({
      "POST /renames": renameProposal({
        running: change({ id: 9, state: "running", done: 10, asked: 40 }),
      }),
      "/changes/9": change({ id: 9, state: "running", done: 10, asked: 40 }),
    });
    renderPage("/rename");

    expect(await screen.findByText("Mado is renaming other pictures")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Rename 3 pictures" })).toBeDisabled();
  });

  it("says it's deleting pictures when that's the change Mado is making", async () => {
    const deleting = change({ id: 9, kind: "delete", state: "running", done: 10, asked: 40 });
    engine({ "POST /renames": renameProposal({ running: deleting }), "/changes/9": deleting });
    renderPage("/rename");

    expect(
      await screen.findByText("Mado is deleting pictures you asked it to"),
    ).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Deleting pictures" })).toBeInTheDocument();
  });

  it("says when there's nothing to rename, and why", async () => {
    const fetch = engine({
      "POST /renames": renameProposal({ pictures: 0, rows: 0, named: 8 }),
      "/renames/ab12": undefined, // a review with no rows has no page of them to ask for
    });
    renderPage("/rename");

    expect(await screen.findByRole("heading", { name: "Nothing to rename" })).toBeInTheDocument();
    expect(
      screen.getByText("Every picture here is named by the moment it was taken already."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Rename/ })).not.toBeInTheDocument();
    expect(sent(fetch, "GET", "/renames/ab12")).toHaveLength(0);
    expect(screen.queryByText(/couldn't load/)).not.toBeInTheDocument();
  });

  it("says the ticked pictures were let go when the window no longer has them", async () => {
    const fetch = engine();
    renderPage("/rename?ticked");

    expect(await screen.findByText("The pictures you ticked were let go")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to the Library" })).toBeInTheDocument();
    expect(sent(fetch, "POST", "/renames")).toHaveLength(0);
  });

  it("renames the pictures ticked in the Library", async () => {
    const fetch = engine();
    renderPage({ pathname: "/rename", search: "?ticked", state: { ids: [21, 22] } });

    await screen.findByRole("region", { name: "Holiday" });
    expect(body(fetch, "POST", "/renames")).toMatchObject({
      pick: { how: "ticked", ids: [21, 22] },
    });
  });
});

describe("RenamePage, undo before renaming", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });
  const undo = () => screen.getByRole("button", { name: "Undo" });
  const settle = () => act(async () => undefined);

  it("takes back a row left out and another pattern, a step at a time", async () => {
    const fetch = engine({ "POST /renames/ab12/rename": change({ state: "running" }) });
    renderPage("/rename");
    const pair = await screen.findByRole("checkbox", {
      name: "Rename IMG_4822.CR3 and IMG_4822.JPG",
    });
    expect(undo()).toBeDisabled();
    fireEvent.click(pair);
    await settle();
    expect(undo()).toHaveAttribute("title", "Undo: Left out IMG_4822.CR3");
    fireEvent.click(screen.getByRole("radio", { name: "20261114_184207.jpg" }));
    await settle();
    expect(undo()).toHaveAttribute("title", "Undo: Names like 20261114_184207.jpg");

    fireEvent.keyDown(document.body, { key: "z", ctrlKey: true });
    await settle();
    await waitFor(() => expect(body(fetch, "POST", "/renames")).toMatchObject({ pattern: "date" }));
    fireEvent.click(undo());
    await settle();

    expect(
      await screen.findByRole("checkbox", { name: "Rename IMG_4822.CR3 and IMG_4822.JPG" }),
    ).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "Rename 4 pictures" }));
    await waitFor(() =>
      expect(body(fetch, "POST", "/renames/ab12/rename")).toEqual({ leaveOut: [] }),
    );
    // Renaming is applied, History's to put back: the review's history starts afresh.
    await waitFor(() => expect(undo()).toBeDisabled());
  });
});

describe("pickFrom", () => {
  it("reads the pictures asked about from the page's address", () => {
    expect(pickFrom(new URLSearchParams(""), null)).toEqual({ how: "library" });
    expect(pickFrom(new URLSearchParams("folder=3"), null)).toEqual({
      how: "folder",
      folder: 3,
      dir: "",
    });
    expect(pickFrom(new URLSearchParams("ticked"), { ids: [1, 2, "x"] })).toEqual({
      how: "ticked",
      ids: [1, 2],
    });
    expect(pickFrom(new URLSearchParams("ticked"), null)).toBe("lost");
    expect(pickFrom(new URLSearchParams("folder=nope"), null)).toEqual({ how: "library" });
  });
});

/** Clicks the primary action once the review's rows have come (it waits for them). */
async function renameWhenReady(name: string) {
  const primary = await screen.findByRole("button", { name });
  await waitFor(() => expect(primary).toBeEnabled());
  fireEvent.click(primary);
}
