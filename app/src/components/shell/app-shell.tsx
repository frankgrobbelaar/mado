import { useCallback, useState } from "react";
import { Outlet, useLocation } from "react-router";
import { ScreenError } from "@/components/screen-error";
import type { OpeningNote } from "@/features/batch/open";
import { DeletedNote, DeletingProvider } from "@/features/deleting/deleting";
import { DamagedRecords } from "@/features/records/damaged-records";
import { useKeepingUp, useRecords } from "@/lib/engine";
import { useWindowFocus } from "@/lib/focus";
import { ClaimProvider } from "./claim";
import { InUse } from "./in-use";
import { NavRail } from "./nav-rail";
import { Notices } from "./notices";
import { Offline } from "./offline";
import { Opening, OpeningNotice } from "./opening";
import { StatusBar } from "./status-bar";
import { StatusNoteProvider } from "./status-note";
import { TitleBar } from "./title-bar";
import { UpdateCard } from "./update-card";

/**
 * The window, as Graphite draws it: the rail down the left side, and beside it the title bar,
 * the current page and the status bar. Only the page scrolls: the rail, the title bar and the
 * status bar stay where they are. Pictures dropped anywhere on it, pasted, or handed over by
 * Windows open (Opening), or go to a page that takes them for itself (the wallpaper studio, through
 * claim.tsx). While Mado's records are damaged, the way back stands in for every page. Every
 * screen keeps up with what changes on disk, and asks again as the window gets the focus.
 */
export function AppShell() {
  const location = useLocation();
  const damage = useRecords().data;
  useKeepingUp(!damage);
  useWindowFocus();
  const [note, setNote] = useState<OpeningNote | null>(null);
  const clear = useCallback(() => setNote(null), []);

  return (
    <StatusNoteProvider>
      <ClaimProvider>
        <DeletingProvider>
          <div className="flex h-screen overflow-hidden">
            <NavRail />
            <div className="flex min-w-0 flex-1 flex-col">
              <TitleBar />
              {/* A fresh start on every screen: it opens at its top, and one that failed to draw
          doesn't follow you around. Every part of a page keeps its full height, so a long
          page scrolls instead of squashing a panel that clips its corners. */}
              <main
                key={location.pathname}
                id="main"
                className="flex min-h-0 min-w-0 flex-1 flex-col gap-6 overflow-y-auto px-7 pb-12 *:shrink-0"
              >
                <ScreenError>
                  {damage ? <DamagedRecords damage={damage} /> : <Outlet />}
                </ScreenError>
              </main>
              <StatusBar />
            </div>
            <UpdateCard />
            {!damage && <Opening onNote={setNote} />}
            {/* Notes at the foot of the window, over the page: being offline, a picture open in
        another app, what was opened or left out, pictures just deleted, and what the engine tells
        of. */}
            <div className="pointer-events-none fixed bottom-12 left-1/2 z-10 flex w-[min(34rem,calc(100vw-3rem))] -translate-x-1/2 flex-col gap-3 *:pointer-events-auto">
              <Offline />
              {!damage && <InUse />}
              {!damage && note && <OpeningNotice note={note} onClose={clear} />}
              {!damage && <DeletedNote />}
              <Notices />
            </div>
          </div>
        </DeletingProvider>
      </ClaimProvider>
    </StatusNoteProvider>
  );
}
