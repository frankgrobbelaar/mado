// Finds what's cut off on Mado's screens (docs/development.md, "Finding what's cut off"): every
// card, panel, tile, placeholder, field and button with a border, every outline, and every focus
// ring as the keyboard shows it, whose line isn't wholly in sight. Each screen comes the way the
// README's pictures do: a screens test draws it with Mado's own components and made-up data
// (src/test/shots.ts), and it opens in headless Edge with the UI's built CSS
// (readme-pictures.mjs), at 1440 × 960 and 1280 × 800, dark and light: at rest, then with each
// page and column that scrolls stepped through all it scrolls.
//
// A line is cut off where an ancestor clips it (overflow hidden, paint containment, the window's
// edge, or a scrolling strip, column, list or card that can't scroll it into sight), or where
// something is painted over it: a sticky page top, a panel's sticky foot, a sibling. What's painted
// over a line only while it scrolls under something stuck there (a page top while the page
// scrolls) is as meant, and so is what a card over the page (fixed) covers.
//
//   node scripts/cut-off.mjs                    # every *screens.test.tsx in app/src
//   node scripts/cut-off.mjs --screens app/src/features/x/x-screens.test.tsx   # just these
//   node scripts/cut-off.mjs --screens app/src/test/pages-screens.test.tsx --only library \
//     --size 1440x960 --scheme dark            # quicker, while fixing: the screens named so
//
// --no-build uses app/dist as it is; --keep keeps the pages it opened, and says where. It says
// what it found and ends with 1 when anything is cut off.
import { mkdtempSync, readdirSync, realpathSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { builtCss, drawSettled, makeSite, newTab, openEdge, SCREEN } from "./readme-pictures.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));

/** The window sizes each screen is looked at: the shots' and a smaller one. */
export const SIZES = [SCREEN, { width: 1280, height: 800 }];

export const SCHEMES = ["dark", "light"];

// The pure parts, used in the page as they are (each is sent there as its source).

/** A CSS colour's alpha: 0 for transparent, 1 for an opaque colour. */
export function colorAlpha(color) {
  const said = String(color).trim();
  if (said === "" || said === "transparent") return 0;
  const slash = said.match(/\/\s*([\d.]+)(%?)\s*\)$/);
  if (slash) return slash[2] ? Number(slash[1]) / 100 : Number(slash[1]);
  const rgba = said.match(/^rgba\([^,]+,[^,]+,[^,]+,\s*([\d.]+)\s*\)$/);
  if (rgba) return Number(rgba[1]);
  return 1;
}

/** Splits a CSS list on its top-level commas: "a, f(b, c), d" is "a", "f(b, c)", "d". */
export function topLevel(list) {
  const parts = [];
  let depth = 0;
  let from = 0;
  for (let at = 0; at < list.length; at++) {
    const letter = list[at];
    if (letter === "(") depth++;
    else if (letter === ")") depth--;
    else if (letter === "," && depth === 0) {
      parts.push(list.slice(from, at).trim());
      from = at + 1;
    }
  }
  parts.push(list.slice(from).trim());
  return parts;
}

/**
 * How opaque a background image is at a point of the box it's drawn in, 0 to 1: a linear gradient's
 * alpha there, from its stops (a fade, as a panel's sticky foot draws above itself); anything else
 * (a picture, a pattern) as opaque.
 */
export function imageAlphaAt(image, box, point) {
  const gradient = String(image).trim().match(/^linear-gradient\((.*)\)$/s);
  if (!gradient) return image === "none" ? 0 : 1;
  const parts = topLevel(gradient[1]);
  let toward = "to bottom";
  if (/^(to |-?[\d.]+(deg|turn|rad)|in )/.test(parts[0] ?? "")) toward = parts.shift() ?? toward;
  const stops = parts.map((part) => {
    const at = part.match(/\s([\d.]+)%$/);
    return { alpha: colorAlpha(at ? part.slice(0, at.index) : part), at: at ? Number(at[1]) / 100 : null };
  });
  if (stops.length === 0) return 1;
  stops.forEach((stop, index) => {
    if (stop.at === null) stop.at = stops.length === 1 ? 0 : index / (stops.length - 1);
  });
  const across = (value, from, length) => (length > 0 ? (value - from) / length : 0);
  let along;
  if (/to top/.test(toward)) along = 1 - across(point.y, box.top, box.height);
  else if (/to left/.test(toward)) along = 1 - across(point.x, box.left, box.width);
  else if (/to right/.test(toward)) along = across(point.x, box.left, box.width);
  else if (/to bottom|in /.test(toward) || !/deg|turn|rad/.test(toward)) along = across(point.y, box.top, box.height);
  else return Math.max(...stops.map((stop) => stop.alpha)); // an angle: as opaque as its most opaque stop
  along = Math.min(1, Math.max(0, along));
  for (let index = 1; index < stops.length; index++) {
    const [a, b] = [stops[index - 1], stops[index]];
    if (along <= b.at) return b.at === a.at ? b.alpha : a.alpha + ((along - a.at) / (b.at - a.at)) * (b.alpha - a.alpha);
  }
  return stops[stops.length - 1].alpha;
}

