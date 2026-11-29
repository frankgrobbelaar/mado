import { describe, expect, it } from "vitest";
import type { BatchSaving } from "@/lib/engine";
import { fixStep, lookStep, type Setup, setupSaid, sizeStep } from "./steps";

const SAVING: BatchSaving = {
  how: "new",
  format: "JPEG",
  quality: 92,
  folder: null,
  keepCamera: true,
  keepColours: true,
  keepLocation: false,
  keepHdr: true,
};

const START: Setup = { steps: [], saving: null, when: "now", recipe: null };
const names = { recipe: (id: number) => (id === 4 ? "Holiday prints" : "a recipe") };
const say = (before: Setup, after: Setup) => setupSaid(before, after, names);

describe("A batch's setup, in words", () => {
  it("says a step added, taken out or changed, a drag of one setting one step", () => {
    const sized = { ...START, steps: [sizeStep("tv-8k")] };
    expect(say(START, sized)).toEqual({ label: "Added the size" });
    expect(say(sized, START)).toEqual({ label: "Took out the size" });
    const looked = { ...START, steps: [lookStep("warm-film")] };
    const lighter = { ...START, steps: [{ ...lookStep("warm-film"), strength: 0.6 }] };
    expect(say(looked, lighter)).toEqual({ label: "Changed the look", merge: "look:strength" });
    const fixed = { ...START, steps: [fixStep()] };
    expect(say(START, fixed).label).toBe("Added the fixes");
  });

  it("says a recipe started from, how they're saved and when", () => {
    const recipe = { ...START, steps: [sizeStep("tv-8k")], saving: SAVING, recipe: 4 };
    expect(say(START, recipe).label).toBe("Started from Holiday prints");
    const png = { ...recipe, saving: { ...SAVING, format: "PNG" as const } };
    expect(say(recipe, png)).toEqual({
      label: "Changed how they're saved",
      merge: "saving:format",
    });
    expect(say(START, { ...START, when: "tonight" }).label).toBe("When: tonight, from 23:00");
  });
});
