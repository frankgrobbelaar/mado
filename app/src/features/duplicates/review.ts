import type { DuplicateGroup, DuplicateKind } from "@/lib/engine";
import type { Described } from "@/lib/history";
import { groupWords } from "./group-card";

/**
 * The owner's choices in the review of duplicates and bursts, each snapshot of its history
 * (lib/history.ts): for each group chosen about on this visit, which of it to keep (null: Mado's
 * pick) and whether it isn't the same. They're written to the engine as they're made, so a step
 * undone or redone writes what changed back (`writes`); setting aside is applied, and History's
 * Put back takes it back.
 */
export interface Said {
  keep: number[] | null;
  apart: boolean;
}

export type Review = Record<number, Said>;

/** A group as it was before this visit's first choice about it, and as it was last shown: its
 * pictures, its words, and what the engine had for it. */
export interface Before {
  members: number[];
  kind: DuplicateKind;
  title: string;
  names: Record<number, string>;
  /** The ones kept as it was shown: Mado's pick, or the owner's. */
  kept: number[];
  said: Said;
}

/** What the engine had for a group as the review showed it. */
export function saidOf(group: DuplicateGroup): Said {
  return {
    keep: group.chosen ? group.pictures.filter((each) => each.keep).map((each) => each.id) : null,
    apart: false,
  };
}

/** A group as it was before the first choice about it. */
export function beforeOf(group: DuplicateGroup): Before {
  return {
    members: group.pictures.map((each) => each.id),
    kind: group.kind === "burst" ? "bursts" : "duplicates",
    title: groupWords(group)[0],
    names: Object.fromEntries(group.pictures.map((each) => [each.id, each.name])),
    kept: group.pictures.filter((each) => each.keep).map((each) => each.id),
    said: saidOf(group),
  };
}

/** One change written to the engine. */
export type Write =
  | { kind: "keep"; key: number; keep: number[]; members: number[] }
  | { kind: "mados"; key: number }
  | { kind: "apart"; key: number }
  | { kind: "same"; members: number[]; keep: number[] | null };

const sameSaid = (one: Said, other: Said) => JSON.stringify(one) === JSON.stringify(other);

/** What to write for the review to go from `was` to `now`: each group that changed, in turn. */
export function writes(was: Review, now: Review, before: Map<number, Before>): Write[] {
  const found: Write[] = [];
  for (const key of new Set([...Object.keys(was), ...Object.keys(now)].map(Number))) {
    const first = before.get(key);
    if (!first) continue; // set aside since: applied, and History's
    const from = was[key] ?? first.said;
    const to = now[key] ?? first.said;
    if (sameSaid(from, to)) continue;
    if (from.apart && !to.apart)
      found.push({ kind: "same", members: first.members, keep: to.keep });
    else if (!from.apart && to.apart) found.push({ kind: "apart", key });
    else if (to.keep) found.push({ kind: "keep", key, keep: to.keep, members: first.members });
    else found.push({ kind: "mados", key });
  }
  return found;
}

/** A choice in words: "Kept IMG_2043.jpg", "Kept IMG_2041.jpg too", "Not the same: Burst · 3
 * shots". */
export function reviewSaid(was: Review, now: Review, before: Map<number, Before>): Described {
  for (const key of new Set([...Object.keys(was), ...Object.keys(now)].map(Number))) {
    const first = before.get(key);
    if (!first) continue;
    const from = was[key] ?? first.said;
    const to = now[key] ?? first.said;
    if (sameSaid(from, to)) continue;
    if (to.apart !== from.apart) {
      return { label: `${to.apart ? "Not the same" : "The same again"}: ${first.title}` };
    }
    const name = (id: number | undefined) =>
      id === undefined ? "one" : (first.names[id] ?? "one");
    if (!to.keep) return { label: `Mado's pick for ${first.title}` };
    const kept = from.keep ?? first.kept;
    const added = to.keep.filter((id) => !kept.includes(id));
    const dropped = kept.filter((id) => !to.keep?.includes(id));
    if (to.keep.length === 1) return { label: `Kept ${name(to.keep[0])}` };
    if (added.length === 1 && dropped.length === 0) return { label: `Kept ${name(added[0])} too` };
    if (dropped.length === 1 && added.length === 0)
      return { label: `Not keeping ${name(dropped[0])}` };
    return { label: `Kept ${to.keep.length} of ${first.title}` };
  }
  return { label: "A choice" };
}
