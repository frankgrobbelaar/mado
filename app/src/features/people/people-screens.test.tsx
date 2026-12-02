/**
 * People's screens, as Mado draws them, written out to be shot in dark and light:
 *
 *   node scripts/readme-pictures.mjs --screens app/src/features/people/people-screens.test.tsx --out <folder>
 *
 * No board draws people, so they're drawn in Graphite's own patterns: the Library's places and
 * grid, the dashed panel an empty place has, Settings' panels and cards over the page. The
 * invitation; the face models coming and not come; the People place with its people, the reading
 * still going, the faces not shown and those hidden; no one in three pictures yet; off; a person's
 * pictures, named and not, typed in place, the same name offering to join, "The same person
 * as…", hidden, one picture, none now, gone, and people off; who's in a picture on its page, a
 * face's card, a crowd; a search by a person's name joined with other words; Settings › General
 * › People, Forget the faces and what it forgot. Skipped unless MADO_SHOTS names a folder. Every face is a cartoon the shoot
 * draws by code (scripts/readme-scenes.mjs), every name made up.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, it, vi } from "vitest";
import { AppShell } from "@/components/shell/app-shell";
import { LibraryPage } from "@/features/library/library-page";
import { PicturePage } from "@/features/picture/picture-page";
import { SettingsPage } from "@/features/settings/settings-page";
import { EngineProvider, type Face, type PictureItem } from "@/lib/engine";
import {
  FOLDERS,
  face,
  faceModels,
  fakeEngine,
  hit,
  LIBRARY,
  PC,
  page,
  peopleState,
  person,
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

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));

vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));
vi.mock("@tauri-apps/api/window", () => ({
  getCurrentWindow: () => ({ minimize() {}, toggleMaximize() {}, close() {} }),
}));

/** The made-up pictures, each with the scene drawn for it. */
const PICTURES: [PictureItem, string][] = [
  [picture(81, "Picnic in the park.jpg", "2026-11-15T13:10:00"), "picnic"],
  [picture(82, "Beach day.jpg", "2026-11-14T15:20:00"), "beach-day"],
  [picture(83, "Lake walk.jpg", "2026-11-12T10:40:00"), "lake-walk"],
  [picture(84, "Birthday cake.jpg", "2026-11-08T19:05:00"), "birthday"],
  [picture(85, "Picnic again.jpg", "2026-11-08T13:30:00"), "picnic/flip"],
  [picture(86, "Seaside.jpg", "2026-11-02T16:00:00"), "beach-day/flip"],
  [picture(87, "Morning walk.jpg", "2026-10-27T09:15:00"), "lake-walk/flip"],
];
const SCENES = new Map(PICTURES.map(([item, drawn]) => [item.id, drawn]));
const item = (id: number) => PICTURES.find(([each]) => each.id === id)?.[0] as PictureItem;

/** Each face's square: its scene's region round it (scripts/readme-scenes.mjs, FACES). */
const SQUARES: Record<number, string> = {
  101: "picnic/region=0.1803,0.2876,0.2295,0.306", // Ana
  102: "birthday/region=0.3505,0.2588,0.189,0.252", // Cai, not named yet
  103: "portrait/region=0.2638,0.1403,0.4725,0.63", // Eli
  104: "beach-day/region=0.5335,0.3194,0.243,0.324", // Dev
  105: "picnic/region=0.422,0.2691,0.216,0.288", // Bea, hidden
  106: "birthday/region=0.7523,0.307,0.1755,0.234", // someone in one picture
  201: "picnic/region=0.1803,0.2876,0.2295,0.306",
  202: "picnic/region=0.422,0.2691,0.216,0.288",
  203: "picnic/region=0.6488,0.3306,0.2025,0.27",
};

const ANA = person(1, "Ana", 42);
const CAI = person(2, null, 18);
const ELI = person(3, "Eli", 11);
const DEV = person(4, "Dev", 6);
const BEA = person(5, "Bea", 9, { hidden: true });
const ONCE = person(6, "Fen", 1);
const PEOPLE = [ANA, CAI, ELI, DEV];

const READING = peopleState({ read: 2340, of: 18200, reading: true, people: 4, hidden: 1 });
const DONE = peopleState({ people: 4, hidden: 1, unshown: 37 });

