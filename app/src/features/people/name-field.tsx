import { useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

/** A name as names are told apart: its spaces tidied, its accents and case set aside ("zoe" is
 * "Zoë "), as the engine tells them apart (it says so with a 409 when the window didn't). */
export function foldedName(name: string): string {
  return name.trim().replace(/\s+/g, " ").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

/** Whether two names are the same person's, however they're written ("ana", "Ana ", "Zoë"). */
export function sameName(a: string | null, b: string | null): boolean {
  return !!a && !!b && foldedName(a) === foldedName(b);
}

/**
 * A name typed in place: Keep (or Enter) keeps it, Cancel (or Escape) leaves it as it was, and a
 * name kept empty takes the one there away. The owner's own names for other people are offered
 * as they type, under "Names you gave:" (never a guess: only names they gave, and not those of
 * people they hid), so a face can be said to be someone named already.
 */
export function NameField(props: {
  label: string;
  start: string;
  /** The owner's names for other people, but those they hid. */
  names: string[];
  onDone: (name: string) => void;
  onCancel: () => void;
  /** The name is being kept: Keep waits. */
  busy?: boolean;
  /** It takes the focus as it shows: the owner asked to type a name this moment. In a card,
   * the card takes it instead, as every card does. */
  focus?: boolean;
  className?: string;
}) {
  const [typed, setTyped] = useState(props.start);
  const offeredId = useId();
  const words = foldedName(typed);
  const offered = words
    ? props.names
        .filter((name) => {
          const folded = name ? foldedName(name) : "";
          return folded.startsWith(words) && folded !== words;
        })
        .slice(0, 4)
    : [];
  // Nothing to keep: empty, with no name there to take away.
  const nothing = !words && !props.start.trim();
  return (
    <span className={cn("flex flex-col gap-2", props.className)}>
      <span className="flex flex-wrap items-center gap-2">
        <Input
          // In place, the owner asked to type a name here this moment.
          autoFocus={props.focus ?? false}
          aria-label={props.label}
          aria-describedby={offered.length > 0 ? offeredId : undefined}
          value={typed}
          maxLength={60}
          placeholder="Add a name"
          onChange={(event) => setTyped(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              if (!nothing && !props.busy) props.onDone(typed);
            } else if (event.key === "Escape") {
              event.preventDefault();
              event.stopPropagation();
              props.onCancel();
            }
          }}
          className="h-9 w-56 font-semibold text-15 placeholder:font-normal"
        />
        <Button
          variant="primary"
          size="sm"
          disabled={nothing || props.busy}
          onClick={() => props.onDone(typed)}
        >
          Keep
        </Button>
        <Button variant="ghost" size="sm" onClick={props.onCancel}>
          Cancel
        </Button>
      </span>
      {offered.length > 0 && (
        <span className="flex flex-wrap items-center gap-1.5">
          <span id={offeredId} className="text-12 text-fg-faint">
            Names you gave:
          </span>
          {offered.map((name) => (
            <button
              key={name}
              type="button"
              onClick={() => props.onDone(name)}
              className="press cursor-pointer rounded-6 border border-field-edge bg-field px-2 py-0.5 text-12 text-fg-soft hover:text-fg"
            >
              {name}
            </button>
          ))}
        </span>
      )}
    </span>
  );
}
