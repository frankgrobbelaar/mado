import { describe, expect, it } from "vitest";
import type { Edit, PaintStep, PickedPart, Stroke } from "@/lib/engine";
import { sameShape } from "@/lib/history";
import {
  type Choices,
  carried,
  FIRST,
  forVersion,
  type Names,
  pickedHeld,
  said,
  withoutGone,
} from "./choices";
import { NOTHING, UNPICKED } from "./editing";

const NAMES: Names = {
  look: (id) => ({ "warm-film": "Warm film", "yours-3": "Holiday warm" })[id] ?? id,
  size: (id) => ({ "tv-8k": "TV 8K", phone: "Phone" })[id] ?? id,
  style: (step) => ({ "van-gogh": "After Van Gogh", pencil: "Pencil sketch" })[step.style] ?? "",
};

const say = (before: Choices, after: Choices) => said(before, after, NAMES);
const with_ = (part: Partial<Choices>): Choices => ({ ...FIRST, ...part });

const PART: PickedPart = {
  name: "Part 1",
  clicks: [{ x: 0.5, y: 0.5, keep: true }],
  choice: 1,
  choices: 3,
};
const STROKE: Stroke = { points: [[0.1, 0.1]], size: 0.04, take: false };
const ERASE: Edit = { kind: "erase", parts: [PART], strokes: [], quality: "fast" };
const PAINT: PaintStep = { style: "van-gogh", strength: 0.8, colours: false, setting: null };

describe("A picture's choices, in words", () => {
  it("says a look and its strength as the board does, a drag of it one step", () => {
    const warm = with_({ look: { ...FIRST.look, look: "warm-film" } });
    expect(say(FIRST, warm)).toEqual({ label: "Warm film at 100%" });
    const sixty = with_({ look: { ...warm.look, strength: 0.6 } });
    expect(say(warm, sixty)).toEqual({ label: "Warm film at 60%", merge: "look.strength" });
    expect(say(warm, FIRST).label).toBe("No look");
  });

  it("says a touch, the size and its point, a painting style and the fixes", () => {
    const grain = with_({ look: { ...FIRST.look, touches: { ...FIRST.look.touches, grain: 20 } } });
    expect(say(FIRST, grain).label).toBe("Grain at 20");
    expect(say(grain, FIRST).label).toBe("Grain off");
    const tv = with_({
      sized: { size: "tv-8k", shape: "crop", focus: null, kind: null, quality: null, clean: true },
    });
    expect(say(FIRST, tv).label).toBe("TV 8K");
    const moved = with_({
      sized: { ...(tv.sized as NonNullable<Choices["sized"]>), focus: [0.2, 0.3] },
    });
    expect(say(tv, moved)).toEqual({ label: "The point to crop around", merge: "size.focus" });
    expect(say(FIRST, with_({ paint: PAINT })).label).toBe("After Van Gogh at 80%");
    expect(say(with_({ paint: PAINT }), FIRST).label).toBe("No painting style");
    const noise = with_({ fix: { ...FIRST.fix, noise: { strength: 0.8 } } });
    expect(say(FIRST, noise).label).toBe("Noise at 80%");
    expect(say(noise, FIRST).label).toBe("Noise off");
  });

  it("says each edit, part and stroke", () => {
    const picked = with_({ editPicked: pickedHeld("k", [PART]) });
    expect(say(FIRST, picked).label).toBe("Picked a part");
    expect(say(picked, FIRST).label).toBe("Let go of a part");
    const erased = with_({ edits: [ERASE], editedOn: "v1" });
    expect(say(picked, { ...erased, editPicked: picked.editPicked }).label).toBe("Erased a part");
    expect(say(FIRST, with_({ strokes: [STROKE] })).label).toBe("A stroke of the brush");
    expect(say(with_({ strokes: [STROKE] }), FIRST).label).toBe("Cleared the brush");
  });

  it("says restoring and the depth tools", () => {
    const scratches = with_({
      restore: { ...FIRST.restore, version: "v1", scratches: { strokes: [] } },
      checking: true,
    });
    expect(say(FIRST, scratches).label).toBe("Scratches and dust");
    expect(say(scratches, { ...scratches, checking: false }).label).toBe("Filled the scratches");
    const portrait = with_({
      depth: { ...FIRST.depth, portrait: { focus: null, aperture: 2.8, quality: null } },
    });
    expect(say(FIRST, portrait).label).toBe("Portrait blur at f/2.8");
  });
});

