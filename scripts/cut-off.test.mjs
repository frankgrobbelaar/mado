import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { edgePath, newTab, openEdge } from "./readme-pictures.mjs";
import {
  beyond,
  colorAlpha,
  imageAlphaAt,
  outside,
  PAGE_CHECK,
  parseArgs,
  pointsOn,
  report,
  SIZES,
  screensTests,
  sideLine,
  topLevel,
} from "./cut-off.mjs";

test("a colour's alpha, however Edge writes it", () => {
  assert.equal(colorAlpha("rgb(42, 43, 46)"), 1);
  assert.equal(colorAlpha("rgba(0, 0, 0, 0)"), 0);
  assert.equal(colorAlpha("rgba(255, 255, 255, 0.85)"), 0.85);
  assert.equal(colorAlpha("transparent"), 0);
  assert.equal(colorAlpha("oklab(0.5 0.01 0.02 / 0.3)"), 0.3);
  assert.equal(colorAlpha("color(srgb 1 1 1 / 50%)"), 0.5);
  assert.equal(colorAlpha("oklch(0.7 0.1 120)"), 1);
});

test("a list split on its own commas, not its functions'", () => {
  assert.deepEqual(topLevel("to top in oklab, rgb(1, 2, 3) 0%, rgba(0, 0, 0, 0) 100%"), [
    "to top in oklab",
    "rgb(1, 2, 3) 0%",
    "rgba(0, 0, 0, 0) 100%",
  ]);
});

test("a fade's alpha along it: a sticky foot's fade is nearly clear at its top", () => {
  const box = { left: 0, top: 100, width: 200, height: 16 };
  const fade = "linear-gradient(to top in oklab, rgb(51, 52, 56) 0%, rgba(0, 0, 0, 0) 100%)";
  assert.equal(imageAlphaAt(fade, box, { x: 10, y: 116 }), 1); // its foot, the panel's colour
  assert.equal(imageAlphaAt(fade, box, { x: 10, y: 100 }), 0); // its top, clear
  assert.ok(Math.abs(imageAlphaAt(fade, box, { x: 10, y: 101.5 }) - 1.5 / 16) < 1e-9);
  assert.equal(imageAlphaAt("linear-gradient(rgba(0, 0, 0, 0), rgb(0, 0, 0))", box, { x: 0, y: 108 }), 0.5);
  assert.equal(imageAlphaAt("none", box, { x: 0, y: 108 }), 0);
  assert.equal(imageAlphaAt("url(\"checks.png\")", box, { x: 0, y: 108 }), 1);
  assert.equal(imageAlphaAt("repeating-conic-gradient(red 0 25%, blue 0 50%)", box, { x: 0, y: 108 }), 1);
});

test("a border's line runs between its corners, through the middle of its width", () => {
  const box = { top: 10, right: 110, bottom: 60, left: 10 };
  const widths = { top: 1, right: 1, bottom: 1, left: 1 };
  const round = { x: 8, y: 8 };
  const radii = { topLeft: round, topRight: round, bottomLeft: round, bottomRight: round };
  assert.deepEqual(sideLine(box, widths, radii, "top"), { across: true, at: 10.5, from: 18, to: 102 });
  assert.deepEqual(sideLine(box, widths, radii, "left"), { across: false, at: 10.5, from: 18, to: 52 });
  // A pill's sides are all corner: its straight part is its middle.
  const pill = { x: 25, y: 25 };
  const pills = { topLeft: pill, topRight: pill, bottomLeft: pill, bottomRight: pill };
  assert.deepEqual(sideLine(box, widths, pills, "left"), { across: false, at: 10.5, from: 35, to: 35 });
});

test("points along a line, its ends included, never more than asked", () => {
  const line = { across: true, at: 5, from: 0, to: 30 };
  assert.deepEqual(
    pointsOn(line, 10, 50).map((point) => point.x),
    [0, 10, 20, 30],
  );
  assert.equal(pointsOn(line, 1, 5).length, 5);
  assert.deepEqual(pointsOn({ across: false, at: 3, from: 7, to: 7 }, 10, 5), [{ x: 3, y: 7 }]);
});

test("a point outside what clips it, by how much; a scroller lets a pixel's slack go", () => {
  assert.equal(outside(null, -50), 0);
  assert.equal(outside({ lo: 0, hi: 100, scrolls: false }, -2), 2);
  assert.equal(outside({ lo: 0, hi: 100, scrolls: false }, 50), 0);
  assert.equal(outside({ lo: 0, hi: 100, scrolls: false }, 103), 3);
  assert.equal(outside({ lo: 0, hi: 100, scrolls: true }, 100.4), 0);
  assert.equal(outside({ lo: 0, hi: 100, scrolls: true }, 101.5), 1.5);
  assert.equal(outside({ lo: 0, hi: 100, scrolls: true }, -3), 3);
  assert.equal(outside({ lo: 0, hi: 100, scrolls: true }, -0.5), 0.5); // where it starts is exact
});

