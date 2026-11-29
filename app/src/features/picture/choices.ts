import type {
  DepthStep,
  Edit,
  FixStep,
  LookStep,
  PaintStep,
  PickedPart,
  RestoreStep,
  SizeStep,
  Stroke,
} from "@/lib/engine";
import type { Described } from "@/lib/history";
import { NO_DEPTH, stopWords } from "./depth";
import { type Held, NOTHING, UNPICKED } from "./editing";
import { NO_FIX } from "./fixes";
import { ORIGINAL, PLAIN, TOUCHES } from "./looks-tab";
import type { PictureStyle } from "./painting";
import { NO_RESTORE } from "./restore";

/**
 * What a picture's page has chosen before Save, on every tab: each snapshot of its history
 * (lib/history.ts). Everything that changes what Save makes is here: the size and its point, the
 * look, its touches and the parts it's on, the painting style, each edit with the parts and
 * strokes it's made from, the fixes, restoring with its scratches' strokes and whether their mask
 * is still being checked, and the depth tools. What's only how a tab is used (which tab, the zoom,
 * the brush's size, Fast or Best for the next erase, the 3D photo's making) isn't.
 */
export interface Choices {
  sized: SizeStep | null;
  look: LookStep;
  paint: PaintStep | null;
  /** A picture of the owner's as the style, read but not kept: its tile among the styles. */
  pictureStyle: PictureStyle | null;
  /** The parts the look and the style go on ("Only on a part"). */
  lookPicked: Held;
  edits: Edit[];
  /** The picture's version the edits were made on; null with none. */
  editedOn: string | null;
  /** The parts picked on the Edit tab, for the next edit. */
  editPicked: Held;
  /** The Erase brush's strokes, for the next erase. */
  strokes: Stroke[];
  fix: FixStep;
  restore: RestoreStep;
  /** The scratches' mask is still being checked: nothing's filled, and Save waits, till it's
   * seen. */
  checking: boolean;
  depth: DepthStep;
}

/** Parts picked on what `key` names. */
export function pickedHeld(key: string, parts: PickedPart[]): Held {
  return { key, picked: parts.length ? { ...NOTHING, parts } : NOTHING };
}

/** Nothing chosen: the picture as it is. */
export const FIRST: Choices = {
  sized: null,
  look: PLAIN,
  paint: null,
  pictureStyle: null,
  lookPicked: UNPICKED,
  edits: [],
  editedOn: null,
  editPicked: UNPICKED,
  strokes: [],
  fix: NO_FIX,
  restore: NO_RESTORE,
  checking: false,
  depth: NO_DEPTH,
};

/** What another picture starts with: the size (its point and what the picture is are each
 * picture's own), the look and the painting style chosen; never the edits, fixes, restoring or
 * depth tools, which are each picture's own as its flaws are. A picture Mado just made, opened
 * from its job, starts as it is. */
export function carried(choices: Choices, fresh: boolean): Choices {
  const style = { pictureStyle: choices.pictureStyle };
  if (fresh) return { ...FIRST, ...style };
  const sized = choices.sized;
  return {
    ...FIRST,
    ...style,
    sized: sized && (sized.focus || sized.kind) ? { ...sized, focus: null, kind: null } : sized,
    look: choices.look,
    paint: choices.paint,
  };
}

/** The picture's version as it is now, `version`: edits made on a version that's gone are let
 * go, with their strokes and the parts picked on it, and restoring's scratches are found again,
 * their strokes gone and the mask to check again (colour goes on with it as it is). When Mado's
 * own Save put the edits and restoring in the original's place (`inPlace`), they're in it now, so
 * restoring goes too, as colouring it again would guess anew. */
