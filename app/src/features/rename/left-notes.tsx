import { type ReactNode, useState } from "react";
import { Button } from "@/components/ui/button";
import type { RenameLeftWhy, RenameProposal } from "@/lib/engine";
import { count } from "@/lib/format";

/** Each reason a picture keeps its name, in words: "38 don't say when they were taken…". */
const WORDS: Record<RenameLeftWhy, (n: number) => string> = {
  undated: (n) =>
    `${count(n)} ${n === 1 ? "doesn't" : "don't"} say when ${n === 1 ? "it was" : "they were"} taken, so ${n === 1 ? "it keeps its name" : "they keep their names"}.`,
  unread: (n) =>
    `${count(n)} ${n === 1 ? "isn't" : "aren't"} read yet: ${n === 1 ? "it joins" : "they join"} once Mado has read ${n === 1 ? "it" : "them"}.`,
  broken: (n) =>
    `${count(n)} won't open, so ${n === 1 ? "it keeps its name" : "they keep their names"}.`,
  paired: (n) =>
    n === 1
      ? "1 waits for the picture it shares its name with: it joins once that one can."
      : `${count(n)} wait for the pictures they share their names with: they join once those can.`,
  queued: (n) =>
    `${count(n)} ${n === 1 ? "is" : "are"} waiting in the queue: rename ${n === 1 ? "it" : "them"} once ${n === 1 ? "it's" : "they're"} made.`,
  away: (n) =>
    `${count(n)} ${n === 1 ? "is" : "are"} on a drive that isn't connected: connect it to rename ${n === 1 ? "it" : "them"} too.`,
  unlisted: (n) =>
    `Mado couldn't look in ${n === 1 ? "the folder of 1 picture" : `the folders of ${count(n)} pictures`}, so ${n === 1 ? "it keeps its name" : "they keep their names"}.`,
  outside: (n) =>
    `${count(n)} ${n === 1 ? "is" : "are"} from outside your library: renaming is for the library's pictures.`,
  long: (n) =>
    `${count(n)} would make a path too long for Windows, so ${n === 1 ? "it keeps its name" : "they keep their names"}.`,
};

/**
 * What the review leaves as it is, and why, a line each, the names shown when asked: pictures
 * without a date taken (named by their files' times, marked as a guess, when the owner asks),
 * named so already, waiting in the queue, not read yet, that won't open, on a drive away, in a
 * folder Mado couldn't look in, from outside the library, or whose path would grow too long.
 */
export function LeftNotes(props: {
  found: RenameProposal;
  guesses: boolean;
  onGuesses: (guesses: boolean) => void;
}) {
  const { found } = props;
  const undated = found.left.find((each) => each.why === "undated");
  const rest = found.left.filter((each) => each.why !== "undated");
  if (!undated && !props.guesses && found.named === 0 && rest.length === 0) return null;
  return (
    <div className="flex flex-col gap-1.5 text-13 text-fg-muted">
      {props.guesses && found.guessed > 0 && (
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span>
            {count(found.guessed)} {found.guessed === 1 ? "is" : "are"} named by{" "}
            {found.guessed === 1 ? "its file's time" : "their files' times"}, a guess: the hollow
            dot marks {found.guessed === 1 ? "it" : "them"} below.
          </span>
          <Button size="sm" variant="ghost" onClick={() => props.onGuesses(false)}>
            Keep their names instead
          </Button>
        </p>
      )}
      {undated && !props.guesses && (
        <Note why="undated" n={undated.count} names={undated.names}>
          <Button size="sm" onClick={() => props.onGuesses(true)}>
            Name {undated.count === 1 ? "it by its file's time" : "them by their files' times"}
          </Button>
        </Note>
      )}
      {found.named > 0 && (
        <p>
          {count(found.named)} {found.named === 1 ? "is" : "are"} named by the moment{" "}
          {found.named === 1 ? "it was" : "they were"} taken already.
        </p>
      )}
      {rest.map((each) => (
        <Note key={each.why} why={each.why} n={each.count} names={each.names} />
      ))}
    </div>
  );
}

function Note(props: { why: RenameLeftWhy; n: number; names: string[]; children?: ReactNode }) {
  const [open, setOpen] = useState(false);
  const more = props.n - props.names.length;
  return (
    <div className="flex flex-col gap-1">
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span>
          {WORDS[props.why](props.n)}{" "}
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen((was) => !was)}
            className="cursor-pointer text-accent-fg underline-offset-3 hover:underline"
          >
            {open ? "Hide which" : "Show which"}
          </button>
        </span>
        {props.children}
      </p>
      {open && (
        <p className="font-mono text-12 text-fg-faint">
          {props.names.join(", ")}
          {more > 0 && ` and ${count(more)} more`}
        </p>
      )}
    </div>
  );
}