test("the page's check carries every part it uses", () => {
  for (const name of ["colorAlpha", "topLevel", "imageAlphaAt", "sideLine", "pointsOn", "outside", "beyond", "lookInPage"])
    assert.match(PAGE_CHECK, new RegExp(`function ${name}\\(`));
  assert.doesNotThrow(() => new Function(`return ${PAGE_CHECK.replace(/return lookInPage\(\);/, "return null;")}`));
});

test("what's asked on the command line", () => {
  assert.deepEqual(parseArgs([]), { screens: [], only: [], sizes: SIZES, schemes: ["dark", "light"], build: true, keep: false });
  const asked = parseArgs(["--screens", "app/src/a-screens.test.tsx", "--only", "home", "--size", "1280x800", "--scheme", "dark", "--no-build", "--keep"]);
  assert.deepEqual(asked, {
    screens: ["app/src/a-screens.test.tsx"],
    only: ["home"],
    sizes: [{ width: 1280, height: 800 }],
    schemes: ["dark"],
    build: false,
    keep: true,
  });
  assert.throws(() => parseArgs(["--size", "big"]), /width and height/);
  assert.throws(() => parseArgs(["--scheme", "dim"]), /dark or light/);
  assert.throws(() => parseArgs(["--only"]), /needs a value/);
  assert.throws(() => parseArgs(["--loud"]), /doesn't know --loud/);
});

test("every screens test in the app, and nothing else", () => {
  const app = mkdtempSync(join(tmpdir(), "mado-cut-off-test-"));
  try {
    mkdirSync(join(app, "src", "features", "home"), { recursive: true });
    mkdirSync(join(app, "src", "test"), { recursive: true });
    writeFileSync(join(app, "src", "features", "home", "home-screens.test.tsx"), "");
    writeFileSync(join(app, "src", "features", "home", "home-page.test.tsx"), "");
    writeFileSync(join(app, "src", "test", "readme-screens.test.tsx"), "");
    assert.deepEqual(screensTests(app), ["src/features/home/home-screens.test.tsx", "src/test/readme-screens.test.tsx"]);
  } finally {
    rmSync(app, { recursive: true, force: true });
  }
});

/** A page of made-up cases, each where the check knows the answer: what's cut off and what isn't. */
const CASES = `<!doctype html><html><head><meta charset="utf-8"><style>
body { margin: 0; font: 14px sans-serif; background: #2a2b2e; color: #eee; }
:focus-visible { outline: 2px solid #c9f24d; outline-offset: 2px; }
.case { position: absolute; width: 300px; }
.column { overflow-y: auto; height: 200px; display: flex; flex-direction: column; }
.top { position: sticky; top: 0; z-index: 20; background: #2a2b2e; padding-bottom: 16px; margin-bottom: -16px; }
.card { border: 1px solid #888; border-radius: 8px; padding: 8px; flex: none; }
.foot { position: sticky; bottom: 0; background: #333; padding: 8px; }
.foot::before { content: ""; position: absolute; left: 0; right: 0; top: -16px; height: 16px; }
.fade::before { background: linear-gradient(to top, #333, transparent); }
.band::before { background: #333; }
</style></head><body>
<div class="case column" style="left:10px;top:10px;gap:14px">
  <header class="top">A page top, 14 px above the card</header>
  <section class="card" id="banded">Its top under the band</section>
  <div style="height:400px;flex:none"></div>
</div>
<div class="case column" style="left:330px;top:10px;gap:24px">
  <header class="top">A page top, 24 px above the card</header>
  <section class="card" id="clear">In sight</section>
  <div style="height:400px;flex:none"></div>
</div>
<div class="case" style="left:650px;top:10px;display:flex;gap:8px;overflow-x:auto;padding:2px">
  <button id="tight" style="width:80px;height:40px;flex:none">In a strip</button>
  <button style="width:400px;height:40px;flex:none">Wider than it</button>
</div>
<div class="case" style="left:650px;top:90px;display:flex;gap:8px;overflow-x:auto;padding:6px">
  <button id="roomy" style="width:80px;height:40px;flex:none">With room</button>
  <button style="width:400px;height:40px;flex:none">Wider than it</button>
</div>
<div class="case" style="left:10px;top:240px;overflow:hidden">
  <section class="card" id="fits">Fits its clip</section>
</div>
<div class="case" style="left:330px;top:240px;overflow:hidden">
  <section class="card" id="pulled" style="margin-top:-3px">Pulled out of its clip</section>
</div>
<div class="case" style="left:650px;top:240px;height:120px">
  <div style="position:absolute;inset:0;background:#456"></div>
  <button id="handle" style="position:absolute;left:40px;top:40px;width:30px;height:30px">H</button>
  <div id="frame" style="position:absolute;left:10px;top:10px;right:10px;bottom:10px;border:1px dashed #fff"></div>
  <span style="position:absolute;left:40px;bottom:4px;background:#111;padding:2px 8px">A label over the frame</span>
</div>
<div class="case column" style="left:10px;top:400px;gap:14px;height:150px">
  <section class="card">One</section><section class="card">Two</section><section class="card">Three</section>
  <section class="card" id="faded">Last, above a fade</section>
  <div class="foot fade">A sticky foot</div>
</div>
<div class="case column" style="left:330px;top:400px;gap:14px;height:150px">
  <section class="card">One</section><section class="card">Two</section><section class="card">Three</section>
  <section class="card" id="footed">Last, above a band</section>
  <div class="foot band">A sticky foot</div>
</div>
<section class="card case" id="carded" style="left:650px;top:400px">Under a card over the page</section>
<div style="position:fixed;left:640px;top:390px;width:330px;height:80px;background:rgba(0,0,0,.7)"></div>
<div class="case column" style="left:10px;top:600px;height:180px">
  <aside style="position:sticky;top:0;height:150px;overflow-y:auto;flex:none;padding:8px">
    <div style="height:800px"></div>
    <button id="deep">Far down a column in a page</button>
  </aside>
  <div style="height:300px;flex:none"></div>
</div>
<div style="position:absolute;left:330px;top:600px;width:300px;height:80px;display:flex">
  <nav style="display:flex;gap:8px;overflow-x:auto;padding:6px;flex:1;min-width:0">
    <a href="#a" style="flex:none;width:80px;height:40px;background:#456">1</a>
    <a href="#b" style="flex:none;width:80px;height:40px;background:#456">2</a>
    <a href="#c" style="flex:none;width:80px;height:40px;background:#456">3</a>
    <a href="#d" id="hidden" style="flex:none;width:80px;height:40px;background:#456">Scrolled out</a>
  </nav>
  <div style="position:relative;width:100px;background:#333">A panel beside the strip</div>
</div>
<div style="position:absolute;left:660px;top:600px;width:170px;height:60px">
  <div id="under" style="position:absolute;left:0;top:0;width:80px;height:50px;background:#456;outline:2px solid #c9f24d;outline-offset:2px">Chosen</div>
  <div style="position:absolute;left:81px;top:0;width:80px;height:50px;background:#654">Beside it</div>
</div>
<div style="position:absolute;left:660px;top:660px;width:170px;height:60px">
  <div id="lifted" style="position:absolute;left:0;top:4px;width:80px;height:50px;background:#456;outline:2px solid #c9f24d;outline-offset:2px;z-index:1">Chosen</div>
  <div style="position:absolute;left:81px;top:4px;width:80px;height:50px;background:#654">Beside it</div>
</div>
<div style="position:absolute;left:860px;top:600px;width:120px;height:80px">
  <div style="overflow:hidden;height:20px">
    <section class="card" id="escaped" style="position:absolute;top:30px;left:10px;width:80px">Placed out</section>
  </div>
</div>
<div style="position:absolute;left:660px;top:730px;width:300px;content-visibility:auto">
  <section class="card" id="contained" style="margin-left:-3px">Pulled out of a day</section>
</div>
<div style="position:absolute;left:860px;top:700px;overflow:hidden;padding:1px"><span role="radio" tabindex="-1" id="roving" style="display:inline-block;width:40px;height:20px">R</span></div>
<section class="card" id="pastwindow" style="position:fixed;right:-20px;top:760px;width:120px">Past the window</section>
</body></html>`;

/** Edge, when this PC has it (CI's Windows runners do). */
function hasEdge() {
  try {
    edgePath();
    return true;
  } catch {
    return false;
  }
}

test("the page's check finds what's cut off, and only that", { skip: !hasEdge() && "no Edge here" }, async () => {
  const work = mkdtempSync(join(tmpdir(), "mado-cut-off-cases-"));
  const edge = await openEdge(join(work, "edge"));
  try {
    writeFileSync(join(work, "cases.html"), CASES);
    const tab = await newTab(edge);
    await tab.open(join(work, "cases.html"), { width: 1000, height: 800, rest: true });
    await tab.press("Tab");
    const found = await tab.evaluate(PAGE_CHECK);
    const of = (id) => found.filter((each) => each.element.includes(`#${id}`)).map(({ what, side, cause }) => `${what} ${side} ${cause}`);
    assert.deepEqual(of("banded"), ["border top covered"]);
    assert.deepEqual(of("clear"), []);
    assert.deepEqual(of("tight").sort(), ["focus ring bottom clipped", "focus ring left clipped", "focus ring top clipped"]);
    assert.deepEqual(of("roomy"), []);
    assert.deepEqual(of("fits"), []);
    assert.deepEqual(of("pulled"), ["border top clipped"]);
    assert.deepEqual(of("handle"), []); // the picture under it was placed before it
    assert.deepEqual(of("frame"), ["border bottom covered"]); // the label was placed after it
    assert.deepEqual(of("faded"), []); // a fade nearly clear where the border is
    assert.deepEqual(of("footed"), ["border bottom covered"]); // with its column scrolled to its end
    assert.deepEqual(of("carded"), []); // a card over the page covers it as meant
    assert.deepEqual(of("deep"), []); // its column scrolls it into the page's sight
    assert.deepEqual(of("hidden"), []); // scrolled out of its strip, not under the panel beside it
    assert.deepEqual(of("under"), ["outline right covered"]); // the box placed after it lies over it
    assert.deepEqual(of("lifted"), []); // z-index 1 lifts it over the box beside it
    assert.deepEqual(of("escaped"), []); // placed in a box outside the clip it's drawn in
    assert.deepEqual(of("contained"), ["border left clipped"]); // content-visibility clips
    // reached by the arrow keys, not Tab: its ring is looked at all the same
    assert.deepEqual(of("roving").sort(), ["focus ring bottom clipped", "focus ring left clipped", "focus ring right clipped", "focus ring top clipped"]);
    assert.deepEqual(of("pastwindow").sort(), ["border bottom clipped", "border right clipped", "border top clipped"]);
  } finally {
    await edge.close();
    try {
      rmSync(work, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 });
    } catch {
      // Edge can hold its profile a moment after it closes: the system's temporary files take it
    }
  }
});

