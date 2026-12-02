import { type Ref, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogFooter,
  DialogHeader,
} from "@/components/ui/dialog";
import {
  type Face,
  type Person,
  type TakenOut,
  usePeopleAction,
  usePeopleState,
  usePictureFaces,
} from "@/lib/engine";
import { count } from "@/lib/format";
import { FaceSquare } from "./face-square";
import { NameField, sameName } from "./name-field";
import { type Same, SameName, useEveryone } from "./person-top";

const MOST = 10; // faces shown before "and 12 more" (a crowd's)

/**
 * Who's in a picture, under its name where the page says what the picture is: the people named,
 * each a small round face and their name, then the faces not named yet, each a round face alone;
 * a click (or Enter) opens a card over the page with what can be said of it: a name typed (the
 * owner's own names offered), their pictures, or "Not Ana". People someone hid are left out;
 * faces too small, cut off or turned away to tell are counted in words. Its page gives it a key
 * per picture, so "and 12 more" and a card open never carry over to the next.
 */
export function PicturePeople({ id }: { id: number }) {
  const state = usePeopleState().data;
  const on = state?.on ?? false;
  const found = usePictureFaces(id, on).data;
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState<Face | null>(null);
  const firstMore = useRef<HTMLButtonElement>(null);
  // "and 12 more" gone, the focus goes on to the first of them.
  useEffect(() => {
    if (all) firstMore.current?.focus();
  }, [all]);
  if (!on || !found || found.state !== "read") return null;
  // The named first, then the rest, each in the picture's order from its left.
  const faces = found.faces
    .filter((face) => !face.hidden)
    .sort((a, b) => Number(a.name === null) - Number(b.name === null));
  const unread = unreadWords(found.small, found.edge, found.turned);
  if (faces.length === 0 && !unread) return null;
  const shown = all ? faces : faces.slice(0, MOST);
  const unnamed = new Map(
    faces.filter((face) => face.name === null).map((face, index) => [face.id, index + 1]),
  );
  return (
    <>
      <ul
        aria-label="Who's in it"
        className="flex max-w-130 flex-wrap items-center gap-1.5 text-12"
      >
        {shown.map((face, index) => (
          <li key={face.id}>
            <FaceButton
              face={face}
              number={unnamed.get(face.id) ?? 0}
              ref={index === MOST ? firstMore : undefined}
              onOpen={() => setOpen(face)}
            />
          </li>
        ))}
        {faces.length > shown.length && (
          <li>
            <Button
              size="sm"
              variant="ghost"
              className="min-h-7 px-2 text-12"
              onClick={() => setAll(true)}
            >
              and {count(faces.length - shown.length)} more
            </Button>
          </li>
        )}
        {unread && <li className="text-fg-faint">{unread}</li>}
      </ul>
      <Dialog open={open !== null} onOpenChange={(now) => !now && setOpen(null)}>
        {open && <FaceCard face={open} onDone={() => setOpen(null)} />}
      </Dialog>
    </>
  );
}

/** "2 faces too small: Mado can't tell who they are", "3 faces too small or turned away: …". */
export function unreadWords(small: number, edge: number, turned: number): string | null {
  const total = small + edge + turned;
  if (total === 0) return null;
  const kinds = [
    small ? "too small" : "",
    edge ? "cut off by the edge" : "",
    turned ? "turned away" : "",
  ].filter(Boolean);
  const why = kinds.length === 1 ? kinds[0] : `${kinds.slice(0, -1).join(", ")} or ${kinds.at(-1)}`;
  const faces = total === 1 ? "A face" : `${count(total)} faces`;
  return `${faces} ${why}: Mado can't tell who ${total === 1 ? "it is" : "they are"}.`;
}

/** A named face, its face and name; one not named yet, its face alone, told apart by its number
 * among them ("Face 2, not named yet"). */
