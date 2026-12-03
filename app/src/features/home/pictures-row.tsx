import type { ReactNode } from "react";
import { Link } from "react-router";
import { Skeleton } from "@/components/skeleton";
import { PictureTag, Thumbnail, tagOf } from "@/features/library/thumbnail";
import {
  type MadeToday,
  madeAddress,
  type PictureItem,
  useMadeToday,
  useNewest,
  usePictureImage,
} from "@/lib/engine";
import { depthAs, editedAs, fixedAs, restoredAs, stem, takenDay } from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * One row of big pictures across the page, as many as the window has room for: three, four from
 * 900 px, five from 1180 and six from 1440. The rest are left out, never squeezed in, so a row
 * is always one row, and Home's two rows line up picture for picture.
 */
const ROW = cn(
  "grid grid-cols-3 gap-3 standard:grid-cols-4 min-[1180px]:grid-cols-5 wide:grid-cols-6",
  "max-standard:[&>:nth-child(n+4)]:hidden max-[1180px]:[&>:nth-child(n+5)]:hidden",
  "max-wide:[&>:nth-child(n+6)]:hidden",
);
/** The most pictures a row shows: the widest window's. */
const SHOWN = 6;
/** A picture in a row: 4:3, the shape most photos are. */
const TILE = "relative block aspect-[4/3] overflow-hidden rounded-4 bg-behind";
/** A picture and its name, in a row's cell. Columns share the row's width in fractions of a
 * pixel, so each picture's height (three quarters of its width) can differ by a hair: the name
 * keeps to the foot of the cell, which the whole row shares, so the names line up exactly. */
const CELL = "flex min-w-0 flex-col justify-between gap-2";

/** A row's places while its pictures come, in the progress tracks' grey. */
export function RowPlaces() {
  return (
    <div aria-hidden="true" className={ROW}>
      {Array.from({ length: SHOWN }, (_, at) => `place ${at + 1}`).map((place) => (
        <Skeleton key={place} className="aspect-[4/3] rounded-4" />
      ))}
    </div>
  );
}

const LINK =
  "ml-auto text-13 text-accent-fg underline underline-offset-3 hover:text-accent-fg-hover";

/** A row of pictures under its heading, the place it leads to beside it. */
function Shelf(props: { id: string; title: string; link?: ReactNode; children: ReactNode }) {
  return (
    <section aria-labelledby={props.id} className="flex animate-fade-up flex-col gap-3">
      <div className="flex items-baseline gap-3">
        <h2 id={props.id} className="font-semibold text-15">
          {props.title}
        </h2>
        {props.link}
      </div>
      {props.children}
    </section>
  );
}

/** A picture's name and a quiet fact about it, under it. */
function Caption({ name, fact }: { name: string; fact: string }) {
  return (
    <span className="flex min-w-0 items-baseline justify-between gap-2 text-13">
      <span className="truncate">{name}</span>
      <span className="shrink-0 font-mono text-12 text-fg-muted">{fact}</span>
    </span>
  );
}

/**
 * The library's newest pictures, the latest found first, each opening its page, and the way to
 * the Library: the owner's own pictures, never one Mado made (Made today shows those). While a
 * library with none yet is read, their places wait, saying so; with none at all, it isn't there.
 */
export function Newest({ reading }: { reading: boolean }) {
  const newest = useNewest().data;
  if (!newest || (!newest.length && !reading)) return null;
  return (
    <Shelf
      id="newest"
      title="Newest in your library"
      link={
        newest.length > 0 && (
          <Link to="/library" className={LINK}>
            Library
          </Link>
        )
      }
    >
      {newest.length > 0 ? (
        <ul className={ROW}>
          {newest.slice(0, SHOWN).map((picture) => (
            <NewPicture key={picture.id} picture={picture} />
          ))}
        </ul>
      ) : (
        <>
          <RowPlaces />
          <p role="status" className="text-13 text-fg-muted">
            Your newest pictures show here as Mado reads your folders.
          </p>
        </>
      )}
    </Shelf>
  );
}

/** A newest picture, opening its page; its tag says a RAW from its JPEG, as the Library's does. */
function NewPicture({ picture }: { picture: PictureItem }) {
  const name = stem(picture.name);
  const tag = tagOf(picture);
  return (
    <li className={CELL}>
      <Link to={`/library/pictures/${picture.id}`} aria-label={name} className={cn(TILE, "lift")}>
        <Thumbnail picture={picture} lazy={false} />
        {tag && (
          <span className="pointer-events-none absolute right-1.5 bottom-1.5 flex">
            <PictureTag picture={picture}>{tag}</PictureTag>
          </span>
        )}
      </Link>
      <Caption name={name} fact={takenDay(picture.takenAt)} />
    </li>
  );
}

/** What was made today, newest first, each with what it was made for, and the way to History. */
export function Today() {
  const today = useMadeToday().data;
  if (!today?.length) return null;
  return (
    <Shelf
      id="today"
      title="Made today"
      link={
        <Link to="/history" className={LINK}>
          History
        </Link>
      }
    >
      <ul className={ROW}>
        {today.slice(0, SHOWN).map((made) => (
          <Made key={made.id} made={made} />
        ))}
      </ul>
    </Shelf>
  );
}

function Made({ made }: { made: MadeToday }) {
  const image = usePictureImage(madeAddress(made.id));
  const madeAs =
    made.madeFor ??
    made.look?.replace(/ at \d+%$/, "") ??
    editedAs(made.edit) ??
    restoredAs(made.restore) ??
    fixedAs(made.fix) ??
    depthAs(made.depth) ??
    "";
  return (
    <li className={CELL}>
      <span className={TILE}>
        {image.address && (
          <img src={image.address} alt="" className="size-full animate-fade-in object-cover" />
        )}
      </span>
      <Caption name={made.name} fact={madeAs} />
    </li>
  );
}
