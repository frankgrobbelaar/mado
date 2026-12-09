import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { type Backup, type DataSizes, EngineProvider, type Health, type Tool } from "@/lib/engine";
import type { ReadyUpdate } from "@/lib/updates";
import {
  captionModel,
  captionsState,
  driveAside,
  fakeEngine,
  PC,
  READY,
  SETTINGS,
  searchModel,
  searchState,
} from "@/test/engine";
import { SettingsPage } from "./settings-page";

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));

vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));

const HEALTH: Health = {
  status: "ok",
  version: "0.1.0",
  dataDir: "C:\\Users\\Someone\\AppData\\Local\\Mado",
  schemaVersion: 1,
};

const DATA: DataSizes = {
  folder: "C:\\Users\\Someone\\AppData\\Local\\Mado",
  database: 48_000_000,
  cache: 20_000_000,
  logs: 12_000_000,
  backups: 0,
  tools: 180_000_000,
  pasted: 0,
  wallpapers: 0,
  search: 0,
  faces: 0,
};

/** A local time `daysAgo` days back, as the engine writes a backup's: "2026-11-22T03:00". */
function stamp(daysAgo: number, time: string): string {
  const day = new Date();
  day.setDate(day.getDate() - daysAgo);
  const date = [day.getFullYear(), day.getMonth() + 1, day.getDate()]
    .map((part) => String(part).padStart(2, "0"))
    .join("-");
  return `${date}T${time}`;
}

function backup(made: string): Backup {
  const [date, time] = made.split("T");
  const name = `mado ${date} ${time?.replace(":", "")}.db`;
  return { name, made, size: 47_000_000, beforeRestoring: false, fromExport: false, byHand: false };
}

/** An AI model or tool as /tools lists it: one Mado downloads when asked, not here yet. */
function tool(id: string, name: string, overrides: Partial<Tool> = {}): Tool {
  return {
    id,
    name,
    version: "models-2",
    purpose: `What ${name} does.`,
    comes: "Comes down the first time it's asked for.",
    licence: "Apache-2.0",
    home: `https://example.com/${id}`,
    group: "editing",
    size: 100_000_000,
    when: "asked",
    state: "missing",
    done: 0,
    problem: null,
    ...overrides,
  };
}

/** One of each: come with Mado, downloaded, not downloaded, fetched at setup, and Windows'. */
const TOOLS: Tool[] = [
  tool("realesr-general-x4v3", "Real-ESRGAN general", {
    version: "0.2.5.0",
    purpose: "The Fast model for photos and drawings.",
    comes: "Comes with Mado.",
    group: "bigger",
    size: 4_868_045,
    when: "shipped",
    state: "ready",
    done: 4_868_045,
  }),
  tool("lama", "LaMa", {
    version: "models-1",
    purpose: "Draws more of a picture at its edges, to extend it to a screen's shape.",
    home: "https://github.com/advimman/lama",
    size: 209_176_178,
    state: "ready",
    done: 209_176_178,
  }),
  tool("mi-gan", "MI-GAN", {
    purpose: "Erases a part of a picture at Fast.",
    comes: "Comes down the first time Erase is asked for.",
    size: 28_081_346,
  }),
  tool("ffmpeg", "ffmpeg", {
    version: "9.0.2",
    purpose: "Reads and writes the picture formats Windows can't show by itself.",
    comes: "Comes down when Mado first starts.",
    group: "tools",
    size: 76_972_461,
    when: "setup",
    state: "ready",
    done: 76_972_461,
  }),
  tool("webview2", "Microsoft Edge WebView2", {
    version: "",
    purpose: "Draws Mado's window.",
    comes: "Part of Windows 11.",
    group: "tools",
    size: 0,
    when: "windows",
    state: "ready",
  }),
];

const TONIGHT = backup(stamp(0, "03:00"));
const LAST_NIGHT = backup(stamp(1, "03:00"));

function renderSettings(section = "general", shellAnswers = true) {
  if (shellAnswers) {
    shell.invoke.mockImplementation(
      async (command: string, args?: { on?: boolean; look?: string }) => {
        if (command === "engine_status") return READY;
        if (command === "pick_folder") return "D:\\Backups";
        if (command === "start_with_windows") return false;
        if (command === "set_start_with_windows") return args?.on;
        if (command === "keep_in_tray") return false;
        if (command === "set_keep_in_tray") return args?.on;
        if (command === "open_in_explorer") return true;
        if (command === "set_open_in_explorer") return args?.on;
        if (command === "look") return "windows";
        if (command === "set_look") return args?.look;
        return undefined;
      },
    );
  }
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queries}>
      <EngineProvider>
        <MemoryRouter initialEntries={[`/settings/${section}`]}>
          <Routes>
            <Route path="/settings/:section" element={<SettingsPage />} />
          </Routes>
        </MemoryRouter>
      </EngineProvider>
    </QueryClientProvider>,
  );
}

