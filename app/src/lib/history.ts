import { useCallback, useEffect, useMemo, useReducer, useRef } from "react";

/**
 * Undo before applying: the history of a page's choices, which every page with choices to undo
 * uses (a picture's page, Many at once, a recipe, the review of duplicates and bursts), so a page
 * that comes later gets undo by using it. It holds what the page's choices are, one snapshot a
 * step: a choice made is a step, Undo goes back one and Redo forward one, and a new choice after
 * an undo lets the steps undone go. It never touches a file or the engine itself: what's applied
 * (a Save, a batch in the queue, pictures set aside) has its own way back, History's Put back.
 *
 * What's one step: everything a page changes in one go (one click's handler, the same moment)
 * is one step; and a drag or a held key is one step, not one per pixel or repeat: changes with the
 * same `merge` key join the step still open till the pointer or the key comes up (or the window
 * loses the focus). Typing in a text field joins one step till the field is left.
 */

/** A step: what it did, in words for its buttons ("Warm film at 60%"); the `merge` key that later
 * changes of a drag join it by; and where it was made (a picture page's tab), so a page can show
 * that place again when it's undone. */
export interface Step {
  label: string;
  merge?: string;
  where?: string;
}

/** What a change between two snapshots is, in words, and the key a drag's changes share. */
export interface Described {
  label: string;
  merge?: string;
}

/** How a choice is made: its words, when the page knows them better than `describe` (Start
 * again); its merge key (null: never joins another, as a result that arrives on its own); where. */
export interface How {
  label?: string;
  merge?: string | null;
  where?: string;
}

/** The most steps a page keeps: past it, the oldest is let go first. */
export const MOST_STEPS = 100;

interface Entry<T> {
  state: T;
  /** The step that made this snapshot; null for where the history starts. */
  step: Step | null;
  /** Its words are the page's own (Start again), not said from what changed. */
  named?: boolean;
}

/** A page's history: the snapshots before the one shown (`past`), the one shown, and those
 * undone (`future`), with the step still open to join. */
export interface Book<T> {
  past: Entry<T>[];
  present: Entry<T>;
  future: Entry<T>[];
  /** The step still open: changes in the same moment (`tick`) join it, and so do those with its
   * merge key while the pointer or key is still `held`. */
  open: { tick: number; merge: string | null; held: boolean; named: string | null } | null;
}

type Next<T> = T | ((was: T) => T);

export type Action<T> =
  | {
      kind: "set";
      next: Next<T>;
      how: How;
      tick: number;
      /** A pointer or a key is down (or a text field is being typed in) as it's made: a drag's
       * change, which the next changes of the drag join. */
      held: boolean;
      describe: (before: T, after: T) => Described;
      same: (a: T, b: T) => boolean;
      limit: number;
    }
  | { kind: "quietly"; next: Next<T>; same: (a: T, b: T) => boolean }
  | {
      kind: "rewrite";
      each: (state: T) => T;
      same: (a: T, b: T) => boolean;
      describe: (before: T, after: T) => Described;
    }
  | { kind: "reset"; state: T }
  | { kind: "undo" }
  | { kind: "redo" }
  | { kind: "close" };

/** A history starting at `state`, with nothing to undo or redo. */
export function begin<T>(state: T): Book<T> {
  return { past: [], present: { state, step: null }, future: [], open: null };
}

const resolve = <T>(next: Next<T>, was: T): T =>
  typeof next === "function" ? (next as (was: T) => T)(was) : next;