export function forVersion(
  choices: Choices,
  version: string,
  { inPlace }: { inPlace: boolean },
): Choices {
  let next = choices;
  if (choices.editedOn !== null && choices.editedOn !== version) {
    next = { ...next, edits: [], editedOn: null, strokes: [], editPicked: UNPICKED };
  }
  if (next.editPicked !== UNPICKED && pickedOn(next.editPicked) !== version) {
    next = { ...next, editPicked: UNPICKED };
  }
  if (next.lookPicked !== UNPICKED && pickedOn(next.lookPicked) !== version) {
    next = { ...next, lookPicked: UNPICKED };
  }
  const restore = next.restore;
  if (
    (restore.scratches || restore.colour || restore.faded) &&
    restore.version !== null &&
    restore.version !== version
  ) {
    next = inPlace
      ? { ...next, restore: NO_RESTORE, checking: false }
      : restore.scratches
        ? { ...next, restore: { ...restore, version, scratches: { strokes: [] } }, checking: true }
        : { ...next, restore: { ...restore, version } };
  }
  return next;
}

/** The version parts were picked on, from their key ("11|<version>|…"). */
function pickedOn(held: Held): string | undefined {
  return held.key.split("|")[1];
}

/** A look or a style of the owner's deleted meanwhile can't come back: a snapshot naming one
 * has the picture without it (a picture's own style, read but not kept, is in the recipe itself,
 * so it stays). Null lists: not here yet, so nothing is taken for gone. */
export function withoutGone(
  choices: Choices,
  known: { looks: Set<string> | null; styles: Set<string> | null },
): Choices {
  let next = choices;
  if (known.looks && next.look.look !== ORIGINAL && !known.looks.has(next.look.look)) {
    next = { ...next, look: { ...next.look, look: ORIGINAL, strength: 1 } };
  }
  const paint = next.paint;
  if (known.styles && paint && paint.style !== "picture" && !known.styles.has(paint.style)) {
    next = { ...next, paint: null };
  }
  return next;
}

/** What names the words need: a look's, a size's and a painting style's. */
export interface Names {
  look: (id: string) => string;
  size: (id: string) => string;
  style: (step: PaintStep) => string;
}

/** A change between two snapshots, in words ("Warm film at 60%"), the first that changed in the
 * order Save makes them; a drag's changes (a strength, a point, a band) share a key, so a drag is
 * one step. */
export function said(before: Choices, after: Choices, names: Names): Described {
  const found =
    editsSaid(before.edits, after.edits) ??
    pickedSaid(before.editPicked, after.editPicked) ??
    strokesSaid(before.strokes, after.strokes) ??
    restoreSaid(before, after) ??
    fixSaid(before.fix, after.fix) ??
    sizeSaid(before.sized, after.sized, names) ??
    depthSaid(before.depth, after.depth) ??
    paintSaid(before.paint, after.paint, names) ??
    (same(before.pictureStyle, after.pictureStyle) ? null : { label: "A picture as the style" }) ??
    lookSaid(before.look, after.look, names) ??
    partsSaid(before.lookPicked, after.lookPicked);
  return found ?? { label: "A change" };
}

const same = (a: unknown, b: unknown) => a === b || JSON.stringify(a) === JSON.stringify(b);
const percent = (value: number) => `${Math.round(value * 100)}%`;

function editsSaid(before: Edit[], after: Edit[]): Described | null {
  if (same(before, after)) return null;
  if (after.length === 0) return { label: "Start again" };
  if (after.length < before.length) return { label: "Took back an edit" };
  const last = after.at(-1) as Edit;
  if (after.length === before.length) {
    return {
      label: last.kind === "erase" ? `Erased it again at ${QUALITY[last.quality]}` : "Edited again",
    };
  }
  switch (last.kind) {
    case "erase":
      return { label: last.parts.length ? "Erased a part" : "Erased what you painted" };
    case "cutout":
      return { label: "Cut it out" };
    case "blur":
      return { label: "Blurred what's behind it" };
    case "subject":
      return { label: "Cut out the subject" };
  }
}

const QUALITY = { fast: "Fast", best: "Best" } as const;

