import { ShieldCheck } from "lucide-react";
import { useId, useState } from "react";
import { Link } from "react-router";
import { EngineProblem } from "@/components/engine-problem";
import { Loading, Skeleton } from "@/components/skeleton";
import { Button } from "@/components/ui/button";
import { Note } from "@/features/library/search-results";
import {
  type PeopleState,
  type Person,
  readingFaces,
  usePeople,
  usePeopleAction,
  usePeopleState,
} from "@/lib/engine";
import { count, pictures as picturesWord, size } from "@/lib/format";
import { cn } from "@/lib/utils";
import { FaceSquare, personFace } from "./face-square";

/**
 * People, a place in the Library beside Favourites, as no board draws it: in the Library's own
 * patterns (its header, a grid, the dashed panel an empty place has), each person a round face
 * with their name or "Add a name" and how many pictures they're in, most pictures first. Till the
 * owner says yes, it's an invitation saying plainly what Mado does and that it stays on this PC.
 */
export function PeoplePlace() {
  const state = usePeopleState();
  const now = state.data;
  const on = now?.on ?? false;
  const reading = readingFaces(now);
  const people = usePeople(false, on, reading);
  const listed = people.data;
  return (
    <>
      <div className="page-top flex flex-col gap-3.5 pt-4.5">
        <header className="flex flex-wrap items-center gap-x-3.5 gap-y-2.5">
          <h1 className="type-title">People</h1>
          <p className="min-w-0 text-14 text-fg-muted">
            {!now ? (
              "…"
            ) : on && listed ? (
              <>
                <span className="font-mono text-fg">{count(listed.people.length)}</span>{" "}
                {listed.people.length === 1 ? "person" : "people"}, those in the most pictures first
              </>
            ) : (
              "Found and kept on this PC"
            )}
          </p>
          {on && (
            <Button asChild size="sm" variant="ghost" className="ml-auto font-medium">
              <Link to="/settings/general">People in Settings</Link>
            </Button>
          )}
        </header>
      </div>
      <EngineProblem queries={[state, people]} />
      {!now && (
        <Loading label="Loading people" queries={[state]}>
          <Skeleton className="h-40 rounded-8" />
        </Loading>
      )}
      {now && !on && <Invitation state={now} />}
      {now && on && (
        <>
          <PeopleNotes state={now} />
          {!listed && (
            <Loading label="Loading people" queries={[people]}>
              <FacesSkeleton />
            </Loading>
          )}
          {listed && listed.people.length === 0 && <NoOneYet state={now} />}
          {listed && listed.people.length > 0 && <PeopleGrid people={listed.people} />}
          {listed && listed.unshown > 0 && listed.people.length > 0 && (
            <p className="max-w-170 text-13 text-fg-muted leading-normal">
              <span className="font-mono text-fg">{count(listed.unshown)}</span>{" "}
              {listed.unshown === 1 ? "face" : "faces"} seen in fewer than three pictures{" "}
              {listed.unshown === 1 ? "isn't" : "aren't"} shown here, so faces in crowds don't fill
              the page. Give one a name on its picture's page and they're here.
            </p>
          )}
          {listed && listed.hidden > 0 && <HiddenPeople count={listed.hidden} />}
        </>
      )}
    </>
  );
}

