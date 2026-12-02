import { useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogFooter,
  DialogHeader,
} from "@/components/ui/dialog";
import { type DriveAside, useEmptyQuarantine, useQuarantine } from "@/lib/engine";
import { count, size } from "@/lib/format";
import { Panel } from "./panel";

/**
 * Set aside, in Settings › Your data: what waits in quarantine on each drive (pictures the owner
 * deleted, replaced originals, the originals of pictures shrunk, duplicates set aside and pictures
 * taken away, each kept 30 days, then cleared out), and emptying a drive's now, asked twice:
 * first saying plainly what it deletes, then that it can't be undone. Shrinking's space comes back
 * only once its originals go, so emptying is how to have it sooner.
 */
export function SetAsidePanel() {
  const found = useQuarantine();
  const [emptying, setEmptying] = useState<DriveAside | null>(null);
  const drives = found.data ?? [];
  return (
    <Panel
      title="Set aside"
      note="Pictures you deleted, originals replaced or shrunk, and duplicates, each kept 30 days, then cleared out: the room they take comes back then."
    >
      {drives.length === 0 && found.data && (
        <p className="text-13 text-fg-muted">Nothing is set aside.</p>
      )}
      <ul className="flex flex-col">
        {drives.map((drive) => (
          <li
            key={drive.drive}
            className="flex flex-wrap items-center gap-3 border-rule border-t py-2.5 first:border-t-0"
          >
            <span className="flex-[1_1_260px] text-14">
              <span className="font-mono">{drive.folder}</span> ·{" "}
              <span className="font-mono">{size(drive.bytes)}</span>
            </span>
            <Button size="sm" variant="danger" onClick={() => setEmptying(drive)}>
              Empty now…
            </Button>
          </li>
        ))}
      </ul>
      {found.isError && (
        <p role="alert" className="text-13 text-broken-fg">
          {found.error.message}
        </p>
      )}
      {emptying && <EmptyNow drive={emptying} onClose={() => setEmptying(null)} />}
    </Panel>
  );
}

/** What a drive's quarantine holds, kind by kind, in plain words. */
function heldIn(drive: DriveAside): string[] {
  const kinds: [number, string, string][] = [
    [drive.deleted, "picture you deleted", "pictures you deleted"],
    [drive.duplicates, "duplicate set aside", "duplicates and bursts set aside"],
    [drive.originals, "original a made picture replaced", "originals made pictures replaced"],
    [drive.made, "picture Mado made that you took away", "pictures Mado made that you took away"],
    [drive.shrunk, "original of a picture Mado shrank", "originals of pictures Mado shrank"],
  ];
  return kinds
    .filter(([n]) => n > 0)
    .map(([n, one, many]) => `${count(n)} ${n === 1 ? one : many}`);
}

/** Emptying a drive's quarantine, asked twice: what it deletes, then that it can't be undone. */
function EmptyNow({ drive, onClose }: { drive: DriveAside; onClose: () => void }) {
  const empty = useEmptyQuarantine();
  const [sure, setSure] = useState(false);
  const pictures = `${count(drive.pictures)} ${drive.pictures === 1 ? "picture" : "pictures"}`;
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="w-[min(32rem,calc(100vw-2rem))]">
        {sure ? (
          <DialogHeader
            title={`Delete ${pictures} for good?`}
            description="This can't be undone: History can't put them back afterwards."
          />
        ) : (
          <DialogHeader
            title={`Empty ${drive.drive}'s quarantine?`}
            description={`${drive.folder} holds ${pictures}, ${size(drive.bytes)}, each waiting out its 30 days.`}
          />
        )}
        <DialogBody>
          {sure ? (
            <p className="text-13 text-fg-muted leading-normal">
              Windows' Recycle Bin won't have them either. History keeps a line saying you emptied
              it.
            </p>
          ) : (
            <>
              <ul className="flex list-disc flex-col gap-1 pl-5 text-14">
                {heldIn(drive).map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
              <p className="text-13 text-fg-muted leading-normal">
                Emptying it deletes them for good now, before their days are up, with the files that
                went beside them. Mado deletes only what's in its quarantine: nothing else on{" "}
                {drive.drive} changes.
              </p>
            </>
          )}
          {empty.isError && (
            <p role="alert" className="text-13 text-broken-fg">
              {empty.error.message}
            </p>
          )}
        </DialogBody>
        <DialogFooter>
          <span />
          {sure ? (
            <span className="flex gap-2">
              <Button variant="ghost" onClick={() => setSure(false)}>
                Go back
              </Button>
              <Button
                variant="danger"
                disabled={empty.isPending}
                onClick={() =>
                  empty.mutate(
                    { path: "/quarantine/empty", body: { drive: drive.drive } },
                    { onSuccess: onClose },
                  )
                }
              >
                Delete them for good
              </Button>
            </span>
          ) : (
            <span className="flex gap-2">
              <Button variant="ghost" onClick={onClose}>
                Keep it
              </Button>
              <Button variant="danger" onClick={() => setSure(true)}>
                Empty it…
              </Button>
            </span>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
