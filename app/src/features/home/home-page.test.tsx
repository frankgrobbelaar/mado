import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  EngineProvider,
  type EngineStatus,
  type PictureItem,
  type ShortOfRoom,
} from "@/lib/engine";
import {
  batch,
  duplicates,
  FOLDERS,
  fakeEngine,
  LIBRARY,
  localTime,
  outsidePicture,
  PICKED,
  PICTURES,
  picture,
  pictureDetails,
  READY,
  SETTINGS,
  scanDone,
} from "@/test/engine";
import { HomePage } from "./home-page";

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));

vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));

function renderHome(
  engine: EngineStatus = READY,
  picked: string | null = null,
  pictures: string[] = [],
) {
  shell.invoke.mockImplementation(async (command: string) => {
    if (command === "engine_status") return engine;
    if (command === "pick_folder") return picked;
    if (command === "pick_pictures") return pictures;
    return undefined;
  });
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queries}>
      <EngineProvider>
        <MemoryRouter initialEntries={["/"]}>
          <Routes>
            <Route index element={<HomePage />} />
            <Route path="/setup" element={<p>Setup</p>} />
            <Route path="/library" element={<Where what="The Library" />} />
            <Route path="/library/pictures/:id" element={<Where what="A picture's page" />} />
            <Route path="/pictures/:id" element={<Where what="A picture's own page" />} />
            <Route path="/batch" element={<Where what="Many at once" />} />
            <Route path="/duplicates" element={<Where what="The review" />} />
            <Route path="/queue" element={<Where what="The queue" />} />
            <Route path="/settings/:section" element={<Where what="Settings" />} />
          </Routes>
        </MemoryRouter>
      </EngineProvider>
    </QueryClientProvider>,
  );
}

function Where({ what }: { what: string }) {
  const location = useLocation();
  return (
    <p>
      {what} at {location.pathname}
      {location.state ? ` with ${JSON.stringify(location.state)}` : ""}
    </p>
  );
}

function sent(fetch: ReturnType<typeof fakeEngine>, method: string, path: string) {
  return fetch.mock.calls.filter(
    ([input, init]) =>
      (init?.method ?? "GET") === method &&
      new URL(input instanceof Request ? input.url : String(input)).pathname === path,
  );
}

/** A paragraph reading exactly `text`, however it's split into parts. */
function paragraph(text: string) {
  return (_: string, element: Element | null) =>
    element?.tagName === "P" && element.textContent === text;
}

/** A drive short of room, as the engine says it: D: with little free under the library. */
function short(overrides: Partial<ShortOfRoom> = {}): ShortOfRoom {
  return { drive: "D:", why: "low", free: 1_500_000_000, queue: 0, quarantine: 0, ...overrides };
}

/** What Home asks of the engine with nothing that needs the owner. */
const CALM = {
  "/settings": SETTINGS,
  "/library": { ...LIBRARY, broken: 0 },
  "/scan": scanDone(),
  "/batches/done": [],
  "/duplicates": duplicates({ groups: [], duplicates: 0, bursts: 0, pictures: 0 }),
  "/space": [],
};

