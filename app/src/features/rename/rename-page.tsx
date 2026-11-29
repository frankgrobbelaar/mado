import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router";
import { EmptyState, WindowIllustration } from "@/components/empty-state";
import { EngineProblem } from "@/components/engine-problem";
import { Loading, PanelSkeleton } from "@/components/skeleton";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { UndoButtons, useUndoKeys } from "@/components/undo";
import {
  type Change,
  type RenamePattern,
  type RenamePick,
  type RenameProposal,
  useChange,
  useEngineChanged,
  useRename,
  useRenameProposal,
  useRenameRows,
  useStopChange,
} from "@/lib/engine";
import { count } from "@/lib/format";
import { type Described, useHistory } from "@/lib/history";
import { LeftNotes } from "./left-notes";
import { FolderRows } from "./rename-rows";

/** The review's choices, one plain value, so Undo and Redo can wrap it: the pattern, whether a
 * picture without a date taken is named by its file's time, and the rows ticked off. */
export interface RenameChoices {
  pattern: RenamePattern;
  guesses: boolean;
  leftOut: number[];
}

const START: RenameChoices = { pattern: "date", guesses: false, leftOut: [] };

/** A change to the review's choices, in words: "Left out IMG_4822.CR3", "Names like
 * 20261114_184207.jpg". `names` says a row's first name and the patterns' examples. */
export function renameSaid(
  before: RenameChoices,
  after: RenameChoices,
  names: { row: (key: number) => string; pattern: (pattern: RenamePattern) => string },
): Described {
  if (before.pattern !== after.pattern)
    return { label: `Names like ${names.pattern(after.pattern)}` };
  if (before.guesses !== after.guesses) {
    return {
      label: after.guesses ? "Named by their files' times" : "Kept the names of those undated",
    };
  }
  const out = after.leftOut.filter((key) => !before.leftOut.includes(key));
  const back = before.leftOut.filter((key) => !after.leftOut.includes(key));
  if (out.length === 1 && back.length === 0) return { label: `Left out ${names.row(out[0] ?? 0)}` };
  if (back.length === 1 && out.length === 0)
    return { label: `Put back ${names.row(back[0] ?? 0)}` };
  return { label: "Changed which are renamed" };
}

/**
 * Renaming by date taken: the review of new names for the pictures asked about (a folder with the
 * folders in it, those ticked in the Library, or the whole library). No board draws it, so it's
 * the duplicates review's patterns: a page of its own, Library's place lit, the one primary action
 * at its top naming what happens, folders as panels, a row for each picture (or a RAW and its
 * JPEG): its old name and new one, and the moment the name comes from, 30 rows at a time. A tick
 * leaves a row out, and the pattern changes here. Nothing changes till the owner says; then the
 * renaming runs in the background, saying how far it's got, and History puts every name back.
 */
