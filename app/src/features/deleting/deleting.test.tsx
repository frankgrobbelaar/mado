import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { StrictMode } from "react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LibraryPage } from "@/features/library/library-page";
import { PicturePage } from "@/features/picture/picture-page";
import { EngineProvider, type PictureDetails, type PictureItem } from "@/lib/engine";
import {
  change,
  deletingPlan,
  FOLDERS,
  fakeEngine,
  PICTURES,
  page,
  READY,
  scanDone,
} from "@/test/engine";
import { DeleteDialog } from "./delete-dialog";
import { DeletedNote, DeletingProvider } from "./deleting";

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));

vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));

function Address() {
  const location = useLocation();
  return <p data-testid="address">{`${location.pathname}${location.search}`}</p>;
}

/** The Library or a picture's page, in the window's provider, with its note at the foot. */
function renderAt(at: string) {
  shell.invoke.mockImplementation(async (command: string) =>
    command === "engine_status" ? READY : undefined,
  );
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <StrictMode>
      <QueryClientProvider client={queries}>
        <EngineProvider>
          <MemoryRouter initialEntries={[at]}>
            <DeletingProvider>
              <Routes>
                <Route path="/library" element={<LibraryPage />} />
                <Route path="/library/pictures/:id" element={<PicturePage />} />
                <Route path="/history" element={<p>History</p>} />
              </Routes>
              <DeletedNote />
              <Address />
            </DeletingProvider>
          </MemoryRouter>
        </EngineProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
}

const [DUSK, SAIL, MEADOW] = PICTURES as [PictureItem, PictureItem, PictureItem];
const blob = () => new Response(new Blob(["made-up picture"], { type: "image/webp" }));

function details(item: PictureItem, overrides: Partial<PictureDetails> = {}): PictureDetails {
  return {
    ...item,
    gainMap: null,
    folderId: 1,
    folder: "D:\\Pictures\\Phone",
    dir: "",
    modifiedAt: item.takenAt,
    takenFrom: "camera",
    camera: "Testcam T7 Pro",
    orientation: 1,
    located: true,
    damaged: false,
    problem: null,
    outside: false,
    pasted: false,
    aside: false,
    savesTo: null,
    ...overrides,
  };
}

const TWO = deletingPlan({
  pictures: 2,
  bytes: 6_200_000,
  names: ["Harbour at dusk.jpg", "Little sail.jpg"],
  shown: [
    { id: 11, version: DUSK.version },
    { id: 12, version: SAIL.version },
  ],
  sidecars: 1,
  sidecarNames: ["Harbour at dusk.xmp"],
});

function engine(answers: Record<string, unknown> = {}) {
  return fakeEngine({
    "/folders": FOLDERS,
    "/scan": scanDone(),
    "/pictures": page(PICTURES),
    ...Object.fromEntries(PICTURES.map((each) => [`/pictures/${each.id}/thumbnail`, blob])),
    "POST /deleting": TWO,
    "POST /deleting/del1": change({ id: 9, kind: "delete", state: "running", asked: 2, done: 0 }),
    "/changes/9": change({ id: 9, kind: "delete", state: "done", asked: 2, done: 2 }),
    "POST /history/changes/9/undo": { done: 2, problems: [] },
    ...answers,
  });
}

function sent(fetch: ReturnType<typeof fakeEngine>, path: string): unknown[] {
  return fetch.mock.calls
    .filter(([input, init]) => new URL(String(input)).pathname === path && init?.method === "POST")
    .map(([, init]) => JSON.parse(String(init?.body ?? "null")));
}