/** The history after an action: pure, so it can be tested and run twice. */
export function written<T>(book: Book<T>, action: Action<T>): Book<T> {
  switch (action.kind) {
    case "set": {
      const was = book.present.state;
      const next = resolve(action.next, was);
      if (action.same(was, next)) return book;
      const asked = action.how.merge;
      const open = book.open;
      const before = book.past.at(-1);
      if (open !== null && before && book.present.step !== null) {
        // The same moment always joins; a drag's change joins while the pointer's still down.
        const merge = asked === null ? null : (asked ?? action.describe(was, next).merge ?? null);
        if (open.tick === action.tick || (open.held && merge !== null && merge === open.merge)) {
          if (action.same(before.state, next)) {
            // Back where the step began: the step goes, as if never made.
            return { ...book, past: book.past.slice(0, -1), present: before, open: null };
          }
          // Words the page gave the step stay its words; else they say the whole step.
          const named = action.how.label ?? open.named;
          const step: Step = {
            ...book.present.step,
            label: named ?? action.describe(before.state, next).label,
          };
          return {
            ...book,
            present: { state: next, step, ...(named !== null ? { named: true } : {}) },
            open: { ...open, tick: action.tick, named },
          };
        }
      }
      const said = action.describe(was, next);
      const merge = asked === null ? undefined : (asked ?? said.merge);
      const step: Step = {
        label: action.how.label ?? said.label,
        ...(merge !== undefined ? { merge } : {}),
        ...(action.how.where !== undefined ? { where: action.how.where } : {}),
      };
      const past = [...book.past, book.present];
      return {
        past: past.length > action.limit ? past.slice(past.length - action.limit) : past,
        present: { state: next, step, ...(action.how.label !== undefined ? { named: true } : {}) },
        future: [],
        open: {
          tick: action.tick,
          merge: merge ?? null,
          held: action.held,
          named: action.how.label ?? null,
        },
      };
    }
    case "quietly": {
      const next = resolve(action.next, book.present.state);
      if (Object.is(next, book.present.state)) return book;
      const before = book.past.at(-1);
      if (before && action.same(before.state, next)) {
        // The step shown does nothing now (a look that changes nothing, taken out as its card
        // closes): it goes.
        return { ...book, past: book.past.slice(0, -1), present: before, open: null };
      }
      // Its words stay: what Undo takes back is still the owner's choice.
      return { ...book, present: { ...book.present, state: next } };
    }
    case "rewrite":
      return rewritten(book, action);
    case "reset":
      return begin(action.state);
    case "undo": {
      const back = book.past.at(-1);
      if (!back) return book;
      return {
        past: book.past.slice(0, -1),
        present: back,
        future: [book.present, ...book.future],
        open: null,
      };
    }
    case "redo": {
      const on = book.future[0];
      if (!on) return book;
      return {
        past: [...book.past, book.present],
        present: on,
        future: book.future.slice(1),
        open: null,
      };
    }
    case "close":
      return book.open?.held ? { ...book, open: { ...book.open, held: false } } : book;
  }
}

/** Every snapshot changed alike (what can't come back taken out of each), and the steps that
 * do nothing now let go: the one shown stays the one shown, or the one before it when it went. A
 * step whose snapshot, or the one before it, changed is said again from what it now changes. */
function rewritten<T>(
  book: Book<T>,
  { each, same, describe }: Extract<Action<T>, { kind: "rewrite" }>,
): Book<T> {
  const all = [...book.past, book.present, ...book.future];
  const states = all.map((entry) => each(entry.state));
  // Nothing to take out: the history stays as it is, a drag under way going on.
  if (states.every((state, index) => Object.is(state, all[index]?.state))) return book;
  const at = book.past.length;
  const kept: Entry<T>[] = [];
  let present = 0;
  let changed = false; // the snapshot kept last changed
  all.forEach((entry, index) => {
    const state = states[index] as T;
    const moved = !Object.is(state, entry.state);
    const last = kept.at(-1);
    if (last && same(last.state, state)) {
      if (index === at) present = kept.length - 1;
      changed = changed || moved;
      return;
    }
    const step =
      last && entry.step && !entry.named && (moved || changed)
        ? { ...entry.step, label: describe(last.state, state).label }
        : entry.step;
    kept.push({ ...entry, state, step });
    changed = moved;
    if (index === at) present = kept.length - 1;
  });
  return {
    past: kept.slice(0, present),
    present: kept[present] as Entry<T>,
    future: kept.slice(present + 1),
    open: null,
  };
}

/** Two snapshots the same: field by field, each the same object or the same as JSON. */
export function sameShape<T>(a: T, b: T): boolean {
  if (Object.is(a, b)) return true;
  if (typeof a !== "object" || typeof b !== "object" || a === null || b === null) {
    return JSON.stringify(a) === JSON.stringify(b);
  }
  const one = a as Record<string, unknown>;
  const other = b as Record<string, unknown>;
  const keys = new Set([...Object.keys(one), ...Object.keys(other)]);
  for (const key of keys) {
    if (Object.is(one[key], other[key])) continue;
    if (JSON.stringify(one[key]) !== JSON.stringify(other[key])) return false;
  }
  return true;
}

// The moment a change is made: changes in one click's handler share it.
let moment = 0;
let counting = false;
function now(): number {
  if (!counting) {
    counting = true;
    queueMicrotask(() => {
      moment += 1;
      counting = false;
    });
  }
  return moment;
}

/** What Undo and Redo need of a history: the buttons and the keys take this. */
export interface Undoable {
  canUndo: boolean;
  canRedo: boolean;
  /** What Undo would take back, in words; null with nothing to undo. */
  undoLabel: string | null;
  redoLabel: string | null;
  undo: () => void;
  redo: () => void;
}

export interface History<T> extends Undoable {
  /** The choices as they are now. */
  value: T;
  /** A choice made: a step of its own, or part of the one still open. */
  set: (next: Next<T>, how?: How) => void;
  /** A change that isn't the owner's choice (a part's outline drawn again, a tab left): the
   * snapshot shown changes, with no step (the step shown keeps its words); a step it leaves doing
   * nothing goes. */
  quietly: (next: Next<T>) => void;
  /** Every snapshot changed alike: what can't come back (edits for a version that's gone, a look
   * deleted) taken out of each, and the steps left doing nothing let go. */
  rewrite: (each: (state: T) => T) => void;
  /** A fresh start at `state`, with nothing to undo or redo. */
  reset: (state: T) => void;
  /** Undo and Redo, saying which step moved (null for none), so a page can show where it was
   * made. */
  undone: () => Step | null;
  redone: () => Step | null;
}