export function RenamePage() {
  const [query] = useSearchParams();
  const location = useLocation();
  const pick = useMemo(() => pickFrom(query, location.state), [query, location.state]);
  // The review's choices are steps of its history till Rename: Undo and Redo in the header.
  const named = useRef<{ rows: Map<number, string>; examples: Record<RenamePattern, string> }>({
    rows: new Map(),
    examples: { date: "", "date-name": "", compact: "" },
  });
  const history = useHistory<RenameChoices>(START, {
    describe: (before, after) =>
      renameSaid(before, after, {
        row: (key) => named.current.rows.get(key) ?? "a picture",
        pattern: (pattern) => named.current.examples[pattern] || "another pattern",
      }),
  });
  const choices = history.value;
  const setChoices = (next: RenameChoices) => history.set(next);
  const proposal = useRenameProposal(
    pick === "lost" ? null : { pick, pattern: choices.pattern, guesses: choices.guesses },
  );
  const found = proposal.data;
  const rows = useRenameRows(found && found.rows > 0 ? found.id : null); // none: nothing to ask
  const shownRows = useMemo(() => rows.data?.pages.flatMap((page) => page.rows) ?? [], [rows.data]);
  for (const row of shownRows) {
    if (!named.current.rows.has(row.key)) {
      named.current.rows.set(row.key, row.pictures[0]?.old ?? "a picture");
    }
  }
  if (found) named.current.examples = found.examples;
  const rename = useRename();
  const stop = useStopChange();
  const [started, setStarted] = useState<number | null>(null);
  const runId = started ?? found?.running?.id ?? null;
  const run = useChange(runId).data ?? null;
  const running = run?.state === "running";
  useUndoKeys(history, { disabled: running || rename.isPending });
  const changed = useEngineChanged();
  const ended = useRef<number | null>(null);
  const { refetch } = proposal;

  // A renaming over: the library catches up, and the review shows what's left to rename.
  useEffect(() => {
    if (!run || run.state === "running" || ended.current === run.id) return;
    ended.current = run.id;
    changed();
    void refetch();
  }, [run, changed, refetch]);

  const leftOut = new Set(choices.leftOut);
  const ticked = picturesTicked(found, leftOut);
  // Rows of the review before (another pattern) show till this one's come: not to rename by.
  const settled = rows.data !== undefined && !rows.isPlaceholderData;

  function begin() {
    if (!found) return;
    rename.mutate(
      { path: `/renames/${found.id}/rename`, body: { leaveOut: choices.leftOut } },
      {
        onSuccess: (change) => {
          setStarted(change.id);
          // Applied: History puts the names back, and the review's history starts afresh.
          history.reset(choices);
        },
      },
    );
  }

  if (pick === "lost") return <LostTicks />;

  return (
    <>
      <header className="page-top flex animate-fade-up flex-wrap items-center gap-x-4 gap-y-2.5">
        <h1 className="type-title">Rename by date taken</h1>
        {found && found.rows > 0 && (
          <p className="text-14 text-fg-muted">
            <Figure value={count(found.pictures)} /> {found.pictures === 1 ? "picture" : "pictures"}{" "}
            in <Figure value={count(found.folders)} /> {found.folders === 1 ? "folder" : "folders"}
            {found.sidecars > 0 && (
              <>
                {" "}
                · <Figure value={count(found.sidecars)} /> {found.sidecars === 1 ? "file" : "files"}{" "}
                beside them
              </>
            )}
          </p>
        )}
        {found && (
          <UndoButtons
            history={history}
            disabled={running || rename.isPending}
            className="ml-auto"
          />
        )}
        {found && found.rows > 0 && (
          <Button
            variant="primary"
            disabled={
              ticked === 0 || running || rename.isPending || proposal.isFetching || !settled
            }
            onClick={begin}
          >
            Rename {count(ticked)} {ticked === 1 ? "picture" : "pictures"}
          </Button>
        )}
      </header>

      <p className="max-w-180 text-13 text-fg-muted leading-normal">
        Mado names each picture from the moment it was taken, as its camera's clock had it. Nothing
        changes till you rename them, and History puts every name back.
      </p>

      <EngineProblem queries={[proposal, rows]} />
      {(rename.isError || stop.isError) && (
        <p role="alert" className="text-13 text-broken-fg">
          {rename.error?.message ?? stop.error?.message}
        </p>
      )}
      {run && (
        <RunPanel
          run={run}
          ours={started === run.id}
          onStop={() => stop.mutate({ path: `/changes/${run.id}/stop` })}
          stopping={stop.isPending}
        />
      )}

      {!found && (
        <Loading label="Finding new names" queries={[proposal]}>
          <PanelSkeleton rows={4} />
          <PanelSkeleton rows={2} />
        </Loading>
      )}

      {found && (
        <Segmented
          label="Names like"
          value={choices.pattern}
          onChange={(pattern) => setChoices({ ...choices, pattern })}
          className="flex-wrap self-start"
          options={[
            { value: "date", label: found.examples.date },
            { value: "date-name", label: found.examples["date-name"] },
            { value: "compact", label: found.examples.compact },
          ]}
        />
      )}

      {found && (
        <LeftNotes
          found={found}
          guesses={choices.guesses}
          onGuesses={(guesses) => setChoices({ ...choices, guesses })}
        />
      )}

      {found && found.rows === 0 && <NothingToRename found={found} />}

      {found && shownRows.length > 0 && (
        <FolderRows
          rows={shownRows}
          leftOut={leftOut}
          busy={running}
          onTick={(key, on) =>
            setChoices({
              ...choices,
              leftOut: on
                ? choices.leftOut.filter((each) => each !== key)
                : [...choices.leftOut, key],
            })
          }
        />
      )}

      {rows.hasNextPage && (
        <Button
          className="self-start"
          disabled={rows.isFetchingNextPage}
          onClick={() => void rows.fetchNextPage()}
        >
          {rows.isFetchingNextPage ? "Loading more…" : "Show more"}
        </Button>
      )}
    </>
  );
}

function Figure({ value }: { value: string }) {
  return <span className="font-mono text-fg">{value}</span>;
}

/** The pictures the primary action renames: the review's, but those of the rows ticked off,
 * counted by the review's own keys (a row not shown yet, or of a review before, counts right). */
function picturesTicked(found: RenameProposal | undefined, leftOut: ReadonlySet<number>): number {
  if (!found) return 0;
  const off = found.keys
    .filter((key) => leftOut.has(key))
    .reduce((sum, key) => sum + (found.sizes[String(key)] ?? 1), 0);
  return Math.max(0, found.pictures - off);
}

/** The pictures asked about, from the page's address: a folder (`folder`, `dir`), those ticked in
 * the Library (`ticked`, their numbers in the navigation's state), else the whole library. */
export function pickFrom(query: URLSearchParams, state: unknown): RenamePick | "lost" {
  const folder = Number(query.get("folder"));
  if (query.has("folder") && Number.isInteger(folder) && folder > 0) {
    return { how: "folder", folder, dir: query.get("dir") ?? "" };
  }
  if (query.has("ticked")) {
    const ids = (state as { ids?: unknown } | null)?.ids;
    const numbers = Array.isArray(ids) ? ids.filter(Number.isInteger) : [];
    return numbers.length > 0 ? { how: "ticked", ids: numbers as number[] } : "lost";
  }
  return { how: "library" };
}

