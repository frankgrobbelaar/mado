import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { type BatchLine, EngineProvider, type HistoryEntry, type ReviewLine } from "@/lib/engine";
import { changeLine, entry, fakeEngine, READY } from "@/test/engine";
import { HistoryPage } from "./history-page";

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));

vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));

function renderHistory() {
  shell.invoke.mockImplementation(async (command: string) =>
    command === "engine_status" ? READY : undefined,
  );
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queries}>
      <EngineProvider>
        <MemoryRouter>
          <HistoryPage />
        </MemoryRouter>
      </EngineProvider>
    </QueryClientProvider>,
  );
}

/** Yesterday at 18:05, as History keeps it. */
function yesterday(): string {
  const day = new Date();
  day.setDate(day.getDate() - 1);
  day.setHours(18, 5, 0, 0);
  return day.toISOString();
}

const REPLACED: HistoryEntry = entry({
  id: 2,
  kind: "replaced",
  name: "Old harbour.jpg",
  madeFor: "TV 8K",
  original: "D:\\Pictures\\Phone\\Old harbour.jpg",
  result: "D:\\Pictures\\Phone\\Old harbour.jpg",
  resultName: "Old harbour.jpg",
  aside: "D:\\Mado quarantine\\2026-11-22\\Old harbour.jpg",
  asideUntil: "2026-12-22",
});

const EMPTIED: HistoryEntry = entry({
  id: 3,
  at: yesterday(),
  kind: "emptied",
  name: "D:",
  madeFor: null,
  original: null,
  result: null,
  resultName: null,
  bytes: 1_400_000_000,
  canUndo: false,
});