/**
 * A line along one side of a box drawn with a border or an outline: the box's outer edge, the
 * line's widths on each side, its corners' radii ({ x, y } each). Where the line runs (across, at
 * `at`, from `from` to `to`): along its outermost row of pixels, the first a clip outside it takes,
 * on its straight part between the corners; a round box's straight part is its middle.
 */
export function sideLine(box, widths, radii, side) {
  const { top, right, bottom, left } = box;
  const across = side === "top" || side === "bottom";
  const row = (width) => Math.min(0.5, width / 2);
  const at =
    side === "top"
      ? top + row(widths.top)
      : side === "bottom"
        ? bottom - row(widths.bottom)
        : side === "left"
          ? left + row(widths.left)
          : right - row(widths.right);
  let from;
  let to;
  if (across) {
    const [start, end] = side === "top" ? [radii.topLeft, radii.topRight] : [radii.bottomLeft, radii.bottomRight];
    from = left + Math.max(start.x, widths.left);
    to = right - Math.max(end.x, widths.right);
  } else {
    const [start, end] = side === "left" ? [radii.topLeft, radii.bottomLeft] : [radii.topRight, radii.bottomRight];
    from = top + Math.max(start.y, widths.top);
    to = bottom - Math.max(end.y, widths.bottom);
  }
  if (from > to) from = to = (from + to) / 2;
  return { across, at, from, to };
}

/** Points along a line, `step` apart at most, `most` at most, its ends included. */
export function pointsOn(line, step, most) {
  const length = line.to - line.from;
  const count = Math.min(most, Math.max(1, Math.ceil(length / step) + 1));
  const points = [];
  for (let index = 0; index < count; index++) {
    const along = count === 1 ? line.from + length / 2 : line.from + (length * index) / (count - 1);
    points.push(line.across ? { x: along, y: line.at } : { x: line.at, y: along });
  }
  return points;
}

/** Where a clipping box lets a point be seen along one axis: `lo` to `hi`, the whole of what it
 * scrolls through when it scrolls. Whether a point is outside it, and by how much (0 when it's
 * in). */
export function outside(range, value) {
  if (!range) return 0;
  if (value < range.lo - 0.01) return range.lo - value;
  const slack = range.scrolls ? 0.5 : 0.01; // how far a scroller scrolls is in whole pixels
  if (value > range.hi + slack) return value - range.hi;
  return 0;
}

/**
 * Whether a point is clipped away: beyond what the boxes that clip it (`clippers`, the nearest
 * first, each with its `clip` ranges and its `view`) show or can scroll into sight. Once a box
 * scrolls along an axis, it can bring the point anywhere in its view there, so what clips it
 * further out is asked about that view, not the point. What clips it and how far it's past, or
 * null.
 */
export function beyond(clippers, point) {
  const shown = { x: { lo: point.x, hi: point.x }, y: { lo: point.y, hi: point.y } };
  for (const { by, clip, view } of clippers)
    for (const axis of ["x", "y"]) {
      const range = clip[axis];
      if (!range) continue;
      const at = shown[axis];
      const past =
        at.lo === at.hi
          ? outside(range, at.lo)
          : at.hi < range.lo
            ? range.lo - at.hi
            : at.lo > range.hi
              ? at.lo - range.hi
              : 0;
      if (past > 0) return { by, past };
      shown[axis] = range.scrolls ? view[axis] : at;
    }
  return null;
}

/**
 * Runs in the page: every line of a border, an outline or a focus ring that isn't wholly in
 * sight, at rest (every scroller at its top) and with each scroller stepped through all it
 * scrolls. Each finding: what's cut (`what`, `side`, `element`), by what (`cause` "clipped" or
 * "covered", `by`), how many of the points looked at (`cut` of `of`) and how deep (`depth`, px).
 */