test("what's found, each cut of an element once, with every screen, scheme and size it was seen in", () => {
  const found = {
    screen: "library-favourites-empty",
    element: 'section.rounded-8 "No favourites yet" at 260,108 (1150 × 150)',
    what: "border",
    side: "top",
    cause: "covered",
    by: "div.page-top at 260,36 (1150 × 72)",
    state: "at rest",
    cut: 24,
    of: 24,
    depth: 2,
  };
  const lines = report([
    { ...found, scheme: "dark", size: "1440x960" },
    { ...found, scheme: "light", size: "1440x960" },
    { ...found, scheme: "dark", size: "1280x800", depth: 2.5, element: 'section.rounded-8 "No favourites yet" at 260,108 (990 × 150)' },
    { ...found, screen: "library-reading", scheme: "light", size: "1440x960", cause: "clipped", state: "any" },
  ]);
  assert.deepEqual(lines, [
    'the top of the border of section.rounded-8 "No favourites yet" is clipped by div.page-top, up to 2 px, on library-reading (light 1440x960)',
    'the top of the border of section.rounded-8 "No favourites yet" is covered by div.page-top, at rest, up to 2.5 px, on library-favourites-empty (1440x960, dark 1280x800)',
  ]);
  assert.deepEqual(report([]), []);
});

