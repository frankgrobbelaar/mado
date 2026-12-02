import { ChevronLeft, Pencil } from "lucide-react";
import { type RefObject, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogFooter,
  DialogHeader,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { MenuItem, MenuSeparator, RowMenu } from "@/components/ui/menu";
import { EngineError, type Person, usePeople, usePeopleAction, usePerson } from "@/lib/engine";
import { pictures as picturesWord } from "@/lib/format";
import { cn } from "@/lib/utils";
import { FaceSquare, personFace } from "./face-square";
import { NameField, sameName } from "./name-field";

/** A person's page opened after two people were joined: the focus starts on their name, as the
 * card it came from is gone. */
const FOCUS_NAME = "person-name";

/** Who a name typed belongs to already, asked before two people join. */
export interface Same {
  other: Person;
  typed: string;
  /** The person (or face) being named is hidden: joined, they stay hidden. */
  hidden: boolean;
}

/**
 * The top of a person's pictures in the Library: the way back to People, their face, their name
 * (or "Add a name", typed in place), how many pictures they're in, and what can be said of them:
 * the same person as someone else, hidden or shown again. A name someone else has offers to join
 * them. Every action is a button or a menu item, so the keyboard reaches all of it.
 */
export function PersonTop(props: { id: number; nameRef?: RefObject<HTMLHeadingElement | null> }) {
  const { id } = props;
  const person = usePerson(id);
  const everyone = useEveryone();
  const navigate = useNavigate();
  const location = useLocation();
  const rename = usePeopleAction<Person>("PUT");
  const hide = usePeopleAction<Person>("PUT");
  const join = usePeopleAction<Person>();
  const [draft, setDraft] = useState<string | null>(null); // the name being typed
  const [asking, setAsking] = useState(false); // a name taken: who has it, asked afresh
  const [joining, setJoining] = useState(false);
  const [same, setSame] = useState<Same | null>(null);
  const ownHeading = useRef<HTMLHeadingElement>(null);
  const heading = props.nameRef ?? ownHeading;
  const renameButton = useRef<HTMLButtonElement>(null);
  const backToRename = useRef(false);
  const found = person.data;
  const called = found?.name ?? null;
  const others = everyone.people.filter((each) => each.id !== id);

  const focusAsked = (location.state as { focus?: string } | null)?.focus === FOCUS_NAME;
  useEffect(() => {
    if (focusAsked) heading.current?.focus();
  }, [focusAsked, heading]);

  // The name kept (or left as it was): the focus goes back to Rename, where it was.
  useEffect(() => {
    if (draft !== null || !backToRename.current) return;
    backToRename.current = false;
    renameButton.current?.focus();
  }, [draft]);

  function closeField() {
    backToRename.current = true;
    setDraft(null);
  }

  function named(typed: string) {
    const cleaned = typed.split(/\s+/).filter(Boolean).join(" ");
    if (cleaned === (called ?? "")) return closeField();
    const other = others.find((each) => sameName(each.name, cleaned));
    if (other) {
      // The field stays, with what was typed, till the owner says whether they're the same.
      setSame({ other, typed: cleaned, hidden: !!found?.hidden });
      return;
    }
    rename.mutate(
      { path: `/people/${id}/name`, body: { name: cleaned || null } },
      {
        onSuccess: closeField,
        onError: (error) => {
          // Someone the window didn't know of has the name: asked afresh, they're offered as
          // the same person. Someone in no picture now (theirs set aside) can't be: the
          // engine's words say why.
          if (!(error instanceof EngineError) || error.status !== 409) return;
          setAsking(true);
          void everyone
            .again()
            .then((fresh) => {
              const taken = fresh.find((each) => each.id !== id && sameName(each.name, cleaned));
              if (!taken) return;
              rename.reset();
              setSame({ other: taken, typed: cleaned, hidden: !!found?.hidden });
            })
            .finally(() => setAsking(false));
        },
      },
    );
  }

  function joinInto(other: Person) {
    // This person's faces join the other, who keeps their name (or takes this one's).
    join.mutate(
      { path: `/people/${other.id}/join`, body: { other: id } },
      {
        onSuccess: () =>
          void navigate(`/library?person=${other.id}`, {
            replace: true,
            state: { focus: FOCUS_NAME },
          }),
      },
    );
  }

  const problem = (rename.isError && !asking ? rename.error : null) ?? join.error ?? hide.error;
  return (
    <>
      <Button asChild size="sm" className="gap-1.5 pr-2.5 pl-1.5 font-normal">
        <Link to="/library?people=1">
          <ChevronLeft size={16} aria-hidden="true" />
          People
        </Link>
      </Button>
      <FaceSquare face={found ? personFace(found) : null} className="size-11" />
      {draft !== null ? (
        <NameField
          label="Their name"
          start={draft}
          names={others.filter((each) => !each.hidden).map((each) => each.name ?? "")}
          busy={rename.isPending || asking}
          focus
          onDone={named}
          onCancel={closeField}
        />
      ) : (
        <h1
          ref={heading}
          tabIndex={-1}
          className={cn("type-title outline-none", !called && "text-fg-muted")}
        >
          {found ? (called ?? "No name yet") : "…"}
        </h1>
      )}
      {found && draft === null && (
        <Button
          ref={renameButton}
          size="sm"
          className="bg-transparent font-medium"
          onClick={() => setDraft(called ?? "")}
          aria-label={called ? `Rename ${called}` : "Add a name"}
        >
          <Pencil size={14} aria-hidden="true" />
          {called ? "Rename" : "Add a name"}
        </Button>
      )}
      {found && (
        <p className="text-14 text-fg-muted">
          In <span className="font-mono text-fg">{picturesWord(found.pictures)}</span>, by the day
          they were taken
        </p>
      )}
      {found && (
        <RowMenu label={`More for ${called ?? "this person"}`}>
          <MenuItem onSelect={() => setJoining(true)}>The same person as…</MenuItem>
          <MenuSeparator />
          <MenuItem
            onSelect={() =>
              hide.mutate({ path: `/people/${id}/hidden`, body: { hidden: !found.hidden } })
            }
          >
            {found.hidden ? `Show ${called ?? "them"} again` : `Hide ${called ?? "them"}`}
          </MenuItem>
        </RowMenu>
      )}
      {found?.hidden && (
        <p role="status" className="flex basis-full items-center gap-2 text-13 text-fg-muted">
          <span aria-hidden="true" className="status-waiting size-2.5 shrink-0 rounded-full" />
          You hid {called ?? "this person"}: they're left out of People, search and their pictures'
          pages.
          <Button
            size="sm"
            variant="ghost"
            className="font-medium"
            onClick={() => hide.mutate({ path: `/people/${id}/hidden`, body: { hidden: false } })}
          >
            Show them again
          </Button>
        </p>
      )}
      {problem && (
        <p role="alert" className="basis-full text-13 text-broken-fg">
          {problem.message}
        </p>
      )}
      <SameName
        same={same}
        busy={join.isPending}
        onClose={() => setSame(null)}
        onJoin={(other) => {
          setSame(null);
          closeField();
          joinInto(other);
        }}
      />
      <JoinCard
        open={joining}
        person={found ?? null}
        people={others}
        busy={join.isPending}
        onClose={() => setJoining(false)}
        onJoin={(other) => {
          setJoining(false);
          joinInto(other);
        }}
      />
    </>
  );
}

/** A person whose page was open but who isn't there any more: joined with someone else, or every
 * face of theirs said not to be them. */
export function PersonGone() {
  return (
    <>
      <header className="page-top flex flex-wrap items-center gap-x-3.5 gap-y-2.5 pt-4.5">
        <Button asChild size="sm" className="gap-1.5 pr-2.5 pl-1.5 font-normal">
          <Link to="/library?people=1">
            <ChevronLeft size={16} aria-hidden="true" />
            People
          </Link>
        </Button>
        <h1 className="type-title">That person isn't there any more</h1>
      </header>
      <section className="flex max-w-180 flex-col items-start gap-2 rounded-8 border border-dash border-dashed bg-surface px-5 py-6">
        <p className="text-13 text-fg-muted leading-normal">
          They were joined with someone else, every face of theirs was said not to be them, or the
          faces were forgotten. Everyone Mado found is on People.
        </p>
        <Button asChild size="sm" className="mt-1">
          <Link to="/library?people=1">Show everyone</Link>
        </Button>
      </section>
    </>
  );
}

/** Everyone the owner might mean: the people shown and those hidden; `again` asks afresh. */
export function useEveryone(): { people: Person[]; again: () => Promise<Person[]> } {
  const shown = usePeople(false);
  const hidden = usePeople(true);
  const people = useMemo(
    () => [...(shown.data?.people ?? []), ...(hidden.data?.people ?? [])],
    [shown.data, hidden.data],
  );
  const { refetch: shownAgain } = shown;
  const { refetch: hiddenAgain } = hidden;
  const again = useCallback(async () => {
    const [first, second] = await Promise.all([shownAgain(), hiddenAgain()]);
    return [...(first.data?.people ?? []), ...(second.data?.people ?? [])];
  }, [shownAgain, hiddenAgain]);
  return { people, again };
}

/** A name someone else has: are they the same person? */
export function SameName(props: {
  same: Same | null;
  busy: boolean;
  onClose: () => void;
  onJoin: (other: Person) => void;
}) {
  const { same } = props;
  const stayHidden = !!same && (same.hidden || same.other.hidden);
  return (
    <Dialog open={same !== null} onOpenChange={(open) => !open && props.onClose()}>
      <DialogContent className="w-[min(28rem,calc(100vw-2rem))]">
        <DialogHeader
          title={same ? `Someone is called ${same.other.name} already` : ""}
          description="Two people can't share a name in Mado."
        />
        <DialogBody>
          {same && (
            <div className="flex items-center gap-3">
              <FaceSquare face={personFace(same.other)} className="size-12" />
              <p className="text-14 text-fg-muted">
                Is this {same.other.name}, who's in {picturesWord(same.other.pictures)}? If so,
                their pictures join, as one person called {same.other.name}
                {stayHidden ? ", hidden as you hid one of them." : "."}
              </p>
            </div>
          )}
        </DialogBody>
        <DialogFooter>
          <Button variant="ghost" size="sm" onClick={props.onClose}>
            Not the same
          </Button>
          <Button
            variant="primary"
            size="sm"
            disabled={props.busy || !same}
            onClick={() => same && props.onJoin(same.other)}
          >
            The same person
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** "The same person as…": everyone else, a filter as the owner types, one picked to join. */
function JoinCard(props: {
  open: boolean;
  person: Person | null;
  people: Person[];
  busy: boolean;
  onClose: () => void;
  onJoin: (other: Person) => void;
}) {
  const [filter, setFilter] = useState("");
  const words = filter.trim().toLowerCase();
  const listed = props.people.filter(
    (each) => !words || (each.name ?? "").toLowerCase().includes(words),
  );
  const called = props.person?.name;
  return (
    <Dialog open={props.open} onOpenChange={(open) => !open && props.onClose()}>
      <DialogContent className="w-[min(32rem,calc(100vw-2rem))]">
        <DialogHeader
          title={`Who else is ${called ?? "this person"}?`}
          description={
            called
              ? `Their pictures join, as one person with the name of the one you pick (or ${called}, when they have none). Hidden if either of them is.`
              : "Their pictures join, as one person with the name of the one you pick. Hidden if either of them is."
          }
        />
        <DialogBody className="flex flex-col gap-3">
          <Input
            type="search"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
            placeholder="Find someone by name"
            aria-label="Find someone by name"
            className="h-9 px-2.5 text-13"
          />
          {listed.length === 0 ? (
            <p className="text-13 text-fg-muted">
              {props.people.length === 0 ? "There's no one else yet." : "No one by that name."}
            </p>
          ) : (
            <ul className="flex max-h-80 flex-col gap-1 overflow-y-auto p-1">
              {listed.map((each) => (
                <li key={each.id}>
                  <button
                    type="button"
                    disabled={props.busy}
                    onClick={() => props.onJoin(each)}
                    className="press flex w-full cursor-pointer items-center gap-3 rounded-6 px-2 py-1.5 text-left hover:bg-tint/6"
                  >
                    <FaceSquare face={personFace(each)} className="size-9" />
                    <span className={cn("font-semibold text-14", !each.name && "text-fg-muted")}>
                      {each.name ?? "No name yet"}
                    </span>
                    <span className="ml-auto font-mono text-12 text-fg-faint">
                      {picturesWord(each.pictures)}
                      {each.hidden && " · hidden"}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </DialogBody>
        <DialogFooter>
          <Button variant="ghost" size="sm" onClick={props.onClose}>
            Cancel
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