export async function lookInPage() {
  // A scroll's results come a frame or two later: what content-visibility draws only near the
  // view is drawn, and can be hit, once it's in it.
  const frames = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  const view = { width: innerWidth, height: innerHeight };
  const shown = document.createElement("style");
  // Hit testing finds everything painted, whatever it lets through to a pointer.
  shown.textContent = "*, *::before, *::after { pointer-events: auto !important; }";
  document.head.append(shown);
  const every = [...document.body.querySelectorAll("*")];
  for (const element of every)
    if (element.scrollTop || element.scrollLeft) element.scrollTo({ top: 0, left: 0, behavior: "instant" });
  await frames();
  // The key the page was told of focused something: focus waits out of sight instead, so nothing
  // shows a ring at rest, and as it moves on from there by script it's still the keyboard's (a blur
  // would end that).
  const parking = document.createElement("span");
  parking.tabIndex = -1;
  parking.style.cssText = "position: fixed; left: -100px; top: -100px; width: 1px; height: 1px;";
  document.body.append(parking);
  parking.focus({ preventScroll: true });

  const css = (element, pseudo = null) => getComputedStyle(element, pseudo);
  /** A line drawn outside its element: an outline, or a focus ring. */
  const ringed = (line) => line.what === "outline" || line.what === "focus ring";
  const SIDES = ["top", "right", "bottom", "left"];
  const REPLACED = new Set(["IMG", "VIDEO", "CANVAS", "IFRAME", "EMBED", "OBJECT"]);

  const opacity = (element) => {
    let seen = 1;
    for (let at = element; at && at !== document.documentElement; at = at.parentElement) seen *= Number(css(at).opacity);
    return seen;
  };
  const box = (element) => element.getBoundingClientRect();
  const showing = (element) => {
    const rect = box(element);
    return rect.width > 0 && rect.height > 0 && css(element).visibility === "visible" && opacity(element) > 0.05;
  };

  const radiiOf = (style, width, height, grow = 0) => {
    const corner = (name) => {
      const [x = "0", y = x] = style.getPropertyValue(`border-${name}-radius`).trim().split(/\s+/);
      const px = (value, of) => (value.endsWith("%") ? (Number.parseFloat(value) / 100) * of : Number.parseFloat(value) || 0);
      const rx = px(x, width);
      const ry = px(y, height);
      return { x: rx > 0 ? Math.min(rx + grow, width / 2 + grow) : 0, y: ry > 0 ? Math.min(ry + grow, height / 2 + grow) : 0 };
    };
    return { topLeft: corner("top-left"), topRight: corner("top-right"), bottomLeft: corner("bottom-left"), bottomRight: corner("bottom-right") };
  };

  /** What could be cut on an element: its border's sides, and its outline when it shows one. */
  const linesOf = (element, what) => {
    const style = css(element);
    const rect = box(element);
    const out = [];
    if (what === "border") {
      const widths = {};
      for (const side of SIDES) widths[side] = Number.parseFloat(style.getPropertyValue(`border-${side}-width`)) || 0;
      const radii = radiiOf(style, rect.width, rect.height);
      for (const side of SIDES) {
        const kind = style.getPropertyValue(`border-${side}-style`);
        if (widths[side] < 0.5 || kind === "none" || kind === "hidden") continue;
        if (colorAlpha(style.getPropertyValue(`border-${side}-color`)) < 0.04) continue;
        out.push({ what, side, line: sideLine(rect, widths, radii, side) });
      }
    } else {
      const width = Number.parseFloat(style.outlineWidth) || 0;
      if (style.outlineStyle === "none" || width < 0.5 || colorAlpha(style.outlineColor) < 0.04) return out;
      const offset = Number.parseFloat(style.outlineOffset) || 0;
      const grow = offset + width;
      const ring = { top: rect.top - grow, left: rect.left - grow, right: rect.right + grow, bottom: rect.bottom + grow };
      const widths = { top: width, right: width, bottom: width, left: width };
      const radii = radiiOf(style, rect.width, rect.height, grow);
      for (const side of SIDES) out.push({ what, side, line: sideLine(ring, widths, radii, side) });
    }
    return out;
  };

  // What clips an element: the ancestors whose overflow (or paint containment) holds it, following
  // its containing blocks, as an absolutely placed element escapes a clip between it and the box
  // it's placed in, and a fixed one every clip but the window's edge.
  /** Paint containment, which clips what's past the padding: `contain`, or `content-visibility`
   * other than visible (the Library's days), which `contain` doesn't say. */
  const contained = (style) =>
    /paint|layout|strict|content/.test(style.contain) || (style.contentVisibility ?? "visible") !== "visible";
  const holdsFixed = (element) => {
    const style = css(element);
    return (
      style.transform !== "none" ||
      style.perspective !== "none" ||
      style.filter !== "none" ||
      style.backdropFilter !== "none" ||
      /transform|perspective|filter/.test(style.willChange) ||
      contained(style) ||
      style.containerType !== "normal"
    );
  };
  const placedIn = (element) => {
    const position = css(element).position;
    if (position === "fixed") {
      for (let at = element.parentElement; at; at = at.parentElement) if (holdsFixed(at)) return at;
      return null;
    }
    if (position === "absolute") {
      for (let at = element.parentElement; at; at = at.parentElement) if (css(at).position !== "static" || holdsFixed(at)) return at;
      return null;
    }
    return element.parentElement;
  };
  const clips = new Map();
  const clipOf = (element) => {
    if (clips.has(element)) return clips.get(element);
    const style = css(element);
    const paint = /paint|strict|content/.test(style.contain) || (style.contentVisibility ?? "visible") !== "visible";
    let found = null;
    if (style.overflowX !== "visible" || style.overflowY !== "visible" || paint || style.clipPath !== "none") {
      const rect = box(element);
      const left = rect.left + element.clientLeft;
      const top = rect.top + element.clientTop;
      const view = { x: { lo: left, hi: left + element.clientWidth }, y: { lo: top, hi: top + element.clientHeight } };
      if (style.clipPath !== "none") {
        found = { clip: { x: { lo: rect.left, hi: rect.right, scrolls: false }, y: { lo: rect.top, hi: rect.bottom, scrolls: false } }, view };
      } else {
        const axis = (overflow, lo, size, scrolled, whole) => {
          if (overflow === "visible" && !paint) return null;
          if (overflow === "auto" || overflow === "scroll") return { lo: lo - scrolled, hi: lo - scrolled + whole, scrolls: true };
          return { lo, hi: lo + size, scrolls: false };
        };
        const clip = {
          x: axis(style.overflowX, left, element.clientWidth, element.scrollLeft, element.scrollWidth),
          y: axis(style.overflowY, top, element.clientHeight, element.scrollTop, element.scrollHeight),
        };
        found = { clip, view };
      }
    }
    clips.set(element, found);
    return found;
  };
  const clippersOf = (element) => {
    const found = [];
    let next = placedIn(element);
    for (let at = element.parentElement; at; at = at.parentElement) {
      if (at !== next) continue; // passed over: the element is placed in a box outside it
      const clipping = clipOf(at);
      if (clipping) found.push({ by: at, ...clipping });
      next = placedIn(at);
    }
    found.push(windowEdge());
    return found;
  };
  /** The window's edge, round everything: what the page scrolls through when it scrolls. */
  const windowEdge = () => {
    const page = document.scrollingElement ?? document.documentElement;
    const axis = (size, scrolled, whole) =>
      whole > size + 1 ? { lo: -scrolled, hi: whole - scrolled, scrolls: true } : { lo: 0, hi: size, scrolls: false };
    return {
      by: null,
      clip: { x: axis(innerWidth, page.scrollLeft, page.scrollWidth), y: axis(innerHeight, page.scrollTop, page.scrollHeight) },
      view: { x: { lo: 0, hi: innerWidth }, y: { lo: 0, hi: innerHeight } },
    };
  };

  // What's painted over a point, and whether that's as meant.
  const fixedOver = (element, under) => {
    for (let at = element; at; at = at.parentElement) if (css(at).position === "fixed") return !at.contains(under);
    return false;
  };
  const stuckOver = (element, under, stuck) => {
    for (let at = element; at; at = at.parentElement) if (stuck.has(at)) return !at.contains(under);
    return false;
  };
  // Painting order, as CSS has it: within a stacking context, what has a negative z-index, then
  // what flows (backgrounds, then outlines), then what's placed (z-index auto or 0, in the
  // document's order), then positive z-indexes.
  const stacks = (element) => {
    if (element === document.documentElement) return true;
    const style = css(element);
    const parent = element.parentElement ? css(element.parentElement).display : "";
    const zIndexed = style.zIndex !== "auto" && (style.position !== "static" || /flex|grid/.test(parent));
    return (
      zIndexed ||
      style.position === "fixed" ||
      style.position === "sticky" ||
      Number(style.opacity) < 1 ||
      style.transform !== "none" ||
      style.filter !== "none" ||
      style.backdropFilter !== "none" ||
      style.perspective !== "none" ||
      style.clipPath !== "none" ||
      style.isolation === "isolate" ||
      style.mixBlendMode !== "normal" ||
      /transform|opacity|filter|perspective/.test(style.willChange) ||
      contained(style) ||
      style.containerType !== "normal"
    );
  };
  /** Where an element paints in a stacking context it's inside: [zone, z, the box placed there]. */
  const slotIn = (element, context, outline) => {
    let outer = null; // the outermost stacking context between them paints as one
    let inner = null; // else the innermost placed box
    for (let at = element; at && at !== context; at = at.parentElement) {
      if (stacks(at)) outer = at;
      if (!inner && (css(at).position !== "static" || stacks(at))) inner = at;
    }
    if (outer) {
      const z = Number(css(outer).zIndex) || 0;
      return z < 0 ? [0, z, outer] : z > 0 ? [3, z, outer] : [2, 0, outer];
    }
    if (inner) return [2, 0, inner];
    return [1, outline ? 1 : 0, element];
  };
  /** Whether what `over` paints is painted after (over) `under`'s outline. */
  const overOutline = (over, under) => {
    let common = over.parentElement;
    while (common && !common.contains(under)) common = common.parentElement;
    let context = common;
    while (context && !stacks(context)) context = context.parentElement;
    if (!context) return false;
    const [zone, z, placed] = slotIn(over, context, false);
    const [mineZone, mineZ, mine] = slotIn(under, context, true);
    if (zone !== mineZone) return zone > mineZone;
    if (z !== mineZ) return z > mineZ;
    if (placed === mine) return false; // what flows in one placed box: its outlines come last
    if (zone === 1) return false; // backgrounds flow before outlines
    return Boolean(mine.compareDocumentPosition(placed) & Node.DOCUMENT_POSITION_FOLLOWING);
  };
  const inside = (rect, point) => point.x >= rect.left && point.x < rect.right && point.y >= rect.top && point.y < rect.bottom;
  const pseudoBox = (element, style) => {
    if (style.position !== "absolute") return null;
    let holder = element;
    while (holder && css(holder).position === "static" && !holdsFixed(holder)) holder = holder.parentElement;
    if (!holder) return null;
    const rect = box(holder);
    const left = rect.left + holder.clientLeft + (Number.parseFloat(style.left) || 0);
    const top = rect.top + holder.clientTop + (Number.parseFloat(style.top) || 0);
    const width = Number.parseFloat(style.width) || 0;
    const height = Number.parseFloat(style.height) || 0;
    return { left, top, width, height, right: left + width, bottom: top + height };
  };
  /** How opaque what an element paints at a point is, 0 to 1. */
  const paintAt = (element, point) => {
    const style = css(element);
    const rect = box(element);
    let alpha = 0;
    if (inside(rect, point)) {
      if (REPLACED.has(element.tagName)) alpha = 1;
      alpha = Math.max(alpha, colorAlpha(style.backgroundColor), imageAlphaAt(style.backgroundImage, rect, point));
      for (const line of linesOf(element, "border")) {
        const { from, to, across } = line.line;
        const width = Number.parseFloat(style.getPropertyValue(`border-${line.side}-width`)) || 0;
        const [along, off] = across ? [point.x, point.y] : [point.y, point.x];
        const edge = { top: rect.top, bottom: rect.bottom - width, left: rect.left, right: rect.right - width }[line.side];
        if (along >= from - width && along <= to + width && off >= edge && off <= edge + width)
          alpha = Math.max(alpha, colorAlpha(style.getPropertyValue(`border-${line.side}-color`)));
      }
    } else {
      for (const pseudo of ["::before", "::after"]) {
        const drawn = css(element, pseudo);
        if (drawn.content === "none" || drawn.display === "none") continue;
        const where = pseudoBox(element, drawn);
        if (where && !inside(where, point)) continue;
        alpha = Math.max(alpha, colorAlpha(drawn.backgroundColor), where ? imageAlphaAt(drawn.backgroundImage, where, point) : drawn.backgroundImage === "none" ? 0 : 1);
      }
    }
    return alpha * opacity(element);
  };

  /** What's painted over a point of an element's line, as it stands: an element, or null. */
  const coverAt = (element, point, outline, stuck) => {
    if (point.x < 0 || point.y < 0 || point.x >= view.width || point.y >= view.height) return undefined;
    const found = document.elementsFromPoint(point.x, point.y);
    // A border is the element's own: what's hit before it is over it. An outline is outside the
    // element: what's hit before the nearest of its ancestors is.
    const mark = outline ? found.findIndex((each) => each.contains(element)) : found.indexOf(element);
    if (mark < 0) return outline ? undefined : null; // a border clipped away: the clip says so
    for (const over of found.slice(0, mark)) {
      if (over === element || element.contains(over) || over.contains(element)) continue;
      if (fixedOver(over, element) || stuckOver(over, element, stuck)) continue;
      if (outline && !overOutline(over, element)) continue;
      if (paintAt(over, point) >= 0.5) return over;
    }
    return null;
  };

  const findings = new Map();
  const note = (element, line, cause, by, depth, state) => {
    const key = [line.what, line.side, cause, state].join("|");
    let mine = findings.get(element);
    if (!mine) findings.set(element, (mine = new Map()));
    let finding = mine.get(key);
    if (!finding) {
      finding = { what: line.what, side: line.side, cause, by, state, cut: 0, of: 0, depth: 0 };
      mine.set(key, finding);
    }
    finding.cut++;
    finding.depth = Math.max(finding.depth, Math.round(depth * 10) / 10);
  };
  const counted = (element, line, cause, state, points) => {
    const finding = findings.get(element)?.get([line.what, line.side, cause, state].join("|"));
    if (finding) finding.of += points;
  };

  /** Every point of a line clipped away, by what and how far. */
  const lookAtClips = (element, line) => {
    const clippers = clippersOf(element);
    const points = pointsOn(line.line, 3, 400);
    for (const point of points) {
      const cut = beyond(clippers, point);
      if (cut) note(element, line, "clipped", cut.by, cut.past, "any");
    }
    counted(element, line, "clipped", "any", points.length);
  };
  /** Whether every box that clips an element shows a point of it now, as things are scrolled: a
   * point scrolled out of its strip isn't there to be painted over. */
  const inViewNow = (clippers, point) => {
    for (const { clip, view } of clippers)
      for (const axis of ["x", "y"]) {
        if (!clip[axis]) continue;
        const range = clip[axis].scrolls ? view[axis] : clip[axis];
        if (point[axis] < range.lo - 0.01 || point[axis] > range.hi + 0.01) return false;
      }
    return true;
  };
  /** The part of an element in sight now, as what clips it shows it. */
  const shownBox = (element) => {
    let { left, top, right, bottom } = box(element);
    for (const { clip, view } of clippersOf(element)) {
      const x = clip.x && (clip.x.scrolls ? view.x : clip.x);
      const y = clip.y && (clip.y.scrolls ? view.y : clip.y);
      if (x) [left, right] = [Math.max(left, x.lo), Math.min(right, x.hi)];
      if (y) [top, bottom] = [Math.max(top, y.lo), Math.min(bottom, y.hi)];
    }
    return { left, top, right, bottom };
  };
  /** Points of a line in sight here that something is painted over, and how far past the line's
   * outer edge it reaches. */
  const lookAtCovers = (element, line, stuck, state) => {
    const points = pointsOn(line.line, 12, 120);
    const clippers = clippersOf(element);
    let looked = 0;
    for (const point of points) {
      if (!inViewNow(clippers, point)) continue;
      const over = coverAt(element, point, ringed(line), stuck);
      if (over === undefined) continue;
      looked++;
      if (!over) continue;
      const cover = shownBox(over);
      const mine = box(element);
      const edge = line.line.at + (line.side === "top" || line.side === "left" ? -0.5 : 0.5);
      const depth = {
        top: Math.min(cover.bottom, mine.bottom) - edge,
        bottom: edge - Math.max(cover.top, mine.top),
        left: Math.min(cover.right, mine.right) - edge,
        right: edge - Math.max(cover.left, mine.left),
      }[line.side];
      note(element, line, "covered", over, Math.max(0, depth), state);
    }
    counted(element, line, "covered", state, looked);
  };

  /** Sticky elements away from where they'd sit: stuck while something scrolls under them. */
  const stuckNow = () => {
    const stuck = new Set();
    for (const element of every) {
      if (css(element).position !== "sticky") continue;
      const was = box(element);
      const kept = element.getAttribute("style");
      element.style.setProperty("position", "static", "important");
      const sits = box(element);
      if (kept === null) element.removeAttribute("style");
      else element.setAttribute("style", kept);
      if (Math.abs(was.top - sits.top) > 0.5 || Math.abs(was.left - sits.left) > 0.5) stuck.add(element);
    }
    return stuck;
  };

  // What the keyboard can focus: by Tab, or by the arrow keys among a group's items (a roving tab
  // stop takes all but one of them out of Tab's way).
  const FOCUSABLE = [
    "a[href]",
    "button:not(:disabled)",
    'input:not(:disabled):not([type="hidden"])',
    "select:not(:disabled)",
    "textarea:not(:disabled)",
    "summary",
    '[tabindex]:not([tabindex="-1"])',
    '[tabindex="-1"]:is([role="tab"], [role="radio"], [role="option"], [role^="menuitem"], [role="gridcell"], [data-radix-collection-item])',
    '[contenteditable="true"]',
    '[contenteditable=""]',
  ].join(", ");
  const focusable = every.filter((element) => element.matches(FOCUSABLE));
  const restSides = new Map(); // the sides of each element's border that show at rest
  /** Each focusable element focused as the keyboard focuses it (the page was told of a key), its
   * ring looked at as it shows, and a border that shows only on focus. */
  const lookAtRings = (within, look) => {
    for (const element of focusable) {
      if (within && !within.contains(element)) continue;
      element.focus({ preventScroll: true });
      if (document.activeElement !== element) continue;
      if (element.matches(":focus-visible") && showing(element)) {
        for (const line of linesOf(element, "focus ring")) look(element, line);
        for (const line of linesOf(element, "border"))
          if (!restSides.get(element)?.has(line.side)) look(element, { ...line, what: "focus border" });
      }
      parking.focus({ preventScroll: true });
    }
  };

  // At rest.
  const bordered = every.filter(showing);
  const stuck = stuckNow();
  for (const element of bordered) {
    const borders = linesOf(element, "border");
    restSides.set(element, new Set(borders.map((line) => line.side)));
    for (const line of [...borders, ...linesOf(element, "outline")]) {
      lookAtClips(element, line);
      lookAtCovers(element, line, stuck, "at rest");
    }
  }
  lookAtRings(null, (element, line) => {
    lookAtClips(element, line);
    lookAtCovers(element, line, stuck, "at rest");
  });

  // Each page, column or strip that scrolls, stepped through all it scrolls a view at a time down
  // (or along) to its end, where a sticky foot sits: what's under something stuck there (a page
  // top, a foot) is as meant, and anything else painted over a line isn't. A scroller inside
  // another is stepped with the outer one at its start.
  const AXES = [
    { overflow: "overflowY", whole: "scrollHeight", shown: "clientHeight", to: "top", said: "scrolled" },
    { overflow: "overflowX", whole: "scrollWidth", shown: "clientWidth", to: "left", said: "scrolled sideways" },
  ];
  for (const axis of AXES) {
    const scrollers = every.filter(
      (element) => /auto|scroll/.test(css(element)[axis.overflow]) && element[axis.whole] > element[axis.shown] + 1,
    );
    for (const column of scrollers) {
      const state = `${axis.said}: ${describe(column, false)}`;
      const inside = bordered.filter((element) => column.contains(element));
      const step = Math.max(column[axis.shown] * 0.8, 40);
      for (let to = step; ; to += step) {
        const last = to >= column[axis.whole] - column[axis.shown];
        column.scrollTo({ [axis.to]: last ? column[axis.whole] : to, behavior: "instant" });
        await frames();
        clips.clear(); // what's in the column moved
        const stuckHere = stuckNow();
        for (const element of inside)
          for (const line of [...linesOf(element, "border"), ...linesOf(element, "outline")]) lookAtCovers(element, line, stuckHere, state);
        lookAtRings(column, (element, line) => lookAtCovers(element, line, stuckHere, state));
        if (last) break;
      }
      column.scrollTo({ [axis.to]: 0, behavior: "instant" });
      await frames();
      clips.clear();
    }
  }

  /** An element as a reader finds it: its tag, role and classes, its words unless `worded` is
   * false (what clips or covers is the same box whatever it holds), and where it sits. */
  function describe(element, worded = true) {
    if (!element) return "the window";
    const tag = `${element.tagName.toLowerCase()}${element.id ? `#${element.id}` : ""}`;
    const role = element.getAttribute("role");
    const named = element.getAttribute("aria-label") ?? element.getAttribute("title");
    const words = worded ? (named ?? element.textContent ?? "").replace(/\s+/g, " ").trim() : "";
    const classes = typeof element.className === "string" ? element.className.split(/\s+/).filter(Boolean).slice(0, 8).join(".") : "";
    const rect = box(element);
    const said = words.length > 50 ? `${words.slice(0, 50)}…` : words;
    return `${tag}${role ? `[role=${role}]` : ""}${classes ? `.${classes}` : ""}${said ? ` "${said}"` : ""} at ${Math.round(rect.left)},${Math.round(rect.top)} (${Math.round(rect.width)} × ${Math.round(rect.height)})`;
  }

  shown.remove();
  parking.remove();
  const out = [];
  for (const [element, mine] of findings)
    for (const finding of mine.values()) if (finding.cut > 0) out.push({ ...finding, element: describe(element), by: describe(finding.by, false) });
  return out;
}