describe("Another picture", () => {
  it("carries the size, the look and the style, never its edits, fixes or point", () => {
    const chosen = with_({
      sized: {
        size: "tv-8k",
        shape: "crop",
        focus: [0.2, 0.2],
        kind: "drawing",
        quality: null,
        clean: true,
      },
      look: { ...FIRST.look, look: "warm-film" },
      paint: PAINT,
      edits: [ERASE],
      editedOn: "v1",
      fix: { ...FIRST.fix, noise: { strength: 1 } },
    });
    expect(carried(chosen, false)).toEqual({
      ...FIRST,
      sized: { ...(chosen.sized as NonNullable<Choices["sized"]>), focus: null, kind: null },
      look: chosen.look,
      paint: PAINT,
    });
    // A picture Mado just made opens as it is.
    expect(carried(chosen, true)).toEqual(FIRST);
  });
});

describe("A picture that changed", () => {
  const edited = with_({
    edits: [ERASE],
    editedOn: "v1",
    strokes: [STROKE],
    editPicked: pickedHeld("11|v1|[]", [PART]),
    lookPicked: pickedHeld("11|v1", [PART]),
    restore: {
      version: "v1",
      scratches: { strokes: [STROKE] },
      colour: { strength: 1 },
      faded: null,
    },
    look: { ...FIRST.look, look: "warm-film" },
  });

  it("never brings back edits, parts or strokes for a version that's gone", () => {
    const now = forVersion(edited, "v2", { inPlace: false });
    expect(now.edits).toEqual([]);
    expect(now.editedOn).toBeNull();
    expect(now.strokes).toEqual([]);
    expect(now.editPicked).toEqual(UNPICKED);
    expect(now.lookPicked).toEqual(UNPICKED);
    // Colour goes on with it as it is; the scratches are found again, the mask to check again.
    expect(now.restore).toEqual({
      version: "v2",
      scratches: { strokes: [] },
      colour: { strength: 1 },
      faded: null,
    });
    expect(now.checking).toBe(true);
    expect(now.look).toEqual(edited.look); // the rest of the choices stay
    expect(sameShape(forVersion(now, "v2", { inPlace: false }), now)).toBe(true);
  });

  it("lets restoring go too when Mado's own Save put it in the original's place", () => {
    const now = forVersion(edited, "v2", { inPlace: true });
    expect(now.restore).toEqual(FIRST.restore);
    expect(now.checking).toBe(false);
  });

  it("leaves what's on the version as it is now alone", () => {
    expect(forVersion(edited, "v1", { inPlace: false })).toBe(edited);
  });
});

describe("A look or a style deleted meanwhile", () => {
  it("can't come back: the snapshot has the picture without it", () => {
    const mine = with_({
      look: { ...FIRST.look, look: "yours-3", strength: 0.5 },
      paint: { ...PAINT, style: "yours-7" },
    });
    const known = { looks: new Set(["warm-film"]), styles: new Set(["van-gogh"]) };
    const now = withoutGone(mine, known);
    expect(now.look.look).toBe("original");
    expect(now.paint).toBeNull();
    // A picture's own style, read but not kept, is in the recipe itself: it never goes.
    const picture = with_({ paint: { ...PAINT, style: "picture", code: "AAAA" } });
    expect(withoutGone(picture, known)).toBe(picture);
    // Before the lists come, nothing is taken for gone.
    expect(withoutGone(mine, { looks: null, styles: null })).toBe(mine);
  });
});

describe("pickedHeld", () => {
  it("holds parts picked on a picture as usePicking keys them", () => {
    expect(pickedHeld("11|v1", [])).toEqual({ key: "11|v1", picked: NOTHING });
  });
});
