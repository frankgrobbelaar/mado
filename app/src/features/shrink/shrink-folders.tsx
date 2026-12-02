import { useRef } from "react";
import { useNear } from "@/features/library/near";
import { type PictureRef, pictureAddress, type ShrinkFolder, usePictureImage } from "@/lib/engine";
import { count, size } from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * The review's folders, a panel each in the renaming review's pattern: its tick (taken off, the
 * folder stays as it is), its name and path, how many of its pictures shrink and into what, what
 * they hold and about what they'd free, and a few of them.
 */
export function ShrinkFolders(props: {
  folders: ShrinkFolder[];
  more: number;
  leftOut: ReadonlySet<string>;
  busy: boolean;
  onTick: (path: string, on: boolean) => void;
}) {
  return (
    <>
      {props.folders.map((folder) => (
        <Folder
          key={folder.path}
          folder={folder}
          ticked={!props.leftOut.has(folder.path)}
          busy={props.busy}
          onTick={(on) => props.onTick(folder.path, on)}
        />
      ))}
      {props.more > 0 && (
        <p className="text-13 text-fg-muted">
          And {count(props.more)} more {props.more === 1 ? "folder" : "folders"}, shrunk with the
          rest.
        </p>
      )}
    </>
  );
}

function Folder(props: {
  folder: ShrinkFolder;
  ticked: boolean;
  busy: boolean;
  onTick: (on: boolean) => void;
}) {
  const { folder, ticked } = props;
  const name = folderName(folder.path);
  const into = [
    folder.jpegXl > 0 && `${count(folder.jpegXl)} to JPEG XL`,
    folder.avif > 0 && `${count(folder.avif)} to AVIF`,
    folder.webp > 0 && `${count(folder.webp)} to WebP`,
  ].filter(Boolean);
  return (
    <section
      aria-label={name}
      className="flex animate-fade-up flex-col gap-2.5 rounded-8 border border-edge bg-glass px-4.5 py-3"
    >
      <div className="flex min-w-0 items-center gap-3">
        <input
          type="checkbox"
          checked={ticked}
          disabled={props.busy}
          onChange={(event) => props.onTick(event.target.checked)}
          aria-label={`Shrink the pictures in ${name}`}
          className="size-4.5 shrink-0 cursor-pointer accent-accent disabled:cursor-default"
        />
        <h2 className="flex min-w-0 flex-1 items-baseline gap-2.5 font-semibold text-15">
          {name}
          <span
            className="min-w-0 truncate font-mono font-normal text-12 text-fg-faint"
            title={folder.path}
          >
            {folder.path}
          </span>
        </h2>
      </div>
      <div className={cn("flex flex-wrap items-center gap-x-4 gap-y-2", !ticked && "opacity-55")}>
        <div className="flex gap-1.5">
          {folder.shown.map((picture) => (
            <Thumb key={picture.id} picture={picture} />
          ))}
        </div>
        <p className="flex min-w-0 flex-col gap-0.5 text-13 text-fg-muted">
          <span>
            <span className="font-mono text-fg">{count(folder.pictures)}</span>{" "}
            {folder.pictures === 1 ? "picture" : "pictures"} ·{" "}
            <span className="font-mono text-fg">{size(folder.bytes)}</span>
            {folder.freed !== null && (
              <>
                , freeing about <span className="font-mono text-fg">{size(folder.freed)}</span>
              </>
            )}
          </span>
          <span className="text-12">{into.join(" · ")}</span>
        </p>
      </div>
    </section>
  );
}

function Thumb({ picture }: { picture: PictureRef }) {
  const box = useRef<HTMLSpanElement>(null);
  const near = useNear(box);
  const image = usePictureImage(near ? pictureAddress(picture, "thumbnail") : null);
  return (
    <span ref={box} className="block h-9 w-13 shrink-0 overflow-hidden rounded-3 bg-behind">
      {image.address && (
        <img src={image.address} alt="" className="size-full animate-fade-in object-cover" />
      )}
    </span>
  );
}

/** A folder's own name, from its path. */
export function folderName(path: string | undefined): string {
  if (!path) return "a folder";
  return (
    path
      .replace(/[\\/]+$/, "")
      .split(/[\\/]/)
      .at(-1) || path
  );
}
