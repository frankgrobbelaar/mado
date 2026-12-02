import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router";
import { EmptyState, WindowIllustration } from "@/components/empty-state";
import { EngineProblem } from "@/components/engine-problem";
import { Loading, PanelSkeleton } from "@/components/skeleton";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { UndoButtons, useUndoKeys } from "@/components/undo";
import { pickFrom } from "@/features/rename/rename-page";
import {
  type Change,
  type ShrinkReview,
  type ShrinkWay,
  type ShrinkWayName,
  useChange,
  useEngineChanged,
  usePauseChange,
  useShrink,
  useShrinkReview,
  useStopChange,
  useTools,
} from "@/lib/engine";
import { count, size } from "@/lib/format";
import { type Described, useHistory } from "@/lib/history";
import { LIBRARY, LibraryNote } from "./library-note";
import { folderName, ShrinkFolders } from "./shrink-folders";
import { StaysNotes } from "./stays-notes";

/** The review's choices, one plain value, so Undo and Redo can wrap it: the way JPEGs shrink,
 * and the folders left out. */
export interface ShrinkChoices {
  way: ShrinkWayName;
  leftOut: string[];
}

const START: ShrinkChoices = { way: "exact", leftOut: [] };

/** A change to the review's choices, in words: "Exact", "Left out Holiday". */
export function shrinkSaid(before: ShrinkChoices, after: ShrinkChoices): Described {
  if (before.way !== after.way) return { label: after.way === "exact" ? "Exact" : "Smaller" };
  const out = after.leftOut.filter((each) => !before.leftOut.includes(each));
  const back = before.leftOut.filter((each) => !after.leftOut.includes(each));
  if (out.length === 1 && back.length === 0) return { label: `Left out ${folderName(out[0])}` };
  if (back.length === 1 && out.length === 0) return { label: `Put back ${folderName(back[0])}` };
  return { label: "Changed which folders shrink" };
}

/**
 * Shrinking the library: the review of what would become smaller files that look the same, or
 * are exactly the same, for the pictures asked about (a folder with the folders in it, those
 * ticked in the Library, or the whole library). No board draws it, so it's the renaming review's
 * patterns: a page of its own, the Library's place lit, the one primary action at its top naming
 * what happens, the choice of Exact or Smaller with what opens the new files, a panel for each
 * folder with what it frees (an estimate, said), and what stays as it is and why. Nothing
 * changes till the owner says; then each picture shrinks in the background, checked before its
 * original goes into quarantine, and History puts each original back.
 */
