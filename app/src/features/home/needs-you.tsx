import type { ReactNode } from "react";
import { useNavigate } from "react-router";
import { Button } from "@/components/ui/button";
import {
  type Batch,
  type Library,
  type ShortOfRoom,
  useDoneBatches,
  useDuplicateCounts,
  useSeenBatch,
  useShortOfRoom,
} from "@/lib/engine";
import { openFolder, useExplorer } from "@/lib/explorer";
import { count, size } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Status by shape, as everywhere in Mado: done is solid, working pulses, waiting is hollow, a
 * problem is hatched. */
const SHAPES = {
  done: "status-done rounded-full",
  working: "status-working rounded-full",
  waiting: "status-waiting rounded-full",
  problem: "status-problem rounded-2",
} as const;

// A row's one action: quiet, as the page's one primary action is Pick pictures.
const ACTION = "bg-transparent font-medium";

/**
 * What needs the owner, a line each with its one action, and only while something does: a drive
 * short of room (the queue it paused, else what's set aside there, or the drive itself), a batch
 * done ("Holiday is ready for the TV", whose folder opening lets it go), duplicates and bursts to
 * review, and pictures that won't open. Nothing needs the owner, it isn't there.
 */
export function NeedsYou({ library, onSeeWhich }: { library: Library; onSeeWhich: () => void }) {
  const done = useDoneBatches().data ?? [];
  const short = useShortOfRoom().data ?? [];
  const duplicates = useDuplicateCounts().data;
  const seen = useSeenBatch();
  const explorer = useExplorer();
  const navigate = useNavigate();
  const unopened = Math.max(library.broken - library.damaged, 0);
  const review = duplicates !== undefined && duplicates.pictures > 0;
  if (!short.length && !done.length && !review && unopened === 0) return null;
  return (
    <section
      aria-labelledby="needs"
      className="flex animate-fade-up flex-col rounded-8 border border-edge bg-glass"
    >
      {/* A whole line height, so what follows sits on whole pixels and the rows below line up. */}
      <h2 id="needs" className="type-eyebrow px-4.5 pt-3.5 pb-2.5 leading-4">
        Needs you
      </h2>
      <ul className="flex flex-col">
        {short.map((drive) => (
          <Row
            key={drive.drive}
            shape="problem"
            title={
              <>
                <span className="font-mono font-medium">{drive.drive}</span> is short of room
              </>
            }
            detail={roomWords(drive)}
          >
            {/* Paused, the queue's card has every choice; else the way is to make room. */}
            {drive.why === "paused" ? (
              <Button size="sm" className={ACTION} onClick={() => void navigate("/queue")}>
                Open the queue
              </Button>
            ) : drive.quarantine > 0 ? (
              <Button size="sm" className={ACTION} onClick={() => void navigate("/settings/data")}>
                See what's set aside
              </Button>
            ) : (
              <Button
                size="sm"
                className={ACTION}
                onClick={() => explorer.run(() => openFolder(`${drive.drive}\\`))}
              >
                Open {drive.drive}
              </Button>
            )}
          </Row>
        ))}
        {done.map((batch) => (
          <Row key={batch.id} shape="done" title={readyWords(batch)} detail={madeWords(batch)}>
            <Button
              size="sm"
              className={ACTION}
              onClick={() => {
                const folder = batch.folder;
                if (folder) explorer.run(() => openFolder(folder));
                seen.mutate({ path: `/batches/${batch.id}/seen` });
              }}
            >
              {batch.folder ? "Open folder" : "Done"}
            </Button>
          </Row>
        ))}
        {review && (
          <Row
            shape={duplicates.looking ? "working" : "waiting"}
            title={
              <>
                <span className="font-mono font-medium">{count(duplicates.pictures)}</span>{" "}
                duplicates and bursts{duplicates.looking ? " so far" : ""}
              </>
            }
            detail={
              duplicates.looking
                ? `Still looking: ${count(duplicates.looking.looked)} of ${count(duplicates.looking.of)} looked at.`
                : "Keep the sharpest of each; the rest wait in quarantine for 30 days."
            }
          >
            <Button size="sm" className={ACTION} onClick={() => void navigate("/duplicates")}>
              Review
            </Button>
          </Row>
        )}
        {unopened > 0 && (
          <Row
            shape="problem"
            title={
              <>
                <span className="font-mono font-medium">{count(unopened)}</span>{" "}
                {unopened === 1 ? "picture won't open" : "pictures won't open"}
              </>
            }
            detail={
              unopened === 1
                ? "Its file is damaged or was only half copied; Mado left it as it is."
                : "Their files are damaged or were only half copied; Mado left them as they are."
            }
          >
            <Button size="sm" className={ACTION} onClick={onSeeWhich}>
              See which
            </Button>
          </Row>
        )}
      </ul>
      {explorer.problem && (
        <p role="alert" className="border-edge border-t px-4.5 py-2.5 text-13 text-broken-fg">
          {explorer.problem}
        </p>
      )}
    </section>
  );
}