/** The page's check, as a script for Edge to run: the pure parts first, then the look. */
export const PAGE_CHECK = `(() => {
${[colorAlpha, topLevel, imageAlphaAt, sideLine, pointsOn, outside, beyond, lookInPage].map(String).join("\n")}
return lookInPage();
})()`;

// Running it.

/** What was asked for on the command line. */
export function parseArgs(args) {
  const asked = { screens: [], only: [], sizes: [], schemes: [], build: true, keep: false };
  const value = (at) => {
    const given = args[at + 1];
    if (given === undefined || given.startsWith("--")) throw new Error(`${args[at]} needs a value.`);
    return given;
  };
  for (let at = 0; at < args.length; at++) {
    const arg = args[at];
    if (arg === "--screens") asked.screens.push(value(at++));
    else if (arg === "--only") asked.only.push(value(at++));
    else if (arg === "--size") {
      const size = value(at++).match(/^(\d+)x(\d+)$/);
      if (!size) throw new Error("--size is a window's width and height, as 1280x800.");
      asked.sizes.push({ width: Number(size[1]), height: Number(size[2]) });
    } else if (arg === "--scheme") {
      const scheme = value(at++);
      if (!SCHEMES.includes(scheme)) throw new Error("--scheme is dark or light.");
      asked.schemes.push(scheme);
    } else if (arg === "--no-build") asked.build = false;
    else if (arg === "--keep") asked.keep = true;
    else throw new Error(`cut-off doesn't know ${arg}.`);
  }
  if (!asked.sizes.length) asked.sizes = SIZES;
  if (!asked.schemes.length) asked.schemes = SCHEMES;
  return asked;
}

