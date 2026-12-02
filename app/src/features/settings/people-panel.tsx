import { useState } from "react";
import { Skeleton } from "@/components/skeleton";
import { Toggle } from "@/components/toggle";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogFooter,
  DialogHeader,
} from "@/components/ui/dialog";
import { PeopleNotes } from "@/features/people/people-place";
import {
  type Forgot,
  type PeopleState,
  useForgetFaces,
  usePeopleAction,
  usePeopleState,
} from "@/lib/engine";
import { count, size } from "@/lib/format";
import { Panel } from "./panel";

/**
 * People, in Settings › General, as no board draws it, in the Search panel's pattern: one switch
 * (on finds the faces in the library's pictures; off stops, keeping what was found), how far
 * reading has got, and Forget the faces, asked once, saying plainly what goes and that the
 * pictures stay as they are, then what it forgot and anything it couldn't.
 */
export function PeoplePanel() {
  const state = usePeopleState().data;
  const turn = usePeopleAction<PeopleState>("PUT");
  const forget = useForgetFaces();
  const [asking, setAsking] = useState(false);
  const [forgot, setForgot] = useState<Forgot | null>(null);
  const on = state?.on ?? false;
  const total = state?.models.reduce((sum, tool) => sum + tool.size, 0) ?? 0;
  const kept = (state?.faces ?? 0) > 0;
  return (
    <Panel
      title="People"
      note="Mado finds the faces in your library's pictures and puts each person's together, so you can name them and find them. It all stays on this PC: no face, picture or name ever leaves it."
    >
      {state ? (
        <Toggle
          label="Find people in your pictures"
          text={
            on
              ? "On: Mado reads your pictures for faces in the background. Off stops it and leaves people out of every screen, keeping what it found."
              : state.answered
                ? "Off: Mado isn't looking for faces. It keeps the faces it found and the names you gave till you forget them below."
                : `Off till you turn it on. It needs YuNet and SFace, two small AI models (${size(total)}), fetched then.`
          }
          checked={on}
          onChange={(next) => {
            setForgot(null);
            turn.mutate({ path: "/people/state", body: { on: next } });
          }}
        />
      ) : (
        <Skeleton className="h-16 rounded-8" />
      )}
      {state && on && <PeopleNotes state={state} always />}
      {state && on && state.ready && (
        <span className="font-mono text-12 text-fg-faint">
          YuNet finds faces and SFace reads them, {size(total)}, on the processor ·{" "}
          {count(state.faces)} {state.faces === 1 ? "face" : "faces"} found · {count(state.people)}{" "}
          {state.people === 1 ? "person" : "people"}
          {state.hidden > 0 && `, ${count(state.hidden)} hidden`}
        </span>
      )}
      <div className="flex flex-wrap items-center gap-x-3.5 gap-y-2.5 border-rule border-t pt-3">
        <span className="flex min-w-0 flex-[1_1_300px] flex-col gap-0.5">
          <span className="font-semibold text-14">Forget the faces</span>
          <span className="text-13 text-fg-muted">
            Every face Mado found, its numbers, the names you gave and who's grouped with whom, gone
            from Mado's records and its backups. Your pictures stay exactly as they are.
          </span>
        </span>
        <Button
          variant="danger"
          size="sm"
          disabled={!state || (!kept && !state.answered)}
          onClick={() => {
            forget.reset();
            setAsking(true);
          }}
        >
          Forget the faces…
        </Button>
      </div>
      {forgot && (
        <div role="status" className="flex flex-col gap-1.5 text-13 text-fg-muted">
          <p>
            Forgot {count(forgot.faces)} {forgot.faces === 1 ? "face" : "faces"} and{" "}
            {count(forgot.people)} {forgot.people === 1 ? "person" : "people"}. People is off.
          </p>
          {forgot.notes.map((note) => (
            <p key={note} className="flex items-start gap-2">
              <span
                aria-hidden="true"
                className="status-waiting mt-1 size-2.5 shrink-0 rounded-full"
              />
              {note}
            </p>
          ))}
        </div>
      )}
      {turn.isError && (
        <p role="alert" className="text-13 text-broken-fg">
          {turn.error.message}
        </p>
      )}
      <Dialog open={asking} onOpenChange={(open) => !forget.isPending && setAsking(open)}>
        <DialogContent className="w-[min(30rem,calc(100vw-2rem))]">
          <DialogHeader
            title="Forget every face?"
            description="This can't be undone: Mado would read your pictures afresh."
          />
          <DialogBody>
            <p className="text-14 text-fg-muted leading-normal">
              Mado forgets the {count(state?.faces ?? 0)} {state?.faces === 1 ? "face" : "faces"} it
              found, each one's numbers, the names you gave and who's grouped with whom, from its
              records and from its backups. Your pictures stay exactly as they are: nothing in them
              changes. People turns off; turn it on again and Mado finds the faces afresh.
            </p>
            {forget.isError && (
              <p role="alert" className="text-13 text-broken-fg">
                Mado couldn't forget them: {forget.error.message}
              </p>
            )}
          </DialogBody>
          <DialogFooter>
            <Button
              variant="ghost"
              size="sm"
              disabled={forget.isPending}
              onClick={() => setAsking(false)}
            >
              Keep them
            </Button>
            <Button
              variant="danger"
              size="sm"
              disabled={forget.isPending}
              onClick={() =>
                forget.mutate(
                  { path: "/people/forget" },
                  {
                    onSuccess: (gone) => {
                      setForgot(gone);
                      setAsking(false);
                    },
                  },
                )
              }
            >
              {forget.isPending ? "Forgetting…" : "Forget the faces"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Panel>
  );
}