/** A line of Needs you: its shape, what it is and more about it, and its one action. */
function Row(props: {
  shape: keyof typeof SHAPES;
  title: ReactNode;
  detail: string;
  children: ReactNode;
}) {
  return (
    <li className="flex items-center gap-3.5 border-edge border-t px-4.5 py-2.5">
      <span aria-hidden="true" className={cn("size-3 shrink-0", SHAPES[props.shape])} />
      <p className="min-w-0 flex-1 text-14 leading-snug">
        <span className="font-semibold">{props.title}</span>
        <span className="text-fg-muted"> · {props.detail}</span>
      </p>
      {props.children}
    </li>
  );
}

/** Why a drive is short of room, in a sentence: "3.4 GB is free there, and the queue needs 4.6
 * GB." */
function roomWords(drive: ShortOfRoom): string {
  const free = size(drive.free);
  if (drive.why === "paused")
    return `The queue paused itself: ${free} is free there, and it needs ${size(drive.queue)}.`;
  if (drive.why === "queue")
    return `${free} is free there, and the queue needs ${size(drive.queue)}.`;
  return drive.quarantine > 0
    ? `Only ${free} is free there; ${size(drive.quarantine)} waits in its quarantine.`
    : `Only ${free} is free there.`;
}

const FOR: Record<string, string> = {
  phone: "the phone",
  tablet: "the tablet",
  laptop: "the laptop",
  monitor: "the monitor",
  ultrawide: "the ultrawide",
  tv: "the TV",
  screen: "your screen",
};

/** "Holiday is ready for the TV", "Scans is ready to print", "Holiday has Warm film". */
function readyWords(batch: Batch): string {
  if (batch.purpose === "print") return `${batch.source} is ready to print`;
  if (batch.purpose) return `${batch.source} is ready for ${FOR[batch.purpose] ?? "its screen"}`;
  return batch.look ? `${batch.source} has ${batch.look}` : `${batch.source} is ready`;
}

/** "48 made for TV 8K overnight, as new pictures in Holiday › Edited."; a batch that was just
 * Save, "240 saved as JPEG, as new pictures beside the originals." */
function madeWords(batch: Batch): string {
  const what = [
    batch.madeFor ? `for ${batch.madeFor}` : null,
    batch.look ? `with ${batch.look}` : null,
  ]
    .filter(Boolean)
    .join(", ");
  const started = batch.startedAt ? new Date(batch.startedAt).getHours() : 12;
  const overnight = started >= 23 || started < 7 ? " overnight" : "";
  const where =
    batch.how === "replace"
      ? "in place of their originals"
      : batch.into === "beside the originals"
        ? "as new pictures beside the originals"
        : `as new pictures in ${batch.into}`;
  const failed = batch.failed ? ` ${count(batch.failed)} didn't work: the queue says why.` : "";
  const made = batch.savedAs ? `saved as ${batch.savedAs}` : `made${what ? ` ${what}` : ""}`;
  return `${count(batch.done)} ${made}${overnight}, ${where}.${failed}`;
}
