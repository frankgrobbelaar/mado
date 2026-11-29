import { Trash2, X } from "lucide-react";
import {
  createContext,
  type ReactNode,
  use,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Button } from "@/components/ui/button";
import { type Change, useChange, useChangeUndo, useEngineChanged } from "@/lib/engine";
import { count, pictures } from "@/lib/format";

const SHOWN_FOR = 12_000; // milliseconds the note stays, longer while it's pointed at or focused

/** What hears once a deleting is over: the page that asked moves on. */
type Ended = (change: Change) => void;

interface Deleting {
  /** The deleting going on now, as it goes; null while none is. */
  running: Change | null;
  /** A deleting started: followed till it's over, then told of at the window's foot. */
  follow: (change: Change, ended?: Ended) => void;
  /** The deleting just over, for the note at the window's foot. */
  note: Change | null;
  dismiss: () => void;
}

const DeletingContext = createContext<Deleting>({
  running: null,
  follow: () => undefined,
  note: null,
  dismiss: () => undefined,
});

/** The deleting going on now, and following one just started. */
export function useDeleting(): Deleting {
  return use(DeletingContext);
}

/**
 * Deleting pictures, wherever it was asked from (a picture's page, the Library's ticks): the change
 * followed while it goes, whatever page is open, then told of at the window's foot (`DeletedNote`),
 * the page that asked hearing it's over. It wraps the whole window.
 */
export function DeletingProvider({ children }: { children: ReactNode }) {
  const [following, setFollowing] = useState<number | null>(null);
  const [note, setNote] = useState<Change | null>(null);
  const ended = useRef<Ended | null>(null);
  const change = useChange(following);
  const engineChanged = useEngineChanged();
  const live = change.data && change.data.id === following ? change.data : null;

  useEffect(() => {
    if (!live || live.state === "running") return;
    setFollowing(null);
    setNote(live);
    engineChanged();
    const then = ended.current;
    ended.current = null;
    then?.(live);
  }, [live, engineChanged]);

  const follow = useCallback((started: Change, then?: Ended) => {
    ended.current = then ?? null;
    setNote(null);
    setFollowing(started.id);
  }, []);
  const dismiss = useCallback(() => setNote(null), []);
  const value = useMemo(
    () => ({ running: following !== null ? live : null, follow, note, dismiss }),
    [following, live, follow, note, dismiss],
  );
  return <DeletingContext value={value}>{children}</DeletingContext>;
}

/**
 * A deleting just over, as a note at the window's foot: what went ("Deleted 3 pictures"), that they
 * wait in quarantine for 30 days, what stayed and why, and Undo, which puts them all back. It goes
 * after a few seconds, longer while it's pointed at or focused, and when it's dismissed.
 */
export function DeletedNote() {
  const { note, dismiss } = useDeleting();
  // Each deleting's note afresh: what an Undo of the last one said never shows on this one.
  return note ? <Note key={note.id} note={note} dismiss={dismiss} /> : null;
}

function Note({ note, dismiss }: { note: Change; dismiss: () => void }) {
  const [held, setHeld] = useState(false);
  const undo = useChangeUndo();
  const [back, setBack] = useState<{ done: number; problems: string[] } | null>(null);

  useEffect(() => {
    if (held || undo.isPending) return;
    const timer = setTimeout(dismiss, SHOWN_FOR);
    return () => clearTimeout(timer);
  }, [held, undo.isPending, dismiss]);

  const { left } = note;
  const title = back
    ? back.done > 0
      ? `Put ${pictures(back.done)} back`
      : "Nothing was put back"
    : note.done > 0
      ? `Deleted ${pictures(note.done)}`
      : "Nothing was deleted";
  const body = back
    ? (back.problems[0] ??
      (back.done === 1
        ? "It's back where it was, as it was."
        : "They're back where they were, as they were."))
    : note.done === 0
      ? (left[0]?.why ?? "The pictures are as they were.")
      : note.done === 1
        ? "It waits in quarantine for 30 days, and History can put it back."
        : "They wait in quarantine for 30 days, and History can put them back.";
  const stayed =
    !back && note.done > 0 && left[0]
      ? left.length === 1
        ? left[0].why
        : `${count(left.length)} stayed as they were. ${left[0].why}`
      : null;
  return (
    <div
      role="status"
      onMouseEnter={() => setHeld(true)}
      onMouseLeave={() => setHeld(false)}
      onFocus={() => setHeld(true)}
      onBlur={() => setHeld(false)}
      className="flex animate-pop flex-wrap items-center gap-x-3.5 gap-y-2 rounded-8 border border-edge bg-raised px-4 py-3 text-fg shadow-toast"
    >
      <Trash2 size={20} strokeWidth={1.6} aria-hidden="true" className="shrink-0 text-fg-muted" />
      <span className="flex min-w-0 flex-[1_1_220px] flex-col">
        <span className="font-semibold">{title}</span>
        <span className="text-12 text-fg-muted">{body}</span>
      </span>
      {!back && note.done > 0 && (
        <Button
          size="sm"
          disabled={undo.isPending}
          onClick={() =>
            undo.mutate(
              { path: `/history/changes/${note.id}/undo` },
              { onSuccess: (done) => setBack(done) },
            )
          }
        >
          {undo.isPending ? "Putting back…" : "Undo"}
        </Button>
      )}
      <button
        type="button"
        aria-label="Dismiss"
        onClick={dismiss}
        className="press inline-flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-6 text-fg-muted hover:bg-tint/6 hover:text-fg"
      >
        <X size={16} aria-hidden="true" />
      </button>
      {stayed && <span className="basis-full text-12 text-fg-faint">{stayed}</span>}
      {undo.isError && (
        <span role="alert" className="basis-full text-12 text-broken-fg">
          {undo.error.message}
        </span>
      )}
    </div>
  );
}
