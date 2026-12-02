import { type FocusEvent, useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router";
import { Input } from "@/components/ui/input";
import {
  type Caption,
  EngineError,
  type PictureDetails,
  useCaption,
  useCaptionAction,
  useCaptionReading,
} from "@/lib/engine";
import { size } from "@/lib/format";

/** Letters a caption of the owner's can have at most (the engine's OWN_MOST). */
export const CAPTION_MOST = 500;

/** Mado's words for "Mado wrote it, and it can be wrong", beside Mado's caption. */
export const MADOS = "Mado's guess";

/** A picture's caption as its description, for a screen reader, wherever it's shown alone (its
 * name is its alt): undefined while it has none. */
export function useDescribed(id: number): string | undefined {
  const caption = useCaption(id).data;
  return caption?.state === "shown" && caption.text ? caption.text : undefined;
}

/**
 * A picture's caption, as no board draws it: under its name and facts, where the page says what
 * the picture is, in Graphite's own type, one line with the whole sentence on hover. Mado's says
 * so ("Mado's guess"); the owner's own words don't need to. A click on it (or Enter, from the
 * keyboard) edits it in place: a field of its own, with its own Ctrl+Z, Enter keeping it and
 * Escape leaving it as it was; "Mado's caption" puts Mado's back in the field. Mado never writes
 * over the owner's words, and says when the picture changed since they wrote them. While there's
 * none, the line says why, with what to do: the caption being written, the model on its way, a
 * picture from outside the library described when asked, too small to read. One for each
 * picture (keyed by it), so nothing being edited carries over to the next.
 */
export function CaptionLine({ picture }: { picture: PictureDetails }) {
  const caption = useCaption(picture.id);
  const [editing, setEditing] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);
  const found = caption.data;
  // A caption that couldn't be got says so; a picture that isn't there is the page's to say.
  const missing = caption.error instanceof EngineError && caption.error.status === 404;
  if (!found && caption.isError && !missing) {
    return (
      <p role="alert" className="w-0 min-w-full truncate text-12 text-fg-faint">
        Mado couldn't get its caption: {caption.error.message}
      </p>
    );
  }
  if (!found || found.state === "none") return null;
  const done = () => {
    setEditing(false);
    requestAnimationFrame(() => opener.current?.focus());
  };
  if (editing && !picture.aside) {
    return <CaptionEditor picture={picture} caption={found} onDone={done} />;
  }
  if (found.state === "shown" && found.text) {
    return (
      <div className="flex w-0 min-w-full flex-col gap-0.5">
        <p className="flex min-w-0 items-baseline gap-1.5 text-13">
          {picture.aside ? (
            <span className="truncate text-fg" title={found.text}>
              {found.text}
            </span>
          ) : (
            <button
              ref={opener}
              type="button"
              className="min-w-0 cursor-text truncate rounded-2 text-left text-fg decoration-fg-faint underline-offset-3 hover:underline"
              title={found.text}
              aria-label={`Edit the caption: ${found.text}${found.by === "mado" ? ` (${MADOS})` : ""}`}
              onClick={() => setEditing(true)}
            >
              {found.text}
            </button>
          )}
          {found.by === "mado" && (
            // Said in the caption's own name where it's a button, so it's heard once.
            <span
              aria-hidden={picture.aside ? undefined : true}
              className="shrink-0 text-12 text-fg-faint"
            >
              · {MADOS}
            </span>
          )}
        </p>
        {found.changed && !picture.aside && (
          <Changed picture={picture} onEdit={() => setEditing(true)} />
        )}
      </div>
    );
  }
  return (
    <Waiting picture={picture} caption={found} opener={opener} onWrite={() => setEditing(true)} />
  );
}

/** The owner's words, written before the picture changed: still right, or edited. */
function Changed(props: { picture: PictureDetails; onEdit: () => void }) {
  const right = useCaptionAction();
  return (
    <>
      <p className="flex flex-wrap items-baseline gap-x-2 text-12 text-fg-faint">
        <span>You wrote this before the picture changed.</span>
        <InlineButton
          disabled={right.isPending}
          onClick={() =>
            right.mutate({ path: `/pictures/${props.picture.id}/caption/still-right` })
          }
        >
          Still right
        </InlineButton>
        <InlineButton onClick={props.onEdit}>Edit</InlineButton>
      </p>
      {right.isError && (
        <p role="alert" className="text-12 text-broken-fg">
          {right.error.message}
        </p>
      )}
    </>
  );
}