describe("HomePage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("says the library in its one line, without a card of numbers or of space", async () => {
    fakeEngine({ "/settings": SETTINGS, "/library": LIBRARY, "/scan": scanDone() });
    renderHome();

    expect(
      await screen.findByText(
        paragraph("4,812 pictures · 3 folders · 38.2 GB · read today 09:14, 6 new"),
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Your library" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /^Space/ })).not.toBeInTheDocument();
  });

  it("says how many camera RAWs wait for Mado's RAW reader, in its line", async () => {
    fakeEngine({
      "/settings": SETTINGS,
      "/library": { ...LIBRARY, rawWaiting: 318 },
      "/scan": scanDone(),
    });
    renderHome();

    expect(
      await screen.findByText(
        paragraph(
          "4,812 pictures · 3 folders · 38.2 GB · read today 09:14, 6 new · 318 waiting for the RAW reader",
        ),
      ),
    ).toBeInTheDocument();
  });

  it("says how far a scan has read while it reads", async () => {
    fakeEngine({
      "/settings": SETTINGS,
      "/library": LIBRARY,
      "/scan": scanDone({ state: "running", stage: "reading", read: 212, toRead: 4812 }),
    });
    renderHome();

    expect(
      await screen.findByText(
        paragraph("4,812 pictures · 3 folders · 38.2 GB · reading 212 of 4,812"),
      ),
    ).toBeInTheDocument();
  });

  it("adds a folder picked in Windows' folder picker", async () => {
    const fetch = fakeEngine({
      "/settings": SETTINGS,
      "/library": LIBRARY,
      "/scan": scanDone(),
      "POST /folders": FOLDERS[0],
    });
    renderHome(READY, "D:\\Pictures\\Phone");

    (await screen.findByRole("button", { name: "Add a folder" })).click();

    await waitFor(() => expect(sent(fetch, "POST", "/folders")).toHaveLength(1));
    const [[, init]] = sent(fetch, "POST", "/folders") as [[unknown, RequestInit]];
    expect(JSON.parse(String(init.body))).toEqual({ path: "D:\\Pictures\\Phone" });
  });

  it("says why a folder couldn't be added", async () => {
    fakeEngine({
      "/settings": SETTINGS,
      "/library": LIBRARY,
      "/scan": scanDone(),
      "POST /folders": () =>
        Response.json(
          { detail: "D:\\Pictures\\Phone is already in your library." },
          { status: 400 },
        ),
    });
    renderHome(READY, "D:\\Pictures\\Phone");

    (await screen.findByRole("button", { name: "Add a folder" })).click();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "D:\\Pictures\\Phone is already in your library.",
    );
  });

  it("shows an empty library with its one next step", async () => {
    fakeEngine({
      "/settings": SETTINGS,
      "/library": { ...LIBRARY, folders: 0, pictures: 0, size: 0, raw: 0, broken: 0, parts: [] },
      "/scan": scanDone({ state: "idle", startedAt: null, finishedAt: null }),
    });
    renderHome();

    expect(
      await screen.findByRole("heading", { name: "Your library is empty" }),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Add a folder" })).toHaveLength(1);
  });

  it("leads to setup until it's done", async () => {
    fakeEngine({ "/settings": { ...SETTINGS, setUp: false } });
    renderHome();

    expect(await screen.findByText("Setup")).toBeInTheDocument();
  });

  it("shows its layout while the engine answers", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => {})),
    );
    renderHome();

    expect(await screen.findByRole("status", { name: "Loading Home" })).toBeInTheDocument();
  });

  it("says when the engine isn't running, instead of the page", async () => {
    fakeEngine({});
    renderHome({ state: "failed", message: "It stopped unexpectedly.", details: "" });

    expect(await screen.findByRole("alert")).toHaveTextContent("Mado's engine isn't running.");
    expect(screen.queryByRole("status", { name: "Loading Home" })).not.toBeInTheDocument();
  });

  it("asks for pictures in one place, saying dropping and pasting once", async () => {
    fakeEngine({ "/settings": SETTINGS, "/library": LIBRARY, "/scan": scanDone() });
    renderHome();

    expect(
      await screen.findByRole("heading", { name: "Drop or paste pictures here" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Make them right for any screen or print, give them a look, or fix them. They don't need to be in your library.",
      ),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/drop/i)).toHaveLength(1);
    expect(screen.getAllByText(/paste/i)).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Pick pictures" })).toHaveClass("bg-accent");
  });

  it("opens one picture picked from the library on its page", async () => {
    fakeEngine({
      "/settings": SETTINGS,
      "/library": LIBRARY,
      "/scan": scanDone(),
      "POST /open": {
        picture: pictureDetails(PICTURES[0] as PictureItem),
        picked: null,
        leftOut: [],
      },
    });
    renderHome(READY, null, ["D:\\Pictures\\Phone\\Harbour at dusk.heic"]);

    fireEvent.click(await screen.findByRole("button", { name: "Pick pictures" }));

    expect(
      await screen.findByText(/A picture's page at \/library\/pictures\/11/),
    ).toBeInTheDocument();
  });

  it("opens one picture from outside the library on its own page", async () => {
    fakeEngine({
      "/settings": SETTINGS,
      "/library": LIBRARY,
      "/scan": scanDone(),
      "POST /open": { picture: outsidePicture(), picked: null, leftOut: [] },
    });
    renderHome(READY, null, ["E:\\Elsewhere\\Pier at dawn.jpg"]);

    fireEvent.click(await screen.findByRole("button", { name: "Pick pictures" }));

    expect(await screen.findByText(/A picture's own page at \/pictures\/42/)).toBeInTheDocument();
  });

  it("opens many pictures in Many at once", async () => {
    fakeEngine({
      "/settings": SETTINGS,
      "/library": LIBRARY,
      "/scan": scanDone(),
      "POST /open": { picture: null, picked: PICKED, leftOut: [] },
    });
    renderHome(READY, null, [
      "C:\\Users\\owner\\Desktop\\Rose.jpg",
      "C:\\Users\\owner\\Desktop\\Lily.jpg",
    ]);

    fireEvent.click(await screen.findByRole("button", { name: "Pick pictures" }));

    expect(await screen.findByText(/Many at once at \/batch/)).toHaveTextContent('"how":"picked"');
  });

  it("says when nothing picked is a picture Mado reads", async () => {
    fakeEngine({
      "/settings": SETTINGS,
      "/library": LIBRARY,
      "/scan": scanDone(),
      "POST /open": () =>
        Response.json(
          { detail: "notes.txt isn't a picture Mado reads. It reads JPEG, PNG, HEIC…" },
          { status: 422 },
        ),
    });
    renderHome(READY, null, ["C:\\notes.txt"]);

    fireEvent.click(await screen.findByRole("button", { name: "Pick pictures" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "notes.txt isn't a picture Mado reads.",
    );
  });

  it("leaves Needs you out while nothing needs you, still looking for duplicates or not", async () => {
    const fetch = fakeEngine({
      ...CALM,
      "/duplicates": duplicates({
        looking: { looked: 120, of: 4812 },
        groups: [],
        duplicates: 0,
        bursts: 0,
        pictures: 0,
      }),
    });
    renderHome();

    await screen.findByRole("heading", { name: "Drop or paste pictures here" });
    await waitFor(() => {
      for (const path of ["/batches/done", "/duplicates", "/space"])
        expect(sent(fetch, "GET", path)).toHaveLength(1);
    });
    await new Promise((done) => setTimeout(done, 50));
    expect(screen.queryByRole("region", { name: "Needs you" })).not.toBeInTheDocument();
    expect(screen.queryByText(/Still looking/)).not.toBeInTheDocument();
  });

  it("says a drive the queue paused itself for is short of room, leading to the queue", async () => {
    fakeEngine({
      ...CALM,
      "/space": [short({ why: "paused", free: 3_400_000_000, queue: 4_600_000_000 })],
    });
    renderHome();

    const needs = await screen.findByRole("region", { name: "Needs you" });
    expect(await within(needs).findByText(/is short of room/)).toBeInTheDocument();
    expect(needs).toHaveTextContent(
      "D: is short of room · The queue paused itself: 3.4 GB is free there, and it needs 4.6 GB.",
    );
    fireEvent.click(within(needs).getByRole("button", { name: "Open the queue" }));

    expect(await screen.findByText("The queue at /queue")).toBeInTheDocument();
  });

  it("says a drive is short of room once the queue wants more of it than is free, to make room", async () => {
    // The queue hasn't paused yet, so it has nothing to say of room: the way is to make some.
    fakeEngine({
      ...CALM,
      "/space": [
        short({ why: "queue", free: 3_400_000_000, queue: 4_600_000_000 }),
        short({ drive: "E:", why: "queue", free: 3_400_000_000, queue: 4_600_000_000 }),
      ].map((drive) => (drive.drive === "D:" ? { ...drive, quarantine: 1_400_000_000 } : drive)),
    });
    renderHome();

    const needs = await screen.findByRole("region", { name: "Needs you" });
    expect(await within(needs).findAllByText(/is short of room/)).toHaveLength(2);
    expect(needs).toHaveTextContent(
      "D: is short of room · 3.4 GB is free there, and the queue needs 4.6 GB.",
    );
    expect(within(needs).queryByRole("button", { name: "Open the queue" })).not.toBeInTheDocument();
    expect(within(needs).getByRole("button", { name: "See what's set aside" })).toBeInTheDocument();
    expect(within(needs).getByRole("button", { name: "Open E:" })).toBeInTheDocument();
  });

  it("says a library drive with little left is short of room, leading to what's set aside", async () => {
    fakeEngine({ ...CALM, "/space": [short({ quarantine: 1_400_000_000 })] });
    renderHome();

    const needs = await screen.findByRole("region", { name: "Needs you" });
    expect(await within(needs).findByText(/is short of room/)).toBeInTheDocument();
    expect(needs).toHaveTextContent(
      "D: is short of room · Only 1.5 GB is free there; 1.4 GB waits in its quarantine.",
    );
    fireEvent.click(within(needs).getByRole("button", { name: "See what's set aside" }));

    expect(await screen.findByText("Settings at /settings/data")).toBeInTheDocument();
  });

  it("opens a drive short of room in File Explorer when nothing is set aside there", async () => {
    fakeEngine({ ...CALM, "/space": [short({ drive: "E:" })] });
    renderHome();

    const needs = await screen.findByRole("region", { name: "Needs you" });
    expect(await within(needs).findByText(/is short of room/)).toBeInTheDocument();
    expect(needs).toHaveTextContent("E: is short of room · Only 1.5 GB is free there.");
    fireEvent.click(within(needs).getByRole("button", { name: "Open E:" }));

    await waitFor(() => expect(shell.invoke).toHaveBeenCalledWith("open_folder", { path: "E:\\" }));
  });

  it("tells of a batch done, and its folder opens, which lets it go", async () => {
    const fetch = fakeEngine({
      ...CALM,
      "/batches/done": [
        batch({ done: 48, failed: 0, waiting: 0, finishedAt: localTime(2026, 11, 23, 6, 40) }),
      ],
      "POST /batches/7/seen": null,
    });
    renderHome();

    await screen.findByText("Holiday is ready for the TV");
    const needs = screen.getByRole("region", { name: "Needs you" });
    expect(needs).toHaveTextContent(
      "Holiday is ready for the TV · 48 made for TV 8K, with Warm film at 60% overnight, as new pictures in Holiday › Edited.",
    );
    fireEvent.click(within(needs).getByRole("button", { name: "Open folder" }));

    await waitFor(() => expect(sent(fetch, "POST", "/batches/7/seen")).toHaveLength(1));
    expect(shell.invoke).toHaveBeenCalledWith("open_folder", {
      path: "D:\\Pictures\\Holiday\\Edited",
    });
  });

  it("tells of a batch that was just Save as the format they were saved in", async () => {
    fakeEngine({
      ...CALM,
      "/batches/done": [
        batch({
          done: 240,
          failed: 0,
          waiting: 0,
          finishedAt: localTime(2026, 11, 23, 15, 10),
          startedAt: localTime(2026, 11, 23, 15),
          madeFor: null,
          look: null,
          purpose: null,
          savedAs: "JPEG",
          into: "beside the originals",
        }),
      ],
    });
    renderHome();

    const needs = await screen.findByRole("region", { name: "Needs you" });
    expect(await within(needs).findByText("Holiday is ready")).toBeInTheDocument();
    expect(needs).toHaveTextContent(
      "Holiday is ready · 240 saved as JPEG, as new pictures beside the originals.",
    );
  });

  it("says what didn't work in a batch done", async () => {
    fakeEngine({
      ...CALM,
      "/batches/done": [batch({ done: 47, failed: 1, waiting: 0, look: null })],
    });
    renderHome();

    const needs = await screen.findByRole("region", { name: "Needs you" });
    expect(await within(needs).findByText("Holiday is ready for the TV")).toBeInTheDocument();
    expect(needs).toHaveTextContent(
      "47 made for TV 8K overnight, as new pictures in Holiday › Edited. 1 didn't work: the queue says why.",
    );
  });

  it("asks for a review of duplicates and bursts", async () => {
    fakeEngine({ ...CALM, "/duplicates": duplicates({ pictures: 212 }) });
    renderHome();

    await screen.findByText(/duplicates and bursts/);
    const needs = screen.getByRole("region", { name: "Needs you" });
    expect(needs).toHaveTextContent(
      "212 duplicates and bursts · Keep the sharpest of each; the rest wait in quarantine for 30 days.",
    );
    fireEvent.click(within(needs).getByRole("button", { name: "Review" }));

    expect(await screen.findByText("The review at /duplicates")).toBeInTheDocument();
  });

  it("says looking for duplicates is under way once some are found", async () => {
    fakeEngine({
      ...CALM,
      "/duplicates": duplicates({ looking: { looked: 3200, of: 4812 }, pictures: 40 }),
    });
    renderHome();

    const needs = await screen.findByRole("region", { name: "Needs you" });
    expect(await within(needs).findByText(/Still looking/)).toBeInTheDocument();
    expect(needs).toHaveTextContent(
      "40 duplicates and bursts so far · Still looking: 3,200 of 4,812 looked at.",
    );
  });

  it("lists the pictures that won't open, each to show, try again or mark as damaged", async () => {
    const fetch = fakeEngine({
      ...CALM,
      "/library": { ...LIBRARY, broken: 3, damaged: 1 },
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
            name: "Torn map.jpg",
            path: "E:\\Scans\\Torn map.jpg",
            folder: "E:\\Scans",
            format: "JPEG",
            size: 900_000,
            problem: "Mado can't tell what kind of picture it is.",
            version: "v33",
          },
        ],
        damaged: 1,
      },
      "POST /pictures/32/read": { ...LIBRARY, id: 32, state: "broken" },
      "POST /pictures/33/damaged": { id: 33, state: "broken", damaged: true },
    });
    renderHome();

    await screen.findByRole("button", { name: "See which" });
    const needs = screen.getByRole("region", { name: "Needs you" });
    expect(needs).toHaveTextContent(
      "2 pictures won't open · Their files are damaged or were only half copied; Mado left them as they are.",
    );
    fireEvent.click(within(needs).getByRole("button", { name: "See which" }));

    const card = await screen.findByRole("dialog");
    await within(card).findByText("Old pier.tif");
    const items = within(card).getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Old pier.tif won't open");
    expect(items[0]).toHaveTextContent("image file is truncated.");
    expect(items[0]).toHaveTextContent("In Scans › 1990");
    expect(card).toHaveTextContent("1 marked as damaged isn't listed.");

    fireEvent.click(
      within(items[0] as HTMLElement).getByRole("button", { name: "Show in folder" }),
    );
    await waitFor(() =>
      expect(shell.invoke).toHaveBeenCalledWith("show_in_folder", {
        path: "E:\\Scans\\1990\\Old pier.tif",
      }),
    );
    fireEvent.click(within(items[0] as HTMLElement).getByRole("button", { name: "Try again" }));
    expect(
      await within(card).findByText("It still won't open, so Mado left it as it is."),
    ).toBeInTheDocument();
    fireEvent.click(
      within(items[1] as HTMLElement).getByRole("button", { name: "Mark as damaged" }),
    );
    await waitFor(() => expect(sent(fetch, "POST", "/pictures/33/damaged")).toHaveLength(1));
    expect(sent(fetch, "POST", "/pictures/32/read")).toHaveLength(1);
  });

  it("says one picture won't open as one", async () => {
    fakeEngine({ ...CALM, "/library": { ...LIBRARY, broken: 1 } });
    renderHome();

    const needs = await screen.findByRole("region", { name: "Needs you" });
    expect(needs).toHaveTextContent(
      "1 picture won't open · Its file is damaged or was only half copied; Mado left it as it is.",
    );
  });

  it("keeps the card of pictures that won't open while the last is marked, to say so", async () => {
    let marked = false;
    const PIER = {
      id: 32,
      name: "Old pier.tif",
      path: "E:\\Scans\\Old pier.tif",
      folder: "E:\\Scans",
      format: "TIF",
      size: 61_000_000,
      problem: "The file is damaged or was only half copied: image file is truncated.",
      version: "v32",
    };
    fakeEngine({
      ...CALM,
      "/library": () => ({ ...LIBRARY, broken: 1, damaged: marked ? 1 : 0 }),
      "/library/wont-open": () => ({ pictures: marked ? [] : [PIER], damaged: marked ? 1 : 0 }),
      "POST /pictures/32/damaged": () => {
        marked = true;
        return { id: 32, state: "broken", damaged: true };
      },
    });
    renderHome();

    fireEvent.click(await screen.findByRole("button", { name: "See which" }));
    const card = await screen.findByRole("dialog");
    // One picture is spoken of as one.
    expect(
      await within(card).findByText(
        "Its file is damaged or was only half copied. Mado left it exactly as it is and carried on with the others.",
      ),
    ).toBeInTheDocument();
    fireEvent.click(await within(card).findByRole("button", { name: "Mark as damaged" }));

    expect(
      await within(card).findByText("Every picture opens now, or you've marked it as damaged."),
    ).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBe(card);
    expect(screen.queryByRole("button", { name: "See which" })).not.toBeInTheDocument();
  });

  it("shows the library's newest pictures, leading to the Library and each to its page", async () => {
    const year = new Date().getFullYear();
    fakeEngine({
      ...CALM,
      "/pictures/newest": [
        picture(41, "Low tide.jpg", `${year}-11-14T14:20:00`),
        picture(42, "Old map.jpg", "1990-06-03T12:00:00"),
      ],
    });
    renderHome();

    const newest = await screen.findByRole("region", { name: "Newest in your library" });
    const items = await within(newest).findAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Low tide14 Nov");
    expect(items[1]).toHaveTextContent("Old map3 Jun 1990");
    expect(within(newest).getByRole("link", { name: "Library" })).toHaveAttribute(
      "href",
      "/library",
    );
    fireEvent.click(within(newest).getByRole("link", { name: "Low tide" }));

    expect(await screen.findByText("A picture's page at /library/pictures/41")).toBeInTheDocument();
  });

  it("tags a camera RAW among the newest, as the Library does, so it isn't taken for its JPEG", async () => {
    fakeEngine({
      ...CALM,
      "/pictures/newest": [
        picture(43, "Harbour at dusk.CR3", "2026-11-14T18:42:07", { raw: true, format: "CR3" }),
        picture(44, "Harbour at dusk.JPG", "2026-11-14T18:42:07"),
      ],
    });
    renderHome();

    const newest = await screen.findByRole("region", { name: "Newest in your library" });
    const [raw, jpeg] = await within(newest).findAllByRole("listitem");
    expect(within(raw as HTMLElement).getByText("RAW")).toBeInTheDocument();
    expect(within(jpeg as HTMLElement).queryByText("RAW")).not.toBeInTheDocument();
  });

  it("says the newest pictures come as the library is read, while none is yet", async () => {
    fakeEngine({
      ...CALM,
      "/library": { ...LIBRARY, pictures: 0, size: 0, parts: [] },
      "/scan": scanDone({ state: "running", stage: "reading", read: 0, toRead: 4812 }),
      "/pictures/newest": [],
    });
    renderHome();

    const newest = await screen.findByRole("region", { name: "Newest in your library" });
    expect(
      await within(newest).findByText("Your newest pictures show here as Mado reads your folders."),
    ).toBeInTheDocument();
    expect(within(newest).queryByRole("link")).not.toBeInTheDocument();
  });

  it("leaves the newest out of a library with none to show", async () => {
    const fetch = fakeEngine({ ...CALM, "/pictures/newest": [] });
    renderHome();

    await screen.findByRole("heading", { name: "Drop or paste pictures here" });
    await waitFor(() => expect(sent(fetch, "GET", "/pictures/newest")).toHaveLength(1));
    await new Promise((done) => setTimeout(done, 50));
    expect(
      screen.queryByRole("region", { name: "Newest in your library" }),
    ).not.toBeInTheDocument();
  });

  it("shows what was made today, each with what it was made for", async () => {
    fakeEngine({
      ...CALM,
      "/history/today": [
        { id: 3, name: "Night market", madeFor: "TV 8K", look: null, edit: null },
        { id: 2, name: "Misty pines", madeFor: null, look: "Warm film at 60%", edit: null },
        { id: 4, name: "Garden rose", madeFor: null, look: null, edit: "cut out the subject" },
        { id: 5, name: "Little sail", madeFor: null, look: null, edit: "erased 2 parts" },
        {
          id: 6,
          name: "Old pier",
          madeFor: null,
          look: null,
          edit: "erased a part, blurred what's behind a part",
        },
        { id: 7, name: "Red canyon", madeFor: "Phone", look: null, edit: "cut out a part" },
      ],
    });
    renderHome();

    const today = await screen.findByRole("region", { name: "Made today" });
    expect(today).toHaveTextContent("Night marketTV 8K");
    expect(today).toHaveTextContent("Misty pinesWarm film");
    // An edit alone says what it did, in the words a new picture's name has for it.
    expect(today).toHaveTextContent("Garden roseCut out");
    expect(today).toHaveTextContent("Little sailErased");
    expect(today).toHaveTextContent("Old pierEdited");
    expect(today).toHaveTextContent("Red canyonPhone");
    expect(within(today).getByRole("link", { name: "History" })).toHaveAttribute(
      "href",
      "/history",
    );
  });
});