/** The shell's answers when Mado checks for updates, in turn (the last one repeats): an update,
 * none (null), or why it couldn't check (a string, as the shell's errors are). */
function answerUpdates(answers: (ReadyUpdate | null | string)[]) {
  shell.invoke.mockImplementation((command: string) => {
    if (command === "engine_status") return Promise.resolve(READY);
    if (command !== "prepare_update") return Promise.resolve(undefined);
    const answer = answers.length > 1 ? answers.shift() : answers[0];
    return typeof answer === "string" ? Promise.reject(answer) : Promise.resolve(answer);
  });
}

function checks() {
  return shell.invoke.mock.calls.filter(([command]) => command === "prepare_update").length;
}

function sent(fetch: ReturnType<typeof fakeEngine>, method: string, path: string) {
  return fetch.mock.calls.filter(
    ([input, init]) =>
      (init?.method ?? "GET") === method && new URL(String(input)).pathname === path,
  );
}

function body(fetch: ReturnType<typeof fakeEngine>, method: string, path: string): unknown {
  const [[, init]] = sent(fetch, method, path) as [[unknown, RequestInit]];
  return JSON.parse(String(init.body));
}

describe("SettingsPage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    shell.invoke.mockReset();
  });

  it("starts Mado with Windows, waiting in the tray, when asked", async () => {
    fakeEngine({});
    renderSettings("general");

    const start = await screen.findByRole("switch", { name: "Start Mado when Windows starts" });
    await waitFor(() => expect(start).toHaveAttribute("aria-checked", "false"));
    start.click();

    await waitFor(() =>
      expect(shell.invoke).toHaveBeenCalledWith("set_start_with_windows", { on: true }),
    );
    await waitFor(() => expect(start).toHaveAttribute("aria-checked", "true"));
  });

  it("keeps Mado running in the tray when its window closes, when asked", async () => {
    fakeEngine({});
    renderSettings("general");

    const keep = await screen.findByRole("switch", {
      name: "Keep Mado running when you close the window",
    });
    await waitFor(() => expect(keep).toHaveAttribute("aria-checked", "false"));
    keep.click();

    await waitFor(() =>
      expect(shell.invoke).toHaveBeenCalledWith("set_keep_in_tray", { on: true }),
    );
    await waitFor(() => expect(keep).toHaveAttribute("aria-checked", "true"));
    expect(shell.invoke).not.toHaveBeenCalledWith("set_start_with_windows", expect.anything());
  });

  it("offers Open in Mado in File Explorer, on till it's turned off", async () => {
    fakeEngine({});
    renderSettings("general");

    const explorer = await screen.findByRole("switch", { name: "Open in Mado in File Explorer" });
    await waitFor(() => expect(explorer).toHaveAttribute("aria-checked", "true"));
    expect(screen.getByText(/under Show more options/)).toBeInTheDocument();
    explorer.click();

    await waitFor(() =>
      expect(shell.invoke).toHaveBeenCalledWith("set_open_in_explorer", { on: false }),
    );
    await waitFor(() => expect(explorer).toHaveAttribute("aria-checked", "false"));
  });

  it("is light or dark as Windows is, or as the owner picks", async () => {
    fakeEngine({});
    renderSettings("general");

    const looks = await screen.findByRole("radiogroup", { name: "Light or dark" });
    const radio = (name: string) => within(looks).getByRole("radio", { name });
    await waitFor(() => expect(radio("Same as Windows")).toHaveAttribute("aria-checked", "true"));
    radio("Light").click();

    await waitFor(() => expect(shell.invoke).toHaveBeenCalledWith("set_look", { look: "light" }));
    await waitFor(() => expect(radio("Light")).toHaveAttribute("aria-checked", "true"));
    expect(radio("Same as Windows")).toHaveAttribute("aria-checked", "false");
  });

  it("shows where the data lives and how big each part is", async () => {
    fakeEngine({ "/data": DATA, "/backups": { backups: [], restored: null } });
    renderSettings("data");

    expect(await screen.findByText(DATA.folder)).toBeInTheDocument();
    expect(screen.getByText("48 MB")).toBeInTheDocument();
    expect(screen.getByText("mado.db, one SQLite file")).toBeInTheDocument();
    expect(screen.getByText(/Your pictures are never touched/)).toBeInTheDocument();
    expect(screen.queryByText("Pasted")).toBeNull(); // nothing pasted: not a part yet
  });

  it("shows what's pasted as a part of the data folder once there is some", async () => {
    fakeEngine({
      "/data": { ...DATA, pasted: 24_000_000 },
      "/backups": { backups: [], restored: null },
    });
    renderSettings("data");

    expect(await screen.findByText("Pasted")).toBeInTheDocument();
    expect(screen.getByText("24 MB")).toBeInTheDocument();
    expect(screen.getByText("a month after last opened")).toBeInTheDocument();
  });

  it("shows Mado's wallpapers as a part of the data folder once there are some", async () => {
    fakeEngine({
      "/data": { ...DATA, wallpapers: 31_000_000 },
      "/backups": { backups: [], restored: null },
    });
    renderSettings("data");

    expect(await screen.findByText("Wallpapers")).toBeInTheDocument();
    expect(screen.getByText("31 MB")).toBeInTheDocument();
    expect(screen.getByText("showing now and the last 3 days'")).toBeInTheDocument();
  });

  it("opens the data folder in Explorer", async () => {
    fakeEngine({ "/data": DATA, "/backups": { backups: [], restored: null } });
    renderSettings("data");

    (await screen.findByRole("button", { name: "Open folder" })).click();

    await waitFor(() =>
      expect(shell.invoke).toHaveBeenCalledWith("open_folder", { path: DATA.folder }),
    );
  });

  it("exports everything to a folder the owner picks", async () => {
    const fetch = fakeEngine({
      "/data": DATA,
      "/backups": { backups: [], restored: null },
      "POST /export": { path: "D:\\Backups\\Mado export 2026-11-22.zip", size: 912_000_000 },
    });
    renderSettings("data");

    (await screen.findByRole("button", { name: "Export everything" })).click();

    expect(
      await screen.findByText("D:\\Backups\\Mado export 2026-11-22.zip · 912 MB"),
    ).toBeInTheDocument();
    expect(body(fetch, "POST", "/export")).toEqual({ folder: "D:\\Backups" });
  });

  it("imports an export once asked, as the engine starts again", async () => {
    shell.invoke.mockImplementation(async (command: string) => {
      if (command === "engine_status") return READY;
      if (command === "pick_export") return "D:\\Backups\\Mado export 2026-11-21.zip";
      return undefined;
    });
    const fetch = fakeEngine({
      "/data": DATA,
      "/backups": { backups: [], restored: null },
      "POST /backups/import": null,
    });
    renderSettings("data", false);

    (await screen.findByRole("button", { name: "Import an export" })).click();
    const asking = await screen.findByRole("group", { name: "Import Mado export 2026-11-21.zip?" });
    within(asking).getByRole("button", { name: "Import it" }).click();

    await waitFor(() => expect(shell.invoke).toHaveBeenCalledWith("restart_engine"));
    expect(body(fetch, "POST", "/backups/import")).toEqual({
      path: "D:\\Backups\\Mado export 2026-11-21.zip",
    });
  });

  it("shows last night's backup, and makes one now", async () => {
    const fetch = fakeEngine({
      "/data": DATA,
      "/backups": { backups: [TONIGHT, LAST_NIGHT], restored: null },
      "POST /backups": backup(stamp(0, "14:12")),
    });
    renderSettings("data");

    expect(await screen.findByText("Last backup today 03:00")).toBeInTheDocument();
    expect(screen.getByText("47 MB · checked")).toBeInTheDocument();
    screen.getByRole("button", { name: "Back up now" }).click();

    await waitFor(() => expect(sent(fetch, "POST", "/backups")).toHaveLength(1));
  });

  it("says when no backup has been made yet", async () => {
    fakeEngine({ "/data": DATA, "/backups": { backups: [], restored: null } });
    renderSettings("data");

    expect(await screen.findByText("No backup yet")).toBeInTheDocument();
    expect(screen.getByText("The first is made tonight at 03:00.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Restore a backup" })).toBeDisabled();
  });

  it("restores the backup the owner picks, as the engine starts again", async () => {
    const restore = `/backups/${encodeURIComponent(LAST_NIGHT.name)}/restore`;
    const fetch = fakeEngine({
      "/data": DATA,
      "/backups": { backups: [TONIGHT, LAST_NIGHT], restored: null },
      [`POST ${restore}`]: null,
    });
    renderSettings("data");

    await screen.findByText("Last backup today 03:00");
    screen.getByRole("button", { name: "Restore a backup" }).click();
    (await screen.findByRole("radio", { name: /Yesterday 03:00/ })).click();
    const go = screen.getByRole("button", { name: "Restore it" });
    await waitFor(() => expect(go).toBeEnabled());
    go.click();

    await waitFor(() => expect(sent(fetch, "POST", restore)).toHaveLength(1));
    await waitFor(() => expect(shell.invoke).toHaveBeenCalledWith("restart_engine"));
    expect(
      await screen.findByText(/^Mado is starting again to restore the backup from yesterday/),
    ).toBeInTheDocument();
  });

  it("says what kind each backup is", async () => {
    const byHand = { ...backup(stamp(0, "14:12")), byHand: true };
    const imported = `mado ${stamp(0, "14:20").replace("T", " ").replace(":", "")} from an export (2).db`;
    fakeEngine({
      "/data": DATA,
      "/backups": {
        backups: [byHand, TONIGHT],
        restored: { name: imported, at: new Date().toISOString(), problem: null },
      },
    });
    renderSettings("data");

    expect(await screen.findByText("Imported the export.")).toBeInTheDocument();
    screen.getByRole("button", { name: "Restore a backup" }).click();
    expect(
      await screen.findByRole("radio", { name: "Today 14:12 · by hand, 47 MB" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Today 03:00, 47 MB" })).toBeInTheDocument();
  });

  it("says how today's restore went", async () => {
    fakeEngine({
      "/data": DATA,
      "/backups": {
        backups: [TONIGHT, LAST_NIGHT],
        restored: { name: LAST_NIGHT.name, at: new Date().toISOString(), problem: null },
      },
    });
    renderSettings("data");

    expect(
      await screen.findByText("Restored the backup from yesterday 03:00."),
    ).toBeInTheDocument();
  });

  it("says what this copy of Mado is up to", async () => {
    fakeEngine({ "/health": HEALTH });
    renderSettings("about");

    expect(await screen.findByText("0.1.0")).toBeInTheDocument();
    expect(screen.getByText("Running")).toBeInTheDocument();
    expect(screen.getByText(HEALTH.dataDir)).toBeInTheDocument();
    expect(screen.getByText("Ready · schema version 1")).toBeInTheDocument();
    expect(screen.getByText("Checked in installed copies of Mado")).toBeInTheDocument();
    expect(
      screen.getByText("MIT. Anyone may fork it; the repo takes no contributions."),
    ).toBeInTheDocument();
  });

  it("says Mado keeps to this PC, and never fetches pictures", async () => {
    fakeEngine({ "/health": HEALTH });
    renderSettings("about");

    expect(await screen.findByText(/looks after pictures already on this PC/)).toHaveTextContent(
      "it never searches for or downloads pictures",
    );
  });

  it("says when the engine isn't running", async () => {
    shell.invoke.mockImplementation(async (command: string) =>
      command === "engine_status"
        ? { state: "failed", message: "It stopped unexpectedly.", details: "" }
        : undefined,
    );
    fakeEngine({});
    renderSettings("about", false);

    expect(await screen.findByText("Not running")).toBeInTheDocument();
  });

  it("opens the downloads page to show every version and what changed", async () => {
    fakeEngine({ "/health": HEALTH });
    renderSettings("about");

    (await screen.findByRole("button", { name: "Every version and what changed" })).click();

    expect(shell.invoke).toHaveBeenCalledWith("open_downloads_page");
  });

  it("checks for a new version when asked, and installs the one it finds", async () => {
    vi.stubEnv("PROD", true); // only installed copies check for updates
    answerUpdates([null, { version: "0.3.0", notes: "- Check for a new version." }]);
    fakeEngine({ "/health": HEALTH });
    renderSettings("updates", false);

    expect(
      await screen.findByText(/^Up to date · last checked today \d\d:\d\d$/),
    ).toBeInTheDocument();
    expect(await screen.findByText("0.1.0")).toBeInTheDocument();
    screen.getByRole("button", { name: "Check for a new version" }).click();

    expect(await screen.findByText("Mado 0.3.0 is ready to install")).toBeInTheDocument();
    expect(checks()).toBe(2);
    expect(screen.queryByRole("button", { name: "Check for a new version" })).toBeNull();
    screen.getByRole("button", { name: "Restart and update" }).click();

    await waitFor(() => expect(shell.invoke).toHaveBeenCalledWith("install_update"));
  });

  it("says why it couldn't check, and checks again when asked", async () => {
    vi.stubEnv("PROD", true);
    answerUpdates(["error sending request", null]);
    fakeEngine({ "/health": HEALTH });
    renderSettings("updates", false);

    expect(
      await screen.findByText("Can't check right now: error sending request"),
    ).toBeInTheDocument();
    screen.getByRole("button", { name: "Check for a new version" }).click();

    expect(await screen.findByText(/^Up to date · last checked today/)).toBeInTheDocument();
  });

  it("leaves checking for updates to installed copies", async () => {
    fakeEngine({ "/health": HEALTH });
    renderSettings("updates");

    expect(await screen.findByText("Checked in installed copies of Mado")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Check for a new version" })).toBeNull();
    expect(checks()).toBe(0);
  });

  it("takes an unknown section to the first", async () => {
    fakeEngine({});
    renderSettings("nowhere");

    expect(
      await screen.findByRole("switch", { name: "Start Mado when Windows starts" }),
    ).toBeInTheDocument();
  });
});

describe("Settings: saving, this PC, downloads and what's set aside", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("keeps what Save offers first, where new pictures go and whether they keep the place", async () => {
    let saved = { ...SETTINGS };
    const fetch = fakeEngine({
      "/health": HEALTH,
      "/settings": () => saved,
      "PUT /settings": (init?: RequestInit) => {
        saved = JSON.parse(String(init?.body));
        return saved;
      },
    });
    renderSettings("general");

    const saving = await screen.findByRole("region", { name: "Saving" });
    await waitFor(() =>
      expect(fetch.mock.calls.some(([input]) => String(input).endsWith("/settings"))).toBe(true),
    );
    await new Promise((settle) => setTimeout(settle, 0));
    fireEvent.click(within(saving).getByRole("radio", { name: "Replace the original" }));
    await waitFor(() => expect(saved.saveFirst).toBe("replace"));
    fireEvent.click(within(saving).getByRole("radio", { name: "In a folder…" }));
    await waitFor(() => expect(saved.newFolder).toBe("D:\\Backups"));
    expect(saved.newPictures).toBe("folder");
    fireEvent.click(within(saving).getByRole("switch", { name: "Keep where a picture was taken" }));
    await waitFor(() => expect(saved.keepLocation).toBe(true));
    expect(fetch).toHaveBeenCalled();
  });

  it("says how far the library has been read for search, pauses it, and keeps the words reader", async () => {
    let saved = { ...SETTINGS };
    const reading = searchState({ read: 2340, of: 18200, reading: true });
    const fetch = fakeEngine({
      "/health": HEALTH,
      "/settings": () => saved,
      "PUT /settings": (init?: RequestInit) => {
        saved = JSON.parse(String(init?.body));
        return saved;
      },
      "/search/state": reading,
      "POST /search/pause": { ...reading, paused: true },
    });
    renderSettings("general");

    const panel = await screen.findByRole("region", { name: "Search" });
    expect(await within(panel).findByText(/so far: search covers those/)).toHaveTextContent(
      "Read 2,340 of 18,200 so far: search covers those.",
    );
    expect(within(panel).getByText(/As this PC suits, that's Best/)).toBeVisible();
    expect(within(panel).getByText(/here English/)).toBeVisible();
    fireEvent.click(within(panel).getByRole("button", { name: "Pause" }));
    await waitFor(() =>
      expect(fetch.mock.calls.some(([input]) => String(input).endsWith("/search/pause"))).toBe(
        true,
      ),
    );
    await waitFor(() =>
      expect(fetch.mock.calls.some(([input]) => String(input).endsWith("/settings"))).toBe(true),
    );
    await new Promise((settle) => setTimeout(settle, 0));
    fireEvent.click(within(panel).getByRole("radio", { name: "Fast" }));
    await waitFor(() => expect(saved.wordsReader).toBe("fast"));
  });

  it("says search's reader of pictures comes the first time the library is searched", async () => {
    fakeEngine({
      "/health": HEALTH,
      "/settings": SETTINGS,
      "/search/state": searchState({
        describer: searchModel("siglip-base-patch16-224", { state: "missing", done: 0 }),
        read: 0,
      }),
    });
    renderSettings("general");

    const panel = await screen.findByRole("region", { name: "Search" });
    expect(
      await within(panel).findByText(/comes the first time you search your library/),
    ).toBeVisible();
  });

  it("turns captions off, says it keeps those written, and how far writing has got", async () => {
    let saved = SETTINGS;
    fakeEngine({
      "/health": HEALTH,
      "/settings": () => saved,
      "PUT /settings": (init?: RequestInit) => {
        saved = JSON.parse(String(init?.body));
        return saved;
      },
      "/search/state": searchState({
        captions: captionsState({ written: 1240, of: 4812, reading: true, each: 1.2 }),
      }),
    });
    renderSettings("general");

    const panel = await screen.findByRole("region", { name: "Search" });
    expect(await within(panel).findByText(/Wrote captions for/)).toHaveTextContent(
      "Wrote captions for 1,240 of 4,812 so far: search finds those by their captions too. The rest take about 1 h 11 min more on your graphics card.",
    );
    expect(
      within(panel).getByText(/Off, Mado writes no more and keeps those it wrote/),
    ).toBeVisible();
    const switched = within(panel).getByRole("switch", { name: "Captions" });
    expect(switched).toBeChecked();
    fireEvent.click(switched);
    await waitFor(() => expect(saved.captions).toBe(false));
  });

  it("gets Florence-2 again after a download that didn't finish, as the owner asks", async () => {
    const fetch = fakeEngine({
      "/health": HEALTH,
      "/settings": SETTINGS,
      "/search/state": searchState({
        captions: captionsState({
          written: 0,
          model: captionModel({
            state: "failed",
            done: 0,
            problem: "The Florence-2 base download didn't match what Mado expects.",
          }),
        }),
      }),
      "POST /tools/florence-2-base-ft/download": captionModel({ state: "downloading", done: 0 }),
    });
    renderSettings("general");

    const panel = await screen.findByRole("region", { name: "Search" });
    expect(await within(panel).findByRole("alert")).toHaveTextContent(/didn't match/);
    fireEvent.click(within(panel).getByRole("button", { name: "Try again" }));

    await waitFor(() =>
      expect(sent(fetch, "POST", "/tools/florence-2-base-ft/download")).toHaveLength(1),
    );
  });

  it("shows search's vectors as a part of the data folder once there are some", async () => {
    fakeEngine({ "/health": HEALTH, "/data": { ...DATA, search: 31_000_000 } });
    renderSettings("data");

    expect(await screen.findByText("Search")).toBeVisible();
    expect(screen.getByText("read again when it's lost")).toBeVisible();
  });

  it("shows the faces' numbers as a part of the data folder once there are some", async () => {
    fakeEngine({ "/health": HEALTH, "/data": { ...DATA, faces: 2_400_000 } });
    renderSettings("data");

    expect(await screen.findByText("Faces")).toBeVisible();
    expect(screen.getByText("2.4 MB")).toBeVisible();
    expect(screen.getByText("never in a backup or export")).toBeVisible();
  });

  it("says what this PC can do, which way each kind starts, and tests it again", async () => {
    const fetch = fakeEngine({
      "/health": HEALTH,
      "/pc": PC,
      "POST /pc/test": { ...PC, testing: true, timing: true },
      "/tools": [],
    });
    renderSettings("about");

    const panel = await screen.findByRole("region", { name: "This PC" });
    expect(await within(panel).findByText(/NVIDIA GeForce GTX 1660 SUPER/)).toBeInTheDocument();
    expect(within(panel).getByText(/6 GB of its own/)).toBeInTheDocument();
    expect(within(panel).getByText(/The AI models run on the graphics card/)).toBeInTheDocument();
    const photos = within(panel).getByRole("row", { name: /Photos/ });
    expect(within(photos).getByText("about 1 min")).toBeInTheDocument();
    expect(within(photos).getByText("starts on")).toBeInTheDocument();
    expect(within(photos).getByText("RealESRGAN x4plus, a download")).toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: "Test again" }));
    await waitFor(() =>
      expect(fetch.mock.calls.some(([input]) => String(input).endsWith("/pc/test"))).toBe(true),
    );
  });

  it("lists every AI model and tool by what it's for: what's on this PC and what isn't", async () => {
    fakeEngine({ "/health": HEALTH, "/data": DATA, "/tools": TOOLS });
    renderSettings("ai");

    const uses = await screen.findByRole("region", { name: "What Mado uses" });
    expect(await within(uses).findByText("3 models and tools")).toBeInTheDocument();
    expect(within(uses).getByText("291 MB in all")).toBeInTheDocument();
    expect(within(uses).getByText("28.1 MB, each when first needed")).toBeInTheDocument();
    expect(
      await within(uses).findByText("C:\\Users\\Someone\\AppData\\Local\\Mado\\tools"),
    ).toBeInTheDocument();
    const shown = within(uses).getByRole("radiogroup", { name: "Show" });
    expect(
      within(shown)
        .getAllByRole("radio")
        .map((each) => each.textContent),
    ).toEqual(["All 5", "On this PC 3", "Not downloaded 1"]);

    const bigger = screen.getByRole("region", { name: "Making pictures bigger" });
    const fast = within(bigger).getByRole("listitem", { name: "Real-ESRGAN general" });
    expect(within(fast).getByText("Comes with Mado")).toBeInTheDocument();
    expect(within(fast).getByText("Comes with Mado.")).toBeInTheDocument();
    expect(within(fast).queryByRole("button", { name: "Remove from this PC" })).toBeNull();
    const editing = screen.getByRole("region", { name: "Editing by clicking" });
    const lama = within(editing).getByRole("listitem", { name: "LaMa" });
    expect(within(lama).getByText("On this PC")).toBeInTheDocument();
    expect(within(lama).getByText(/Draws more of a picture at its edges/)).toBeInTheDocument();
    expect(within(lama).getByText("209 MB")).toBeInTheDocument();
    expect(within(lama).getByRole("button", { name: "Remove from this PC" })).toBeInTheDocument();
    const migan = within(editing).getByRole("listitem", { name: "MI-GAN" });
    expect(within(migan).getByText("Not downloaded yet")).toBeInTheDocument();
    expect(within(migan).getByText("Comes down the first time Erase is asked for.")).toBeVisible();
    const tools = screen.getByRole("region", { name: "Tools" });
    const ffmpeg = within(tools).getByRole("listitem", { name: "ffmpeg" });
    expect(within(ffmpeg).getByText("On this PC")).toBeInTheDocument();
    expect(within(ffmpeg).queryByRole("button", { name: "Remove from this PC" })).toBeNull();
    const webview = within(tools).getByRole("listitem", { name: "Microsoft Edge WebView2" });
    expect(within(webview).getByText("Part of Windows")).toBeInTheDocument();
    expect(within(webview).queryByRole("button", { name: /Download|Remove/ })).toBeNull();

    fireEvent.click(within(shown).getByRole("radio", { name: "Not downloaded 1" }));
    expect(screen.getByRole("listitem", { name: "MI-GAN" })).toBeInTheDocument();
    expect(screen.queryByRole("listitem", { name: "LaMa" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Making pictures bigger" })).toBeNull();
    fireEvent.click(within(shown).getByRole("radio", { name: "On this PC 3" }));
    expect(screen.getByRole("listitem", { name: "LaMa" })).toBeInTheDocument();
    expect(screen.queryByRole("listitem", { name: "MI-GAN" })).toBeNull();
    expect(screen.queryByRole("listitem", { name: "Microsoft Edge WebView2" })).toBeNull();
  });

  it("takes a downloaded model off this PC, and says why when Mado keeps one", async () => {
    let listed = [...TOOLS, tool("sam2.1-hiera-tiny", "SAM 2.1", { state: "ready" })];
    const fetch = fakeEngine({
      "/health": HEALTH,
      "/data": DATA,
      "/tools": () => listed,
      "DELETE /tools/lama": () => {
        listed = listed.map((each) =>
          each.id === "lama" ? { ...each, state: "missing" as const, done: 0 } : each,
        );
        return listed.find((each) => each.id === "lama");
      },
      "DELETE /tools/sam2.1-hiera-tiny": Response.json(
        { detail: "A picture in the queue uses SAM 2.1: remove it once it's made." },
        { status: 409 },
      ),
    });
    renderSettings("ai");

    const lama = await screen.findByRole("listitem", { name: "LaMa" });
    fireEvent.click(within(lama).getByRole("button", { name: "Remove from this PC" }));
    expect(await within(lama).findByRole("status")).toHaveTextContent("Taken off this PC.");
    expect(within(lama).getByText("Not downloaded yet")).toBeInTheDocument();
    expect(within(lama).getByRole("button", { name: "Download" })).toBeInTheDocument();
    expect(sent(fetch, "DELETE", "/tools/lama")).toHaveLength(1);

    const sam = screen.getByRole("listitem", { name: "SAM 2.1" });
    fireEvent.click(within(sam).getByRole("button", { name: "Remove from this PC" }));
    expect(await within(sam).findByRole("alert")).toHaveTextContent(
      "A picture in the queue uses SAM 2.1: remove it once it's made.",
    );
    expect(within(sam).getByText("On this PC")).toBeInTheDocument();
  });

  it("downloads a model, and fetches a tool again when it's gone missing", async () => {
    const fetch = fakeEngine({
      "/health": HEALTH,
      "/data": DATA,
      "/tools": TOOLS.map((each) =>
        each.id === "ffmpeg" ? { ...each, state: "missing" as const, done: 0 } : each,
      ),
      "POST /tools/mi-gan/download": {},
      "POST /tools/ffmpeg/download": {},
    });
    renderSettings("ai");

    const migan = await screen.findByRole("listitem", { name: "MI-GAN" });
    fireEvent.click(within(migan).getByRole("button", { name: "Download" }));
    await waitFor(() => expect(sent(fetch, "POST", "/tools/mi-gan/download")).toHaveLength(1));
    const ffmpeg = screen.getByRole("listitem", { name: "ffmpeg" });
    expect(within(ffmpeg).getByText("Missing: Mado needs it")).toBeInTheDocument();
    fireEvent.click(within(ffmpeg).getByRole("button", { name: "Download it again" }));
    await waitFor(() => expect(sent(fetch, "POST", "/tools/ffmpeg/download")).toHaveLength(1));
  });

  it("shows a model downloading, and one that didn't come with why and Try again", async () => {
    fakeEngine({
      "/health": HEALTH,
      "/data": DATA,
      "/tools": TOOLS.map((each) =>
        each.id === "mi-gan"
          ? { ...each, state: "failed" as const, problem: "The download was cut off." }
          : each.id === "lama"
            ? { ...each, state: "downloading" as const, done: 104_588_089 }
            : each,
      ),
    });
    renderSettings("ai");

    const lama = await screen.findByRole("listitem", { name: "LaMa" });
    expect(within(lama).getByText("Downloading · 50%")).toBeInTheDocument();
    expect(within(lama).queryByRole("button", { name: "Remove from this PC" })).toBeNull();
    const migan = screen.getByRole("listitem", { name: "MI-GAN" });
    expect(within(migan).getByText("Didn't come")).toBeInTheDocument();
    expect(within(migan).getByRole("alert")).toHaveTextContent("The download was cut off.");
    expect(within(migan).getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("opens a model's official page in the browser", async () => {
    fakeEngine({ "/health": HEALTH, "/data": DATA, "/tools": TOOLS });
    renderSettings("ai");

    const lama = await screen.findByRole("listitem", { name: "LaMa" });
    fireEvent.click(within(lama).getByRole("button", { name: "Official page" }));

    await waitFor(() =>
      expect(shell.invoke).toHaveBeenCalledWith("open_link", {
        url: "https://github.com/advimman/lama",
      }),
    );
  });

  it("says when everything is on this PC, and when the list didn't come", async () => {
    const here = TOOLS.map((each) => ({ ...each, state: "ready" as const, done: each.size }));
    fakeEngine({ "/health": HEALTH, "/data": DATA, "/tools": here });
    renderSettings("ai");

    const uses = await screen.findByRole("region", { name: "What Mado uses" });
    expect(await within(uses).findByText("Everything is here")).toBeInTheDocument();
    fireEvent.click(within(uses).getByRole("radio", { name: "Not downloaded 0" }));
    expect(screen.getByRole("heading", { name: "Everything is here" })).toBeInTheDocument();
    expect(screen.queryByRole("listitem")).toBeNull();
  });

  it("says why the AI models and tools didn't load, with Try again", async () => {
    fakeEngine({
      "/health": HEALTH,
      "/data": DATA,
      "/tools": Response.json({ detail: "The engine is busy." }, { status: 500 }),
    });
    renderSettings("ai");

    const problem = await screen.findByRole("alert");
    expect(problem).toHaveTextContent("Mado couldn't load this screen.");
    expect(within(problem).getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "What Mado uses" })).toBeNull();
  });

  it("empties a drive's quarantine only after asking twice, saying plainly what goes", async () => {
    const fetch = fakeEngine({
      "/health": HEALTH,
      "/data": DATA,
      "/backups": { backups: [], restored: null },
      "/quarantine": [driveAside()],
      "POST /quarantine/empty": { bytes: 1_900_000_000 },
    });
    renderSettings("data");

    const panel = await screen.findByRole("region", { name: "Set aside" });
    expect(await within(panel).findByText("D:\\Mado quarantine")).toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: "Empty now…" }));
    const first = await screen.findByRole("dialog", { name: "Empty D:'s quarantine?" });
    expect(
      within(first).getByText(
        "D:\\Mado quarantine holds 48 pictures, 1.9 GB, each waiting out its 30 days.",
      ),
    ).toBeInTheDocument();
    expect(within(first).getByText("30 pictures you deleted")).toBeInTheDocument();
    expect(within(first).getByText("12 duplicates and bursts set aside")).toBeInTheDocument();
    expect(within(first).getByText("6 originals made pictures replaced")).toBeInTheDocument();
    fireEvent.click(within(first).getByRole("button", { name: "Empty it…" }));

    const second = await screen.findByRole("dialog", { name: "Delete 48 pictures for good?" });
    expect(
      within(second).getByText("This can't be undone: History can't put them back afterwards."),
    ).toBeInTheDocument();
    expect(fetch.mock.calls.some(([input]) => String(input).endsWith("/quarantine/empty"))).toBe(
      false,
    );
    fireEvent.click(within(second).getByRole("button", { name: "Delete them for good" }));
    await waitFor(() => {
      const emptied = fetch.mock.calls.find(([input]) =>
        String(input).endsWith("/quarantine/empty"),
      );
      expect(JSON.parse(String(emptied?.[1]?.body))).toEqual({ drive: "D:" });
    });
  });
});