/** No caption yet: why, and what to do. */
function Waiting(props: {
  picture: PictureDetails;
  caption: Caption;
  opener: React.RefObject<HTMLButtonElement | null>;
  onWrite: () => void;
}) {
  const { picture, caption } = props;
  const write = useCaptionAction();
  const reading = useCaptionReading(picture.id);
  const ask = () => write.mutate({ path: `/pictures/${picture.id}/caption/write` });
  const own = picture.aside ? null : (
    <InlineButton buttonRef={props.opener} onClick={props.onWrite}>
      Write one
    </InlineButton>
  );
  const model = caption.model;
  let said: React.ReactNode = null;
  let action: React.ReactNode = own;
  switch (caption.state) {
    case "writing":
      said = picture.outside ? "Mado is describing it…" : "Mado is writing its caption…";
      action = null;
      break;
    case "paused":
      said = "Its caption waits while reading your library is paused.";
      action = (
        <InlineButton
          disabled={reading.isPending}
          onClick={() => reading.mutate({ path: "/search/resume" })}
        >
          Go on
        </InlineButton>
      );
      break;
    case "model":
      if (model && (model.state === "downloading" || model.state === "unpacking")) {
        // Read aloud as it starts, not at every step: its numbers aren't.
        said = (
          <>
            Getting Mado's caption writer:{" "}
            <span aria-live="off" className="whitespace-nowrap font-mono">
              {size(model.done)}
            </span>{" "}
            of <span className="whitespace-nowrap font-mono">{size(model.size)}</span>
          </>
        );
        action = null;
      } else if (model?.state === "failed") {
        said = `Mado couldn't get its caption writer: ${model.problem ?? "the download didn't finish."}`;
        action = (
          <InlineButton disabled={write.isPending} onClick={ask}>
            Try again
          </InlineButton>
        );
      } else {
        said = (
          <>
            {picture.outside
              ? "Mado can describe it once its caption writer is here"
              : "Mado writes a caption for each picture once its caption writer is here"}
            {model ? (
              <>
                {" "}
                <span className="whitespace-nowrap">
                  (<span className="font-mono">{size(model.size)}</span>).
                </span>
              </>
            ) : (
              "."
            )}
          </>
        );
        action = (
          <>
            <InlineButton disabled={write.isPending} onClick={ask}>
              Get it
            </InlineButton>
            {picture.outside && own && (
              <>
                <span className="text-fg-faint">or</span>
                {own}
              </>
            )}
          </>
        );
      }
      break;
    case "problem":
      said = `Mado's caption writer couldn't run: ${caption.said ?? ""}`;
      action = (
        <InlineButton
          disabled={reading.isPending}
          onClick={() => reading.mutate({ path: "/search/resume" })}
        >
          Try again
        </InlineButton>
      );
      break;
    case "off":
      said = (
        <>
          Mado's captions are off in{" "}
          <Link
            to="/settings/general"
            className="text-accent-fg underline-offset-3 hover:underline"
          >
            Settings › General
          </Link>
          .
        </>
      );
      break;
    case "small":
      said = "Too small for Mado to say what it shows.";
      break;
    case "empty":
      said = "Mado couldn't say what it shows.";
      break;
    case "unreadable":
      said = "Mado couldn't read it for a caption just now; it tries again after the next scan.";
      break;
    case "outside":
      said = write.isPending ? "Mado is describing it…" : null;
      action = write.isPending ? null : (
        <>
          <InlineButton onClick={ask}>Describe it</InlineButton>
          {own && (
            <>
              <span className="text-fg-faint">or</span>
              {own}
            </>
          )}
        </>
      );
      break;
    default:
      break;
  }
  if (said === null && action === null) return null;
  return (
    <div className="flex w-0 min-w-full flex-col gap-0.5">
      <p
        role={caption.state === "problem" || caption.model?.state === "failed" ? "alert" : "status"}
        className="flex flex-wrap items-baseline gap-x-2 text-13 text-fg-faint"
      >
        {said && <span>{said}</span>}
        {action}
      </p>
      {write.isError && (
        <p role="alert" className="text-12 text-broken-fg">
          {write.error.message}
        </p>
      )}
      {reading.isError && (
        <p role="alert" className="text-12 text-broken-fg">
          {reading.error.message}
        </p>
      )}
    </div>
  );
}