export function ShrinkPage() {
  const [query] = useSearchParams();
  const location = useLocation();
  const pick = useMemo(() => pickFrom(query, location.state), [query, location.state]);
  const history = useHistory<ShrinkChoices>(START, { describe: shrinkSaid });
  const choices = history.value;
  const asked = useMemo(() => (pick === "lost" ? null : { pick, way: START.way }), [pick]);
  const { first, later, review } = useShrinkReview(asked);
  const shrink = useShrink();
  const stop = useStopChange();
  const pause = usePauseChange();
  const [started, setStarted] = useState<number | null>(null);
  const runId = started ?? review?.running?.id ?? null;
  const run = useChange(runId).data ?? null;
  const running = run?.state === "running";
  useUndoKeys(history, { disabled: running || shrink.isPending });
  const changed = useEngineChanged();
  const ended = useRef<number | null>(null);
  const tool = useTools().data?.find((each) => each.id === LIBRARY);
  const { refetch } = first;

  // A shrinking over: the library catches up, and the review shows what's left to shrink.
  useEffect(() => {
    if (!run || run.state === "running" || ended.current === run.id) return;
    ended.current = run.id;
    changed();
    void refetch();
  }, [run, changed, refetch]);

  if (pick === "lost") return <LostTicks />;

  const way = review ? review[choices.way] : undefined;
  const leftOut = new Set(choices.leftOut);
  // What the way shrinks in all (past the folders listed too), but the folders left out.
  const out = way ? way.folders.filter((each) => leftOut.has(each.path)) : [];
  const pictures = (way?.pictures ?? 0) - out.reduce((sum, each) => sum + each.pictures, 0);
  const unknown = way?.freed === null || out.some((each) => each.freed === null);
  const freed = (way?.freed ?? 0) - out.reduce((sum, each) => sum + (each.freed ?? 0), 0);
  const needsLibrary = choices.way === "exact" && review !== undefined && !review.libraryReady;
  const hasJpegXl =
    choices.way === "exact" &&
    way !== undefined &&
    (way.moreFolders > 0 || way.folders.some((each) => !leftOut.has(each.path) && each.jpegXl > 0));

  function begin() {
    if (!review) return;
    shrink.mutate(
      {
        path: `/shrinks/${review.id}/shrink`,
        body: { way: choices.way, leaveOut: choices.leftOut },
      },
      {
        onSuccess: (change) => {
          setStarted(change.id);
          // Applied: History puts each original back, and the review's history starts afresh.
          history.reset(choices);
        },
      },
    );
  }

  return (
    <>
      <header className="page-top flex animate-fade-up flex-wrap items-center gap-x-4 gap-y-2.5">
        <h1 className="type-title">Shrink pictures</h1>
        {way && way.pictures > 0 && (
          <p className="text-14 text-fg-muted">
            <Figure value={count(way.pictures)} /> {way.pictures === 1 ? "picture" : "pictures"} in{" "}
            <Figure value={count(way.folders.length + way.moreFolders)} />{" "}
            {way.folders.length + way.moreFolders === 1 ? "folder" : "folders"} ·{" "}
            <Figure value={size(way.bytes)} />
          </p>
        )}
        {review && (
          <UndoButtons
            history={history}
            disabled={running || shrink.isPending}
            className="ml-auto"
          />
        )}
        {way && way.pictures > 0 && (
          <Button
            variant="primary"
            disabled={pictures === 0 || running || shrink.isPending || (needsLibrary && hasJpegXl)}
            onClick={begin}
          >
            Shrink {count(pictures)} {pictures === 1 ? "picture" : "pictures"}
            {!unknown && freed > 0 && `, freeing about ${size(freed)}`}
          </Button>
        )}
      </header>

      <p className="max-w-180 text-13 text-fg-muted leading-normal">
        Mado makes each picture a smaller file that looks the same, or is exactly the same, and
        checks it before the original goes into quarantine for 30 days. History puts each original
        back. The space comes back once the quarantine is cleared after its 30 days, or sooner when
        you empty it in{" "}
        <Link to="/settings/data" className="text-accent-fg underline underline-offset-3">
          Settings › Your data
        </Link>
        .
      </p>

      <EngineProblem queries={[first, later]} />
      {(shrink.isError || stop.isError || pause.isError) && (
        <p role="alert" className="text-13 text-broken-fg">
          {shrink.error?.message ?? stop.error?.message ?? pause.error?.message}
        </p>
      )}
      {run && (
        <RunPanel
          run={run}
          ours={started === run.id}
          busy={stop.isPending || pause.isPending}
          onStop={() => stop.mutate({ path: `/changes/${run.id}/stop` })}
          onPause={() =>
            pause.mutate({ path: `/changes/${run.id}/${run.paused ? "resume" : "pause"}` })
          }
        />
      )}

      {!review && (
        <Loading label="Looking at your pictures" queries={[first]}>
          <PanelSkeleton rows={3} />
          <PanelSkeleton rows={2} />
        </Loading>
      )}

      {review && way && (
        <>
          <Segmented
            label="JPEGs"
            value={choices.way}
            onChange={(next) => history.set({ ...choices, way: next })}
            className="self-start"
            options={[
              { value: "exact", label: "Exact" },
              { value: "smaller", label: "Smaller" },
            ]}
          />
          <WayNotes way={choices.way} review={review} />
          {needsLibrary && hasJpegXl && <LibraryNote tool={tool} />}
          <Estimate way={way} chosen={pictures} freed={unknown ? null : freed} review={review} />
          <StaysNotes stays={way.stays} outside={review.outside} />
          {way.pictures === 0 && <NothingToShrink way={way} />}
          <ShrinkFolders
            folders={way.folders}
            more={way.moreFolders}
            leftOut={leftOut}
            busy={running}
            onTick={(path, on) =>
              history.set({
                ...choices,
                leftOut: on
                  ? choices.leftOut.filter((each) => each !== path)
                  : [...choices.leftOut, path],
              })
            }
          />
        </>
      )}
    </>
  );
}

function Figure({ value }: { value: string }) {
  return <span className="font-mono text-fg">{value}</span>;
}

/** What the way chosen makes, and what opens the files it makes, plainly. */
function WayNotes({ way, review }: { way: ShrinkWayName; review: ShrinkReview }) {
  const lossless = review[way].folders.some((each) => each.webp > 0);
  return (
    <section
      aria-label="What opens them"
      className="flex max-w-180 flex-col gap-2 rounded-8 border border-edge bg-glass px-4.5 py-3.5 text-13 leading-normal"
    >
      {way === "exact" ? (
        <>
          <p>
            <span className="font-semibold">JPEGs become JPEG XL files that keep every bit:</span>{" "}
            the very JPEG can be rebuilt from one, byte for byte. They're usually a sixth to a third
            smaller.
          </p>
          <p className="text-fg-muted">
            Mado reads them everywhere, and shows them as the JPEGs they keep. Windows' Photos opens
            them once Microsoft's free JPEG XL Image Extension is installed from the Microsoft
            Store. Edge, Chrome and most phones don't show JPEG XL yet, so share a JPEG saved from
            Mado.
          </p>
        </>
      ) : (
        <>
          <p>
            <span className="font-semibold">JPEGs become AVIF files that look the same:</span> often
            half the size or less, but not exact. Each is checked against its JPEG first, and an HDR
            photo stays as it is.
          </p>
          <p className="text-fg-muted">
            Windows' Photos, Edge, Chrome, Firefox, iPhones and Android phones open AVIF; Photos
            needs Microsoft's AV1 Video Extension, which Windows 11 usually has.
          </p>
        </>
      )}
      {lossless && (
        <p className="text-fg-muted">
          PNGs, TIFFs and BMPs become lossless WebP, exactly their pixels, which Windows and every
          browser open.
        </p>
      )}
    </section>
  );
}

