import { useRef } from "react";
import { Arrow } from "@/components/arrow";
import { useNear } from "@/features/library/near";
import { pictureAddress, type RenameRow, usePictureImage } from "@/lib/engine";
import { count } from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * The review's rows, a panel for each folder in the pattern of History's days: each row its tick
 * (taken off, the row keeps its name), its picture, its old name and new one (a RAW and its JPEG
 * one under the other, the files beside them said), and the moment its name comes from, a solid
 * dot for a camera's clock and a hollow one for a file's time, a guess.
 */
export function FolderRows(props: {
  rows: RenameRow[];
  leftOut: ReadonlySet<number>;
  busy: boolean;
  onTick: (key: number, on: boolean) => void;
}) {
  return (
    <>
      {byFolder(props.rows).map(([folder, inside]) => (
        <section
          key={folder}
          aria-label={folderName(folder)}
          className="flex animate-fade-up flex-col rounded-8 border border-edge bg-glass"
        >
          <h2 className="flex min-w-0 items-baseline gap-2.5 px-4.5 pt-3 pb-2.5 font-semibold text-15">
            {folderName(folder)}
            <span
              className="min-w-0 truncate font-mono font-normal text-12 text-fg-faint"
              title={folder}
            >
              {folder}
            </span>
          </h2>
          <ul>
            {inside.map((row) => (
              <Row
                key={row.key}
                row={row}
                ticked={!props.leftOut.has(row.key)}
                busy={props.busy}
                onTick={(on) => props.onTick(row.key, on)}
              />
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}

function Row(props: {
  row: RenameRow;
  ticked: boolean;
  busy: boolean;
  onTick: (on: boolean) => void;
}) {
  const { row, ticked } = props;
  const box = useRef<HTMLLIElement>(null);
  const near = useNear(box);
  const image = usePictureImage(near ? pictureAddress(row.picture, "thumbnail") : null);
  const names = row.pictures.map((each) => each.old);
  const detail = details(row);
  return (
    <li ref={box} className="flex items-center gap-3.5 border-edge border-t px-4.5 py-2.5">
      <input
        type="checkbox"
        checked={ticked}
        disabled={props.busy}
        onChange={(event) => props.onTick(event.target.checked)}
        aria-label={`Rename ${names.join(" and ")}`}
        className="size-4.5 shrink-0 cursor-pointer accent-accent disabled:cursor-default"
      />
      {image.address ? (
        <img
          src={image.address}
          alt=""
          className={cn(
            "h-9 w-13 shrink-0 animate-fade-in rounded-3 object-cover",
            !ticked && "opacity-55",
          )}
        />
      ) : (
        <span aria-hidden="true" className="h-9 w-13 shrink-0 rounded-3 bg-behind" />
      )}
      <span className={cn("flex min-w-0 flex-1 flex-col gap-0.5", !ticked && "opacity-55")}>
        {row.pictures.map((each) => (
          <span key={each.old} className="flex min-w-0 items-center gap-2 font-mono text-13">
            <span className="min-w-0 truncate text-fg-muted" title={each.old}>
              {each.old}
            </span>
            <Arrow said="to" />
            <span className="min-w-0 truncate text-fg" title={each.new}>
              {each.new}
            </span>
          </span>
        ))}
        {detail && <span className="text-12 text-fg-muted">{detail}</span>}
      </span>
      <span className="flex shrink-0 flex-col items-end gap-0.5 text-right">
        <span className="font-mono text-13 text-fg-soft">{moment(row)}</span>
        <span className="flex items-center gap-1.5 text-12 text-fg-faint">
          <span
            aria-hidden="true"
            className={cn(
              "size-2 shrink-0 rounded-full",
              row.guess ? "status-waiting" : "status-done",
            )}
          />
          {row.guess ? "File's time, a guess" : "Date taken"}
        </span>
      </span>
    </li>
  );
}

/** A row's folder's last name: "Holiday". */
export function folderName(folder: string): string {
  return folder.split(/[\\/]/).filter(Boolean).at(-1) ?? folder;
}

/** Rows by folder, in the order they came (folders by their paths, each oldest first). */
function byFolder(rows: RenameRow[]): [string, RenameRow[]][] {
  const found = new Map<string, RenameRow[]>();
  for (const row of rows) found.set(row.folder, [...(found.get(row.folder) ?? []), row]);
  return [...found];
}

/** When a row's picture was taken, as its name says it, to the second: "14 Nov 2026, 18:42:07";
 * its sub-seconds and offset as the camera wrote them, when its second is shared. */
function moment(row: RenameRow): string {
  const [day, time = ""] = row.takenAt.split("T");
  const [year, month, date] = (day ?? "").split("-").map(Number);
  const shown = new Date(year ?? 0, (month ?? 1) - 1, date ?? 1);
  const days = Number.isNaN(shown.getTime())
    ? (day ?? "")
    : shown.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  const fraction = row.subsec ? `.${row.subsec}` : "";
  const zone = row.offset ? ` ${row.offset}` : "";
  return `${days}, ${time}${fraction}${zone}`;
}

/** What a row says under its names: the files beside it going with it, its second shared (and
 * by which cameras), or its name held by another file, so it's numbered. */
function details(row: RenameRow): string {
  const said: string[] = [];
  if (row.pictures.length > 1) {
    const raw = row.pictures.some((each) => each.raw);
    said.push(
      raw ? "A RAW and its JPEG, kept to one name" : "Two pictures of one moment, kept to one name",
    );
  }
  if (row.sidecars.length > 0) {
    const kinds = [...new Set(row.sidecars.map((each) => extension(each.old)))];
    said.push(`with its ${kinds.join(" and ")}`);
  }
  if (row.second > 1) {
    const others = row.second - 1;
    const cameras = row.cameras.length > 1 ? `, by ${row.cameras.join(" and ")}` : "";
    said.push(
      `taken in the same second as ${count(others)} ${others === 1 ? "other" : "others"}${cameras}: numbered in the order taken`,
    );
  } else if (row.held) {
    said.push(`${row.held} is here already, so it's numbered`);
  }
  const text = said.join("; ");
  return text ? `${text.charAt(0).toUpperCase()}${text.slice(1)}.` : "";
}

function extension(name: string): string {
  return (name.split(".").pop() ?? "").toUpperCase();
}