async function tickTwo() {
  fireEvent.click(await screen.findByRole("checkbox", { name: "Tick Harbour at dusk" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Tick Little sail" }));
}

describe("Deleting pictures", () => {
  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => "blob:made-up");
    URL.revokeObjectURL = vi.fn();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("asks first, naming what goes, then deletes the ticked pictures with Undo at the foot", async () => {
    const fetch = engine();
    renderAt("/library?folder=1");
    await tickTwo();

    const bar = screen.getByRole("toolbar", { name: "Ticked pictures" });
    fireEvent.click(within(bar).getByRole("button", { name: "Delete…" }));

    const card = await screen.findByRole("dialog", { name: "Delete 2 pictures?" });
    expect(
      within(card).getByText(
        "6.2 MB · They wait in quarantine on D: for 30 days, and History can put them back.",
      ),
    ).toBeInTheDocument();
    expect(
      within(card).getByText("With the file beside them, which goes too: Harbour at dusk.xmp."),
    ).toBeInTheDocument();
    expect(sent(fetch, "/deleting")).toEqual([
      {
        pictures: [
          { id: 11, version: DUSK.version },
          { id: 12, version: SAIL.version },
        ],
      },
    ]);
    expect(sent(fetch, "/deleting/del1")).toEqual([]); // nothing deleted till asked

    fireEvent.click(within(card).getByRole("button", { name: "Delete 2 pictures" }));

    expect(await screen.findByText("Deleted 2 pictures")).toBeInTheDocument();
    expect(
      screen.getByText("They wait in quarantine for 30 days, and History can put them back."),
    ).toBeInTheDocument();
    expect(sent(fetch, "/deleting/del1")).toEqual([{ partners: false }]);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.queryByRole("toolbar", { name: "Ticked pictures" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Undo" }));

    expect(await screen.findByText("Put 2 pictures back")).toBeInTheDocument();
    expect(sent(fetch, "/history/changes/9/undo")).toHaveLength(1);
  });

  it("asks with the Delete key too, and Keep them deletes nothing", async () => {
    const fetch = engine();
    renderAt("/library?folder=1");
    await tickTwo();

    fireEvent.keyDown(window, { key: "Delete" });
    const card = await screen.findByRole("dialog", { name: "Delete 2 pictures?" });
    fireEvent.click(within(card).getByRole("button", { name: "Keep them" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(sent(fetch, "/deleting/del1")).toEqual([]);
    expect(screen.getByRole("toolbar", { name: "Ticked pictures" })).toBeInTheDocument();
  });

  it("leaves a camera's RAW of the same moment unless it's ticked, and then deletes it too", async () => {
    const fetch = engine({
      "POST /deleting": deletingPlan({
        partners: 1,
        partnerRaws: 1,
        partnerNames: ["Harbour at dusk.CR3"],
        partnerBytes: 24_100_000,
      }),
    });
    renderAt("/library?folder=1");
    fireEvent.click(await screen.findByRole("checkbox", { name: "Tick Harbour at dusk" }));
    fireEvent.keyDown(window, { key: "Delete" });

    const card = await screen.findByRole("dialog", { name: "Delete Harbour at dusk.jpg?" });
    const raw = within(card).getByRole("checkbox", { name: "Also delete Harbour at dusk.CR3" });
    expect(raw).not.toBeChecked();
    expect(
      within(card).getByText(
        "The camera's RAW of the same moment, 24.1 MB. Left unticked, it stays in your library.",
      ),
    ).toBeInTheDocument();
    fireEvent.click(raw);

    expect(within(card).getByRole("heading", { name: "Delete 2 pictures?" })).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Delete 2 pictures" }));

    await waitFor(() => expect(sent(fetch, "/deleting/del1")).toEqual([{ partners: true }]));
  });

  it("says what stays and why, and with nothing that can go offers only Close", async () => {
    engine({
      "POST /deleting": deletingPlan({
        pictures: 0,
        bytes: 0,
        names: [],
        shown: [],
        left: [
          { why: "queued", count: 1, names: ["Harbour at dusk.jpg"] },
          { why: "away", count: 2, names: ["Little sail.jpg", "Spring meadow.heic"] },
        ],
      }),
    });
    renderAt("/library?folder=1");
    await tickTwo();
    fireEvent.keyDown(window, { key: "Delete" });

    const card = await screen.findByRole("dialog", { name: "Nothing can be deleted now" });
    expect(card).toHaveTextContent(
      "Harbour at dusk.jpg stays: it's waiting in the queue, so delete it once it's made.",
    );
    expect(card).toHaveTextContent("2 pictures stay: they're on a drive that isn't connected.");
    expect(within(card).getAllByRole("button", { name: "Close" })).toHaveLength(2); // and its cross
    expect(within(card).queryByRole("button", { name: /^Delete/ })).not.toBeInTheDocument();
  });

  it("says a favourite on the desktop keeps its heart and the wallpaper stays", async () => {
    engine({
      "POST /deleting": deletingPlan({
        favourites: 1,
        favouritesWith: 1,
        favouriteNames: ["Harbour at dusk.jpg"],
        wallpaper: ["Harbour at dusk.jpg"],
        daily: true,
      }),
    });
    renderAt("/library?folder=1");
    fireEvent.click(await screen.findByRole("checkbox", { name: "Tick Harbour at dusk" }));
    fireEvent.keyDown(window, { key: "Delete" });

    const card = await screen.findByRole("dialog", { name: "Delete Harbour at dusk.jpg?" });
    expect(card).toHaveTextContent(
      "It's one of your favourites: put back, it's a favourite again.",
    );
    expect(card).toHaveTextContent(
      "It's on your desktop now. Your wallpaper stays as it is: it's Mado's own copy.",
    );
    expect(card).toHaveTextContent("The daily wallpaper won't choose it while it's deleted.");
  });

  it("says what stayed and why once it's over", async () => {
    engine({
      "/changes/9": change({
        id: 9,
        kind: "delete",
        state: "done",
        asked: 2,
        done: 1,
        left: [
          {
            name: "Little sail.jpg",
            why: "Little sail.jpg is open in another app, so Mado left it as it is. Close it there, then delete it again.",
          },
        ],
      }),
    });
    renderAt("/library?folder=1");
    await tickTwo();
    fireEvent.keyDown(window, { key: "Delete" });
    const card = await screen.findByRole("dialog", { name: "Delete 2 pictures?" });
    fireEvent.click(within(card).getByRole("button", { name: "Delete 2 pictures" }));

    expect(await screen.findByText("Deleted 1 picture")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Little sail.jpg is open in another app, so Mado left it as it is. Close it there, then delete it again.",
      ),
    ).toBeInTheDocument();
    // What stayed stays ticked; what went is let go of.
    const bar = await screen.findByRole("toolbar", { name: "Ticked pictures" });
    expect(within(bar).getByText("1")).toBeInTheDocument();
  });

  it("follows a deleting from the request, though the card is closed before it's answered", async () => {
    let answer: (value: Response) => void = () => undefined;
    const answered = new Promise<Response>((resolve) => {
      answer = resolve;
    });
    engine({ "POST /deleting/del1": () => answered });
    renderAt("/library?folder=1");
    await tickTwo();
    fireEvent.keyDown(window, { key: "Delete" });
    const card = await screen.findByRole("dialog", { name: "Delete 2 pictures?" });
    fireEvent.click(within(card).getByRole("button", { name: "Delete 2 pictures" }));
    fireEvent.click(within(card).getAllByRole("button", { name: "Close" })[0] as HTMLElement);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    answer(Response.json(change({ id: 9, kind: "delete", state: "running", asked: 2, done: 0 })));

    expect(await screen.findByText("Deleted 2 pictures")).toBeInTheDocument();
  });

  it("waits while Mado makes another change, then asks again what goes", async () => {
    let asked = 0;
    const fetch = engine({
      "POST /deleting": () => {
        asked += 1;
        return asked === 1
          ? deletingPlan({ running: change({ id: 5, state: "running" }) })
          : deletingPlan();
      },
      "/changes/5": change({ id: 5, state: "done" }),
    });
    renderAt("/library?folder=1");
    fireEvent.click(await screen.findByRole("checkbox", { name: "Tick Harbour at dusk" }));
    fireEvent.keyDown(window, { key: "Delete" });
    const card = await screen.findByRole("dialog", { name: "Delete Harbour at dusk.jpg?" });

    await waitFor(() => expect(sent(fetch, "/deleting").length).toBeGreaterThanOrEqual(2));
    await waitFor(() =>
      expect(within(card).getByRole("button", { name: "Delete it" })).toBeEnabled(),
    );
    expect(within(card).queryByText(/still making a change/)).not.toBeInTheDocument();
  });

  it("names the picture of the same moment by its own kind, and what goes with it once ticked", async () => {
    engine({
      "POST /deleting": deletingPlan({
        partners: 1,
        partnerRaws: 0,
        partnerNames: ["Harbour at dusk.heic"],
        partnerBytes: 2_900_000,
        sidecarsWith: 1,
        sidecarNamesWith: ["Harbour at dusk.xmp"],
      }),
    });
    renderAt("/library?folder=1");
    fireEvent.click(await screen.findByRole("checkbox", { name: "Tick Harbour at dusk" }));
    fireEvent.keyDown(window, { key: "Delete" });
    const card = await screen.findByRole("dialog", { name: "Delete Harbour at dusk.jpg?" });

    expect(
      within(card).getByText(
        "The HEIC of the same moment, 2.9 MB. Left unticked, it stays in your library.",
      ),
    ).toBeInTheDocument();
    expect(within(card).queryByText(/Harbour at dusk.xmp/)).not.toBeInTheDocument();
    fireEvent.click(
      within(card).getByRole("checkbox", { name: "Also delete Harbour at dusk.heic" }),
    );

    expect(
      within(card).getByText("With the file beside them, which goes too: Harbour at dusk.xmp."),
    ).toBeInTheDocument();
  });

  it("says what the page chose and didn't save goes with the picture", async () => {
    engine();
    shell.invoke.mockImplementation(async (command: string) =>
      command === "engine_status" ? READY : undefined,
    );
    render(
      <QueryClientProvider client={new QueryClient()}>
        <EngineProvider>
          <DeletingProvider>
            <DeleteDialog
              pictures={[{ id: 11, version: DUSK.version }]}
              unsaved="an edit and its fixes"
              onClose={() => undefined}
            />
          </DeletingProvider>
        </EngineProvider>
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText(
        "What you chose for it on this page (an edit and its fixes) isn't saved: deleting lets it go, and putting the picture back doesn't bring it back.",
      ),
    ).toBeInTheDocument();
  });

  it("deletes a picture from its page, then opens the next in its list", async () => {
    const fetch = engine({
      "/pictures/12": details(SAIL),
      "/pictures/12/neighbours": { before: [DUSK], after: [MEADOW] },
      "/pictures/12/view": blob,
      "/pictures/13": details(MEADOW),
      "/pictures/13/neighbours": { before: [SAIL], after: [] },
      "/pictures/13/view": blob,
      "POST /deleting": deletingPlan({
        names: ["Little sail.jpg"],
        shown: [{ id: 12, version: SAIL.version }],
      }),
      "/changes/9": change({ id: 9, kind: "delete", state: "done", asked: 1, done: 1 }),
    });
    renderAt("/library/pictures/12?folder=1");

    fireEvent.click(await screen.findByRole("button", { name: "Delete…" }));

    const card = await screen.findByRole("dialog", { name: "Delete Little sail.jpg?" });
    fireEvent.click(within(card).getByRole("button", { name: "Delete it" }));

    await waitFor(() =>
      expect(screen.getByTestId("address")).toHaveTextContent("/library/pictures/13?folder=1"),
    );
    expect(await screen.findByText("Deleted 1 picture")).toBeInTheDocument();
    expect(sent(fetch, "/deleting")).toEqual([{ pictures: [{ id: 12, version: SAIL.version }] }]);
  });

  it("goes back to the list when the picture deleted was the last in it", async () => {
    engine({
      "/pictures/12": details(SAIL),
      "/pictures/12/neighbours": { before: [], after: [] },
      "/pictures/12/view": blob,
      "POST /deleting": deletingPlan({ names: ["Little sail.jpg"] }),
      "/changes/9": change({ id: 9, kind: "delete", state: "done", asked: 1, done: 1 }),
    });
    renderAt("/library/pictures/12?folder=1");
    await screen.findByRole("heading", { name: "Little sail", level: 1 });

    fireEvent.keyDown(window, { key: "Delete" });
    const card = await screen.findByRole("dialog", { name: "Delete Little sail.jpg?" });
    fireEvent.click(within(card).getByRole("button", { name: "Delete it" }));

    await waitFor(() =>
      expect(screen.getByTestId("address")).toHaveTextContent(/^\/library\?folder=1$/),
    );
  });

  it("offers no Delete for a picture pasted, which is Mado's own copy", async () => {
    engine({
      "/pictures/12": details(SAIL, { outside: true, pasted: true, folderId: null }),
      "/pictures/12/neighbours": { before: [], after: [] },
      "/pictures/12/view": blob,
    });
    renderAt("/library/pictures/12");

    await screen.findByRole("heading", { name: "Little sail", level: 1 });
    expect(screen.queryByRole("button", { name: "Delete…" })).not.toBeInTheDocument();
  });

  it("says a picture the owner deleted was deleted, with the way to History", async () => {
    engine({
      "/pictures/12": () =>
        Response.json(
          {
            detail:
              "You deleted that picture: it waits in quarantine for 30 days, and History puts it back.",
          },
          { status: 404 },
        ),
      "/pictures/12/neighbours": { before: [], after: [] },
    });
    renderAt("/library/pictures/12?folder=1");

    expect(
      await screen.findByRole("heading", { name: "You deleted this picture" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open History" })).toHaveAttribute("href", "/history");
  });
});