describe("History", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("shows a review as one line, puts all of it back, and each picture's own line under it", async () => {
    const lines = ["IMG_2043.jpg", "IMG_2041.jpg"].map((name, at) =>
      entry({
        id: 20 + at,
        kind: "aside",
        name,
        madeFor: null,
        original: `D:\\Pictures\\Phone\\${name}`,
        result: null,
        resultName: null,
        aside: `D:\\Mado quarantine\\2026-11-22\\${name}`,
        asideUntil: "2026-12-22",
        keptName: "IMG_2042.jpg",
        review: 3,
        bytes: 3_200_000,
      }),
    );
    const review: ReviewLine = {
      id: 3,
      at: lines[0]?.at ?? "",
      duplicates: 1,
      bursts: 1,
      pictures: 2,
      bytes: 1_400_000_000,
      back: 0,
      cleared: 0,
      canUndo: true,
      drives: ["D:"],
      asideUntil: "2026-12-22",
      picture: null,
    };
    const fetch = fakeEngine({
      "/history": { entries: lines, older: null, batches: [], reviews: [review] },
      "POST /history/reviews/3/undo": { done: 2, problems: [] },
      "POST /history/20/undo": lines[0],
    });
    renderHistory();

    const line = await screen.findByText("Set aside 2 duplicates and bursts, freeing 1.4 GB");
    const row = line.closest("li") as HTMLElement;
    expect(row).toHaveTextContent(
      "Kept the sharpest of each; the rest are in quarantine until 22 Dec.",
    );
    fireEvent.click(within(row).getByRole("button", { name: "Show the 2 pictures" }));
    expect(screen.getByText("Set aside IMG_2043.jpg")).toBeInTheDocument();
    expect(
      screen.getAllByText("IMG_2042.jpg was kept; this one is in quarantine on D: until 22 Dec."),
    ).toHaveLength(2);

    fireEvent.click(within(row).getByRole("button", { name: "Put back all 2" }));
    await waitFor(() =>
      expect(
        fetch.mock.calls.filter(([input]) => String(input).endsWith("/history/reviews/3/undo")),
      ).toHaveLength(1),
    );
  });

  it("says when a review was put back whole", async () => {
    const back = entry({
      id: 20,
      kind: "aside",
      name: "IMG_2043.jpg",
      madeFor: null,
      result: null,
      resultName: null,
      keptName: "IMG_2042.jpg",
      review: 3,
      undoneAt: new Date().toISOString(),
      canUndo: false,
    });
    fakeEngine({
      "/history": {
        entries: [back],
        older: null,
        batches: [],
        reviews: [
          {
            id: 3,
            at: back.at,
            duplicates: 1,
            bursts: 0,
            pictures: 1,
            bytes: 3_200_000,
            back: 1,
            cleared: 0,
            canUndo: false,
            drives: [],
            asideUntil: null,
            picture: null,
          },
        ],
      },
    });
    renderHistory();

    const line = await screen.findByText("Put back the 1 duplicate");
    const row = line.closest("li") as HTMLElement;
    expect(row).toHaveTextContent("Everything set aside is back where it was");
    expect(within(row).queryByRole("button", { name: /Put/ })).not.toBeInTheDocument();
  });

  it("lists what Mado did by day, newest first, with each line's undo", async () => {
    fakeEngine({ "/history": { entries: [entry(), REPLACED, EMPTIED], older: null } });
    renderHistory();

    const today = await screen.findByRole("region", { name: /^Today/ });
    expect(within(today).getByText("Made Harbour at dusk for TV 8K")).toBeInTheDocument();
    expect(
      within(today).getByText("As a new picture: Harbour at dusk (TV 8K).jpg in Phone"),
    ).toBeInTheDocument();
    expect(within(today).getByRole("button", { name: "Take it away" })).toBeInTheDocument();
    expect(
      within(today).getByText("Replaced Old harbour.jpg with its TV 8K version"),
    ).toBeInTheDocument();
    expect(
      within(today).getByText("The original is in quarantine on D: until 22 Dec."),
    ).toBeInTheDocument();
    expect(within(today).getByRole("button", { name: "Put back" })).toBeInTheDocument();
    const before = screen.getByRole("region", { name: /^Yesterday/ });
    expect(within(before).getByText("Emptied D:'s quarantine, 1.4 GB")).toBeInTheDocument();
    expect(within(before).queryByRole("button")).not.toBeInTheDocument();
  });

  it("says a picture made that went outside Mado isn't there, with nothing to take away", async () => {
    fakeEngine({
      "/history": {
        entries: [entry({ resultGone: "outside", canUndo: false })],
        older: null,
      },
    });
    renderHistory();

    const line = (await screen.findByText("Made Harbour at dusk for TV 8K")).closest("li");
    expect(line).toHaveTextContent(
      "Harbour at dusk (TV 8K).jpg isn't there any more: it was moved or deleted outside Mado.",
    );
    expect(within(line as HTMLElement).queryByRole("button")).not.toBeInTheDocument();
  });

  it("says a picture made that was deleted in Mado waits in quarantine on a line of its own", async () => {
    fakeEngine({
      "/history": {
        entries: [entry({ resultGone: "deleted", canUndo: false })],
        older: null,
      },
    });
    renderHistory();

    const line = (await screen.findByText("Made Harbour at dusk for TV 8K")).closest("li");
    expect(line).toHaveTextContent(
      "Harbour at dusk (TV 8K).jpg is in quarantine: you deleted it, and its own line puts it back.",
    );
    expect(within(line as HTMLElement).queryByRole("button")).not.toBeInTheDocument();
  });

  it("says what a picture saved as it is was saved as, and a batch of just Save", async () => {
    fakeEngine({
      "/history": {
        entries: [
          entry({
            name: "IMG_2041.HEIC",
            madeFor: null,
            result: "D:\\Pictures\\Phone\\IMG_2041.jpg",
            resultName: "IMG_2041.jpg",
            batch: 9,
          }),
          entry({
            id: 5,
            madeFor: null,
            result: "D:\\Pictures\\Phone\\Harbour at dusk (2).avif",
            resultName: "Harbour at dusk (2).avif",
          }),
        ],
        older: null,
        batches: [
          batchLine({
            id: 9,
            madeFor: null,
            purpose: null,
            savedAs: "JPEG",
            overnight: false,
            made: 48,
          }),
        ],
      },
    });
    renderHistory();

    expect(await screen.findByText("Saved Harbour at dusk as AVIF")).toBeInTheDocument();
    expect(screen.getByText("Saved 48 pictures as JPEG")).toBeInTheDocument();
  });

  it("says what a picture was made with: its look, alone or with a size", async () => {
    fakeEngine({
      "/history": {
        entries: [
          entry({
            madeFor: null,
            look: "Warm film at 60%",
            result: "D:\\Pictures\\Phone\\Harbour at dusk (Warm film).jpg",
            resultName: "Harbour at dusk (Warm film).jpg",
          }),
          { ...REPLACED, look: "Silver" },
        ],
        older: null,
      },
    });
    renderHistory();

    const today = await screen.findByRole("region", { name: /^Today/ });
    expect(
      within(today).getByText("Made Harbour at dusk with Warm film at 60%"),
    ).toBeInTheDocument();
    expect(
      within(today).getByText("Replaced Old harbour.jpg with its TV 8K, Silver version"),
    ).toBeInTheDocument();
  });

  it("says whether a picture went after its days or when the quarantine was emptied", async () => {
    const gone = { clearedAt: "2026-11-23T10:00:00+02:00", aside: null, canUndo: false };
    fakeEngine({
      "/history": {
        entries: [
          { ...REPLACED, ...gone, clearedBy: "owner" },
          entry({ id: 5, undoneAt: "x", ...gone, clearedBy: "days" }),
        ],
        older: null,
      },
    });
    renderHistory();

    expect(
      await screen.findByText("The original went when you emptied the quarantine."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("It was cleared out of quarantine after its 30 days."),
    ).toBeInTheDocument();
  });

  it("takes a new picture away, puts it back, and puts a replaced original back", async () => {
    const fetch = fakeEngine({
      "/history": {
        entries: [
          entry(),
          entry({
            id: 4,
            undoneAt: "x",
            canUndo: false,
            canRedo: true,
            aside: "D:\\Mado quarantine\\2026-11-22\\Harbour at dusk (TV 8K).jpg",
            asideUntil: "2026-12-22",
          }),
          REPLACED,
        ],
        older: null,
      },
      "POST /history/1/undo": entry({ canUndo: false, canRedo: true }),
      "POST /history/4/redo": entry({ id: 4 }),
      "POST /history/2/undo": REPLACED,
    });
    renderHistory();

    fireEvent.click(await screen.findByRole("button", { name: "Take it away" }));
    fireEvent.click(screen.getByRole("button", { name: "Put it back" }));
    fireEvent.click(screen.getByRole("button", { name: "Put back" }));

    await waitFor(() => {
      const posted = fetch.mock.calls
        .filter(([, init]) => init?.method === "POST")
        .map(([input]) => new URL(String(input)).pathname);
      expect(posted).toEqual(["/history/1/undo", "/history/4/redo", "/history/2/undo"]);
    });
    expect(screen.getByText("Took away Harbour at dusk (TV 8K).jpg")).toBeInTheDocument();
  });

  it("replaces an original put back again, and says why an older change waits", async () => {
    const putBack = {
      ...REPLACED,
      undoneAt: "x",
      canUndo: false,
      canRedo: true,
      aside: "D:\\Mado quarantine\\2026-11-22\\Old harbour.jpg",
    };
    const fetch = fakeEngine({
      "/history": { entries: [putBack], older: null },
      "POST /history/2/redo": () =>
        new Response(
          JSON.stringify({
            detail:
              "Old harbour.jpg was replaced again since. Put that back first: History undoes a picture's changes newest first.",
          }),
          { status: 409, headers: { "Content-Type": "application/json" } },
        ),
    });
    renderHistory();

    expect(await screen.findByText("Put Old harbour.jpg back")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Put it back" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Replace it again" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/newest first/);
    const posted = fetch.mock.calls
      .filter(([, init]) => init?.method === "POST")
      .map(([input]) => new URL(String(input)).pathname);
    expect(posted).toEqual(["/history/2/redo"]);
  });

  it("shows the week before, and filters by picture or folder", async () => {
    const fetch = fakeEngine({
      "/history": (_init: RequestInit | undefined, url: URL) =>
        url.searchParams.get("before")
          ? { entries: [EMPTIED], older: null }
          : { entries: [entry()], older: "2026-11-15" },
    });
    renderHistory();

    fireEvent.click(await screen.findByRole("button", { name: "Show the week before" }));
    expect(await screen.findByText("Emptied D:'s quarantine, 1.4 GB")).toBeInTheDocument();

    fireEvent.change(screen.getByRole("searchbox", { name: "Filter by picture or folder" }), {
      target: { value: "harbour" },
    });
    await waitFor(() =>
      expect(
        fetch.mock.calls.some(
          ([input]) => new URL(String(input)).searchParams.get("q") === "harbour",
        ),
      ).toBe(true),
    );
  });

  it("says when there's nothing yet, and clears History after asking", async () => {
    let entries = [entry()];
    const fetch = fakeEngine({
      "/history": () => ({ entries, older: null }),
      "POST /history/clear": () => {
        entries = [];
        return { cleared: 1 };
      },
    });
    renderHistory();

    fireEvent.click(await screen.findByRole("button", { name: "Clear History…" }));
    const dialog = await screen.findByRole("dialog", { name: "Clear History?" });
    fireEvent.click(within(dialog).getByRole("radio", { name: "Nothing" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Clear History" }));

    expect(await screen.findByText(/1 line cleared from History/)).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Nothing yet" })).toBeInTheDocument();
    const cleared = fetch.mock.calls.find(([input]) => String(input).endsWith("/history/clear"));
    expect(JSON.parse(String(cleared?.[1]?.body))).toEqual({ keep: "nothing" });
  });

  it("shows a batch as one line, with what undoes all of it, and each picture's own lines", async () => {
    const lines = [
      entry({ id: 11, batch: 7, name: "Warm dunes.jpg", resultName: "Warm dunes (TV 8K).jpg" }),
      entry({ id: 12, batch: 7, name: "Still lake.heic", resultName: "Still lake (TV 8K).jpg" }),
    ];
    const fetch = fakeEngine({
      "/history": {
        entries: lines,
        older: null,
        batches: [
          {
            id: 7,
            name: "Holiday prints",
            source: "Holiday",
            watch: null,
            how: "new",
            madeFor: "TV 8K",
            look: null,
            purpose: "tv",
            into: "Holiday › Edited",
            made: 47,
            undone: 0,
            failed: ["Old pier.tif"],
            overnight: true,
            canUndo: true,
            canRedo: false,
            working: false,
            drive: null,
            asideUntil: null,
            picture: null,
          },
        ],
      },
      "POST /history/batches/7/undo": { done: 47, problems: [] },
    });
    renderHistory();

    expect(await screen.findByText("Made 47 pictures for the TV overnight")).toBeInTheDocument();
    expect(
      screen.getByText(
        /Holiday prints, as new pictures in Holiday › Edited · Old pier.tif didn't work/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("Warm dunes (TV 8K).jpg", { exact: false })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show the 2 pictures" }));
    expect(await screen.findAllByRole("button", { name: "Take it away" })).toHaveLength(2);

    fireEvent.click(screen.getByRole("button", { name: "Take them away" }));
    await waitFor(() =>
      expect(
        fetch.mock.calls.some(
          ([input, init]) =>
            init?.method === "POST" && String(input).endsWith("/history/batches/7/undo"),
        ),
      ).toBe(true),
    );
  });

  it("keeps a batch made across midnight as one line, on the day of its newest picture", async () => {
    const late = new Date();
    late.setDate(late.getDate() - 1);
    late.setHours(23, 40, 0, 0);
    const early = new Date();
    early.setHours(0, 20, 0, 0);
    fakeEngine({
      "/history": {
        entries: [
          entry({ id: 21, batch: 9, at: early.toISOString(), name: "Pier.jpg" }),
          entry({ id: 20, batch: 9, at: late.toISOString(), name: "Sail.jpg" }),
          entry({ id: 19, batch: 8, at: late.toISOString(), name: "Dunes.jpg" }),
        ],
        older: null,
        batches: [batchLine({ id: 9, made: 2 }), batchLine({ id: 8, name: "Dunes", made: 1 })],
      },
    });
    renderHistory();

    expect(await screen.findByText("Made 2 pictures for the TV overnight")).toBeInTheDocument();
    const today = screen.getByRole("region", { name: /^Today/ });
    expect(within(today).getByRole("button", { name: "Show the 2 pictures" })).toBeInTheDocument();
    const before = screen.getByRole("region", { name: /^Yesterday/ });
    expect(within(before).queryByText("Made 2 pictures for the TV overnight")).toBeNull();
    expect(within(before).getByRole("button", { name: "Show the picture" })).toBeInTheDocument();
  });

  it("says a batch is still being made rather than undoing what's made so far", async () => {
    fakeEngine({
      "/history": {
        entries: [entry({ id: 31, batch: 4, name: "Pier.jpg" })],
        older: null,
        batches: [batchLine({ id: 4, made: 1, working: true })],
      },
    });
    renderHistory();

    expect(await screen.findByText("Still being made")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Take them away" })).toBeNull();
  });

  it("shows a renaming as one line, Put back for every name, and each picture's own", async () => {
    const renamings: [string, string, string[]][] = [
      ["IMG_4822.CR3", "2026-11-14 18.42.07-2.cr3", ["IMG_4822.xmp"]],
      ["IMG_4821.JPG", "2026-11-14 18.42.07.jpg", []],
    ];
    const lines = renamings.map(([name, renamed, sidecars], at) =>
      entry({
        id: 40 + at,
        kind: "renamed",
        name,
        madeFor: null,
        original: `D:\\Pictures\\Holiday\\${name}`,
        result: `D:\\Pictures\\Holiday\\${renamed}`,
        resultName: renamed,
        change: 7,
        sidecars,
      }),
    );
    const fetch = fakeEngine({
      "/history": {
        entries: lines,
        older: null,
        batches: [],
        reviews: [],
        changes: [changeLine({ pictures: 2, asked: 2 })],
      },
      "POST /history/changes/7/undo": { done: 2, problems: [] },
      "POST /history/40/undo": lines[0],
    });
    renderHistory();

    const line = await screen.findByText("Renamed 2 pictures by date taken");
    const row = line.closest("li") as HTMLElement;
    expect(row).toHaveTextContent("In 1 folder.");
    fireEvent.click(within(row).getByRole("button", { name: "Show the 2 pictures" }));
    expect(screen.getByText("Renamed IMG_4822.CR3")).toBeInTheDocument();
    expect(
      screen.getByText("It's 2026-11-14 18.42.07-2.cr3 now, with the file beside it."),
    ).toBeInTheDocument();
    expect(screen.getByText("It's 2026-11-14 18.42.07.jpg now.")).toBeInTheDocument();
    const own = screen.getByText("Renamed IMG_4822.CR3").closest("li") as HTMLElement;
    fireEvent.click(within(own).getByRole("button", { name: "Put back" }));
    await waitFor(() =>
      expect(
        fetch.mock.calls.filter(([input]) => String(input).endsWith("/history/40/undo")),
      ).toHaveLength(1),
    );

    fireEvent.click(within(row).getByRole("button", { name: "Put back all 2 names" }));
    await waitFor(() =>
      expect(
        fetch.mock.calls.filter(([input]) => String(input).endsWith("/history/changes/7/undo")),
      ).toHaveLength(1),
    );
  });

  it("says how far a renaming got when it was stopped, and when every name is back", async () => {
    const back = entry({
      id: 44,
      kind: "renamed",
      name: "IMG_4821.JPG",
      madeFor: null,
      resultName: "2026-11-14 18.42.07.jpg",
      change: 8,
      undoneAt: new Date().toISOString(),
      canUndo: false,
    });
    const stopped = entry({
      id: 45,
      kind: "renamed",
      name: "IMG_4825.JPG",
      madeFor: null,
      resultName: "2026-11-14 18.42.09.jpg",
      change: 9,
    });
    const some = entry({
      id: 46,
      kind: "renamed",
      name: "IMG_4826.JPG",
      madeFor: null,
      resultName: "2026-11-14 18.42.11.jpg",
      change: 10,
    });
    fakeEngine({
      "/history": {
        entries: [back, stopped, some],
        older: null,
        batches: [],
        reviews: [],
        changes: [
          changeLine({ id: 8, pictures: 1, asked: 1, back: 1, canUndo: false }),
          changeLine({ id: 9, state: "stopped", asked: 40, pictures: 1 }),
          changeLine({ id: 10, asked: 3, pictures: 1 }), // two were open in another app
        ],
      },
    });
    renderHistory();

    expect(await screen.findByText("Put back the names of 1 picture")).toBeInTheDocument();
    expect(screen.getByText("Renamed 1 of 40 pictures by date taken")).toBeInTheDocument();
    expect(screen.getByText(/You stopped it; the rest kept their names/)).toBeInTheDocument();
    expect(screen.getByText("Renamed 1 picture by date taken")).toBeInTheDocument();
  });
});

describe("History's renamings, as the second review found them", () => {
  afterEach(() => vi.unstubAllGlobals());

  function renamed(id: number, name: string, renamedTo: string, sidecars: string[] = []) {
    return entry({
      id,
      kind: "renamed",
      name,
      madeFor: null,
      original: `D:\\Pictures\\Holiday\\${name}`,
      result: `D:\\Pictures\\Holiday\\${renamedTo}`,
      resultName: renamedTo,
      change: 7,
      sidecars,
    });
  }

  function history(lines: HistoryEntry[], line = changeLine({ pictures: lines.length })) {
    return fakeEngine({
      "/history": { entries: lines, older: null, batches: [], reviews: [], changes: [line] },
      "POST /history/40/undo": lines[0],
    });
  }

  it("shows a RAW and its JPEG as one line, put back together", async () => {
    const fetch = history([
      renamed(40, "IMG_4821.CR3", "2026-11-14 18.42.07.cr3", ["IMG_4821.xmp"]),
      renamed(41, "IMG_4821.JPG", "2026-11-14 18.42.07.jpg"),
    ]);
    renderHistory();

    fireEvent.click(await screen.findByRole("button", { name: "Show the 2 pictures" }));
    const pair = screen.getByText("Renamed IMG_4821.CR3 and IMG_4821.JPG").closest("li");
    expect(pair).toHaveTextContent(
      "They're 2026-11-14 18.42.07.cr3 and 2026-11-14 18.42.07.jpg now, with the file beside them.",
    );
    fireEvent.click(within(pair as HTMLElement).getByRole("button", { name: "Put back" }));
    await waitFor(() =>
      expect(
        fetch.mock.calls.filter(([input]) => String(input).endsWith("/history/40/undo")),
      ).toHaveLength(1),
    );
    expect(screen.queryByText("Renamed IMG_4821.JPG")).not.toBeInTheDocument();
  });

  it("says which pictures kept their names, and why", async () => {
    history(
      [renamed(40, "IMG_4821.JPG", "2026-11-14 18.42.07.jpg")],
      changeLine({
        asked: 2,
        pictures: 1,
        left: [
          {
            name: "IMG_4822.JPG",
            why: "IMG_4822.JPG is open in another app, so Mado left it as it is. Close it there, then rename it again.",
          },
        ],
      }),
    );
    renderHistory();

    const line = (await screen.findByText("Renamed 1 picture by date taken")).closest("li");
    expect(line).toHaveTextContent("One kept its name.");
    fireEvent.click(within(line as HTMLElement).getByRole("button", { name: "Show the picture" }));
    expect(screen.getByText(/IMG_4822.JPG is open in another app/)).toBeInTheDocument();
  });

  it("shows a big renaming's pictures 30 at a time", async () => {
    const lines = Array.from({ length: 45 }, (_, at) =>
      renamed(
        100 + at,
        `IMG_${5000 + at}.JPG`,
        `2026-11-14 18.${String(at).padStart(2, "0")}.00.jpg`,
      ),
    );
    history(lines);
    renderHistory();

    fireEvent.click(await screen.findByRole("button", { name: "Show the 45 pictures" }));
    expect(screen.getAllByRole("button", { name: "Put back" })).toHaveLength(30);
    fireEvent.click(screen.getByRole("button", { name: "Show 15 more" }));
    expect(screen.getAllByRole("button", { name: "Put back" })).toHaveLength(45);
  });
});

describe("History's deletings", () => {
  afterEach(() => vi.unstubAllGlobals());

  function deleted(id: number, name: string, sidecars: string[] = []) {
    return entry({
      id,
      kind: "deleted",
      name,
      madeFor: null,
      original: `D:\\Pictures\\Holiday\\${name}`,
      result: null,
      resultName: null,
      aside: `D:\\Mado quarantine\\2026-11-29\\${name}`,
      asideUntil: "2026-12-29",
      picture: null,
      change: 9,
      sidecars,
    });
  }

  const DELETING = changeLine({
    id: 9,
    kind: "delete",
    asked: 3,
    pictures: 3,
    bytes: 12_400_000,
    drives: ["D:"],
    asideUntil: "2026-12-29",
  });

  it("shows a deleting as one line, its pictures waiting in quarantine, put back whole or each", async () => {
    const lines = [
      deleted(50, "IMG_4821.JPG", ["IMG_4821.xmp"]),
      deleted(51, "IMG_4822.JPG"),
      deleted(52, "IMG_4823.JPG"),
    ];
    const fetch = fakeEngine({
      "/history": { entries: lines, older: null, batches: [], reviews: [], changes: [DELETING] },
      "/history/50/thumbnail": () =>
        new Response(new Blob(["made-up picture"], { type: "image/webp" })),
      "POST /history/changes/9/undo": { done: 3, problems: [] },
      "POST /history/51/undo": { ...lines[1], undoneAt: "2026-11-29T12:00:00+02:00" },
    });
    URL.createObjectURL = vi.fn(() => "blob:made-up");
    URL.revokeObjectURL = vi.fn();
    renderHistory();

    expect(await screen.findByText("Deleted 3 pictures, 12.4 MB")).toBeInTheDocument();
    expect(screen.getByText(/They're in quarantine on D: until 29 Dec\./)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show the 3 pictures" }));
    expect(screen.getByText("Deleted IMG_4821.JPG")).toBeInTheDocument();
    expect(
      screen.getByText(
        "It waits in quarantine on D: until 29 Dec. It went, with the file beside it.",
      ),
    ).toBeInTheDocument();
    const puts = screen.getAllByRole("button", { name: "Put back" });
    expect(puts).toHaveLength(3);
    fireEvent.click(puts[1] as HTMLElement);
    await waitFor(() =>
      expect(fetch.mock.calls.some(([input]) => String(input).endsWith("/history/51/undo"))).toBe(
        true,
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "Put back all 3" }));
    await waitFor(() =>
      expect(
        fetch.mock.calls.some(([input]) => String(input).endsWith("/history/changes/9/undo")),
      ).toBe(true),
    );
  });

  it("says when a deleting's pictures are all back", async () => {
    const back = deleted(50, "IMG_4821.JPG");
    fakeEngine({
      "/history": {
        entries: [{ ...back, undoneAt: "2026-11-29T12:00:00+02:00", canUndo: false }],
        older: null,
        batches: [],
        reviews: [],
        changes: [{ ...DELETING, asked: 1, pictures: 1, back: 1, canUndo: false }],
      },
    });
    renderHistory();

    expect(await screen.findByText("Put back the 1 picture you deleted")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Put back/ })).not.toBeInTheDocument();
  });
});

describe("HistoryPage's shrinkings", () => {
  afterEach(() => vi.unstubAllGlobals());

  function shrunk(id: number, name: string, made: string, freed: number) {
    return entry({
      id,
      kind: "shrunk",
      name,
      madeFor: null,
      original: `D:\\Pictures\\Holiday\\${name}`,
      result: `D:\\Pictures\\Holiday\\${made}`,
      resultName: made,
      aside: `D:\\Mado quarantine\\2026-12-02\\${name}`,
      asideUntil: "2027-01-01",
      bytes: freed,
      picture: null,
      change: 11,
    });
  }

  const SHRINKING = changeLine({
    id: 11,
    kind: "shrink",
    asked: 2,
    pictures: 2,
    bytes: 1_400_000,
    drives: ["D:"],
    asideUntil: "2027-01-01",
  });

  it("shows a shrinking as one line, what it freed and when the space comes back", async () => {
    const lines = [
      shrunk(60, "IMG_4821.JPG", "IMG_4821.jxl", 900_000),
      shrunk(61, "Screenshot 1.png", "Screenshot 1.webp", 500_000),
    ];
    const fetch = fakeEngine({
      "/history": { entries: lines, older: null, batches: [], reviews: [], changes: [SHRINKING] },
      "POST /history/changes/11/undo": { done: 2, problems: [] },
      "POST /history/60/undo": { ...lines[0], undoneAt: "2026-12-02T12:00:00+02:00" },
    });
    renderHistory();

    expect(await screen.findByText("Shrank 2 pictures, freeing 1.4 MB")).toBeInTheDocument();
    expect(
      screen.getByText(
        /Their originals are in quarantine on D: until 1 Jan: the space comes back then\./,
      ),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show the 2 pictures" }));
    expect(screen.getByText("Shrank IMG_4821.JPG")).toBeInTheDocument();
    expect(
      screen.getByText(
        "It's IMG_4821.jxl now, 900 KB smaller; the original is in quarantine on D: until 1 Jan.",
      ),
    ).toBeInTheDocument();
    const puts = screen.getAllByRole("button", { name: "Put back" });
    expect(puts).toHaveLength(2); // each picture's own; the line's says "Put back all 2 originals"
    fireEvent.click(puts[0] as HTMLElement);
    await waitFor(() =>
      expect(fetch.mock.calls.some(([input]) => String(input).endsWith("/history/60/undo"))).toBe(
        true,
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "Put back all 2 originals" }));
    await waitFor(() =>
      expect(
        fetch.mock.calls.some(([input]) => String(input).endsWith("/history/changes/11/undo")),
      ).toBe(true),
    );
  });

  it("says what putting back left as it was", async () => {
    const line = shrunk(60, "IMG_4821.JPG", "IMG_4821.jxl", 900_000);
    fakeEngine({
      "/history": {
        entries: [
          {
            ...line,
            undoneAt: "2026-12-02T12:00:00+02:00",
            canUndo: false,
            aside: null,
            asideUntil: null,
            note: "IMG_4821.jxl changed since Mado made it, so it stays beside IMG_4821.JPG, which came back as a picture of its own.",
          },
        ],
        older: null,
        batches: [],
        reviews: [],
        changes: [{ ...SHRINKING, asked: 1, pictures: 1, back: 1, canUndo: false }],
      },
    });
    renderHistory();

    expect(
      await screen.findByText("Put back the originals of 1 picture Mado shrank"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show the picture" }));
    expect(screen.getByText(/changed since Mado made it, so it stays beside/)).toBeInTheDocument();
  });
});

function batchLine(overrides: Partial<BatchLine>): BatchLine {
  return {
    id: 7,
    name: "Holiday prints",
    source: "Holiday",
    watch: null,
    how: "new",
    madeFor: "TV 8K",
    look: null,
    edit: null,
    restore: null,
    fix: null,
    depth: null,
    purpose: "tv",
    savedAs: null,
    into: "Holiday › Edited",
    made: 47,
    undone: 0,
    failed: [],
    overnight: true,
    canUndo: true,
    canRedo: false,
    working: false,
    drive: null,
    asideUntil: null,
    picture: null,
    ...overrides,
  };
}
