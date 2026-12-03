import { Plus, Upload } from "lucide-react";
import { useState } from "react";
import { Navigate } from "react-router";
import { EngineProblem } from "@/components/engine-problem";
import { Loading, Skeleton } from "@/components/skeleton";
import { Button } from "@/components/ui/button";
import { useOpenPictures } from "@/features/batch/open";
import { useAddFolderPicker } from "@/features/library/add-folder";
import { EmptyLibrary } from "@/features/library/empty-library";
import { type Library, type Scan, useEngineQuery, useLibrary, useSettings } from "@/lib/engine";
import { count, dayAndTime, size } from "@/lib/format";
import { NeedsYou } from "./needs-you";
import { Newest, RowPlaces, Today } from "./pictures-row";
import { WontOpen } from "./wont-open";

/**
 * Home: the library in one line, with Add a folder; the one way in, pictures dropped, pasted or
 * picked from the PC; what needs the owner, only while something does; and the owner's own
 * pictures carrying the rest, the library's newest and what was made today. Until setup is done,
 * it leads there.
 */
export function HomePage() {
  const settings = useSettings();
  const library = useLibrary();
  const scan = useEngineQuery<Scan>("/scan");
  const adding = useAddFolderPicker();
  const [seeing, setSeeing] = useState(false);

  if (settings.data && !settings.data.setUp) return <Navigate to="/setup" replace />;
  const found = library.data;
  const empty = found?.folders === 0;

  return (
    <>
      <header className="page-top flex animate-fade-up flex-wrap items-center gap-x-4 gap-y-2.5">
        <h1 className="type-title">Home</h1>
        {found && !empty && <Summary library={found} scan={scan.data} />}
        {found && !empty && (
          <Button className="ml-auto font-medium" disabled={adding.busy} onClick={adding.pick}>
            <Plus size={16} aria-hidden="true" />
            Add a folder
          </Button>
        )}
      </header>
      {adding.problem && !empty && (
        <p role="alert" className="-mt-3 text-13 text-broken-fg">
          {adding.problem}
        </p>
      )}

      <EngineProblem queries={[settings, library]} />
      {(!settings.data || !found) && (
        <Loading label="Loading Home" queries={[settings, library]}>
          <Skeleton className="h-30 rounded-8" />
          <div className="flex flex-col gap-3">
            <Skeleton className="h-4 w-44" />
            <RowPlaces />
          </div>
        </Loading>
      )}
      {found && empty && (
        <EmptyLibrary
          className="min-h-90"
          onAdd={adding.pick}
          adding={adding.busy}
          problem={adding.problem}
        />
      )}
      {found && !empty && (
        <>
          <DropHere />
          <NeedsYou library={found} onSeeWhich={() => setSeeing(true)} />
          <Newest reading={scan.data?.state === "running"} />
          <Today />
        </>
      )}
      {/* Apart from Needs you, which goes once nothing needs the owner: the card stays to say so. */}
      {seeing && <WontOpen onClose={() => setSeeing(false)} />}
    </>
  );
}

/** "4,812 pictures · 3 folders · 38.2 GB · read today 09:14, 6 new", and the camera RAWs that
 * wait for Mado's RAW reader. */
function Summary({ library, scan }: { library: Library; scan: Scan | undefined }) {
  const reading = scan?.state === "running";
  const when = scan?.finishedAt ? dayAndTime(new Date(scan.finishedAt)) : null;
  const changed = [
    scan?.added ? `${count(scan.added)} new` : "",
    scan?.gone ? `${count(scan.gone)} gone` : "",
  ].filter(Boolean);
  return (
    <p className="text-14 text-fg-muted">
      <Figure value={count(library.pictures)} /> pictures ·{" "}
      <Figure value={count(library.folders)} /> {library.folders === 1 ? "folder" : "folders"} ·{" "}
      <Figure value={size(library.size)} />
      {reading && (
        <>
          {" · reading "}
          <Figure value={count(scan.read)} /> of <Figure value={count(scan.toRead)} />
        </>
      )}
      {!reading && when && (
        <>
          {" · read "}
          <Figure value={when} />
          {changed.length > 0 && <>, {changed.join(", ")}</>}
        </>
      )}
      {library.rawWaiting > 0 && (
        <>
          {" · "}
          <Figure value={count(library.rawWaiting)} /> waiting for the RAW reader
        </>
      )}
    </p>
  );
}

function Figure({ value }: { value: string }) {
  return <span className="font-mono text-fg">{value}</span>;
}

/** The one way in: pictures dropped on the window (anywhere on it), pasted (Ctrl+V, anywhere) or
 * picked from the PC, in the library or not. One picture opens its page; several, or a folder,
 * open Many at once. */
function DropHere() {
  const opening = useOpenPictures();
  return (
    <section
      aria-labelledby="drop"
      className="flex animate-fade-up flex-wrap items-center gap-x-6 gap-y-4 rounded-8 border border-dash border-dashed bg-surface px-6 py-5"
    >
      {/* Below 900 px its icon is left out, to give the words and buttons the room: the panel
          then stacks only in a window narrower than about 735 px. */}
      <span
        aria-hidden="true"
        className="flex size-12 shrink-0 items-center justify-center rounded-8 bg-raised text-fg max-standard:hidden"
      >
        <Upload size={22} strokeWidth={1.6} />
      </span>
      <div className="flex min-w-0 flex-[1_1_18rem] flex-col gap-1">
        <h2 id="drop" className="font-semibold text-18">
          Drop or paste pictures here
        </h2>
        <p className="text-14 text-fg-muted leading-normal">
          Make them right for any screen or print, give them a look, or fix them. They don't need to
          be in your library.
        </p>
        <p className="mt-0.5 font-mono text-12 text-fg-faint">
          JPEG PNG HEIC RAW WebP AVIF TIFF BMP GIF
        </p>
        {opening.problem && (
          <p role="alert" className="text-13 text-broken-fg">
            {opening.problem}
          </p>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button
          variant="primary"
          disabled={opening.busy}
          onClick={() => void opening.choosePictures()}
        >
          Pick pictures
        </Button>
        <Button disabled={opening.busy} onClick={() => void opening.chooseFolder()}>
          Pick a folder
        </Button>
      </div>
    </section>
  );
}
