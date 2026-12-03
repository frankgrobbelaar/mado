import { useState } from "react";
import type { ShrinkStays } from "@/lib/engine";
import { count } from "@/lib/format";

/**
 * What the review leaves as it is, and why, a line each, the names shown when asked: camera RAW,
 * HEIC, a format small already, GIF, an HDR photo Smaller would make again, a picture past what
 * its new format holds, not read yet, won't open, waiting in the queue, on a drive away, a new
 * name another picture has; and the ticked pictures from outside the library.
 */
export function StaysNotes(props: { stays: ShrinkStays[]; outside: number }) {
  if (props.stays.length === 0 && props.outside === 0) return null;
  return (
    <div className="flex flex-col gap-1.5 text-13 text-fg-muted">
      <p className="font-semibold text-fg-soft">Stay as they are</p>
      {props.stays.map((each) => (
        <Note key={each.why} stays={each} />
      ))}
      {props.outside > 0 && (
        <p>
          {count(props.outside)} {props.outside === 1 ? "is" : "are"} from outside your library:
          shrinking is for the library's pictures.
        </p>
      )}
    </div>
  );
}

function Note({ stays }: { stays: ShrinkStays }) {
  const [open, setOpen] = useState(false);
  const more = stays.count - stays.names.length;
  return (
    <div className="flex flex-col gap-1">
      <p>
        <span className="font-mono text-fg">{count(stays.count)}</span> · {stays.label}.{" "}
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((was) => !was)}
          className="cursor-pointer text-accent-fg underline-offset-3 hover:underline"
        >
          {open ? "Hide which" : "Show which"}
        </button>
      </p>
      {open && (
        <p className="font-mono text-12 text-fg-faint">
          {stays.names.join(", ")}
          {more > 0 && ` and ${count(more)} more`}
        </p>
      )}
    </div>
  );
}