function FaceButton(props: {
  face: Face;
  number: number;
  onOpen: () => void;
  ref?: Ref<HTMLButtonElement>;
}) {
  const { face, onOpen } = props;
  if (face.name) {
    return (
      <button
        ref={props.ref}
        type="button"
        onClick={onOpen}
        aria-label={`${face.name}: what to say of them`}
        className="press inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-edge bg-glass py-0.5 pr-2.5 pl-0.5 font-medium hover:bg-tint/6"
      >
        <FaceSquare face={face} className="size-5" />
        {face.name}
      </button>
    );
  }
  return (
    <button
      ref={props.ref}
      type="button"
      onClick={onOpen}
      aria-label={`Face ${props.number}, not named yet: add a name`}
      title="Add a name"
      className="press inline-flex cursor-pointer rounded-full border border-edge p-0.5 hover:bg-tint/6"
    >
      <FaceSquare face={face} className="size-5" />
    </button>
  );
}

/** What can be said of a face, in a card over the page: its name, their pictures, or that it
 * isn't them. */
function FaceCard(props: { face: Face; onDone: () => void }) {
  const { face } = props;
  const everyone = useEveryone().people;
  const name = usePeopleAction<Person>("PUT");
  const not = usePeopleAction<TakenOut>();
  const [same, setSame] = useState<Same | null>(null);
  const called = face.name;

  function named(typed: string) {
    const cleaned = typed.split(/\s+/).filter(Boolean).join(" ");
    if (!cleaned) return;
    const other = everyone.find((each) => each.id !== face.person && sameName(each.name, cleaned));
    // A face of someone not named yet, who's someone named: asked first, as their pictures join.
    // The field stays, with what was typed, till the owner says.
    if (other && face.person !== null) {
      setSame({ other, typed: cleaned, hidden: face.hidden });
      return;
    }
    name.mutate(
      { path: `/faces/${face.id}/name`, body: { name: other?.name ?? cleaned } },
      { onSuccess: props.onDone },
    );
  }

  return (
    <DialogContent className="w-[min(26rem,calc(100vw-2rem))]">
      <DialogHeader
        title={called ?? "Who is this?"}
        description={
          called
            ? "Named by you."
            : face.person !== null
              ? "Mado has seen them in other pictures too. Only you can name them."
              : "Mado has seen them in this picture alone. Only you can name them."
        }
      />
      <DialogBody className="flex flex-col gap-3.5">
        <div className="flex items-start gap-4">
          <FaceSquare face={face} className="size-20" />
          {!called && (
            <NameField
              label="Their name"
              start=""
              names={everyone.filter((each) => !each.hidden).map((each) => each.name ?? "")}
              busy={name.isPending}
              onDone={named}
              onCancel={props.onDone}
            />
          )}
        </div>
        {(name.isError || not.isError) && (
          <p role="alert" className="text-13 text-broken-fg">
            {(name.error ?? not.error)?.message}
          </p>
        )}
      </DialogBody>
      {face.person !== null && (
        <DialogFooter>
          <Button
            size="sm"
            variant="ghost"
            className="mr-auto font-medium"
            disabled={not.isPending}
            onClick={() =>
              not.mutate({ path: `/faces/${face.id}/not` }, { onSuccess: props.onDone })
            }
          >
            {called ? `Not ${called}` : "Not the same person"}
          </Button>
          {face.shown && (
            <Button asChild size="sm" className="font-medium">
              <Link to={`/library?person=${face.person}`}>
                {called ? `${called}'s pictures` : "Their pictures"}
              </Link>
            </Button>
          )}
        </DialogFooter>
      )}
      <SameName
        same={same}
        busy={name.isPending}
        onClose={() => setSame(null)}
        onJoin={(other) => {
          setSame(null);
          name.mutate(
            { path: `/faces/${face.id}/name`, body: { name: other.name } },
            { onSuccess: props.onDone },
          );
        }}
      />
    </DialogContent>
  );
}