const EVERYWHERE: Record<string, unknown> = {
  "/health": { status: "ok", version: "0.17.0", dataDir: "", schemaVersion: 17 },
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
  "POST /screens": [],
  "/search/state": searchState(),
  "/people/state": DONE,
  "/people": (_init: RequestInit | undefined, url: URL) =>
    url.searchParams.get("hidden") === "true"
      ? { people: [BEA], hidden: 1, unshown: 37 }
      : { people: PEOPLE, hidden: 1, unshown: 37 },
  "/people/1": ANA,
  "/people/2": CAI,
  "/people/5": BEA,
  "/people/6": ONCE,
  "/pictures": page(PICTURES.map(([each]) => each)),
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

function imageFor(url: URL): Response | undefined {
  const copy = url.pathname.match(/^\/pictures\/(\d+)\/(thumbnail|view|full)$/);
  if (copy) return scene(SCENES.get(Number(copy[1])) ?? "picnic");
  const square = url.pathname.match(/^\/faces\/(\d+)\/square$/);
  if (square) return scene(SQUARES[Number(square[1])] ?? "portrait");
  return undefined;
}

function engine(answers: Record<string, unknown> = {}) {
  const fetch = fakeEngine({ ...EVERYWHERE, ...answers });
  const answer = fetch.getMockImplementation();
  fetch.mockImplementation(async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    return (
      imageFor(url) ??
      (answer ? answer(input, init) : Response.json({ detail: "Not found" }, { status: 404 }))
    );
  });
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

/** Faces with their people, as a picture's page asks for them. */
function faces(
  list: Face[],
  unread: Partial<{ small: number; edge: number; turned: number }> = {},
) {
  return { state: "read", faces: list, small: 0, edge: 0, turned: 0, ...unread };
}

const PICNIC_FACES = faces(
  [
    face(201, { pictureId: 81, person: 1, name: "Ana", shown: true }),
    face(202, { pictureId: 81, person: 5, name: "Bea", hidden: true }),
    face(203, { pictureId: 81, person: 2, shown: true }),
  ],
  { small: 2 },
);

function picturePage(answers: Record<string, unknown> = {}) {
  engine({
    "/pictures/81": pictureDetails(item(81), { camera: null }),
    "/pictures/81/neighbours": { before: [], after: [item(82), item(83)] },
    "POST /pictures/81/plan": plan({ width: 4032, height: 3024, label: "", sides: "none" }),
    "/pictures/81/faces": PICNIC_FACES,
    ...answers,
  });
}

describe.runIf(SHOTS)("People's screens", () => {
  beforeEach(() => drawScenes());
  afterEach(() => {
    vi.unstubAllGlobals();
    shell.invoke.mockReset();
  });

  it("people-invitation", async () => {
    engine({
      "/people/state": peopleState({ on: false, answered: false, ready: false, faces: 0 }),
    });
    await measuredBoxes("people-invitation");
    draw("/library", "/library?people=1", <LibraryPage />);
    await screen.findByText("Find the people in your pictures");
    await settle();
    await dump("people-invitation");
  });

  it("people-models-coming", async () => {
    engine({
      "/people/state": peopleState({ ready: false, models: faceModels("downloading"), faces: 0 }),
      "/people": { people: [], hidden: 0, unshown: 0 },
    });
    await measuredBoxes("people-models-coming");
    draw("/library", "/library?people=1", <LibraryPage />);
    await screen.findByText(/Getting the face models/);
    await settle();
    await dump("people-models-coming");
  });

  it("people-models-failed", async () => {
    engine({
      "/people/state": peopleState({
        ready: false,
        models: faceModels("failed", "Mado couldn't reach GitHub: this PC looks to be offline."),
        faces: 0,
      }),
      "/people": { people: [], hidden: 0, unshown: 0 },
    });
    await measuredBoxes("people-models-failed");
    draw("/library", "/library?people=1", <LibraryPage />);
    await screen.findByText(/didn't download/);
    await settle();
    await dump("people-models-failed");
  });

  it("people", async () => {
    engine({ "/people/state": READING });
    await measuredBoxes("people");
    draw("/library", "/library?people=1", <LibraryPage />);
    await screen.findByText("Ana");
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Show them" }));
    await screen.findByText("Bea");
    await settle(600);
    await dump("people");
  });

  it("people-no-one-yet", async () => {
    engine({
      "/people/state": peopleState({ faces: 14, people: 0 }),
      "/people": { people: [], hidden: 0, unshown: 14 },
    });
    await measuredBoxes("people-no-one-yet");
    draw("/library", "/library?people=1", <LibraryPage />);
    await screen.findByText("No one is in three pictures yet");
    await settle();
    await dump("people-no-one-yet");
  });

  it("people-off", async () => {
    engine({ "/people/state": peopleState({ on: false }) });
    await measuredBoxes("people-off");
    draw("/library", "/library?people=1", <LibraryPage />);
    await screen.findByText("People is off");
    await settle();
    await dump("people-off");
  });

  it("person", async () => {
    engine();
    await measuredBoxes("person");
    draw("/library", "/library?person=1", <LibraryPage />);
    await screen.findByRole("heading", { name: "Ana" });
    await settle();
    fireEvent.click(screen.getByRole("checkbox", { name: "Tick Lake walk" }));
    await settle(300);
    await dump("person");
  });

  it("person-add-a-name", async () => {
    engine();
    await measuredBoxes("person-add-a-name");
    draw("/library", "/library?person=2", <LibraryPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Add a name" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Their name" }), {
      target: { value: "E" },
    });
    await settle();
    await dump("person-add-a-name");
  });

  it("person-same-name", async () => {
    engine();
    await measuredBoxes("person-same-name");
    draw("/library", "/library?person=2", <LibraryPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Add a name" }));
    const field = screen.getByRole("textbox", { name: "Their name" });
    fireEvent.change(field, { target: { value: "ana" } });
    fireEvent.keyDown(field, { key: "Enter" });
    await screen.findByText("Someone is called Ana already");
    await settle();
    await dump("person-same-name");
  });

  it("person-same-person", async () => {
    engine();
    await measuredBoxes("person-same-person");
    draw("/library", "/library?person=2", <LibraryPage />);
    fireEvent.pointerDown(await screen.findByRole("button", { name: "More for this person" }), {
      button: 0,
      ctrlKey: false,
    });
    fireEvent.click(await screen.findByRole("menuitem", { name: "The same person as…" }));
    await screen.findByText("Who else is this person?");
    await settle();
    await dump("person-same-person");
  });

  it("person-hidden", async () => {
    engine({ "/pictures": page([item(81), item(85)]) });
    await measuredBoxes("person-hidden");
    draw("/library", "/library?person=5", <LibraryPage />);
    await screen.findByText(/You hid Bea/);
    await settle();
    await dump("person-hidden");
  });

  it("person-one-picture", async () => {
    engine({ "/pictures": page([item(84)]) });
    await measuredBoxes("person-one-picture");
    draw("/library", "/library?person=6", <LibraryPage />);
    await screen.findByRole("heading", { name: "Fen" });
    await settle();
    await dump("person-one-picture");
  });

  it("person-no-pictures-now", async () => {
    engine({ "/pictures": page([]), "/people/6": { ...ONCE, pictures: 0, face: null } });
    await measuredBoxes("person-no-pictures-now");
    draw("/library", "/library?person=6", <LibraryPage />);
    await screen.findByText("No pictures of Fen now");
    await settle();
    await dump("person-no-pictures-now");
  });

  it("person-gone", async () => {
    engine({
      "/people/9": () =>
        Response.json({ detail: "That person isn't there any more." }, { status: 404 }),
    });
    await measuredBoxes("person-gone");
    draw("/library", "/library?person=9", <LibraryPage />);
    await screen.findByRole("heading", { name: "That person isn't there any more" });
    await settle();
    await dump("person-gone");
  });

  it("person-off", async () => {
    engine({ "/people/state": peopleState({ on: false, people: 4, hidden: 1 }) });
    await measuredBoxes("person-off");
    draw("/library", "/library?person=1", <LibraryPage />);
    await screen.findByRole("heading", { name: "People is off" });
    await settle();
    await dump("person-off");
  });

  it("picture-people", async () => {
    picturePage();
    await measuredBoxes("picture-people");
    draw("/library/pictures/:id", "/library/pictures/81?person=1", <PicturePage />);
    await screen.findByRole("list", { name: "Who's in it" });
    await settle();
    await dump("picture-people");
  });

  it("picture-people-name", async () => {
    picturePage();
    await measuredBoxes("picture-people-name");
    draw("/library/pictures/:id", "/library/pictures/81?person=1", <PicturePage />);
    const list = await screen.findByRole("list", { name: "Who's in it" });
    await settle();
    fireEvent.click(list.querySelectorAll("button")[1] as HTMLElement);
    const field = await screen.findByRole("textbox", { name: "Their name" });
    fireEvent.change(field, { target: { value: "E" } });
    await settle(600);
    await dump("picture-people-name");
  });

  it("picture-people-not", async () => {
    picturePage();
    await measuredBoxes("picture-people-not");
    draw("/library/pictures/:id", "/library/pictures/81?person=1", <PicturePage />);
    fireEvent.click(await screen.findByRole("button", { name: /^Ana/ }));
    await screen.findByRole("button", { name: "Not Ana" });
    await settle(600);
    await dump("picture-people-not");
  });

  it("picture-people-crowd", async () => {
    const crowd = Array.from({ length: 13 }, (_, at) =>
      face(300 + at, {
        pictureId: 84,
        ...(at === 0 ? { person: 1, name: "Ana", shown: true } : {}),
        ...(at === 1 ? { person: 3, name: "Eli", shown: true } : {}),
      }),
    );
    engine({
      "/pictures/84": pictureDetails(item(84), { camera: null }),
      "/pictures/84/neighbours": { before: [item(83)], after: [item(85)] },
      "POST /pictures/84/plan": plan({ width: 4032, height: 3024, label: "", sides: "none" }),
      "/pictures/84/faces": faces(crowd, { small: 9, edge: 2, turned: 1 }),
    });
    await measuredBoxes("picture-people-crowd");
    draw("/library/pictures/:id", "/library/pictures/84", <PicturePage />);
    await screen.findByRole("list", { name: "Who's in it" });
    await settle();
    await dump("picture-people-crowd");
  });

  it("search-person", async () => {
    engine({
      "/search": searchResults(
        "beach",
        [
          { kind: "described", pictures: [hit(item(82), { score: 0.8 }), hit(item(86))], total: 2 },
          { kind: "name", pictures: [hit(item(86))], total: 1 },
        ],
        { people: [{ id: 1, name: "Ana" }] },
      ),
    });
    await measuredBoxes("search-person");
    draw("/library", "/library?q=Ana%20beach", <LibraryPage />);
    await screen.findByText(/Only pictures with Ana/);
    await settle();
    await dump("search-person");
  });

  it("settings-people", async () => {
    engine({ "/people/state": READING });
    await measuredBoxes("settings-people");
    draw("/settings/:section", "/settings/general", <SettingsPage />);
    const panel = await screen.findByRole("region", { name: "People" });
    await settle();
    // Only the page scrolls: the panels above it are left out, so it shows in the shot.
    for (const above of ["General", "Saving", "Many at once", "Search"])
      screen.getByRole("region", { name: above }).remove();
    panel.scrollIntoView?.();
    await dump("settings-people");
  });

  it("settings-people-forget", async () => {
    engine();
    await measuredBoxes("settings-people-forget");
    draw("/settings/:section", "/settings/general", <SettingsPage />);
    await screen.findByRole("region", { name: "People" });
    await settle();
    for (const above of ["General", "Saving", "Many at once", "Search"])
      screen.getByRole("region", { name: above }).remove();
    fireEvent.click(screen.getByRole("button", { name: "Forget the faces…" }));
    await screen.findByText("Forget every face?");
    await settle(600);
    await dump("settings-people-forget");
  });

  it("settings-people-forgot", async () => {
    let forgotten = false;
    engine({
      "/people/state": () =>
        forgotten ? peopleState({ on: false, faces: 0, people: 0, read: 0, of: 18200 }) : DONE,
      "POST /people/forget": () => {
        forgotten = true;
        return {
          faces: 1240,
          people: 5,
          named: 4,
          notes: [
            "The records set aside as damaged on 2 November wouldn't open, so whatever faces it holds are still in it.",
          ],
        };
      },
    });
    await measuredBoxes("settings-people-forgot");
    draw("/settings/:section", "/settings/general", <SettingsPage />);
    await screen.findByRole("region", { name: "People" });
    await settle();
    for (const above of ["General", "Saving", "Many at once", "Search"])
      screen.getByRole("region", { name: above }).remove();
    fireEvent.click(screen.getByRole("button", { name: "Forget the faces…" }));
    const card = await screen.findByRole("dialog", { name: "Forget every face?" });
    fireEvent.click(within(card).getByRole("button", { name: "Forget the faces" }));
    await screen.findByText(/Forgot 1,240 faces and 5 people/);
    await settle(600);
    await dump("settings-people-forgot");
  });
});