test("a point inside a column that scrolls is in sight once the column scrolls to it", () => {
  const page = { by: "page", clip: { x: null, y: { lo: 0, hi: 900, scrolls: true } }, view: { x: { lo: 0, hi: 1000 }, y: { lo: 0, hi: 900 } } };
  const column = { by: "column", clip: { x: { lo: 600, hi: 1000, scrolls: true }, y: { lo: 40, hi: 2000, scrolls: true } }, view: { x: { lo: 600, hi: 1000 }, y: { lo: 40, hi: 900 } } };
  // Far down the column, past where the page scrolls to: the column brings it up.
  assert.equal(beyond([column, page], { x: 700, y: 1500 }), null);
  // Above where the column starts, or past its side: no scrolling shows it.
  assert.deepEqual(beyond([column, page], { x: 700, y: 38 }), { by: "column", past: 2 });
  assert.deepEqual(beyond([column, page], { x: 1003, y: 100 }), { by: "column", past: 3 });
  // A box that clips without scrolling, inside the column: the point itself must be in it.
  const tile = { by: "tile", clip: { x: { lo: 620, hi: 700, scrolls: false }, y: { lo: 1400, hi: 1480, scrolls: false } }, view: { x: { lo: 620, hi: 700 }, y: { lo: 1400, hi: 1480 } } };
  assert.deepEqual(beyond([tile, column, page], { x: 640, y: 1398 }), { by: "tile", past: 2 });
  assert.equal(beyond([tile, column, page], { x: 640, y: 1402 }), null);
  // A column shown wholly outside what clips it further out: nothing in it is in sight.
  const away = { by: "away", clip: { x: null, y: { lo: 1000, hi: 1100, scrolls: false } }, view: { x: { lo: 0, hi: 0 }, y: { lo: 1000, hi: 1100 } } };
  assert.deepEqual(beyond([column, away], { x: 700, y: 1500 }), { by: "away", past: 100 });
});