/** The people, a round face each, opening their pictures. */
export function PeopleGrid({ people }: { people: Person[] }) {
  return (
    <ul className="grid grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))] gap-x-4 gap-y-5">
      {people.map((person) => (
        <li key={person.id}>
          <Link
            to={`/library?person=${person.id}`}
            className="press group flex flex-col items-center gap-2 rounded-8 p-2 text-center outline-offset-2 hover:bg-tint/6"
          >
            <FaceSquare face={personFace(person)} className="size-24" />
            <span
              className={cn(
                "max-w-full truncate font-semibold text-14",
                person.name ? "text-fg" : "text-fg-muted",
              )}
            >
              {person.name ?? "Add a name"}
            </span>
            <span className="-mt-1.5 font-mono text-12 text-fg-faint">
              {picturesWord(person.pictures)}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** Round faces standing in for the people while they load (six at most). */
function FacesSkeleton({ count: many = 6 }: { count?: number }) {
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))] gap-x-4 gap-y-5">
      {["a", "b", "c", "d", "e", "f"].slice(0, many).map((shape) => (
        <div key={shape} className="flex flex-col items-center gap-2 p-2">
          <Skeleton className="size-24 rounded-full" />
          <Skeleton className="h-3.5 w-20" />
          <Skeleton className="h-3 w-14" />
        </div>
      ))}
    </div>
  );
}

/** The people the owner hid, shown on asking. */
function HiddenPeople({ count: hidden }: { count: number }) {
  const [open, setOpen] = useState(false);
  const people = usePeople(true, open);
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3 border-rule border-t pt-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 id={id} className="font-semibold text-15">
          Hidden{" "}
          <span className="font-mono font-normal text-12 text-fg-faint">
            {count(hidden)} {hidden === 1 ? "person" : "people"}
          </span>
        </h2>
        <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Hide the list" : "Show them"}
        </Button>
      </div>
      {open && <EngineProblem queries={[people]} />}
      {open && !people.data && (
        <Loading label="Loading the people you hid" queries={[people]}>
          <FacesSkeleton count={hidden} />
        </Loading>
      )}
      {open && people.data && <PeopleGrid people={people.data.people} />}
    </section>
  );
}

/** Asking first: what people does, plainly, and that nothing leaves this PC; or, turned off,
 * the way back on. */
function Invitation({ state }: { state: PeopleState }) {
  const turn = usePeopleAction<PeopleState>("PUT");
  const total = state.models.reduce((sum, tool) => sum + tool.size, 0);
  const off = state.answered;
  return (
    <section
      aria-labelledby="people-invitation"
      className="flex max-w-180 animate-fade-up flex-col items-start gap-3.5 rounded-8 border border-dash border-dashed bg-surface px-6 py-6"
    >
      <h2 id="people-invitation" className="font-semibold text-20">
        {off ? "People is off" : "Find the people in your pictures"}
      </h2>
      <p className="text-14 text-fg-muted leading-[1.55]">
        {off
          ? "Mado isn't looking for faces now, and leaves people out of the Library, search and your pictures' pages. It keeps the faces it found and the names you gave, so turning it back on brings them all back."
          : "Mado can find the faces in your library's pictures and put each person's together, so you can give them a name, see every picture they're in, and find them by name in a search."}
      </p>
      <ul className="flex flex-col gap-2 text-13 text-fg-muted leading-normal">
        <Point>
          It all happens on this PC: no face, picture or name ever leaves it, and nothing is looked
          up online.
        </Point>
        <Point>
          Mado never guesses who anyone is. A person has a name only when you give them one.
        </Point>
        {!off && (
          <Point>
            It needs two small AI models (<span className="font-mono">{size(total)}</span>), fetched
            once you say yes, then reads your pictures in the background.
          </Point>
        )}
        <Point>
          {off ? (
            <>
              To forget every face, number and name Mado keeps, use Forget the faces in{" "}
              <Link to="/settings/general" className="text-accent-fg underline underline-offset-3">
                Settings › General
              </Link>
              .
            </>
          ) : (
            "Turn it off again any time in Settings, where you can also forget every face Mado found."
          )}
        </Point>
      </ul>
      <Button
        variant="primary"
        className="mt-1"
        disabled={turn.isPending}
        onClick={() => turn.mutate({ path: "/people/state", body: { on: true } })}
      >
        {off ? "Turn people back on" : "Find people"}
      </Button>
      {turn.isError && (
        <p role="alert" className="text-13 text-broken-fg">
          {turn.error.message}
        </p>
      )}
    </section>
  );
}

function Point({ children }: { children: React.ReactNode }) {
  return (
    <li className="flex gap-2">
      <ShieldCheck size={15} aria-hidden="true" className="mt-0.5 shrink-0 text-accent-fg" />
      <span>{children}</span>
    </li>
  );
}