function pickedSaid(before: Held, after: Held): Described | null {
  if (same(before, after)) return null;
  const now = after.picked.parts;
  // Parts picked on something else (before the last edit) are none now.
  const was = now.length && before.key !== after.key ? [] : before.picked.parts;
  if (now.length > was.length) return { label: "Picked a part" };
  if (now.length === 0)
    return { label: was.length > 1 ? "Let go of every part" : "Let go of a part" };
  if (now.length < was.length) return { label: "Let go of a part" };
  const changed = now.findIndex((part, at) => !same(part.clicks, was[at]?.clicks));
  if (changed >= 0) return { label: "Took from a part" };
  const stepped = now.findIndex((part, at) => part.choice !== was[at]?.choice);
  if (stepped >= 0) {
    return {
      label:
        (now[stepped]?.choice ?? 0) > (was[stepped]?.choice ?? 0)
          ? "A bigger part"
          : "A smaller part",
    };
  }
  return null; // only its outline drawn again
}

function strokesSaid(before: Stroke[], after: Stroke[]): Described | null {
  if (before === after || same(before, after)) return null;
  if (after.length === 0) return { label: "Cleared the brush" };
  return { label: after.length > before.length ? "A stroke of the brush" : "Took back a stroke" };
}

function restoreSaid(before: Choices, after: Choices): Described | null {
  const was = before.restore;
  const now = after.restore;
  if (!same(was.scratches, now.scratches)) {
    if (!now.scratches) return { label: "Scratches and dust off" };
    if (!was.scratches) return { label: "Scratches and dust" };
    if (now.scratches.strokes.length === 0) return { label: "Cleared what you painted" };
    return { label: "Painted on the scratches' mask" };
  }
  const colour = (step: typeof now) => step.colour ?? step.faded;
  if (!same(colour(was), colour(now))) {
    const on = colour(now);
    if (!on) return { label: "Colour off" };
    const way = now.colour ? "Coloured" : "Faded colours back";
    const label = `${way} at ${percent(on.strength)}`;
    const dragged = colour(was) && Boolean(was.colour) === Boolean(now.colour);
    return dragged ? { label, merge: "restore.colour" } : { label };
  }
  if (before.checking !== after.checking) {
    return { label: after.checking ? "Checking the scratches' mask" : "Filled the scratches" };
  }
  return null;
}

function fixSaid(before: FixStep, after: FixStep): Described | null {
  if (same(before, after)) return null;
  const strength = (
    name: string,
    was: { strength: number } | null,
    now: { strength: number } | null,
    key: string,
  ): Described | null => {
    if (same(was, now)) return null;
    if (!now) return { label: `${name} off` };
    const label = `${name} at ${percent(now.strength)}`;
    return was ? { label, merge: key } : { label };
  };
  return (
    strength("Noise", before.noise, after.noise, "fix.noise") ??
    strength("Blur", before.blur, after.blur, "fix.blur") ??
    jpegSaid(before.jpeg, after.jpeg) ??
    (same(before.dark, after.dark)
      ? null
      : !after.dark
        ? { label: "Dark photo off" }
        : !before.dark
          ? { label: "Dark photo brightened" }
          : { label: `Local contrast at ${percent(after.dark.contrast)}`, merge: "fix.dark" })
  );
}

function jpegSaid(before: FixStep["jpeg"], after: FixStep["jpeg"]): Described | null {
  if (same(before, after)) return null;
  if (!after) return { label: "JPEG blocks off" };
  if (!before) return { label: "JPEG blocks" };
  if (before.quality !== after.quality) {
    return {
      label: after.quality
        ? `JPEG blocks at ${QUALITY[after.quality]}`
        : "JPEG blocks as this PC has it",
    };
  }
  return {
    label:
      after.strength === null
        ? "JPEG blocks as each was saved"
        : `JPEG blocks at ${percent(after.strength)}`,
    merge: "fix.jpeg",
  };
}

const KINDS = { photo: "Photo", drawing: "Drawing", pixels: "Pixel art", screenshot: "Screenshot" };

