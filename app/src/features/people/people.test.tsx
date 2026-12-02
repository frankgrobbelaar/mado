import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { StrictMode } from "react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LibraryPage } from "@/features/library/library-page";
import { PeoplePanel } from "@/features/settings/people-panel";
import { EngineProvider } from "@/lib/engine";
import {
  FOLDERS,
  face,
  faceModels,
  fakeEngine,
  hit,
  LIBRARY,
  page,
  peopleState,
  person,
  picture,
  READY,
  scanDone,
  searchResults,
} from "@/test/engine";
import { PicturePeople, unreadWords } from "./picture-people";

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));

vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));

function Address() {
  const location = useLocation();
  return <p data-testid="address">{`${location.pathname}${location.search}`}</p>;
}

function show(at: string, element = <LibraryPage />) {
  shell.invoke.mockImplementation(async (command: string) =>
    command === "engine_status" ? READY : undefined,
  );
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <StrictMode>
      <QueryClientProvider client={queries}>
        <EngineProvider>
          <MemoryRouter initialEntries={[at]}>
            <Routes>
              <Route path="/library" element={element} />
              <Route path="/library/pictures/:id" element={element} />
              <Route path="/settings/general" element={element} />
            </Routes>
            <Address />
          </MemoryRouter>
        </EngineProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
  return queries;
}

/** What the page knows of an engine address, once it has asked. */
function known(queries: QueryClient, path: string) {
  return queries.getQueryData(["engine", READY.state === "ready" ? READY.url : null, path]);
}

/** A refusal, as the engine sends one: its status and its sentence. */
function refusal(status: number, detail: string) {
  return () => Response.json({ detail }, { status });
}

const ANA = person(1, "Ana", 24);
const SOMEONE = person(2, null, 9);
const BEA = person(3, "Bea", 4, { hidden: true });
const PICTURES = [picture(11, "Beach.jpg", "2026-11-14T10:00:00")];

/** The Library with people in it, answering what each page asks. */
function library(answers: Record<string, unknown> = {}) {
  return fakeEngine({
    "/folders": FOLDERS,
    "/library": LIBRARY,
    "/scan": scanDone(),
    "/pictures": page(PICTURES),
    "/people/state": peopleState(),
    "/people": (_init: RequestInit | undefined, url: URL) =>
      url.searchParams.get("hidden") === "true"
        ? { people: [BEA], hidden: 1, unshown: 0 }
        : { people: [ANA, SOMEONE], hidden: 1, unshown: 37 },
    "/people/1": ANA,
    "/people/2": SOMEONE,
    "/people/3": BEA,
    ...answers,
  });
}

/** What was sent: each request's method, path and body. */
function sent(fetch: ReturnType<typeof fakeEngine>) {
  return fetch.mock.calls.map(([input, init]) => {
    const url = new URL(String(input));
    return {
      method: init?.method ?? "GET",
      path: url.pathname,
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
    };
  });
}

