import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fakeEngine, READY } from "@/test/engine";
import {
  askAgain,
  EngineProvider,
  type Recipe,
  useEngineQuery,
  useKeepingUp,
  useNewest,
  usePlan,
} from "./engine";
import { useWindowFocus } from "./focus";

type Focused = (event: { payload: boolean }) => void;
const shell = vi.hoisted(() => ({ invoke: vi.fn(), focused: [] as Focused[] }));

vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: async () => () => {} }));
vi.mock("@tauri-apps/api/window", () => ({
  getCurrentWindow: () => ({
    onFocusChanged: async (handler: Focused) => {
      shell.focused.push(handler);
      return () => {};
    },
  }),
}));

const RECIPE = { size: { size: "tv-8k" } } as unknown as Recipe;

function asked(fetch: ReturnType<typeof fakeEngine>, path: string): number {
  return fetch.mock.calls.filter(([input]) => new URL(String(input)).pathname === path).length;
}

/** A window showing a picture's page (its details, and the plan its tools work out), with Home's
 * newest pictures behind it. */
function Window() {
  useKeepingUp();
  useWindowFocus();
  useEngineQuery("/library");
  useNewest();
  useEngineQuery("/pictures/7");
  usePlan(7, RECIPE);
  return null;
}

/** Two pictures' pages, saying how each one's asking stands. */
function TwoPages({ seen }: { seen: Record<string, string> }) {
  const gone = useEngineQuery("/pictures/9");
  const there = useEngineQuery("/pictures/10");
  seen.gone = gone.status;
  seen.there = there.status;
  return null;
}

function shown() {
  shell.invoke.mockResolvedValue(READY);
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <EngineProvider>
        <Window />
      </EngineProvider>
    </QueryClientProvider>,
  );
}

describe("Keeping up with what changes on disk", () => {
  beforeEach(() => {
    shell.focused.length = 0;
  });

  it("asks every screen again within a second of the engine seeing a change", async () => {
    let count = 4;
    const fetch = fakeEngine({
      "/changed": () => ({ count }),
      "/library": { folders: 1 },
      "/pictures/7": { id: 7 },
      "/pictures/newest": [],
      "POST /pictures/7/plan": { label: "TV 8K" },
    });
    shown();
    await waitFor(() => expect(asked(fetch, "/changed")).toBeGreaterThan(0));
    await waitFor(() => expect(asked(fetch, "/pictures/7/plan")).toBe(1));
    expect(asked(fetch, "/library")).toBe(1);

    count = 5; // a picture renamed in File Explorer, say

    await waitFor(() => expect(asked(fetch, "/library")).toBe(2), { timeout: 3000 });
    expect(asked(fetch, "/pictures/7")).toBe(2);
    expect(asked(fetch, "/pictures/newest")).toBe(2);
    // What's worked out for its tools follows the picture's version, not every change.
    expect(asked(fetch, "/pictures/7/plan")).toBe(1);
  });

  it("asks the screen shown again as the window gets the focus", async () => {
    const fetch = fakeEngine({
      "/changed": { count: 1 },
      "/library": { folders: 1 },
      "/pictures/7": { id: 7 },
      "/pictures/newest": [],
      "POST /pictures/7/plan": { label: "TV 8K" },
    });
    shown();
    await waitFor(() => expect(asked(fetch, "/library")).toBe(1));
    await waitFor(() => expect(shell.focused.length).toBe(1));

    act(() => shell.focused[0]?.({ payload: false })); // away, to File Explorer
    expect(asked(fetch, "/library")).toBe(1);
    act(() => shell.focused[0]?.({ payload: true })); // and back

    await waitFor(() => expect(asked(fetch, "/library")).toBe(2));
    expect(asked(fetch, "/pictures/7")).toBe(2);
  });

  it("takes the engine's no for an answer at once, and asks again when it didn't answer", async () => {
    let answered = false;
    const fetch = fakeEngine({
      "/pictures/9": () =>
        Response.json({ detail: "That picture isn't in your library any more." }, { status: 404 }),
      "/pictures/10": () => {
        if (!answered) {
          answered = true;
          throw new TypeError("Failed to fetch"); // the engine busy restarting, say
        }
        return { id: 10 };
      },
    });
    shell.invoke.mockResolvedValue(READY);
    const seen: Record<string, string> = {};
    render(
      // As the app has it.
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: askAgain } } })}
      >
        <EngineProvider>
          <TwoPages seen={seen} />
        </EngineProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => expect(seen.gone).toBe("error"), { timeout: 500 });
    expect(asked(fetch, "/pictures/9")).toBe(1);
    await waitFor(() => expect(seen.there).toBe("success"), { timeout: 2500 });
  });

  it("keeps asking for the change count while File Explorer has the focus", async () => {
    const fetch = fakeEngine({
      "/changed": { count: 1 },
      "/library": { folders: 1 },
      "/pictures/7": { id: 7 },
      "/pictures/newest": [],
      "POST /pictures/7/plan": { label: "TV 8K" },
    });
    shown();
    await waitFor(() => expect(shell.focused.length).toBe(1));

    act(() => shell.focused[0]?.({ payload: false })); // File Explorer beside Mado has the focus
    const before = asked(fetch, "/changed");

    await waitFor(() => expect(asked(fetch, "/changed")).toBeGreaterThan(before + 1), {
      timeout: 3500,
    });
  });
});