/** Every screens test in the app (named …screens.test.tsx), from the repo's root. */
export function screensTests(app) {
  return readdirSync(join(app, "src"), { recursive: true })
    .map((path) => String(path).replaceAll("\\", "/"))
    .filter((path) => /screens\.test\.tsx$/.test(path))
    .sort()
    .map((path) => `src/${path}`);
}

/** An element as described, without where it sits: the same one on several screens. */
const unplaced = (said) => said.replace(/ at -?\d+,-?\d+ \([\d.]+ × [\d.]+\)/g, "");

/** The schemes and sizes a cut was seen in: "1440x960" for both schemes, "dark 1280x800" for one. */
function seenIn(where) {
  const sizes = new Map();
  for (const each of where) {
    const [scheme, size] = each.split(" ");
    sizes.set(size, [...(sizes.get(size) ?? []), scheme]);
  }
  return [...sizes].map(([size, schemes]) => (schemes.length > 1 ? size : `${schemes[0]} ${size}`)).join(", ");
}

/** What was found, as lines to read: each cut of an element once, with every screen it was seen on,
 * and the schemes and sizes there. */
export function report(findings) {
  const groups = new Map();
  for (const found of findings) {
    const element = unplaced(found.element);
    const by = unplaced(found.by);
    const state = unplaced(found.state);
    const key = [element, found.what, found.side, found.cause, by, state].join("|");
    let group = groups.get(key);
    if (!group) groups.set(key, (group = { ...found, element, by, state, screens: new Map(), depth: 0 }));
    group.depth = Math.max(group.depth, found.depth);
    const where = group.screens.get(found.screen) ?? new Set();
    where.add(`${found.scheme} ${found.size}`);
    group.screens.set(found.screen, where);
  }
  const lines = [];
  for (const group of groups.values()) {
    const screens = [...group.screens]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([screen, where]) => `${screen} (${seenIn(where)})`);
    const when = group.state === "any" ? "" : `, ${group.state}`;
    lines.push(
      `the ${group.side} of the ${group.what} of ${group.element} is ${group.cause} by ${group.by}${when}, up to ${group.depth} px, on ${screens.join(", ")}`,
    );
  }
  return lines.sort();
}