beforeEach(() => {
  vi.stubGlobal("IntersectionObserver", undefined);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("the People place", () => {
  it("invites the owner first, saying plainly what Mado does and that it stays on this PC", async () => {
    const fetch = library({
      "/people/state": peopleState({ on: false, answered: false, ready: false, faces: 0 }),
      "PUT /people/state": peopleState(),
    });
    show("/library?people=1");
    expect(
      await screen.findByRole("heading", { name: "Find the people in your pictures" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/no face, picture or name ever leaves it/)).toBeInTheDocument();
    expect(screen.getByText(/never guesses who anyone is/)).toBeInTheDocument();
    expect(screen.getByText("38.9 MB")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Find people" }));
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "PUT",
        path: "/people/state",
        body: { on: true },
      }),
    );
    // Nothing about people was asked before the owner said yes.
    expect(sent(fetch).some((each) => each.path === "/people")).toBe(false);
  });

  it("turned off, says it keeps what it found and offers to turn it back on", async () => {
    library({ "/people/state": peopleState({ on: false }) });
    show("/library?people=1");
    expect(await screen.findByRole("heading", { name: "People is off" })).toBeInTheDocument();
    expect(screen.getByText(/keeps the faces it found and the names you gave/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Turn people back on" })).toBeInTheDocument();
  });

  it("says the face models are coming, and offers Try again when they didn't", async () => {
    const fetch = library({
      "/people/state": peopleState({
        ready: false,
        models: faceModels("failed", "Mado couldn't reach GitHub."),
      }),
      "POST /people/again": peopleState(),
      "/people": { people: [], hidden: 0, unshown: 0 },
    });
    show("/library?people=1");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The face models didn't download: Mado couldn't reach GitHub.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "POST",
        path: "/people/again",
        body: undefined,
      }),
    );
  });

  it("shows each person round with their name or Add a name, most pictures first", async () => {
    library();
    show("/library?people=1");
    const ana = await screen.findByRole("link", { name: /Ana/ });
    expect(ana).toHaveAttribute("href", "/library?person=1");
    expect(within(ana).getByText("24 pictures")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Add a name/ })).toHaveAttribute(
      "href",
      "/library?person=2",
    );
    // One-off faces in crowds are said, not shown.
    expect(screen.getByText(/seen in fewer than three pictures aren't shown/)).toBeInTheDocument();
    // The People row in the folder tree is lit.
    expect(screen.getByRole("link", { name: /^People/, current: "page" })).toBeInTheDocument();
  });

  it("shows the people the owner hid only on asking", async () => {
    library();
    show("/library?people=1");
    await screen.findByRole("link", { name: /Ana/ });
    expect(screen.queryByRole("link", { name: /Bea/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show them" }));
    expect(await screen.findByRole("link", { name: /Bea/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Hide the list" }));
    expect(screen.queryByRole("link", { name: /Bea/ })).not.toBeInTheDocument();
  });

  it("shows round shapes while the people load", async () => {
    library({ "/people": () => new Promise(() => {}) });
    show("/library?people=1");
    expect(await screen.findByText("Found and kept on this PC")).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Loading people" })).toBeInTheDocument();
  });

  it("says so when trying the models again doesn't work", async () => {
    library({
      "/people/state": peopleState({
        ready: false,
        models: faceModels("failed", "Mado couldn't reach GitHub."),
      }),
      "POST /people/again": refusal(500, "The engine couldn't start the download."),
      "/people": { people: [], hidden: 0, unshown: 0 },
    });
    show("/library?people=1");
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(
      await screen.findByText(/Trying again didn't work: The engine couldn't start the download./),
    ).toBeInTheDocument();
  });

  it("says people is off on a person's pictures too, with the way back on", async () => {
    library({ "/people/state": peopleState({ on: false }) });
    show("/library?person=1");
    expect(await screen.findByRole("heading", { name: "People is off" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Turn people back on" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Ana" })).not.toBeInTheDocument();
  });

  it("says a person isn't there any more, with the way back to People", async () => {
    library({ "/people/9": refusal(404, "That person isn't there any more.") });
    show("/library?person=9");
    expect(
      await screen.findByRole("heading", { name: "That person isn't there any more" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Show everyone" })).toHaveAttribute(
      "href",
      "/library?people=1",
    );
  });

  it("says when no one is in three pictures yet", async () => {
    library({
      "/people/state": peopleState({ faces: 12, people: 0 }),
      "/people": { people: [], hidden: 0, unshown: 12 },
    });
    show("/library?people=1");
    expect(
      await screen.findByRole("heading", { name: "No one is in three pictures yet" }),
    ).toBeInTheDocument();
  });

  it("says how far reading for faces has got", async () => {
    library({ "/people/state": peopleState({ read: 2340, of: 18200, reading: true }) });
    show("/library?people=1");
    expect(await screen.findByText(/pictures for faces so far/)).toHaveTextContent(
      "Read 2,340 of 18,200 pictures for faces so far.",
    );
  });
});

describe("a person's pictures", () => {
  it("names a person in place, from the keyboard, and goes back to Rename", async () => {
    let now = SOMEONE;
    const fetch = library({
      "/people/2": () => now,
      "PUT /people/2/name": () => {
        now = { ...SOMEONE, name: "Cai" };
        return now;
      },
    });
    show("/library?person=2");
    fireEvent.click(await screen.findByRole("button", { name: "Add a name" }));
    const field = screen.getByRole("textbox", { name: "Their name" });
    expect(field).toHaveFocus();
    fireEvent.change(field, { target: { value: "  Cai " } });
    fireEvent.keyDown(field, { key: "Enter" });
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "PUT",
        path: "/people/2/name",
        body: { name: "Cai" },
      }),
    );
    expect(await screen.findByRole("heading", { name: "Cai" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "Rename Cai" })).toHaveFocus());
  });

  it("keeps a name with Keep, and leaves it as it was with Cancel", async () => {
    const fetch = library({ "PUT /people/2/name": { ...SOMEONE, name: "Cai" } });
    show("/library?person=2");
    fireEvent.click(await screen.findByRole("button", { name: "Add a name" }));
    expect(screen.getByRole("button", { name: "Keep" })).toBeDisabled(); // nothing typed yet
    fireEvent.change(screen.getByRole("textbox", { name: "Their name" }), {
      target: { value: "Cai" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("textbox", { name: "Their name" })).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "Add a name" })).toHaveFocus());
    expect(sent(fetch).some((each) => each.method === "PUT")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Add a name" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Their name" }), {
      target: { value: "Cai" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Keep" }));
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "PUT",
        path: "/people/2/name",
        body: { name: "Cai" },
      }),
    );
  });

  it("offers the owner's names for people not hidden, saying they're the owner's", async () => {
    library();
    show("/library?person=2");
    fireEvent.click(await screen.findByRole("button", { name: "Add a name" }));
    const field = screen.getByRole("textbox", { name: "Their name" });
    fireEvent.change(field, { target: { value: "b" } });
    expect(screen.queryByRole("button", { name: "Bea" })).not.toBeInTheDocument(); // hidden
    fireEvent.change(field, { target: { value: "a" } });
    expect(await screen.findByRole("button", { name: "Ana" })).toBeInTheDocument();
    expect(field).toHaveAccessibleDescription("Names you gave:");
  });

  it("says so when a name can't be kept", async () => {
    library({ "PUT /people/2/name": refusal(422, "A name is 60 letters at most.") });
    show("/library?person=2");
    fireEvent.click(await screen.findByRole("button", { name: "Add a name" }));
    const field = screen.getByRole("textbox", { name: "Their name" });
    fireEvent.change(field, { target: { value: "Cai" } });
    fireEvent.keyDown(field, { key: "Enter" });
    expect(await screen.findByRole("alert")).toHaveTextContent("A name is 60 letters at most.");
    expect(screen.getByRole("textbox", { name: "Their name" })).toHaveValue("Cai"); // to change
  });

  it("offers to join someone who has the name typed already", async () => {
    const fetch = library({ "POST /people/1/join": ANA });
    show("/library?person=2");
    fireEvent.click(await screen.findByRole("button", { name: "Add a name" }));
    const field = screen.getByRole("textbox", { name: "Their name" });
    fireEvent.change(field, { target: { value: "ana" } });
    fireEvent.keyDown(field, { key: "Enter" });
    const card = await screen.findByRole("dialog", { name: "Someone is called Ana already" });
    fireEvent.click(within(card).getByRole("button", { name: "The same person" }));
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "POST",
        path: "/people/1/join",
        body: { other: 2 },
      }),
    );
    await waitFor(() => expect(screen.getByTestId("address")).toHaveTextContent("?person=1"));
    expect(sent(fetch).some((each) => each.path === "/people/2/name")).toBe(false);
    // The card it came from is gone: the focus starts on the name of the one person now.
    await waitFor(() => expect(screen.getByRole("heading", { name: "Ana" })).toHaveFocus());
  });

  it("keeps the name typed when they're not the same person, to type another", async () => {
    const fetch = library();
    show("/library?person=2");
    fireEvent.click(await screen.findByRole("button", { name: "Add a name" }));
    const field = screen.getByRole("textbox", { name: "Their name" });
    fireEvent.change(field, { target: { value: "ana" } });
    fireEvent.keyDown(field, { key: "Enter" });
    const card = await screen.findByRole("dialog", { name: "Someone is called Ana already" });
    fireEvent.click(within(card).getByRole("button", { name: "Not the same" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getByRole("textbox", { name: "Their name" })).toHaveValue("ana");
    await waitFor(() => expect(screen.getByRole("textbox", { name: "Their name" })).toHaveFocus());
    expect(sent(fetch).some((each) => each.method !== "GET")).toBe(false);
  });

  it("asks afresh who has a name the window didn't know of, and offers them as the same", async () => {
    const ELI = person(5, "Eli", 3);
    let asked = 0;
    const fetch = library({
      "/people": (_init: RequestInit | undefined, url: URL) => {
        if (url.searchParams.get("hidden") === "true") return { people: [], hidden: 0, unshown: 0 };
        asked += 1;
        // Eli was named elsewhere a moment ago: the first answer hadn't him.
        return {
          people: asked === 1 ? [ANA, SOMEONE] : [ANA, ELI, SOMEONE],
          hidden: 0,
          unshown: 0,
        };
      },
      "PUT /people/2/name": refusal(409, "Someone else is called Eli already."),
      "POST /people/5/join": ELI,
      "/people/5": ELI,
    });
    show("/library?person=2");
    fireEvent.click(await screen.findByRole("button", { name: "Add a name" }));
    const field = screen.getByRole("textbox", { name: "Their name" });
    fireEvent.change(field, { target: { value: "Eli" } });
    fireEvent.keyDown(field, { key: "Enter" });
    const card = await screen.findByRole("dialog", { name: "Someone is called Eli already" });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "The same person" }));
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "POST",
        path: "/people/5/join",
        body: { other: 2 },
      }),
    );
  });

  it("says who has a name when they're in no picture now, as the engine words it", async () => {
    library({ "PUT /people/2/name": refusal(409, "Someone else is called Cai already.") });
    show("/library?person=2");
    fireEvent.click(await screen.findByRole("button", { name: "Add a name" }));
    const field = screen.getByRole("textbox", { name: "Their name" });
    fireEvent.change(field, { target: { value: "Cai" } });
    fireEvent.keyDown(field, { key: "Enter" });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Someone else is called Cai already.",
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("joins someone picked as the same person", async () => {
    const fetch = library({ "POST /people/1/join": ANA });
    show("/library?person=2");
    fireEvent.pointerDown(await screen.findByRole("button", { name: "More for this person" }), {
      button: 0,
      ctrlKey: false,
    });
    fireEvent.click(await screen.findByRole("menuitem", { name: "The same person as…" }));
    const card = await screen.findByRole("dialog", { name: "Who else is this person?" });
    // Honest about what happens: the name of the one picked, and hidden if either is.
    expect(card).toHaveAccessibleDescription(
      "Their pictures join, as one person with the name of the one you pick. Hidden if either of them is.",
    );
    fireEvent.click(within(card).getByRole("button", { name: /Ana/ }));
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "POST",
        path: "/people/1/join",
        body: { other: 2 },
      }),
    );
  });

  it("says a named person keeps their name only when the one picked has none", async () => {
    library();
    show("/library?person=1");
    fireEvent.pointerDown(await screen.findByRole("button", { name: "More for Ana" }), {
      button: 0,
      ctrlKey: false,
    });
    fireEvent.click(await screen.findByRole("menuitem", { name: "The same person as…" }));
    const card = await screen.findByRole("dialog", { name: "Who else is Ana?" });
    expect(card).toHaveAccessibleDescription(
      "Their pictures join, as one person with the name of the one you pick (or Ana, when they have none). Hidden if either of them is.",
    );
  });

  it("says so when joining two people doesn't work", async () => {
    library({ "POST /people/1/join": refusal(404, "That person isn't there any more.") });
    show("/library?person=2");
    fireEvent.pointerDown(await screen.findByRole("button", { name: "More for this person" }), {
      button: 0,
      ctrlKey: false,
    });
    fireEvent.click(await screen.findByRole("menuitem", { name: "The same person as…" }));
    const card = await screen.findByRole("dialog", { name: "Who else is this person?" });
    fireEvent.click(within(card).getByRole("button", { name: /Ana/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That person isn't there any more.");
    expect(screen.getByTestId("address")).toHaveTextContent("?person=2");
  });

  it("hides a person, and says so with the way to show them again", async () => {
    let now = ANA;
    const fetch = library({
      "/people/1": () => now,
      "PUT /people/1/hidden": (init: RequestInit | undefined) => {
        now = { ...ANA, hidden: JSON.parse(String(init?.body)).hidden };
        return now;
      },
    });
    show("/library?person=1");
    fireEvent.pointerDown(await screen.findByRole("button", { name: "More for Ana" }), {
      button: 0,
      ctrlKey: false,
    });
    fireEvent.click(await screen.findByRole("menuitem", { name: "Hide Ana" }));
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "PUT",
        path: "/people/1/hidden",
        body: { hidden: true },
      }),
    );
    expect(await screen.findByText(/You hid Ana/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show them again" }));
    await waitFor(() => expect(screen.queryByText(/You hid Ana/)).not.toBeInTheDocument());
  });

  it("says a hidden person is hidden", async () => {
    library();
    show("/library?person=3");
    expect(await screen.findByText(/You hid Bea/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show them again" })).toBeInTheDocument();
  });

  it("takes the ticked pictures out as not them, the focus going to their name", async () => {
    const fetch = library({ "POST /people/1/not": { faces: 1, person: ANA } });
    show("/library?person=1");
    fireEvent.click(await screen.findByRole("checkbox", { name: "Tick Beach" }));
    fireEvent.click(screen.getByRole("button", { name: "Not Ana" }));
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "POST",
        path: "/people/1/not",
        body: { pictures: [11] },
      }),
    );
    await waitFor(() => expect(screen.getByRole("heading", { name: "Ana" })).toHaveFocus());
  });

  it("goes to People once the last of a person's pictures is said not to be them", async () => {
    library({ "POST /people/1/not": { faces: 1, person: null } });
    show("/library?person=1");
    fireEvent.click(await screen.findByRole("checkbox", { name: "Tick Beach" }));
    fireEvent.click(screen.getByRole("button", { name: "Not Ana" }));
    await waitFor(() =>
      expect(screen.getByTestId("address")).toHaveTextContent("/library?people=1"),
    );
  });

  it("says so when the ticked pictures can't be taken out", async () => {
    library({ "POST /people/1/not": refusal(500, "Mado's records are busy.") });
    show("/library?person=1");
    fireEvent.click(await screen.findByRole("checkbox", { name: "Tick Beach" }));
    fireEvent.click(screen.getByRole("button", { name: "Not Ana" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Mado's records are busy.");
    expect(screen.getByRole("checkbox", { name: "Tick Beach" })).toBeChecked(); // still ticked
  });

  it("asks the engine for that person's pictures only", async () => {
    const fetch = library();
    show("/library?person=1");
    await screen.findByRole("checkbox", { name: "Tick Beach" });
    const asked = fetch.mock.calls.map(([input]) => new URL(String(input)));
    expect(
      asked.some((url) => url.pathname === "/pictures" && url.searchParams.get("person") === "1"),
    ).toBe(true);
  });
});

describe("who's in a picture", () => {
  const FACES = {
    state: "read",
    faces: [
      face(21, { person: 1, name: "Ana", shown: true }),
      face(22, { person: 2, shown: true }),
      face(23),
      face(24, { person: 3, name: "Bea", hidden: true }),
    ],
    small: 2,
    edge: 0,
    turned: 1,
  };

  function picturePeople(answers: Record<string, unknown> = {}) {
    const fetch = library({ "/pictures/1/faces": FACES, ...answers });
    show("/library/pictures/1", <PicturePeople id={1} />);
    return fetch;
  }

  it("names each face, leaves out the people hidden and counts those too hard to tell", async () => {
    picturePeople();
    const list = await screen.findByRole("list", { name: "Who's in it" });
    expect(within(list).getByRole("button", { name: /^Ana/ })).toBeInTheDocument();
    expect(within(list).getAllByRole("button", { name: /add a name/i })).toHaveLength(2);
    // Faces not named yet are told apart by their number.
    expect(
      within(list).getByRole("button", { name: "Face 1, not named yet: add a name" }),
    ).toBeInTheDocument();
    expect(
      within(list).getByRole("button", { name: "Face 2, not named yet: add a name" }),
    ).toBeInTheDocument();
    expect(within(list).queryByText("Bea")).not.toBeInTheDocument();
    expect(list).toHaveTextContent(
      "3 faces too small or turned away: Mado can't tell who they are.",
    );
  });

  it("says nothing while people is off", async () => {
    const fetch = library({ "/people/state": peopleState({ on: false }) });
    const queries = show("/library/pictures/1", <PicturePeople id={1} />);
    // Once the page knows people is off, not merely that it asked.
    await waitFor(() => expect(known(queries, "/people/state")).toBeDefined());
    expect(screen.queryByRole("list", { name: "Who's in it" })).not.toBeInTheDocument();
    expect(sent(fetch).some((each) => each.path === "/pictures/1/faces")).toBe(false);
  });

  it("names a face on its own", async () => {
    const fetch = picturePeople({ "PUT /faces/23/name": person(4, "Dev", 1) });
    const list = await screen.findByRole("list", { name: "Who's in it" });
    fireEvent.click(within(list).getAllByRole("button", { name: /add a name/i })[1] as HTMLElement);
    const card = await screen.findByRole("dialog", { name: "Who is this?" });
    const field = within(card).getByRole("textbox", { name: "Their name" });
    // The card takes the focus as it opens, as every card does, not its field.
    await waitFor(() => expect(card).toHaveFocus());
    // A face on its own has nothing more to say of it: no foot, only Keep and Cancel.
    expect(
      within(card)
        .getAllByRole("button")
        .map((each) => each.getAttribute("aria-label") ?? each.textContent),
    ).toEqual(["Close", "Keep", "Cancel"]);
    fireEvent.change(field, { target: { value: "Dev" } });
    fireEvent.keyDown(field, { key: "Enter" });
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "PUT",
        path: "/faces/23/name",
        body: { name: "Dev" },
      }),
    );
  });

  it("says inside the card when a face can't be named", async () => {
    picturePeople({ "PUT /faces/23/name": refusal(422, "That's Ana. Say they're not Ana first.") });
    const list = await screen.findByRole("list", { name: "Who's in it" });
    fireEvent.click(within(list).getAllByRole("button", { name: /add a name/i })[1] as HTMLElement);
    const card = await screen.findByRole("dialog", { name: "Who is this?" });
    const field = within(card).getByRole("textbox", { name: "Their name" });
    fireEvent.change(field, { target: { value: "Dev" } });
    fireEvent.keyDown(field, { key: "Enter" });
    expect(await within(card).findByRole("alert")).toHaveTextContent(
      "That's Ana. Say they're not Ana first.",
    );
  });

  it("offers the owner's own names, and asks before joining someone not named yet to them", async () => {
    const fetch = picturePeople({ "PUT /faces/22/name": ANA });
    const list = await screen.findByRole("list", { name: "Who's in it" });
    fireEvent.click(within(list).getAllByRole("button", { name: /add a name/i })[0] as HTMLElement);
    const field = await screen.findByRole("textbox", { name: "Their name" });
    fireEvent.change(field, { target: { value: "b" } });
    expect(screen.queryByRole("button", { name: "Bea" })).not.toBeInTheDocument(); // hidden
    fireEvent.change(field, { target: { value: "an" } });
    fireEvent.click(await screen.findByRole("button", { name: "Ana" }));
    const card = await screen.findByRole("dialog", { name: "Someone is called Ana already" });
    fireEvent.click(within(card).getByRole("button", { name: "The same person" }));
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "PUT",
        path: "/faces/22/name",
        body: { name: "Ana" },
      }),
    );
  });

  it("says a face isn't Ana", async () => {
    const fetch = picturePeople({ "POST /faces/21/not": { faces: 1, person: ANA } });
    const list = await screen.findByRole("list", { name: "Who's in it" });
    fireEvent.click(within(list).getByRole("button", { name: /^Ana/ }));
    expect(await screen.findByRole("link", { name: "Ana's pictures" })).toHaveAttribute(
      "href",
      "/library?person=1",
    );
    fireEvent.click(screen.getByRole("button", { name: "Not Ana" }));
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "POST",
        path: "/faces/21/not",
        body: undefined,
      }),
    );
  });

  it("shows a crowd's first faces and the rest on asking", async () => {
    const crowd = Array.from({ length: 14 }, (_, at) => face(40 + at));
    picturePeople({ "/pictures/1/faces": { ...FACES, faces: crowd, small: 0, turned: 0 } });
    const list = await screen.findByRole("list", { name: "Who's in it" });
    expect(within(list).getAllByRole("button", { name: /add a name/i })).toHaveLength(10);
    fireEvent.click(within(list).getByRole("button", { name: "and 4 more" }));
    const all = within(list).getAllByRole("button", { name: /add a name/i });
    expect(all).toHaveLength(14);
    // "and 4 more" gone, the focus goes on to the first of them.
    await waitFor(() => expect(all[10]).toHaveFocus());
  });

  it("says faces it can't read in plain words", () => {
    expect(unreadWords(0, 0, 0)).toBeNull();
    expect(unreadWords(1, 0, 0)).toBe("A face too small: Mado can't tell who it is.");
    expect(unreadWords(0, 2, 0)).toBe("2 faces cut off by the edge: Mado can't tell who they are.");
    expect(unreadWords(1, 1, 1)).toBe(
      "3 faces too small, cut off by the edge or turned away: Mado can't tell who they are.",
    );
  });
});