function sizeSaid(before: SizeStep | null, after: SizeStep | null, names: Names): Described | null {
  if (same(before, after)) return null;
  if (!after) return { label: "No size" };
  if (!before || before.size !== after.size) return { label: names.size(after.size) };
  if (before.shape !== after.shape) {
    return { label: after.shape === "extend" ? "Extend the edges" : "Crop around the subject" };
  }
  if (!same(before.focus, after.focus)) {
    return after.focus
      ? { label: "The point to crop around", merge: "size.focus" }
      : { label: "Around its subject again" };
  }
  if (before.kind !== after.kind) {
    return {
      label: after.kind ? `What it is: ${KINDS[after.kind]}` : "What it is, as Mado guesses",
    };
  }
  if (before.quality !== after.quality) {
    return {
      label: after.quality ? `The model: ${QUALITY[after.quality]}` : "The model, as this PC suits",
    };
  }
  return {
    label: after.clean ? "Clean noise and blocks first" : "Not cleaning noise and blocks first",
  };
}

function depthSaid(before: DepthStep, after: DepthStep): Described | null {
  if (same(before, after)) return null;
  const was = before.portrait;
  const now = after.portrait;
  if (!same(was, now)) {
    if (!now) return { label: "Portrait blur off" };
    const label = `Portrait blur at ${stopWords(now.aperture)}`;
    if (!was) return { label };
    if (!same(was.focus, now.focus)) {
      return now.focus
        ? { label: "Portrait blur's focus", merge: "depth.focus" }
        : { label: "In focus at its subject" };
    }
    if (was.aperture !== now.aperture) return { label, merge: "depth.aperture" };
    return {
      label: now.quality
        ? `The subject's edges at ${QUALITY[now.quality]}`
        : "The subject's edges as this PC suits",
    };
  }
  if (!same(before.fog, after.fog)) {
    if (!after.fog) return { label: "Fog off" };
    const label = `Fog at ${percent(after.fog.density)}`;
    if (!before.fog) return { label };
    if (before.fog.colour !== after.fog.colour) return { label: "Fog's colour" };
    return { label, merge: "depth.fog" };
  }
  if (!after.tilt) return { label: "Tilt-shift off" };
  if (!before.tilt) return { label: "Tilt-shift" };
  if (before.tilt.strength !== after.tilt.strength) {
    return { label: `Tilt-shift at ${percent(after.tilt.strength)}`, merge: "depth.tilt.strength" };
  }
  return { label: "Tilt-shift's band", merge: "depth.tilt" };
}

function paintSaid(
  before: PaintStep | null,
  after: PaintStep | null,
  names: Names,
): Described | null {
  if (same(before, after)) return null;
  if (!after) return { label: "No painting style" };
  const name = names.style(after) || "A painting style";
  const label = `${name} at ${percent(after.strength)}`;
  if (!before || before.style !== after.style || before.code !== after.code) return { label };
  if (before.strength !== after.strength) return { label, merge: "paint.strength" };
  if (before.colours !== after.colours) {
    return {
      label: after.colours ? `${name} in the picture's own colours` : `${name} in its own colours`,
    };
  }
  return { label: `${name}, set to ${after.setting ?? "where it starts"}`, merge: "paint.setting" };
}

function lookSaid(before: LookStep, after: LookStep, names: Names): Described | null {
  if (same(before, after)) return null;
  const label = `${names.look(after.look) || "A look"} at ${percent(after.strength)}`;
  if (before.look !== after.look) return { label: after.look === ORIGINAL ? "No look" : label };
  if (before.strength !== after.strength) return { label, merge: "look.strength" };
  for (const touch of TOUCHES) {
    const was = before.touches[touch.name];
    const now = after.touches[touch.name];
    if (was === now) continue;
    if (now === 0) return { label: `${touch.label} off` };
    const said = `${touch.label} at ${now}`;
    return was === 0 ? { label: said } : { label: said, merge: `touch.${touch.name}` };
  }
  return null;
}

function partsSaid(before: Held, after: Held): Described | null {
  if (same(before, after)) return null;
  const now = after.picked.parts.length;
  const was = now && before.key !== after.key ? 0 : before.picked.parts.length;
  if (now > was) return { label: "A part for the look" };
  if (now === 0) return { label: "The look on the whole picture" };
  if (now < was) return { label: "A part taken from the look" };
  return pickedSaid(before, after) ? { label: "A part for the look changed" } : null;
}