async function main() {
  const asked = parseArgs(process.argv.slice(2));
  const app = join(root, "app");
  const tests = asked.screens.length ? asked.screens.map((test) => test.replace(/^app[\\/]/, "").replaceAll("\\", "/")) : screensTests(app);
  const css = builtCss(asked.build);
  const work = mkdtempSync(join(tmpdir(), "mado-cut-off-"));
  let edge = null;
  const findings = [];
  let looked = 0;
  try {
    edge = await openEdge(join(work, "edge"));
    const tab = await newTab(edge);
    for (const size of asked.sizes) {
      const named = `${size.width}x${size.height}`;
      const site = join(work, `site-${named}`);
      makeSite(site, css);
      console.log(`Drawing the screens at ${size.width} × ${size.height} (${tests.length} tests)…`);
      const names = await drawSettled({ tests, screens: join(work, `screens-${named}`), site, css, tab, size });
      const chosen = names.filter((name) => !asked.only.length || asked.only.some((word) => name.includes(word))).sort();
      for (const name of chosen)
        for (const scheme of asked.schemes) {
          await tab.open(join(site, `${name}-${scheme}.html`), { ...size, scheme, rest: true });
          await tab.press("Tab"); // as the keyboard is used: focus rings show on focus
          const found = await tab.evaluate(PAGE_CHECK);
          looked++;
          findings.push(...found.map((each) => ({ ...each, screen: name, scheme, size: named })));
        }
    }
  } finally {
    try {
      await edge?.close();
    } catch (problem) {
      console.warn(`Edge didn't close cleanly: ${problem.message}`);
    }
    if (asked.keep) console.log(`The pages it opened are in ${relative(process.cwd(), work) || work}`);
    else
      try {
        rmSync(work, { recursive: true, force: true, maxRetries: 30, retryDelay: 500 }); // Edge's helpers can hold it a few seconds
      } catch (problem) {
        console.warn(`Couldn't remove ${work}: ${problem.message}`);
      }
  }
  const lines = report(findings);
  if (!lines.length) {
    console.log(`Nothing cut off, in ${looked} screens looked at.`);
    return;
  }
  console.log(`\n${lines.length} cut off, in ${looked} screens looked at:\n`);
  for (const line of lines) console.log(`- ${line}`);
  process.exitCode = 1;
}

/** Run as `node scripts/cut-off.mjs`, not imported by its tests. */
function runDirectly() {
  try {
    const real = (path) => realpathSync(path).toLowerCase();
    return real(resolve(process.argv[1] ?? "")) === real(fileURLToPath(import.meta.url));
  } catch {
    return false;
  }
}

if (runDirectly()) {
  main().catch((problem) => {
    console.error(problem.message);
    process.exitCode = 1;
  });
}
