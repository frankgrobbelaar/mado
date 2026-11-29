import { act, fireEvent, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  type Action,
  type Book,
  begin,
  type Described,
  MOST_STEPS,
  sameShape,
  typing,
  useHistory,
  written,
} from "./history";

interface Choice {
  look: string;
  strength: number;
}

const START: Choice = { look: "original", strength: 1 };

/** Words for a change, as a page says them: a drag of the strength shares its key. */
function say(before: Choice, after: Choice): Described {
  if (before.look !== after.look) return { label: after.look };
  return { label: `${after.look} at ${Math.round(after.strength * 100)}%`, merge: "strength" };
}

/** A choice made at a moment, as the hook sends it: while a pointer or key is down (`held`), as
 * a drag's are, or not, as a click's is (made once the pointer came up). */
function set(
  next: Partial<Choice>,
  tick: number,
  how: { merge?: string | null } = {},
  held = true,
) {
  return {
    kind: "set",
    next: (was: Choice) => ({ ...was, ...next }),
    how,
    tick,
    held,
    describe: say,
    same: sameShape,
    limit: MOST_STEPS,
  } as Action<Choice>;
}

function run(...actions: Action<Choice>[]): Book<Choice> {
  return actions.reduce(written, begin(START));
}

const close: Action<Choice> = { kind: "close" };

describe("A page's history", () => {
  it("makes each choice a step, undone and redone in turn, saying what it did", () => {
    const book = run(set({ look: "warm-film" }, 1), close, set({ strength: 0.6 }, 2), close);
    expect(book.present.state).toEqual({ look: "warm-film", strength: 0.6 });
    expect(book.present.step?.label).toBe("warm-film at 60%");

    const undone = written(book, { kind: "undo" });
    expect(undone.present.state).toEqual({ look: "warm-film", strength: 1 });
    expect(undone.future[0]?.step?.label).toBe("warm-film at 60%");

    const twice = written(undone, { kind: "undo" });
    expect(twice.present.state).toEqual(START);
    expect(twice.past).toHaveLength(0);
    expect(written(twice, { kind: "undo" })).toBe(twice); // nothing more to undo

    const redone = written(twice, { kind: "redo" });
    expect(redone.present.state).toEqual({ look: "warm-film", strength: 1 });
  });

  it("lets the steps undone go once a new choice is made", () => {
    const book = run(set({ look: "warm-film" }, 1), close, { kind: "undo" });
    expect(book.future).toHaveLength(1);
    const chosen = written(book, set({ look: "noir" }, 2));
    expect(chosen.future).toHaveLength(0);
    expect(written(chosen, { kind: "redo" })).toBe(chosen);
  });

  it("makes a drag one step, not one a pixel, and the next drag a step of its own", () => {
    const book = run(
      set({ look: "warm-film" }, 1),
      close,
      set({ strength: 0.9 }, 2),
      set({ strength: 0.8 }, 3),
      set({ strength: 0.6 }, 4),
      close,
      set({ strength: 0.4 }, 5),
      close,
    );
    expect(book.past).toHaveLength(3);
    expect(written(book, { kind: "undo" }).present.state.strength).toBe(0.6);
    expect(written(written(book, { kind: "undo" }), { kind: "undo" }).present.state.strength).toBe(
      1,
    );
  });

  it("never joins a change to a step made once the pointer was up, as a click's is", () => {
    // The crop point dropped where it was dragged, then nudged with a key: two steps.
    const book = run(set({ strength: 0.9 }, 1, {}, false), set({ strength: 0.8 }, 2));
    expect(book.past).toHaveLength(2);
  });

  it("joins everything made in the same moment into one step", () => {
    const book = run(set({ look: "warm-film" }, 1), set({ strength: 0.5 }, 1), close);
    expect(book.past).toHaveLength(1);
    expect(book.present.step?.label).toBe("warm-film");
  });

  it("never joins a change that comes on its own, as a result arriving", () => {
    const book = run(
      set({ strength: 0.9 }, 1, { merge: null }),
      set({ strength: 0.8 }, 2, { merge: null }),
    );
    expect(book.past).toHaveLength(2);
  });

  it("lets a drag go that ends where it began, and a change that changes nothing", () => {
    const book = run(set({ strength: 0.7 }, 1), set({ strength: 1 }, 2), close);
    expect(book.past).toHaveLength(0);
    expect(run(set({ strength: 1 }, 1)).past).toHaveLength(0);
  });

  it(`keeps the last ${MOST_STEPS} steps, letting the oldest go`, () => {
    const actions: Action<Choice>[] = [];
    for (let at = 1; at <= MOST_STEPS + 20; at += 1) {
      actions.push(set({ look: `look-${at}` }, at), close);
    }
    const book = run(...actions);
    expect(book.past).toHaveLength(MOST_STEPS);
    expect(book.past[0]?.state.look).toBe("look-20");
  });

  it("changes every snapshot alike, letting go of the steps that then do nothing", () => {
    const book = run(
      set({ look: "yours-3" }, 1),
      close,
      set({ strength: 0.5 }, 2),
      close,
      set({ look: "noir" }, 3),
      close,
      { kind: "undo" },
    );
    // yours-3 deleted: it can't come back, so each snapshot holding it has the original instead.
    const gone = written(book, {
      kind: "rewrite",
      each: (state) => (state.look === "yours-3" ? { ...state, look: "original" } : state),
      same: sameShape,
      describe: say,
    });
    expect(gone.present.state).toEqual({ look: "original", strength: 0.5 });
    expect(gone.past.map((entry) => entry.state)).toEqual([START]);
    expect(gone.future.map((entry) => entry.state.look)).toEqual(["noir"]);
    // Its words say what it changes now.
    expect(gone.present.step?.label).toBe("original at 50%");
    // Nothing to take out: the history stays as it was, a drag still under way going on.
    const open = run(set({ strength: 0.9 }, 1));
    const same = written(open, {
      kind: "rewrite",
      each: (state) => state,
      same: sameShape,
      describe: say,
    });
    expect(same).toBe(open);
  });

  it("changes the snapshot shown quietly, with no step, letting go of one left doing nothing", () => {
    const quietly = (next: Choice): Action<Choice> => ({ kind: "quietly", next, same: sameShape });
    const book = written(run(set({ look: "noir" }, 1)), quietly({ look: "noir", strength: 0.5 }));
    expect(book.present.state).toEqual({ look: "noir", strength: 0.5 });
    expect(book.past).toHaveLength(1);
    // What Undo takes back is still the owner's choice: its words stay.
    expect(book.present.step?.label).toBe("noir");
    const nothing = written(book, quietly(START));
    expect(nothing.present.state).toEqual(START);
    expect(nothing.past).toHaveLength(0);
  });

  it("starts afresh on reset", () => {
    const book = written(run(set({ look: "noir" }, 1)), {
      kind: "reset",
      state: { look: "sepia", strength: 1 },
    });
    expect(book).toEqual(begin({ look: "sepia", strength: 1 }));
  });
});