/** The caption being edited: Enter keeps it, Escape leaves it as it was, and leaving the field
 * keeps it too; "Mado's caption" puts Mado's back in the field (its own Ctrl+Z takes it out). */
function CaptionEditor(props: { picture: PictureDetails; caption: Caption; onDone: () => void }) {
  const { picture, caption } = props;
  const keep = useCaptionAction("PUT");
  const field = useRef<HTMLInputElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const hint = useId();
  const leaving = useRef(false); // kept or left: a blur as the field goes keeps nothing more
  const stored = caption.by === "you" ? (caption.text ?? "") : (caption.mado ?? "");
  const [text, setText] = useState(stored);
  useEffect(() => {
    field.current?.focus();
    field.current?.select();
  }, []);
  // A keep that failed says why, and the field has the focus again to put it right.
  useEffect(() => {
    if (keep.isError) field.current?.focus();
  }, [keep.isError]);
  const save = () => {
    if (keep.isPending || leaving.current) return;
    const words = text.split(/\s+/).filter(Boolean).join(" ");
    if (words === stored.split(/\s+/).filter(Boolean).join(" ")) {
      leaving.current = true;
      props.onDone();
      return;
    }
    keep.mutate(
      { path: `/pictures/${picture.id}/caption`, body: { text: words } },
      {
        onSuccess: () => {
          leaving.current = true;
          props.onDone();
        },
      },
    );
  };
  // Leaving the editor keeps it: from the field, or from "Mado's caption" beside it.
  const left = (event: FocusEvent) => {
    const to = event.relatedTarget;
    if (to instanceof Node && box.current?.contains(to)) return;
    save();
  };
  const mados = () => {
    const input = field.current;
    if (!input || caption.mado === null) return;
    input.focus();
    input.select();
    // Typed in, as if the owner had, so the field's own Ctrl+Z takes it back out.
    const typed =
      typeof document.execCommand === "function"
        ? document.execCommand("insertText", false, caption.mado)
        : false;
    if (!typed) setText(caption.mado);
  };
  return (
    <div ref={box} className="flex w-0 min-w-full flex-col gap-1">
      <Input
        ref={field}
        value={text}
        maxLength={CAPTION_MOST}
        aria-label="Caption"
        aria-describedby={hint}
        placeholder="What this picture shows"
        readOnly={keep.isPending}
        className="h-7 px-2 text-13"
        onChange={(event) => setText(event.target.value)}
        onBlur={left}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            event.preventDefault();
            event.stopPropagation();
            save();
          } else if (event.key === "Escape") {
            event.preventDefault();
            event.stopPropagation();
            leaving.current = true;
            props.onDone();
          }
        }}
      />
      <p className="flex flex-wrap items-baseline gap-x-2 text-12 text-fg-faint">
        <span id={hint}>Enter keeps it · Esc leaves it as it was</span>
        {caption.mado && text.trim() !== caption.mado && (
          <InlineButton onClick={mados} onBlur={left}>
            Mado's caption
          </InlineButton>
        )}
      </p>
      {keep.isError && (
        <p role="alert" className="text-12 text-broken-fg">
          {keep.error.message}
        </p>
      )}
    </div>
  );
}

/** A quiet action within a line of words. */
function InlineButton(props: {
  onClick: () => void;
  onBlur?: (event: FocusEvent) => void;
  disabled?: boolean;
  buttonRef?: React.RefObject<HTMLButtonElement | null>;
  children: React.ReactNode;
}) {
  return (
    <button
      ref={props.buttonRef}
      type="button"
      disabled={props.disabled}
      onClick={props.onClick}
      onBlur={props.onBlur}
      className="cursor-pointer rounded-2 text-accent-fg underline-offset-3 hover:underline disabled:opacity-50"
    >
      {props.children}
    </button>
  );
}