/**
 * A page's history of its choices, starting at `initial`. `describe` says a change in words (and
 * the key its drag's changes join by); `same` says two snapshots are the same (by default, field
 * by field), so a change that changes nothing isn't a step.
 */
export function useHistory<T>(
  initial: T | (() => T),
  options: {
    describe: (before: T, after: T) => Described;
    same?: (a: T, b: T) => boolean;
    limit?: number;
  },
): History<T> {
  const [book, dispatch] = useReducer(
    written as (book: Book<T>, action: Action<T>) => Book<T>,
    initial,
    (first) => begin(typeof first === "function" ? (first as () => T)() : first),
  );
  const latest = useRef(book);
  latest.current = book;
  const told = useRef(options);
  told.current = options;

  // Whether a pointer or a key is down: a change made then is a drag's (or a held key's), which
  // the drag's next changes join. A drag, a held key or typing ends: the step it made is closed,
  // and the next is its own. (Closing what isn't open changes nothing, so React draws nothing.)
  const down = useRef({ pointer: false, key: false });
  useEffect(() => {
    const close = () => dispatch({ kind: "close" });
    const pointerDown = () => {
      down.current.pointer = true;
    };
    const pointerUp = () => {
      down.current.pointer = false;
      close();
    };
    const keyDown = () => {
      down.current.key = true;
    };
    const keyUp = (event: KeyboardEvent) => {
      down.current.key = false;
      if (!typing(event.target)) close();
    };
    const away = () => {
      down.current = { pointer: false, key: false };
      close();
    };
    window.addEventListener("pointerdown", pointerDown, true);
    window.addEventListener("pointerup", pointerUp, true);
    window.addEventListener("pointercancel", pointerUp, true);
    window.addEventListener("keydown", keyDown, true);
    window.addEventListener("keyup", keyUp, true);
    window.addEventListener("focusout", close, true);
    window.addEventListener("blur", away);
    return () => {
      window.removeEventListener("pointerdown", pointerDown, true);
      window.removeEventListener("pointerup", pointerUp, true);
      window.removeEventListener("pointercancel", pointerUp, true);
      window.removeEventListener("keydown", keyDown, true);
      window.removeEventListener("keyup", keyUp, true);
      window.removeEventListener("focusout", close, true);
      window.removeEventListener("blur", away);
    };
  }, []);

  const set = useCallback((next: Next<T>, how: How = {}) => {
    const { describe, same = sameShape, limit = MOST_STEPS } = told.current;
    const held = down.current.pointer || down.current.key || typing(document.activeElement ?? null);
    dispatch({ kind: "set", next, how, tick: now(), held, describe, same, limit });
  }, []);
  const quietly = useCallback(
    (next: Next<T>) => dispatch({ kind: "quietly", next, same: told.current.same ?? sameShape }),
    [],
  );
  const rewrite = useCallback(
    (each: (state: T) => T) =>
      dispatch({
        kind: "rewrite",
        each,
        same: told.current.same ?? sameShape,
        describe: told.current.describe,
      }),
    [],
  );
  const reset = useCallback((state: T) => dispatch({ kind: "reset", state }), []);
  const undone = useCallback(() => {
    const { past, present } = latest.current;
    if (!past.length) return null;
    dispatch({ kind: "undo" });
    return present.step;
  }, []);
  const redone = useCallback(() => {
    const on = latest.current.future[0];
    if (!on) return null;
    dispatch({ kind: "redo" });
    return on.step;
  }, []);

  return useMemo(
    () => ({
      value: book.present.state,
      set,
      quietly,
      rewrite,
      reset,
      undone,
      redone,
      undo: () => void undone(),
      redo: () => void redone(),
      canUndo: book.past.length > 0,
      canRedo: book.future.length > 0,
      undoLabel: book.past.length ? (book.present.step?.label ?? null) : null,
      redoLabel: book.future[0]?.step?.label ?? null,
    }),
    [book, set, quietly, rewrite, reset, undone, redone],
  );
}

/** A text field, which keeps its own Ctrl+Z, and whose typing is one step till it's left. */
export function typing(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  if (target instanceof HTMLTextAreaElement) return true;
  if (target instanceof HTMLSelectElement) return false;
  if (!(target instanceof HTMLInputElement)) return false;
  return !NOT_TEXT.has(target.type);
}

/** Inputs that aren't typed in: Ctrl+Z on one is the page's. */
const NOT_TEXT = new Set([
  "checkbox",
  "radio",
  "range",
  "button",
  "submit",
  "reset",
  "color",
  "file",
  "image",
  "hidden",
]);
