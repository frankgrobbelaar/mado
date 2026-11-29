import { describe, expect, it } from "vitest";
import { burstGroup } from "@/test/engine";
import { type Before, beforeOf, reviewSaid, writes } from "./review";

const burst = burstGroup();
const before = new Map<number, Before>([[41, beforeOf(burst)]]);

describe("The review's choices", () => {
  it("are said as the owner made them", () => {
    expect(reviewSaid({}, { 41: { keep: [43], apart: false } }, before).label).toBe(
      "Kept IMG_2043.jpg",
    );
    expect(reviewSaid({}, { 41: { keep: [42, 41], apart: false } }, before).label).toBe(
      "Kept IMG_2041.jpg too",
    );
    expect(
      reviewSaid(
        { 41: { keep: [42, 41], apart: false } },
        { 41: { keep: [42], apart: false } },
        before,
      ).label,
    ).toBe("Kept IMG_2042.jpg");
    expect(reviewSaid({}, { 41: { keep: null, apart: true } }, before).label).toBe(
      "Not the same: Burst · 3 shots",
    );
  });

  it("write back only what changed, a group at a time", () => {
    const chosen = { 41: { keep: [43], apart: false } };
    expect(writes({}, chosen, before)).toEqual([
      { kind: "keep", key: 41, keep: [43], members: [41, 42, 43] },
    ]);
    // Undone: Mado's pick again.
    expect(writes(chosen, {}, before)).toEqual([{ kind: "mados", key: 41 }]);
    const apart = { 41: { keep: [43], apart: true } };
    expect(writes(chosen, apart, before)).toEqual([{ kind: "apart", key: 41 }]);
    // Not the same undone: the group again, with the choice it had.
    expect(writes(apart, chosen, before)).toEqual([
      { kind: "same", members: [41, 42, 43], keep: [43] },
    ]);
    // A group set aside since is History's: nothing is written for it.
    expect(writes(chosen, {}, new Map())).toEqual([]);
  });
});