/** No one to show yet: the models coming, the pictures still being read, or no faces found. */
function NoOneYet({ state }: { state: PeopleState }) {
  const reading = readingFaces(state);
  const waiting = !state.ready;
  return (
    <section className="flex max-w-180 flex-col items-start gap-2 rounded-8 border border-dash border-dashed bg-surface px-5 py-6">
      <h2 className="font-semibold text-16">
        {waiting
          ? "People shows here once its models are here"
          : reading
            ? "No one to show yet"
            : state.faces === 0
              ? "Mado found no faces in your pictures"
              : "No one is in three pictures yet"}
      </h2>
      <p className="text-13 text-fg-muted leading-normal">
        {waiting
          ? "Then Mado reads your pictures for faces in the background, newest first."
          : reading
            ? "Mado is reading your pictures for faces. Each person shows here once Mado has seen them in three pictures."
            : state.faces === 0
              ? "It looked at every picture in your library. Faces too small, cut off or turned away aren't counted. Pictures you add are read as they come."
              : `It found ${count(state.faces)} ${state.faces === 1 ? "face" : "faces"}, but no one in three pictures or more. Give a face a name on its picture's page, and that person shows here.`}
      </p>
    </section>
  );
}

/** What people is doing, as the Library's status lines say a scan's: its models coming or not
 * come, the library being read for faces (paused with search's reading), a model that couldn't
 * run, and pictures that couldn't be read. */
export function PeopleNotes({ state, always = false }: { state: PeopleState; always?: boolean }) {
  const again = usePeopleAction<PeopleState>();
  const tryAgain = (
    <>
      <Button
        size="sm"
        className="ml-auto font-medium"
        disabled={again.isPending}
        onClick={() => again.mutate({ path: "/people/again" })}
      >
        {again.isPending ? "Trying again…" : "Try again"}
      </Button>
      {again.isError && (
        <span className="basis-full text-broken-fg">
          Trying again didn't work: {again.error.message}
        </span>
      )}
    </>
  );
  const failed = state.models.find((tool) => tool.state === "failed");
  if (!state.ready && failed) {
    return (
      <Note shape="status-problem" alert>
        <span>
          The face models didn't download: {failed.problem ?? "the download didn't finish"}
        </span>
        {tryAgain}
      </Note>
    );
  }
  if (!state.ready) {
    const total = state.models.reduce((sum, tool) => sum + tool.size, 0);
    const done = state.models.reduce((sum, tool) => sum + tool.done, 0);
    return (
      <Note shape="status-working">
        <span>
          Getting the face models: <span className="font-mono text-fg">{size(done)}</span> of{" "}
          <span className="font-mono text-fg">{size(total)}</span>. Mado reads your pictures for
          faces once they're here.
        </span>
      </Note>
    );
  }
  if (state.problem) {
    return (
      <Note shape="status-problem" alert>
        <span>Mado couldn't read faces: {state.problem}</span>
        {tryAgain}
      </Note>
    );
  }
  if (state.of === 0) return null;
  const done = state.read + state.failed >= state.of;
  if (done && !always && state.failed === 0) return null;
  const failedNow =
    state.failed > 0 ? (
      <>
        {" "}
        <span className="font-mono text-fg">{count(state.failed)}</span>{" "}
        {state.failed === 1 ? "picture" : "pictures"} couldn't be read for faces. Mado tries
        {state.failed === 1 ? " it" : " them"} again the next time it looks through your library.
      </>
    ) : null;
  return (
    <Note shape={state.paused || done ? "status-waiting" : "status-working"}>
      <span>
        {done ? (
          <>
            Read all <span className="font-mono text-fg">{count(state.read)}</span> of{" "}
            <span className="font-mono text-fg">{count(state.of)}</span> pictures for faces.
            {failedNow}
          </>
        ) : state.paused ? (
          <>
            Reading for faces is paused at{" "}
            <span className="font-mono text-fg">{count(state.read)}</span> of{" "}
            <span className="font-mono text-fg">{count(state.of)}</span>, with search's reading in
            Settings › General.
          </>
        ) : (
          <>
            Read <span className="font-mono text-fg">{count(state.read)}</span> of{" "}
            <span className="font-mono text-fg">{count(state.of)}</span> pictures for faces so far.
            {failedNow}
          </>
        )}
      </span>
    </Note>
  );
}
