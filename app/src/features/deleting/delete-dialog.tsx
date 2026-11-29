import { useEffect, useId, useRef, useState } from "react";
import { Skeleton } from "@/components/skeleton";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogFooter,
  DialogHeader,
} from "@/components/ui/dialog";
import {
  type Change,
  type DeletingPicture,
  type DeletingPlan,
  type DeletingWhy,
  type PictureRef,
  pictureAddress,
  useChange,
  useDelete,
  useDeletingPlan,
  usePictureImage,
  useStopChange,
} from "@/lib/engine";
import { count, pictures as picturesWord, size } from "@/lib/format";
import { useDeleting } from "./deleting";

const SHOWN = 6; // pictures shown in the card

/**
 * Deleting pictures, asked first, as no board draws it: a card in the duplicates review's and
 * Settings' patterns naming what goes ("Delete 3 pictures?"), what they hold and that they wait in
 * quarantine for 30 days where History can put them back; the files beside them that go with
 * them; a camera's RAW or JPEG of the same moment, staying unless ticked; favourites and the
 * wallpaper; what the page chose and didn't save; and what can't go and why. Once asked, it says
 * how far it's got, with Stop. Always asked: there's no "don't ask again".
 */
export function DeleteDialog(props: {
  pictures: DeletingPicture[];
  /** What the page chose for it and hasn't saved ("2 edits and its fixes"): it goes with it. */
  unsaved?: string | null;
  onClose: () => void;
  /** It's over: what it did, what it was asked, and whether the RAWs and JPEGs went too. */
  onDone?: (change: Change, plan: DeletingPlan, partners: boolean) => void;
}) {
  const [asked] = useState(props.pictures); // what was shown as it opened
  const plan = useDeletingPlan(asked);
  const remove = useDelete();
  const stop = useStopChange();
  const { running, follow } = useDeleting();
  const [partners, setPartners] = useState(false);
  const [started, setStarted] = useState<number | null>(null);
  const partnerId = useId();
  const open = useRef(true);
  const { onDone, onClose } = props;
  useEffect(() => {
    open.current = true;
    return () => {
      open.current = false;
    };
  }, []);
  const found = plan.data;
  const going = running && running.id === started ? running : null;
  // A change Mado was making as the card opened: once it's over, what goes is asked again, as
  // it may have renamed or deleted some of these.
  const before = useChange(found?.running?.id ?? null);
  const waiting = found?.running ? (before.data?.state ?? "running") === "running" : false;
  const refetch = plan.refetch;
  const ended = Boolean(found?.running) && before.data !== undefined && !waiting;
  useEffect(() => {
    if (ended) void refetch();
  }, [ended, refetch]);

  function start(chosen: DeletingPlan) {
    // Followed from the request itself, not the card: closed while it's sent, the deleting is
    // still followed and told of at the window's foot.
    remove
      .mutateAsync({ path: `/deleting/${chosen.id}`, body: { partners } })
      .then((change) => {
        if (open.current) setStarted(change.id);
        follow(change, (over) => {
          if (!open.current) return; // closed meanwhile: the note at the window's foot tells
          onDone?.(over, chosen, partners);
          onClose();
        });
      })
      .catch(() => undefined); // said in the card, by `remove.error`
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="w-[min(34rem,calc(100vw-2rem))]">
        <DialogHeader
          title={found ? titleOf(found, partners) : "Delete…"}
          description={found ? descriptionOf(found, partners) : "Looking at what goes…"}
        />
        <DialogBody>
          {plan.isError && (
            <p role="alert" className="text-13 text-broken-fg">
              {plan.error.message}
            </p>
          )}
          {!found && !plan.isError && (
            <div role="status" aria-label="Looking at what goes" className="flex gap-2">
              {["a", "b", "c"].map((each) => (
                <Skeleton key={each} className="h-14 w-19 rounded-4" />
              ))}
            </div>
          )}
          {found && going && <Progress change={going} />}
          {found && !going && (
            <>
              {found.shown.length > 0 && <Shown plan={found} />}
              {(partners ? found.sidecarsWith : found.sidecars) > 0 && (
                <p className="text-13 text-fg-muted">{sidecarsSaid(found, partners)}</p>
              )}
              {found.partners > 0 && (
                <div className="flex flex-col gap-1">
                  <label
                    htmlFor={partnerId}
                    className="flex cursor-pointer items-start gap-2 text-13"
                  >
                    <input
                      id={partnerId}
                      type="checkbox"
                      checked={partners}
                      onChange={(event) => setPartners(event.target.checked)}
                      className="mt-0.5 size-4 accent-[var(--color-accent)]"
                    />
                    <span>{partnersLabel(found)}</span>
                  </label>
                  <p className="pl-6 text-12 text-fg-faint leading-normal">{partnersSaid(found)}</p>
                </div>
              )}
              {notesOf(found, partners, props.unsaved ?? null).map((note) => (
                <p key={note} className="text-13 text-fg-muted leading-normal">
                  {note}
                </p>
              ))}
              {found.left.length > 0 && <Left left={found.left} />}
              {waiting && (
                <p role="status" className="text-13 text-fg-muted">
                  Mado is still making a change you approved before: deleting can start once that's
                  done.
                </p>
              )}
            </>
          )}
          {remove.isError && (
            <p role="alert" className="text-13 text-broken-fg">
              {remove.error.message}
            </p>
          )}
        </DialogBody>
        <DialogFooter>
          <span />
          {going ? (
            <span className="flex gap-2">
              <Button
                size="sm"
                disabled={stop.isPending}
                onClick={() => stop.mutate({ path: `/changes/${going.id}/stop` })}
              >
                Stop after this one
              </Button>
            </span>
          ) : found && found.pictures > 0 ? (
            <span className="flex gap-2">
              <Button variant="ghost" size="sm" onClick={onClose}>
                {found.pictures === 1 ? "Keep it" : "Keep them"}
              </Button>
              <Button
                variant="danger"
                size="sm"
                disabled={remove.isPending || started !== null || waiting || plan.isFetching}
                onClick={() => start(found)}
              >
                {buttonOf(found, partners)}
              </Button>
            </span>
          ) : (
            <Button variant="ghost" size="sm" onClick={onClose}>
              Close
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** The pictures that go, the first few as thumbnails, how many more beside them. */
function Shown({ plan }: { plan: DeletingPlan }) {
  const more = plan.pictures - plan.shown.length;
  return (
    <ul aria-label="Pictures that go" className="flex flex-wrap gap-2">
      {plan.shown.slice(0, SHOWN).map((picture, at) => (
        <li key={picture.id}>
          <Thumb picture={picture} name={plan.names[at] ?? ""} />
        </li>
      ))}
      {more > 0 && (
        <li className="flex h-14 min-w-19 items-center justify-center rounded-4 bg-raised px-2 font-mono text-12 text-fg-muted">
          +{count(more)}
        </li>
      )}
    </ul>
  );
}

function Thumb({ picture, name }: { picture: PictureRef; name: string }) {
  const image = usePictureImage(pictureAddress(picture, "thumbnail"));
  return image.address ? (
    <img
      src={image.address}
      alt={name}
      title={name}
      className="h-14 w-19 animate-fade-in rounded-4 object-cover"
    />
  ) : (
    <span title={name} className="block h-14 w-19 rounded-4 bg-raised" />
  );
}

/** How far it's got: "Moving 340 of 1,000 into quarantine", the picture it's on, a bar. */
function Progress({ change }: { change: Change }) {
  // A region with a progress bar, as the renaming's is, so it isn't read aloud at every step.
  const percent = change.asked > 0 ? Math.round(Math.min(1, change.done / change.asked) * 100) : 0;
  return (
    <section aria-label="Deleting" className="flex flex-col gap-2">
      <p className="text-14">
        Moving <span className="font-mono">{count(change.done)}</span> of{" "}
        <span className="font-mono">{count(change.asked)}</span> into quarantine…
      </p>
      <div
        role="progressbar"
        aria-label="Deleting pictures"
        aria-valuenow={percent}
        aria-valuemin={0}
        aria-valuemax={100}
        className="h-1.5 overflow-hidden rounded-full bg-track"
      >
        <div
          className="h-full rounded-full bg-accent transition-[width] duration-200 ease-mado"
          style={{ width: `${percent}%` }}
        />
      </div>
      {change.current && (
        <p className="truncate font-mono text-12 text-fg-faint">{change.current}</p>
      )}
      <p className="text-12 text-fg-faint">
        Each is checked first and moved whole, with the files beside it. Closing this lets it go on:
        a note says when it's done.
      </p>
    </section>
  );
}

/** Why pictures stay, after "Harbour at dusk.jpg stays:" or "2 pictures stay:". */
const WHY: Record<DeletingWhy, [string, string]> = {
  gone: ["it isn't in your library any more", "they aren't in your library any more"],
  changed: [
    "it changed since you chose it, so look at it again first",
    "they changed since you chose them, so look at them again first",
  ],
  pasted: [
    "it's a picture you pasted, kept in Mado's own folder, which Mado lets go by itself a month after you last open it",
    "they're pictures you pasted, kept in Mado's own folder, which Mado lets go by itself a month after you last open one",
  ],
  aside: ["it's in a quarantine already", "they're in a quarantine already"],
  queued: [
    "it's waiting in the queue, so delete it once it's made",
    "they're waiting in the queue, so delete them once they're made",
  ],
  away: ["it's on a drive that isn't connected", "they're on a drive that isn't connected"],
  unlisted: ["it's in a folder Mado couldn't look in", "they're in a folder Mado couldn't look in"],
};

/** What can't go now, a line for each reason. */
function Left({ left }: { left: DeletingPlan["left"] }) {
  return (
    <div className="flex flex-col gap-1 rounded-6 border border-edge bg-tint/3 px-3 py-2.5 text-13">
      {left.map((each) => (
        <p key={each.why} className="text-fg-muted leading-normal">
          <span className="font-semibold text-fg">
            {each.count === 1 ? (each.names[0] ?? "One") : `${count(each.count)} pictures`}
          </span>{" "}
          {each.count === 1 ? "stays" : "stay"}: {WHY[each.why][each.count === 1 ? 0 : 1]}.
        </p>
      ))}
    </div>
  );
}

function going(plan: DeletingPlan, partners: boolean): number {
  return plan.pictures + (partners ? plan.partners : 0);
}

/** "Delete Harbour at dusk.jpg?", "Delete 3 pictures?". */
function titleOf(plan: DeletingPlan, partners: boolean): string {
  const n = going(plan, partners);
  if (n === 0) return "Nothing can be deleted now";
  if (n === 1 && plan.names[0]) return `Delete ${plan.names[0]}?`;
  return `Delete ${picturesWord(n)}?`;
}

/** "12.4 MB · It waits in quarantine on D: for 30 days, and History can put it back." */
function descriptionOf(plan: DeletingPlan, partners: boolean): string {
  const n = going(plan, partners);
  if (n === 0) return "The pictures stay as they are.";
  const held = size(plan.bytes + (partners ? plan.partnerBytes : 0));
  const on = plan.drives.length === 1 ? ` on ${plan.drives[0]}` : "";
  return n === 1
    ? `${held} · It waits in quarantine${on} for 30 days, and History can put it back.`
    : `${held} · They wait in quarantine${on} for 30 days, and History can put them back.`;
}

function buttonOf(plan: DeletingPlan, partners: boolean): string {
  const n = going(plan, partners);
  return n === 1 ? "Delete it" : `Delete ${picturesWord(n)}`;
}

/** "With the file beside it: IMG_4821.xmp", "With 3 files beside them: … and 1 more". */
function sidecarsSaid(plan: DeletingPlan, partners: boolean): string {
  const all = partners ? plan.sidecarsWith : plan.sidecars;
  const names = (partners ? plan.sidecarNamesWith : plan.sidecarNames).slice(0, 2);
  const more = all - names.length;
  const listed = more > 0 ? `${names.join(", ")} and ${count(more)} more` : names.join(" and ");
  const beside = going(plan, partners) === 1 ? "beside it" : "beside them";
  return all === 1
    ? `With the file ${beside}, which goes too: ${listed}.`
    : `With the ${count(all)} files ${beside}, which go too: ${listed}.`;
}

/** "Also delete IMG_4821.CR3", "Also delete the 3 RAWs of the same moments". */
function partnersLabel(plan: DeletingPlan): string {
  if (plan.partners === 1) return `Also delete ${plan.partnerNames[0] ?? "the other"}`;
  const kind = plan.partnerRaws === plan.partners ? "RAWs" : "pictures";
  return `Also delete the ${count(plan.partners)} ${kind} of the same moments`;
}

/** What one partner is, by its own file: "The camera's RAW", "The HEIC", "The JPEG". */
function partnerKind(plan: DeletingPlan): string {
  if (plan.partnerRaws === 1) return "The camera's RAW";
  const name = plan.partnerNames[0] ?? "";
  const extension = name.includes(".") ? name.split(".").pop()?.toUpperCase() : undefined;
  return extension ? `The ${extension === "JPG" ? "JPEG" : extension}` : "The picture";
}

function partnersSaid(plan: DeletingPlan): string {
  const held = size(plan.partnerBytes);
  if (plan.partners === 1) {
    return `${partnerKind(plan)} of the same moment, ${held}. Left unticked, it stays in your library.`;
  }
  return `Each is the same moment as one you chose, ${held} in all. Left unticked, they stay in your library.`;
}

/** What else the owner should know before they say: favourites, the wallpaper, unsaved choices. */
function notesOf(plan: DeletingPlan, partners: boolean, unsaved: string | null): string[] {
  const notes: string[] = [];
  const loved = partners ? plan.favouritesWith : plan.favourites;
  if (loved === 1 && plan.favouriteNames[0] && plan.pictures === 1) {
    notes.push("It's one of your favourites: put back, it's a favourite again.");
  } else if (loved === 1) {
    notes.push("One of them is a favourite: put back, it's a favourite again.");
  } else if (loved > 1) {
    notes.push(`${count(loved)} are favourites: put back, they're favourites again.`);
  }
  if ((partners ? plan.wallpaperWith : plan.wallpaper).length > 0) {
    notes.push(
      going(plan, partners) === 1
        ? "It's on your desktop now. Your wallpaper stays as it is: it's Mado's own copy."
        : "Your desktop shows one of them now. Your wallpaper stays as it is: it's Mado's own copy.",
    );
  }
  if (partners ? plan.dailyWith : plan.daily) {
    notes.push(
      going(plan, partners) === 1
        ? "The daily wallpaper won't choose it while it's deleted."
        : "The daily wallpaper won't choose them while they're deleted.",
    );
  }
  if (unsaved) {
    notes.push(
      `What you chose for it on this page (${unsaved}) isn't saved: deleting lets it go, and putting the picture back doesn't bring it back.`,
    );
  }
  return notes;
}
