import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { EngineProvider, type PictureDetails } from "@/lib/engine";
import {
  caption,
  captionModel,
  fakeEngine,
  outsidePicture,
  picture,
  pictureDetails,
  READY,
} from "@/test/engine";
import { CaptionLine, MADOS } from "./caption";

const shell = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));

const SAIL = pictureDetails(picture(7, "Little sail.jpg", "2026-11-14T16:05:00"));

async function draw(shown: PictureDetails = SAIL) {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queries}>
      <EngineProvider>
        <MemoryRouter>
          <button type="button">Elsewhere</button>
          <CaptionLine key={shown.id} picture={shown} />
        </MemoryRouter>
      </EngineProvider>
    </QueryClientProvider>,
  );
  await act(async () => {}); // the engine is ready, as the shell says
}

describe("CaptionLine", () => {
  beforeEach(() => {
    shell.invoke.mockImplementation(async (command: string) =>
      command === "engine_status" ? READY : undefined,
    );
  });

  it("shows Mado's caption on one line, says it's Mado's guess, and the whole of it on hover", async () => {
    fakeEngine({ "/pictures/7/caption": caption() });
    await draw();

    const line = await screen.findByRole("button", {
      name: `Edit the caption: A sailboat floating on a calm sea at dusk. (${MADOS})`,
    });
    expect(line).toHaveAttribute("title", "A sailboat floating on a calm sea at dusk.");
    expect(line.className).toContain("truncate");
    // Said once to a screen reader, in the caption's own name.
    expect(screen.getByText(`· ${MADOS}`)).toHaveAttribute("aria-hidden", "true");
  });

  it("doesn't say the owner's own words are a guess", async () => {
    fakeEngine({
      "/pictures/7/caption": caption({ text: "Grandma's boat", by: "you", mado: "A boat." }),
    });
    await draw();

    await screen.findByRole("button", { name: /Grandma's boat/ });
    expect(screen.queryByText(`· ${MADOS}`)).not.toBeInTheDocument();
  });

  it("edits it in place: Enter keeps the owner's words", async () => {
    const kept: unknown[] = [];
    fakeEngine({
      "/pictures/7/caption": caption(),
      "PUT /pictures/7/caption": (init: RequestInit | undefined) => {
        kept.push(JSON.parse(String(init?.body)));
        return caption({ text: "Our boat at dusk", by: "you" });
      },
    });
    await draw();

    fireEvent.click(await screen.findByRole("button", { name: /Edit the caption/ }));
    const field = screen.getByRole("textbox", { name: "Caption" });
    expect(field).toHaveValue("A sailboat floating on a calm sea at dusk.");
    expect(field).toHaveFocus();
    expect(screen.getByText("Enter keeps it · Esc leaves it as it was")).toBeInTheDocument();
    fireEvent.change(field, { target: { value: "  Our boat   at dusk " } });
    fireEvent.keyDown(field, { key: "Enter" });

    await waitFor(() => expect(kept).toEqual([{ text: "Our boat at dusk" }]));
    await waitFor(() =>
      expect(screen.queryByRole("textbox", { name: "Caption" })).not.toBeInTheDocument(),
    );
    // The line shows what was kept at once, and the keyboard is back on it.
    const line = screen.getByRole("button", { name: "Edit the caption: Our boat at dusk" });
    await waitFor(() => expect(line).toHaveFocus());
  });

  it("says why a keep failed, keeps the words, and gives the field its focus back", async () => {
    fakeEngine({
      "/pictures/7/caption": caption(),
      "PUT /pictures/7/caption": () =>
        Response.json({ detail: "A caption can be 500 letters long at most." }, { status: 422 }),
    });
    await draw();

    fireEvent.click(await screen.findByRole("button", { name: /Edit the caption/ }));
    const field = screen.getByRole("textbox", { name: "Caption" });
    fireEvent.change(field, { target: { value: "Our boat" } });
    fireEvent.keyDown(field, { key: "Enter" });

    expect(await screen.findByRole("alert")).toHaveTextContent("500 letters");
    expect(field).toHaveValue("Our boat");
    await waitFor(() => expect(field).toHaveFocus());
  });

  it("leaves it as it was on Escape, keeping nothing", async () => {
    const fetch = fakeEngine({ "/pictures/7/caption": caption() });
    await draw();

    fireEvent.click(await screen.findByRole("button", { name: /Edit the caption/ }));
    const field = screen.getByRole("textbox", { name: "Caption" });
    fireEvent.change(field, { target: { value: "Something else" } });
    fireEvent.keyDown(field, { key: "Escape" });

    expect(screen.queryByRole("textbox", { name: "Caption" })).not.toBeInTheDocument();
    expect(fetch.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(false);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Edit the caption/ })).toHaveFocus(),
    );
  });

  it("keeps the owner's words when they leave the field", async () => {
    const kept: unknown[] = [];
    fakeEngine({
      "/pictures/7/caption": caption(),
      "PUT /pictures/7/caption": (init: RequestInit | undefined) => {
        kept.push(JSON.parse(String(init?.body)));
        return caption({ text: "Dusk", by: "you" });
      },
    });
    await draw();

    fireEvent.click(await screen.findByRole("button", { name: /Edit the caption/ }));
    const field = screen.getByRole("textbox", { name: "Caption" });
    fireEvent.change(field, { target: { value: "Dusk" } });
    fireEvent.blur(field, { relatedTarget: screen.getByRole("button", { name: "Elsewhere" }) });

    await waitFor(() => expect(kept).toEqual([{ text: "Dusk" }]));
  });

  it("keeps the owner's words when the focus leaves from Mado's caption beside the field", async () => {
    const kept: unknown[] = [];
    fakeEngine({
      "/pictures/7/caption": caption({ text: "Grandma's boat", by: "you", mado: "A boat." }),
      "PUT /pictures/7/caption": (init: RequestInit | undefined) => {
        kept.push(JSON.parse(String(init?.body)));
        return caption({ text: "Grandpa's boat", by: "you", mado: "A boat." });
      },
    });
    await draw();

    fireEvent.click(await screen.findByRole("button", { name: /Grandma's boat/ }));
    const field = screen.getByRole("textbox", { name: "Caption" });
    fireEvent.change(field, { target: { value: "Grandpa's boat" } });
    const mados = screen.getByRole("button", { name: "Mado's caption" });
    fireEvent.blur(field, { relatedTarget: mados }); // Tab: on to Mado's caption, kept open
    expect(kept).toEqual([]);
    fireEvent.blur(mados, { relatedTarget: screen.getByRole("button", { name: "Elsewhere" }) });

    await waitFor(() => expect(kept).toEqual([{ text: "Grandpa's boat" }]));
  });

  it("puts Mado's caption back in the field for the owner to keep", async () => {
    const kept: unknown[] = [];
    fakeEngine({
      "/pictures/7/caption": caption({ text: "Grandma's boat", by: "you", mado: "A boat." }),
      "PUT /pictures/7/caption": (init: RequestInit | undefined) => {
        kept.push(JSON.parse(String(init?.body)));
        return caption({ text: "A boat." });
      },
    });
    await draw();

    fireEvent.click(await screen.findByRole("button", { name: /Grandma's boat/ }));
    const field = screen.getByRole("textbox", { name: "Caption" });
    expect(field).toHaveValue("Grandma's boat");
    fireEvent.click(screen.getByRole("button", { name: "Mado's caption" }));
    expect(field).toHaveValue("A boat.");
    fireEvent.keyDown(field, { key: "Enter" });

    await waitFor(() => expect(kept).toEqual([{ text: "A boat." }]));
  });

  it("says when the owner's words were written before the picture changed", async () => {
    const asked: string[] = [];
    fakeEngine({
      "/pictures/7/caption": caption({ text: "Grandma's boat", by: "you", changed: true }),
      "POST /pictures/7/caption/still-right": () => {
        asked.push("still right");
        return caption({ text: "Grandma's boat", by: "you" });
      },
    });
    await draw();

    expect(await screen.findByText("You wrote this before the picture changed.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Still right" }));
    await waitFor(() => expect(asked).toEqual(["still right"]));
  });

  it("says why Still right didn't keep", async () => {
    fakeEngine({
      "/pictures/7/caption": caption({ text: "Grandma's boat", by: "you", changed: true }),
      "POST /pictures/7/caption/still-right": () =>
        Response.json({ detail: "That picture isn't there any more." }, { status: 404 }),
    });
    await draw();

    fireEvent.click(await screen.findByRole("button", { name: "Still right" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "That picture isn't there any more.",
    );
  });

  it("says when its caption couldn't be got", async () => {
    fakeEngine({
      "/pictures/7/caption": () =>
        Response.json({ detail: "Mado's records couldn't be read just now." }, { status: 503 }),
    });
    await draw();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Mado couldn't get its caption: Mado's records couldn't be read just now.",
    );
  });

  it("says while Mado writes it", async () => {
    fakeEngine({ "/pictures/7/caption": caption({ text: null, mado: null, state: "writing" }) });
    await draw();

    expect(await screen.findByText("Mado is writing its caption…")).toBeVisible();
  });

  it("goes on when reading was paused, and the line moves on", async () => {
    let state: "paused" | "writing" = "paused";
    const asked: string[] = [];
    fakeEngine({
      "/pictures/7/caption": () => caption({ text: null, mado: null, state }),
      "POST /search/resume": () => {
        asked.push("resume");
        state = "writing";
        return {};
      },
    });
    await draw();

    fireEvent.click(await screen.findByRole("button", { name: "Go on" }));

    await waitFor(() => expect(asked).toEqual(["resume"]));
    expect(await screen.findByText("Mado is writing its caption…")).toBeVisible();
  });

  it("says why Go on didn't go on", async () => {
    fakeEngine({
      "/pictures/7/caption": caption({ text: null, mado: null, state: "paused" }),
      "POST /search/resume": () =>
        Response.json({ detail: "Mado's records couldn't be written just now." }, { status: 503 }),
    });
    await draw();

    fireEvent.click(await screen.findByRole("button", { name: "Go on" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Mado's records couldn't be written just now.",
    );
  });

  it("tries the caption writer again when it couldn't run, and the line moves on", async () => {
    let state: "problem" | "writing" = "problem";
    fakeEngine({
      "/pictures/7/caption": () =>
        caption({
          text: null,
          mado: null,
          state,
          said: state === "problem" ? "It ran out of memory." : null,
        }),
      "POST /search/resume": () => {
        state = "writing";
        return {};
      },
    });
    await draw();

    expect(await screen.findByRole("alert")).toHaveTextContent("It ran out of memory.");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByText("Mado is writing its caption…")).toBeVisible();
  });

  it("says captions are off and where, and lets the owner write one", async () => {
    fakeEngine({ "/pictures/7/caption": caption({ text: null, mado: null, state: "off" }) });
    await draw();

    expect(await screen.findByText(/Mado's captions are off in/)).toBeVisible();
    expect(screen.getByRole("link", { name: "Settings › General" })).toHaveAttribute(
      "href",
      "/settings/general",
    );
    fireEvent.click(screen.getByRole("button", { name: "Write one" }));
    expect(screen.getByRole("textbox", { name: "Caption" })).toHaveValue("");
  });

  it("asks for the model when it isn't here, and says how far it's got", async () => {
    let state = captionModel({ state: "missing", done: 0 });
    const asked: string[] = [];
    fakeEngine({
      "/pictures/7/caption": () =>
        caption({ text: null, mado: null, state: "model", model: state }),
      "POST /pictures/7/caption/write": () => {
        asked.push("write");
        state = captionModel({ state: "downloading", done: 120_000_000 });
        return caption({ text: null, mado: null, state: "model", model: state });
      },
    });
    await draw();

    expect(
      await screen.findByText(/once its caption writer is here/, { exact: false }),
    ).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Get it" }));

    await waitFor(() => expect(asked).toEqual(["write"]));
    expect(await screen.findByText(/Getting Mado's caption writer/)).toBeVisible();
    // Its state is said as it changes, not its numbers at every step.
    expect(screen.getByText("120 MB").closest("[aria-live]")).toHaveAttribute("aria-live", "off");
    expect(screen.getByRole("status")).toHaveTextContent(/Getting Mado's caption writer/);
  });

  it("offers to describe a picture from outside the library, or to write one", async () => {
    const asked: string[] = [];
    fakeEngine({
      "/pictures/42/caption": caption({ text: null, mado: null, state: "outside" }),
      "POST /pictures/42/caption/write": () => {
        asked.push("write");
        return caption({ text: "A wooden pier at dawn." });
      },
    });
    await draw(outsidePicture());

    const describe = await screen.findByRole("button", { name: "Describe it" });
    expect(screen.getByRole("button", { name: "Write one" })).toBeInTheDocument();
    fireEvent.click(describe);
    await waitFor(() => expect(asked).toEqual(["write"]));
    expect(
      await screen.findByRole("button", {
        name: `Edit the caption: A wooden pier at dawn. (${MADOS})`,
      }),
    ).toBeVisible();
  });

  it("gets the model first for a picture from outside the library, then describes it", async () => {
    let model = captionModel({ state: "missing", done: 0 });
    let written = false;
    const asked: string[] = [];
    fakeEngine({
      "/pictures/42/caption": () =>
        written
          ? caption({ text: "A wooden pier at dawn." })
          : caption({
              text: null,
              mado: null,
              state: model.state === "ready" ? "writing" : "model",
              model,
            }),
      "POST /pictures/42/caption/write": () => {
        asked.push("write");
        model = captionModel({ state: "downloading", done: 40_000_000 });
        return caption({ text: null, mado: null, state: "model", model });
      },
    });
    await draw(outsidePicture());

    expect(
      await screen.findByText(/Mado can describe it once its caption writer is here/),
    ).toBeVisible();
    // the size and its brackets never split across two lines
    expect(screen.getByText("265 MB").closest(".whitespace-nowrap")).toHaveTextContent("(265 MB).");
    expect(screen.getByRole("button", { name: "Write one" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Get it" }));

    await waitFor(() => expect(asked).toEqual(["write"]));
    expect(await screen.findByText(/Getting Mado's caption writer/)).toBeVisible();
    model = captionModel(); // it came
    expect(await screen.findByText("Mado is describing it…", {}, { timeout: 3000 })).toBeVisible();
    written = true;
    expect(
      await screen.findByRole(
        "button",
        { name: `Edit the caption: A wooden pier at dawn. (${MADOS})` },
        { timeout: 3000 },
      ),
    ).toBeVisible();
  });

  it("says a picture is too small to read, and lets the owner write one", async () => {
    fakeEngine({ "/pictures/7/caption": caption({ text: null, mado: null, state: "small" }) });
    await draw();

    expect(await screen.findByText("Too small for Mado to say what it shows.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Write one" }));
    expect(screen.getByRole("textbox", { name: "Caption" })).toHaveValue("");
  });

  it("shows nothing for a picture that won't have one", async () => {
    fakeEngine({ "/pictures/7/caption": caption({ text: null, mado: null, state: "none" }) });
    await draw();
    await act(async () => {});

    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Edit the caption|Write/ }),
    ).not.toBeInTheDocument();
  });

  it("shows a caption without editing it on a picture waiting in a quarantine", async () => {
    fakeEngine({ "/pictures/7/caption": caption() });
    await draw({ ...SAIL, aside: true });

    expect(await screen.findByText("A sailboat floating on a calm sea at dusk.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Edit the caption/ })).not.toBeInTheDocument();
  });
});