describe("People in Settings", () => {
  it("shows its switch only once it knows whether people is on", async () => {
    let answer: (state: unknown) => void = () => {};
    library({ "/people/state": () => new Promise((resolve) => (answer = resolve)) });
    show("/settings/general", <PeoplePanel />);
    await waitFor(() => expect(screen.getByText("Forget the faces")).toBeInTheDocument());
    expect(screen.queryByRole("switch")).not.toBeInTheDocument();
    answer(peopleState());
    expect(
      await screen.findByRole("switch", { name: "Find people in your pictures" }),
    ).toBeChecked();
  });

  it("turns people off with one switch", async () => {
    const fetch = library({ "PUT /people/state": peopleState({ on: false }) });
    show("/settings/general", <PeoplePanel />);
    const turned = await screen.findByRole("switch", { name: "Find people in your pictures" });
    await waitFor(() => expect(turned).toBeChecked());
    fireEvent.click(turned);
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "PUT",
        path: "/people/state",
        body: { on: false },
      }),
    );
  });

  it("asks once before forgetting the faces, saying what goes and that the pictures stay", async () => {
    let done: (forgot: unknown) => void = () => {};
    const fetch = library({
      "POST /people/forget": () => new Promise((resolve) => (done = resolve)),
    });
    show("/settings/general", <PeoplePanel />);
    const asking = await screen.findByRole("button", { name: "Forget the faces…" });
    await waitFor(() => expect(asking).toBeEnabled());
    fireEvent.click(asking);
    const card = await screen.findByRole("dialog", { name: "Forget every face?" });
    expect(card).toHaveTextContent("1,240 faces");
    expect(card).toHaveTextContent("from its records and from its backups");
    expect(card).toHaveTextContent("Your pictures stay exactly as they are");
    fireEvent.click(within(card).getByRole("button", { name: "Forget the faces" }));
    await waitFor(() =>
      expect(sent(fetch)).toContainEqual({
        method: "POST",
        path: "/people/forget",
        body: undefined,
      }),
    );
    expect(await within(card).findByRole("button", { name: "Forgetting…" })).toBeDisabled();
    done({ faces: 1240, people: 3, named: 2, notes: [] });
    expect(await screen.findByText(/Forgot 1,240 faces and 3 people/)).toBeInTheDocument();
  });

  it("says what it couldn't forget, and why", async () => {
    const note =
      "The records set aside as damaged on 2 November wouldn't open, so whatever faces it holds are still in it.";
    library({ "POST /people/forget": { faces: 12, people: 1, named: 0, notes: [note] } });
    show("/settings/general", <PeoplePanel />);
    const asking = await screen.findByRole("button", { name: "Forget the faces…" });
    await waitFor(() => expect(asking).toBeEnabled());
    fireEvent.click(asking);
    const card = await screen.findByRole("dialog", { name: "Forget every face?" });
    fireEvent.click(within(card).getByRole("button", { name: "Forget the faces" }));
    expect(await screen.findByText(note)).toBeInTheDocument();
  });

  it("says inside its card when the faces couldn't be forgotten", async () => {
    library({ "POST /people/forget": refusal(500, "The disk couldn't be written.") });
    show("/settings/general", <PeoplePanel />);
    const asking = await screen.findByRole("button", { name: "Forget the faces…" });
    await waitFor(() => expect(asking).toBeEnabled());
    fireEvent.click(asking);
    const card = await screen.findByRole("dialog", { name: "Forget every face?" });
    fireEvent.click(within(card).getByRole("button", { name: "Forget the faces" }));
    expect(await within(card).findByRole("alert")).toHaveTextContent(
      "Mado couldn't forget them: The disk couldn't be written.",
    );
  });
});

describe("a person's name in a search", () => {
  it("shows the pictures they're in, and says other words find only theirs", async () => {
    const found = searchResults(
      "",
      [{ kind: "people", pictures: PICTURES.map((each) => hit(each)), total: 1 }],
      { people: [{ id: 1, name: "Ana" }] },
    );
    library({ "/search": found });
    show("/library?q=Ana");
    expect(await screen.findByRole("heading", { name: /Pictures of Ana/ })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Tick Beach" })).toBeInTheDocument();
  });

  it("says a search with other words looks only at the pictures of the people it names", async () => {
    const found = searchResults(
      "beach",
      [{ kind: "name", pictures: PICTURES.map((each) => hit(each)), total: 1 }],
      { people: [{ id: 1, name: "Ana" }] },
    );
    library({ "/search": found });
    show("/library?q=Ana%20beach");
    expect(
      await screen.findByText("Only pictures with Ana, by the name you gave."),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /“beach” in the name/ })).toBeInTheDocument();
  });
});