/** A renaming going on, or over: how far it's got, and Stop; then what it did and left. */
function RunPanel(props: { run: Change; ours: boolean; stopping: boolean; onStop: () => void }) {
  const { run } = props;
  if (run.state === "running") {
    const percent = run.asked > 0 ? Math.round((run.done / run.asked) * 100) : 0;
    return (
      <section
        aria-label="Renaming"
        className="flex animate-fade-up flex-col gap-2.5 rounded-8 border border-edge bg-glass px-4.5 py-3.5"
      >
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="font-semibold text-14">
            {props.ours
              ? "Renaming"
              : run.kind === "delete"
                ? "Mado is deleting pictures you asked it to"
                : "Mado is renaming other pictures"}
          </span>
          <span className="min-w-0 flex-1 truncate text-13 text-fg-muted">
            <span className="font-mono text-fg">{count(run.done)}</span> of{" "}
            <span className="font-mono text-fg">{count(run.asked)}</span>
            {run.current && (
              <>
                {" "}
                · <span className="font-mono">{run.current}</span>
              </>
            )}
            {!props.ours && ". This review waits for it."}
          </span>
          <Button size="sm" disabled={props.stopping} onClick={props.onStop}>
            Stop
          </Button>
        </div>
        <div
          role="progressbar"
          aria-label={run.kind === "delete" ? "Deleting pictures" : "Renaming pictures"}
          aria-valuenow={percent}
          aria-valuemin={0}
          aria-valuemax={100}
          className="h-1.5 overflow-hidden rounded-3 bg-track"
        >
          <div
            className="h-full bg-accent transition-[width] duration-320 ease-mado"
            style={{ width: `${percent}%` }}
          />
        </div>
      </section>
    );
  }
  if (!props.ours) return null;
  return <RunDone run={run} />;
}

/** What a renaming did, and what it left as it was, each with why. */
function RunDone({ run }: { run: Change }) {
  const renamed = `${count(run.done)} ${run.done === 1 ? "picture" : "pictures"}`;
  const said = {
    done: `Renamed ${renamed} by the moment each was taken.`,
    stopped: `Stopped: renamed ${renamed}, and the rest kept their names.`,
    cut: `Mado closed before it finished: renamed ${renamed}, and the rest kept their names.`,
    running: "",
  }[run.state];
  return (
    <>
      <p role="status" className="text-13 text-fg-muted">
        {said}{" "}
        {run.done > 0 && (
          <>
            <Link to="/history" className="text-accent-fg underline underline-offset-3">
              History
            </Link>{" "}
            puts every name back.
          </>
        )}
      </p>
      {run.left.length > 0 && (
        <div role="alert" className="flex flex-col gap-1 text-13 text-broken-fg">
          <span>
            {run.left.length === 1
              ? "One kept its name:"
              : `${count(run.left.length)} kept their names:`}
          </span>
          {keyed(run.left.slice(0, 5)).map((each) => (
            <span key={each.key}>{each.why}</span>
          ))}
          {run.left.length > 5 && <span>And {count(run.left.length - 5)} more like them.</span>}
          <span className="text-fg-muted">
            Those Mado can still rename are in the review again: rename them once that's put right.
          </span>
        </div>
      )}
    </>
  );
}

/** What was left as it was, each with a key of its own: two pictures of one name, in two
 * folders, can be left for the same reason. */
function keyed(left: Change["left"]): { key: string; why: string }[] {
  const seen = new Map<string, number>();
  return left.map((each) => {
    const times = (seen.get(each.why) ?? 0) + 1;
    seen.set(each.why, times);
    return { key: `${each.why}#${times}`, why: each.why };
  });
}

/** Nothing to rename here, saying why. */
function NothingToRename({ found }: { found: RenameProposal }) {
  const undated = found.left.find((each) => each.why === "undated")?.count ?? 0;
  const text =
    found.named > 0 && undated === 0
      ? "Every picture here is named by the moment it was taken already."
      : undated > 0
        ? "These pictures don't say when they were taken, so they keep their names. Their files' times can name them instead, marked as a guess."
        : "There's nothing here Mado can rename yet: what's below says why.";
  return (
    <EmptyState title="Nothing to rename" illustration={<WindowIllustration />}>
      {text}
    </EmptyState>
  );
}

/** Ticked pictures the window let go of (opened again, or Back after a while). */
function LostTicks() {
  return (
    <>
      <header className="page-top flex animate-fade-up items-center">
        <h1 className="type-title">Rename by date taken</h1>
      </header>
      <EmptyState
        title="The pictures you ticked were let go"
        illustration={<WindowIllustration />}
        action={
          <Button asChild size="sm">
            <Link to="/library">Back to the Library</Link>
          </Button>
        }
      >
        Tick them again in the Library, then ask to rename them by date taken.
      </EmptyState>
    </>
  );
}