/** About what the folders chosen free, said as an estimate from the pictures it was worked out
 * from; working it out meanwhile. */
function Estimate(props: {
  way: ShrinkWay;
  chosen: number;
  freed: number | null;
  review: ShrinkReview;
}) {
  const { way } = props;
  if (way.pictures === 0) return null;
  if (props.freed === null) {
    return (
      <p role="status" className="text-13 text-fg-muted">
        {props.review.waitingForLibrary && way.way === "exact"
          ? "Mado works out how much space this frees once its JPEG XL library is here."
          : "Working out how much space this frees, from a few of your pictures shrunk in memory…"}
      </p>
    );
  }
  return (
    <p role="status" className="text-13 text-fg-muted">
      About <span className="font-mono text-fg">{size(props.freed)}</span> freed, estimated from{" "}
      {count(way.sampled)} {way.sampled === 1 ? "picture" : "pictures"} shrunk in memory. Mado looks
      at each picture again as it shrinks it, and any that stays as it is says why.
      {way.estimating && " Still working it out…"}
    </p>
  );
}

/** Nothing to shrink here, saying why. */
function NothingToShrink({ way }: { way: ShrinkWay }) {
  const text =
    way.stays.length > 0
      ? "Nothing here would get meaningfully smaller this way: what's above says why."
      : "There are no pictures here to shrink.";
  return (
    <EmptyState title="Nothing to shrink" illustration={<WindowIllustration />}>
      {text}
    </EmptyState>
  );
}

/** A shrinking going on, or over: how far it's got, Pause and Stop; then what it did and left. */
function RunPanel(props: {
  run: Change;
  ours: boolean;
  busy: boolean;
  onStop: () => void;
  onPause: () => void;
}) {
  const { run } = props;
  // A shrinking is this page's own however it was started (before the page was left, say), so
  // it can be paused and go on from here.
  const ours = props.ours || run.kind === "shrink";
  if (run.state === "running") {
    const percent = run.asked > 0 ? Math.round((run.done / run.asked) * 100) : 0;
    const label = !ours
      ? `Mado is ${run.kind === "delete" ? "deleting" : "renaming"} other pictures`
      : run.paused
        ? "Paused"
        : "Shrinking";
    return (
      <section
        aria-label="Shrinking"
        className="flex animate-fade-up flex-col gap-2.5 rounded-8 border border-edge bg-glass px-4.5 py-3.5"
      >
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="font-semibold text-14">{label}</span>
          <span className="min-w-0 flex-1 truncate text-13 text-fg-muted">
            <span className="font-mono text-fg">{count(run.done)}</span> of{" "}
            <span className="font-mono text-fg">{count(run.asked)}</span>
            {run.current && !run.paused && (
              <>
                {" "}
                · <span className="font-mono">{run.current}</span>
              </>
            )}
            {!ours && ". This review waits for it."}
          </span>
          {ours && (
            <Button size="sm" disabled={props.busy} onClick={props.onPause}>
              {run.paused ? "Go on" : "Pause"}
            </Button>
          )}
          <Button size="sm" disabled={props.busy} onClick={props.onStop}>
            Stop
          </Button>
        </div>
        <div
          role="progressbar"
          aria-label="Shrinking pictures"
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

/** What a shrinking did, and what it left as it was, each with why. */
function RunDone({ run }: { run: Change }) {
  const shrank = `${count(run.done)} ${run.done === 1 ? "picture" : "pictures"}`;
  const said = {
    done: `Shrank ${shrank}. Their originals wait in quarantine for 30 days.`,
    stopped: `Stopped: shrank ${shrank}, and the rest stayed as they were.`,
    cut: `Mado closed before it finished: shrank ${shrank}, and the rest stayed as they were.`,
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
            puts each original back.
          </>
        )}
      </p>
      {run.left.length > 0 && (
        <div role="alert" className="flex flex-col gap-1 text-13 text-broken-fg">
          <span>
            {run.left.length === 1
              ? "One stayed as it was:"
              : `${count(run.left.length)} stayed as they were:`}
          </span>
          {keyed(run.left.slice(0, 5)).map((each) => (
            <span key={each.key}>{each.why}</span>
          ))}
          {run.left.length > 5 && <span>And {count(run.left.length - 5)} more like them.</span>}
          <span className="text-fg-muted">
            Those Mado can still shrink are in the review again: shrink them once that's put right.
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

/** Ticked pictures the window let go of (opened again, or Back after a while). */
function LostTicks() {
  return (
    <>
      <header className="page-top flex animate-fade-up items-center">
        <h1 className="type-title">Shrink pictures</h1>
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
        Tick them again in the Library, then ask to shrink them.
      </EmptyState>
    </>
  );
}