describe("useHistory", () => {
  it("ends a drag's step when the pointer comes up, but not typing's while the field is in use", async () => {
    const { result } = renderHook(() => useHistory(START, { describe: say }));
    const strength = (value: number) =>
      act(async () => result.current.set({ ...result.current.value, strength: value }));
    fireEvent.pointerDown(window);
    await strength(0.9);
    await strength(0.8);
    expect(result.current.undoLabel).toBe("original at 80%");
    fireEvent.pointerUp(window);
    const field = document.createElement("input");
    document.body.append(field);
    field.focus();
    await strength(0.7);
    fireEvent.keyDown(field, { key: "5" });
    fireEvent.keyUp(field, { key: "5" }); // typing: the step stays open
    await strength(0.6);
    field.blur(); // the field left: the step ends
    fireEvent.keyDown(document.body, { key: "ArrowLeft" });
    await strength(0.5);
    fireEvent.keyUp(document.body, { key: "ArrowLeft" });
    field.remove();

    await act(async () => result.current.undo());
    expect(result.current.value.strength).toBe(0.6);
    await act(async () => result.current.undo());
    expect(result.current.value.strength).toBe(0.8);
    await act(async () => result.current.undo());
    expect(result.current.value.strength).toBe(1);
    expect(result.current.canUndo).toBe(false);
    expect(result.current.redoLabel).toBe("original at 80%");
  });

  it("says which step moved, so a page can show where it was made", () => {
    const { result } = renderHook(() => useHistory(START, { describe: say }));
    act(() => result.current.set({ ...result.current.value, look: "noir" }, { where: "looks" }));
    let moved: ReturnType<typeof result.current.undone> = null;
    act(() => {
      moved = result.current.undone();
    });
    expect(moved).toEqual({ label: "noir", where: "looks" });
    act(() => {
      moved = result.current.redone();
    });
    expect(moved).toEqual({ label: "noir", where: "looks" });
  });

  it("tells a text field, which keeps its own Ctrl+Z, from a control that isn't typed in", () => {
    const field = document.createElement("input");
    const box = document.createElement("input");
    box.type = "checkbox";
    expect(typing(field)).toBe(true);
    expect(typing(document.createElement("textarea"))).toBe(true);
    expect(typing(box)).toBe(false);
    expect(typing(document.createElement("button"))).toBe(false);
  });
});
