// The made-up pictures in the README's screens, drawn by code: the Mado Screens boards' own
// scenes (docs/design/screens/, the Pic board and the Library board's tiles), as SVG. The screens
// test asks for one by name and what's done to it ("harbour/look=warm-film/part=sky",
// "harbour/style=monet/paint=.8", see app/src/test/shots.ts); `placeScenes` draws each where the
// page shows it. Never a real photo, and never a painting: a style is drawn by SVG's own filters.

// Made-up people for People's screens, drawn as friendly cartoons (never a real face): each a
// face, hair and shoulders at a place in the scene's frame. `FACES` says where each face is, so
// its round square is the scene's region round it.
const PEOPLE = {
  ana: { skin: "#f1c9a5", hair: "#3b2a20", shirt: "#d0574b", fringe: "side" },
  bea: { skin: "#c68b63", hair: "#1f1a17", shirt: "#3f7cc0", fringe: "bun" },
  cai: { skin: "#8d5b3c", hair: "#16120f", shirt: "#4a9a63", fringe: "short" },
  dev: { skin: "#f6dcc4", hair: "#c58b3f", shirt: "#e0a83a", fringe: "side" },
  eli: { skin: "#a8704a", hair: "#5a3a26", shirt: "#8d5bb8", fringe: "long" },
};

function person(who, cx, cy, r) {
  const { skin, hair, shirt, fringe } = PEOPLE[who];
  const back =
    fringe === "long"
      ? `<ellipse cx="${cx}" cy="${cy + r * 0.35}" rx="${r * 1.2}" ry="${r * 1.45}" fill="${hair}"/>`
      : fringe === "bun"
        ? `<circle cx="${cx}" cy="${cy - r * 1.1}" r="${r * 0.45}" fill="${hair}"/>`
        : "";
  const front =
    fringe === "short"
      ? `<path d="M${cx - r} ${cy - r * 0.2} Q${cx} ${cy - r * 1.55} ${cx + r} ${cy - r * 0.2} Q${cx} ${cy - r * 0.75} ${cx - r} ${cy - r * 0.2} Z" fill="${hair}"/>`
      : `<path d="M${cx - r * 1.05} ${cy} Q${cx - r * 0.9} ${cy - r * 1.35} ${cx + r * 0.2} ${cy - r * 1.05} Q${cx + r * 1.1} ${cy - r * 0.9} ${cx + r * 1.05} ${cy} Q${cx + r * 0.3} ${cy - r * 0.75} ${cx - r * 1.05} ${cy} Z" fill="${hair}"/>`;
  const eye = (x) =>
    `<ellipse cx="${x}" cy="${cy - r * 0.05}" rx="${r * 0.12}" ry="${r * 0.15}" fill="#2a211c"/>` +
    `<circle cx="${x + r * 0.04}" cy="${cy - r * 0.1}" r="${r * 0.04}" fill="#ffffff"/>`;
  return `<path d="M${cx - r * 1.5} ${cy + r * 2.6} Q${cx - r * 1.4} ${cy + r * 1.15} ${cx} ${cy + r * 1.1} Q${cx + r * 1.4} ${cy + r * 1.15} ${cx + r * 1.5} ${cy + r * 2.6} Z" fill="${shirt}"/>
${back}<rect x="${cx - r * 0.28}" y="${cy + r * 0.7}" width="${r * 0.56}" height="${r * 0.55}" fill="${skin}"/>
<ellipse cx="${cx}" cy="${cy}" rx="${r * 0.92}" ry="${r}" fill="${skin}"/>
${front}${eye(cx - r * 0.34)}${eye(cx + r * 0.34)}
<circle cx="${cx - r * 0.55}" cy="${cy + r * 0.3}" r="${r * 0.14}" fill="#e98b7a" opacity=".45"/>
<circle cx="${cx + r * 0.55}" cy="${cy + r * 0.3}" r="${r * 0.14}" fill="#e98b7a" opacity=".45"/>
<path d="M${cx - r * 0.3} ${cy + r * 0.42} Q${cx} ${cy + r * 0.68} ${cx + r * 0.3} ${cy + r * 0.42}" stroke="#7a3b32" stroke-width="${r * 0.08}" fill="none" stroke-linecap="round"/>`;
}

/** Where each made-up person's face is in each people scene: [cx, cy, r] in its 400 x 300 frame. */
export const FACES = {
  picnic: { ana: [118, 128, 34], bea: [212, 120, 32], cai: [300, 136, 30] },
  "beach-day": { ana: [150, 132, 40], dev: [262, 140, 36] },
  birthday: { bea: [92, 120, 28], cai: [178, 112, 28], eli: [262, 118, 28], dev: [336, 124, 26] },
  portrait: { eli: [200, 128, 70] },
  "lake-walk": { ana: [140, 142, 30], eli: [250, 138, 30] },
};

/** The region of a people scene that's a person's round square: their face and a little round it. */
export function faceRegion(scene, who) {
  const [cx, cy, r] = FACES[scene][who];
  const side = r * 2.7;
  const round4 = (value) => Math.round(value * 1e4) / 1e4;
  return [(cx - side / 2) / 400, (cy - side / 2.2) / 300, side / 400, side / 300].map(round4);
}

function people(scene) {
  return Object.entries(FACES[scene])
    .map(([who, [cx, cy, r]]) => person(who, cx, cy, r))
    .join("\n");
}

/** Each scene: its sky (the boards' CSS gradient, from top to bottom), what's drawn on it in a
 * frame 400 by 300, and its parts, for a look or a cut-out on just that part. */
export const SCENES = {
  harbour: {
    sky: ["#2a2350 0", "#6f3c6c .36", "#e2784f .66", "#f5c16c .8"],
    body: `<circle cx="262" cy="198" r="32" fill="#ffd9a3"/>
<path d="M0 194 L52 180 L118 190 L182 170 L250 186 L322 172 L400 184 L400 216 L0 216 Z" fill="#4b2f5f"/>
<rect x="0" y="214" width="400" height="86" fill="#251c3b"/>
<rect x="228" y="224" width="66" height="3" rx="1.5" fill="#f3a86b" opacity=".75"/>
<rect x="240" y="234" width="44" height="2.5" rx="1.25" fill="#f3a86b" opacity=".55"/>
<rect x="250" y="244" width="26" height="2" rx="1" fill="#f3a86b" opacity=".4"/>
<rect x="18" y="205" width="168" height="5" fill="#140f23"/>
<rect x="38" y="205" width="4" height="34" fill="#140f23"/>
<rect x="92" y="205" width="4" height="34" fill="#140f23"/>
<rect x="146" y="205" width="4" height="34" fill="#140f23"/>
<circle cx="182" cy="198" r="3" fill="#ffd27a"/>`,
    parts: {
      sky: `<path d="M0 0 L400 0 L400 184 L322 172 L250 186 L182 170 L118 190 L52 180 L0 194 Z"/>`,
    },
  },
  "little-sail": {
    sky: ["#8fc1ee 0", "#d4eafb .62"],
    body: `<circle cx="90" cy="70" r="22" fill="#fff6d8" opacity=".9"/>
<rect x="0" y="168" width="400" height="132" fill="#3a7db4"/>
<rect x="0" y="206" width="400" height="94" fill="#2f6898"/>
<rect x="0" y="250" width="400" height="50" fill="#285b86"/>
<path d="M262 120 L262 162 L232 162 Z" fill="#ffffff"/>
<path d="M266 128 L266 162 L288 162 Z" fill="#eeeeee"/>
<path d="M228 164 L296 164 L288 174 L238 174 Z" fill="#7a4b2b"/>
<rect x="40" y="186" width="80" height="2" rx="1" fill="#cfe6f7" opacity=".7"/>
<rect x="300" y="224" width="70" height="2" rx="1" fill="#cfe6f7" opacity=".5"/>`,
    parts: {
      boat: `<path d="M262 120 L262 162 L232 162 Z M266 128 L266 162 L288 162 Z M228 164 L296 164 L288 174 L238 174 Z"/>`,
    },
  },
  "low-tide": {
    sky: ["#bfe2f2 0", "#e9f6fb .52"],
    body: `<circle cx="320" cy="64" r="18" fill="#fffbe6" opacity=".9"/>
<rect x="0" y="140" width="400" height="160" fill="#4ea2c6"/>
<path d="M0 196 Q50 186 100 196 T200 196 T300 196 T400 196 L400 300 L0 300 Z" fill="#7cc1dc"/>
<path d="M0 222 Q60 210 120 222 T240 222 T360 222 L400 220 L400 300 L0 300 Z" fill="#f4fbfd" opacity=".85"/>
<path d="M0 238 Q100 226 220 240 T400 236 L400 300 L0 300 Z" fill="#e8d2a6"/>`,
    parts: {},
  },
  "night-market": {
    sky: ["#0a0f25 0", "#1b2350 .64", "#3a2c5b 1"],
    body: `<circle cx="320" cy="62" r="16" fill="#f1ecd6"/>
<circle cx="327" cy="57" r="14" fill="#111838"/>
<circle cx="60" cy="40" r="1.2" fill="#ffffff"/>
<circle cx="140" cy="28" r="1" fill="#ffffff"/>
<circle cx="230" cy="48" r="1.3" fill="#ffffff"/>
<circle cx="380" cy="30" r="1" fill="#ffffff"/>
<rect x="10" y="150" width="46" height="150" fill="#0c0f1d"/>
<rect x="60" y="120" width="36" height="180" fill="#10142a"/>
<rect x="100" y="170" width="54" height="130" fill="#0c0f1d"/>
<rect x="158" y="96" width="40" height="204" fill="#121733"/>
<rect x="202" y="140" width="50" height="160" fill="#0c0f1d"/>
<rect x="256" y="112" width="34" height="188" fill="#10142a"/>
<rect x="294" y="160" width="58" height="140" fill="#0c0f1d"/>
<rect x="356" y="130" width="44" height="170" fill="#121733"/>
<rect x="18" y="162" width="5" height="7" fill="#ffd27a"/>
<rect x="32" y="180" width="5" height="7" fill="#ffd27a"/>
<rect x="68" y="134" width="5" height="7" fill="#9fd0ff"/>
<rect x="80" y="160" width="5" height="7" fill="#ffd27a"/>
<rect x="110" y="184" width="5" height="7" fill="#ffd27a"/>
<rect x="132" y="200" width="5" height="7" fill="#9fd0ff"/>
<rect x="166" y="110" width="5" height="7" fill="#ffd27a"/>
<rect x="180" y="140" width="5" height="7" fill="#ffd27a"/>
<rect x="166" y="170" width="5" height="7" fill="#9fd0ff"/>
<rect x="212" y="156" width="5" height="7" fill="#ffd27a"/>
<rect x="232" y="186" width="5" height="7" fill="#ffd27a"/>
<rect x="264" y="126" width="5" height="7" fill="#9fd0ff"/>
<rect x="276" y="150" width="5" height="7" fill="#ffd27a"/>
<rect x="304" y="176" width="5" height="7" fill="#ffd27a"/>
<rect x="330" y="200" width="5" height="7" fill="#9fd0ff"/>
<rect x="366" y="146" width="5" height="7" fill="#ffd27a"/>
<rect x="382" y="172" width="5" height="7" fill="#ffd27a"/>
<rect x="0" y="286" width="400" height="14" fill="#2a2140" opacity=".8"/>`,
    parts: {},
  },
  "still-lake": {
    sky: ["#eeaf79 0", "#f6d6b0 .48", "#a6bfcf .484", "#6d8ea7 1"],
    body: `<circle cx="230" cy="112" r="16" fill="#fff0d6" opacity=".9"/>
<path d="M0 145 L60 96 L110 128 L170 70 L230 120 L290 88 L350 126 L400 104 L400 145 Z" fill="#5a6a86"/>
<path d="M0 145 L60 194 L110 162 L170 220 L230 170 L290 202 L350 164 L400 186 L400 145 Z" fill="#5a6a86" opacity=".45"/>
<rect x="60" y="210" width="90" height="2" rx="1" fill="#e9f1f6" opacity=".5"/>
<rect x="230" y="240" width="110" height="2" rx="1" fill="#e9f1f6" opacity=".4"/>
<path d="M0 270 Q120 256 260 272 T400 266 L400 300 L0 300 Z" fill="#3b4a3a"/>`,
    parts: {},
  },
  "spring-meadow": {
    sky: ["#78b1e8 0", "#cde5fa .62"],
    body: `<ellipse cx="90" cy="64" rx="38" ry="14" fill="#ffffff" opacity=".92"/>
<ellipse cx="118" cy="56" rx="26" ry="14" fill="#ffffff" opacity=".92"/>
<ellipse cx="290" cy="90" rx="44" ry="13" fill="#ffffff" opacity=".85"/>
<path d="M0 190 Q120 160 240 182 T400 172 L400 300 L0 300 Z" fill="#86b552"/>
<path d="M0 230 Q160 198 400 226 L400 300 L0 300 Z" fill="#5f9640"/>
<circle cx="40" cy="252" r="3.5" fill="#f5d04a"/>
<circle cx="72" cy="270" r="3" fill="#ffffff"/>
<circle cx="104" cy="246" r="3.5" fill="#e86b8a"/>
<circle cx="138" cy="282" r="3.5" fill="#f5d04a"/>
<circle cx="170" cy="258" r="3" fill="#ffffff"/>
<circle cx="204" cy="276" r="3.5" fill="#e86b8a"/>
<circle cx="236" cy="250" r="3.5" fill="#f5d04a"/>
<circle cx="268" cy="286" r="3" fill="#ffffff"/>
<circle cx="300" cy="262" r="3.5" fill="#f5d04a"/>
<circle cx="334" cy="278" r="3.5" fill="#e86b8a"/>
<circle cx="366" cy="254" r="3" fill="#ffffff"/>
<circle cx="388" cy="284" r="3.5" fill="#f5d04a"/>`,
    parts: {},
  },
  snowfield: {
    sky: ["#4f86d2 0", "#9ec2ec .58", "#e3edf7 1"],
    body: `<path d="M0 205 L64 130 L118 172 L186 78 L248 150 L300 108 L360 160 L400 140 L400 300 L0 300 Z" fill="#8199bb"/>
<path d="M186 78 L168 104 L180 100 L188 110 L196 99 L206 106 Z" fill="#f4f7fb"/>
<path d="M300 108 L286 126 L297 123 L304 131 L312 121 Z" fill="#f4f7fb"/>
<path d="M64 130 L52 146 L62 143 L70 150 L76 141 Z" fill="#f4f7fb"/>
<path d="M0 246 L84 176 L146 216 L228 150 L316 226 L400 196 L400 300 L0 300 Z" fill="#46597a"/>
<path d="M228 150 L212 168 L224 165 L232 174 L242 163 Z" fill="#eef3f8"/>
<path d="M0 266 Q200 238 400 260 L400 300 L0 300 Z" fill="#3d5537"/>`,
    parts: {},
  },
  "misty-pines": {
    sky: ["#cdd8cd 0", "#eef2ea .7"],
    body: `<path d="M0 170 L14 146 L28 170 L40 140 L54 170 L68 150 L82 170 L96 138 L110 170 L124 148 L138 170 L152 142 L166 170 L180 150 L194 170 L208 136 L222 170 L236 148 L250 170 L264 140 L278 170 L292 150 L306 170 L320 142 L334 170 L348 148 L362 170 L376 140 L390 170 L400 158 L400 300 L0 300 Z" fill="#a3b6a6"/>
<path d="M0 206 L18 172 L36 206 L52 166 L70 206 L88 176 L106 206 L124 162 L142 206 L160 174 L178 206 L196 168 L214 206 L232 178 L250 206 L268 164 L286 206 L304 176 L322 206 L340 166 L358 206 L376 178 L394 206 L400 200 L400 300 L0 300 Z" fill="#62836c"/>
<path d="M0 252 L24 204 L48 252 L70 196 L94 252 L118 210 L142 252 L166 198 L190 252 L214 208 L238 252 L262 192 L286 252 L310 206 L334 252 L358 200 L382 252 L400 228 L400 300 L0 300 Z" fill="#2f4b3a"/>
<rect x="0" y="252" width="400" height="48" fill="#26402f"/>`,
    parts: {},
  },
  "red-canyon": {
    sky: ["#8cc3e7 0", "#d4ebf7 .6"],
    body: `<path d="M0 120 L80 118 L96 150 L150 148 L160 176 L0 180 Z" fill="#c9673a"/>
<path d="M400 110 L310 112 L296 146 L250 148 L236 182 L400 186 Z" fill="#c25f33"/>
<path d="M0 150 L96 150" stroke="#e08a58" stroke-width="2"/>
<path d="M400 146 L296 146" stroke="#df8653" stroke-width="2"/>
<path d="M0 180 L160 176 L176 214 L120 300 L0 300 Z" fill="#9a4423"/>
<path d="M400 186 L236 182 L222 222 L270 300 L400 300 Z" fill="#8f3e1f"/>
<path d="M176 214 Q200 250 150 300 L270 300 Q230 262 222 222 Z" fill="#4c8db2"/>`,
    parts: {},
  },
  "warm-dunes": {
    sky: ["#f2d2a0 0", "#f8e7cb .6"],
    body: `<circle cx="300" cy="80" r="20" fill="#fff4dc"/>
<path d="M0 170 Q90 130 180 168 T400 150 L400 300 L0 300 Z" fill="#e3ab6a"/>
<path d="M0 214 Q110 168 230 210 T400 196 L400 300 L0 300 Z" fill="#cd8b4d"/>
<path d="M0 258 Q140 214 280 254 T400 246 L400 300 L0 300 Z" fill="#b2713c"/>
<path d="M180 168 Q230 190 300 186" stroke="#f3c88f" stroke-width="2" fill="none" opacity=".7"/>`,
    parts: {},
  },
  "green-sky": {
    sky: ["#040d18 0", "#0b2131 .6", "#12303f 1"],
    body: `<circle cx="40" cy="30" r="1.2" fill="#ffffff" opacity=".8"/>
<circle cx="110" cy="54" r="1" fill="#ffffff" opacity=".8"/>
<circle cx="170" cy="22" r="1.3" fill="#ffffff" opacity=".8"/>
<circle cx="250" cy="40" r="1" fill="#ffffff" opacity=".8"/>
<circle cx="330" cy="24" r="1.4" fill="#ffffff" opacity=".8"/>
<circle cx="372" cy="60" r="1" fill="#ffffff" opacity=".8"/>
<path d="M0 120 C60 60 120 150 190 90 S320 50 400 110 L400 150 C320 100 260 170 190 130 S70 120 0 170 Z" fill="#3cf0a6" opacity=".35"/>
<path d="M0 100 C80 50 150 120 220 70 S340 40 400 80 L400 105 C330 70 270 120 210 98 S90 90 0 130 Z" fill="#84f6d4" opacity=".25"/>
<path d="M0 230 L70 180 L130 214 L200 160 L270 210 L330 176 L400 214 L400 300 L0 300 Z" fill="#071019"/>`,
    parts: {},
  },
  picnic: {
    sky: ["#9fd0f0 0", "#dff1fb .55"],
    body: `<rect x="0" y="190" width="400" height="110" fill="#6fae58"/>
<ellipse cx="60" cy="170" rx="70" ry="40" fill="#4f8f45"/>
<ellipse cx="350" cy="165" rx="80" ry="42" fill="#4a8a40"/>
${people("picnic")}
<rect x="40" y="250" width="320" height="50" fill="#e9d8b4"/>
<path d="M40 250 L360 250" stroke="#d1556a" stroke-width="6" stroke-dasharray="16 16"/>`,
    parts: {},
  },
  "beach-day": {
    sky: ["#7cc0ea 0", "#cfe9f8 .6"],
    body: `<circle cx="330" cy="58" r="22" fill="#fff4cf"/>
<rect x="0" y="178" width="400" height="60" fill="#3d8fc4"/>
<rect x="0" y="232" width="400" height="68" fill="#ecd7a6"/>
${people("beach-day")}`,
    parts: {},
  },
  birthday: {
    sky: ["#3a2a4a 0", "#6b4a63 .7"],
    body: `<rect x="0" y="0" width="400" height="300" fill="#4a3448" opacity=".35"/>
<circle cx="60" cy="40" r="5" fill="#ffd27a"/><circle cx="340" cy="30" r="4" fill="#f29bb6"/>
${people("birthday")}
<rect x="0" y="236" width="400" height="64" fill="#7a5238"/>
<rect x="160" y="200" width="80" height="40" rx="6" fill="#f7e3ea"/>
<rect x="196" y="184" width="8" height="18" fill="#9fd0ff"/><circle cx="200" cy="180" r="4" fill="#ffd27a"/>`,
    parts: {},
  },
  portrait: {
    sky: ["#c9d6c2 0", "#e8efe3 .8"],
    body: `${people("portrait")}`,
    parts: {},
  },
  "lake-walk": {
    sky: ["#bcd8ea 0", "#e7f2f8 .55"],
    body: `<path d="M0 170 L80 120 L150 160 L230 110 L320 150 L400 120 L400 200 L0 200 Z" fill="#7c9a8a"/>
<rect x="0" y="196" width="400" height="104" fill="#5f8fae"/>
${people("lake-walk")}`,
    parts: {},
  },
  "garden-rose": {
    // The board's sky here is round: radial-gradient(circle at 50% 46%, #2e3f2b 0%, #141c12 70%).
    sky: { round: [200, 138, 257], stops: ["#2e3f2b 0", "#141c12 .7"] },
    body: `<ellipse cx="90" cy="250" rx="70" ry="18" fill="#3f6b3a" transform="rotate(-24 90 250)"/>
<ellipse cx="318" cy="246" rx="70" ry="18" fill="#365f33" transform="rotate(22 318 246)"/>
<g transform="translate(200 146)">${petals()}
<circle cx="0" cy="0" r="20" fill="#f6cf4d"/>
<circle cx="0" cy="0" r="11" fill="#e8a63a"/>
</g>`,
    parts: {
      // A clip holds shapes only, never a group: each petal is placed itself.
      flower: `${[0, 45, 90, 135, 180, 225, 270, 315]
        .map((turn) => `<ellipse cx="0" cy="-50" rx="22" ry="46" transform="translate(200 146) rotate(${turn})"/>`)
        .join("")}<circle cx="200" cy="146" r="20"/>`,
    },
  },
};

function petals() {
  return [0, 45, 90, 135, 180, 225, 270, 315]
    .map(
      (turn, at) =>
        `<ellipse cx="0" cy="-50" rx="22" ry="46" fill="${at % 2 ? "#f7c3d4" : "#f29bb6"}" transform="rotate(${turn})"/>`,
    )
    .join("");
}

/** Mado's looks as the Looks board draws them, CSS filters on the picture (the five the board
 * hasn't, Mado's own, drawn the same way). */
export const LOOKS = {
  "warm-film": "sepia(.3) saturate(1.3) contrast(1.06) brightness(1.03)",
  "cool-film": "hue-rotate(-14deg) saturate(.85) brightness(1.05)",
  faded: "contrast(.82) saturate(.75) brightness(1.1)",
  "teal-and-orange": "saturate(1.4) hue-rotate(-8deg) contrast(1.12)",
  silver: "grayscale(1) contrast(1.15)",
  "golden-hour": "sepia(.45) saturate(1.5) brightness(1.08)",
  "night-neon": "hue-rotate(40deg) saturate(1.8) contrast(1.15)",
  duotone: "grayscale(1) sepia(1) hue-rotate(190deg) saturate(2.2)",
  "bold-colour": "saturate(1.6) contrast(1.08)",
  "sepia-print": "sepia(.9) contrast(1.05) brightness(1.02)",
  "moody-blue": "sepia(.25) hue-rotate(175deg) saturate(.8) brightness(.9)",
  "cross-processed": "contrast(1.15) saturate(1.3) hue-rotate(-12deg)",
  "soft-pastel": "contrast(.82) saturate(.8) brightness(1.12)",
};

const round = (value) => Number(value.toFixed(4));

/** The painting styles as SVG filters, a stand-in for each drawn by code: a painter's palette over
 * brushwork the scene's own shapes are pushed about by, a pencil's lines, oil paint's flattened
 * strokes, a cartoon's few tones and ink; a picture's own style a palette of its own. */
export const STYLES = {
  "van-gogh": brushed(0.035, 7, gradient(["#16245e", "#2f5aa8", "#7fa6d8", "#f3d36b"])),
  hokusai: brushed(0.02, 4, steps(["#0f2a4f", "#2f5f8f", "#e9dcc0", "#f7f1e3"])),
  monet: `${brushed(0.09, 3, gradient(["#3a4a5a", "#5f7f6a", "#a7b48d", "#d4c9e6"]), 0.55)}<feGaussianBlur stdDeviation=".6"/>`,
  seurat: `${brushed(0.6, 2, gradient(["#8d9cc6", "#c8cfe6", "#f2e6c4", "#fbf6e8"]))}<feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="1" seed="3" result="dots"/><feColorMatrix in="dots" type="saturate" values="0" result="grey"/><feComponentTransfer in="grey" result="specks"><feFuncA type="discrete" tableValues="0 0 .35"/></feComponentTransfer><feComposite in="specks" in2="painted" operator="over"/>`,
  pencil: `${lines()}<feColorMatrix type="saturate" values="0"/>`,
  "coloured-pencil": `${lines("inked")}<feComponentTransfer in="SourceGraphic" result="pale"><feFuncR type="linear" slope=".45" intercept=".55"/><feFuncG type="linear" slope=".45" intercept=".55"/><feFuncB type="linear" slope=".45" intercept=".55"/></feComponentTransfer><feBlend in="inked" in2="pale" mode="multiply"/>`,
  oil: `${brushed(0.05, 6, null)}${posterized(6)}`,
  cartoon: `${posterized(4, "flat")}${lines("ink", "flat")}<feBlend in="ink" in2="flat" mode="multiply"/>`,
  picture: brushed(0.06, 5, gradient(["#3b1f4f", "#b04a5a", "#f2a65a", "#fbe7b5"]), 0.7),
};

/** Brushwork: the picture pushed about by a soft noise (`scale` pixels at `frequency`), then put
 * through `palette` (its lightness mapped to the painting's colours), mixed back with the scene's
 * own colours by `own`. The result is "painted". */
function brushed(frequency, scale, palette, own = 0) {
  const moved = `<feTurbulence type="fractalNoise" baseFrequency="${frequency}" numOctaves="2" seed="5" result="noise"/><feDisplacementMap in="SourceGraphic" in2="noise" scale="${scale}" xChannelSelector="R" yChannelSelector="G" result="moved"/>`;
  if (!palette) return `${moved}<feMerge result="painted"><feMergeNode in="moved"/></feMerge>`;
  const toned = `<feColorMatrix in="moved" type="saturate" values="0" result="light"/><feComponentTransfer in="light" result="toned">${palette}</feComponentTransfer>`;
  return own > 0
    ? `${moved}${toned}<feComposite in="toned" in2="moved" operator="arithmetic" k2="${round(1 - own)}" k3="${round(own)}" result="painted"/>`
    : `${moved}${toned}<feMerge result="painted"><feMergeNode in="toned"/></feMerge>`;
}

/** A lightness ramp to a painting's colours, darkest first ("#16245e"). */
function gradient(colours) {
  return transfer(colours, "table");
}

/** The same in flat steps, as a print's few inks. */
function steps(colours) {
  return transfer(colours, "discrete");
}

function transfer(colours, type) {
  const channel = (at) =>
    colours.map((hex) => round(Number.parseInt(hex.slice(1 + at * 2, 3 + at * 2), 16) / 255)).join(" ");
  return ["R", "G", "B"].map((c, at) => `<feFunc${c} type="${type}" tableValues="${channel(at)}"/>`).join("");
}

/** A picture's colours in `count` steps each. */
function posterized(count, result = "posterized") {
  const values = Array.from({ length: count }, (_, at) => round(at / (count - 1))).join(" ");
  return `<feComponentTransfer result="${result}">${["R", "G", "B"].map((c) => `<feFunc${c} type="discrete" tableValues="${values}"/>`).join("")}</feComponentTransfer>`;
}

/** Dark lines where the picture changes, on white: an edge-finding kernel, turned over. */
function lines(result = "lines", source = "SourceGraphic") {
  return `<feColorMatrix in="${source}" type="saturate" values="0" result="grey"/><feConvolveMatrix in="grey" order="3" kernelMatrix="-1 -1 -1 -1 8 -1 -1 -1 -1" preserveAlpha="true" result="edges"/><feComponentTransfer in="edges" result="${result}"><feFuncR type="linear" slope="-3" intercept="1"/><feFuncG type="linear" slope="-3" intercept="1"/><feFuncB type="linear" slope="-3" intercept="1"/></feComponentTransfer>`;
}


/** A CSS filter ("sepia(.3) saturate(1.3)") as SVG filter primitives, by the matrices the
 * Filter Effects spec gives each function. */
export function filterPrimitives(css) {
  const out = [];
  for (const [, name, raw] of css.matchAll(/([a-z-]+)\(([^)]*)\)/g)) {
    const amount = Number.parseFloat(raw);
    const rest = 1 - Math.min(Math.max(amount, 0), 1);
    const matrix = (rows) =>
      out.push(`<feColorMatrix type="matrix" values="${rows.flat().map(round).join(" ")}"/>`);
    const linear = (slope, intercept) =>
      out.push(
        `<feComponentTransfer>${["R", "G", "B"]
          .map((c) => `<feFunc${c} type="linear" slope="${round(slope)}" intercept="${round(intercept)}"/>`)
          .join("")}</feComponentTransfer>`,
      );
    switch (name) {
      case "saturate":
        out.push(`<feColorMatrix type="saturate" values="${round(amount)}"/>`);
        break;
      case "hue-rotate":
        out.push(`<feColorMatrix type="hueRotate" values="${round(amount)}"/>`);
        break;
      case "grayscale":
        matrix([
          [0.2126 + 0.7874 * rest, 0.7152 - 0.7152 * rest, 0.0722 - 0.0722 * rest, 0, 0],
          [0.2126 - 0.2126 * rest, 0.7152 + 0.2848 * rest, 0.0722 - 0.0722 * rest, 0, 0],
          [0.2126 - 0.2126 * rest, 0.7152 - 0.7152 * rest, 0.0722 + 0.9278 * rest, 0, 0],
          [0, 0, 0, 1, 0],
        ]);
        break;
      case "sepia":
        matrix([
          [0.393 + 0.607 * rest, 0.769 - 0.769 * rest, 0.189 - 0.189 * rest, 0, 0],
          [0.349 - 0.349 * rest, 0.686 + 0.314 * rest, 0.168 - 0.168 * rest, 0, 0],
          [0.272 - 0.272 * rest, 0.534 - 0.534 * rest, 0.131 + 0.869 * rest, 0, 0],
          [0, 0, 0, 1, 0],
        ]);
        break;
      case "brightness":
        linear(amount, 0);
        break;
      case "contrast":
        linear(amount, 0.5 - 0.5 * amount);
        break;
      default:
        throw new Error(`The scenes can't draw the filter ${name}().`);
    }
  }
  return out.join("");
}

/** What's asked of a scene, from its address ("harbour/look=warm-film/strength=.6/part=sky"). */
export function parseScene(spec) {
  const [name, ...asks] = decodeURIComponent(spec).split("/");
  const scene = {
    name,
    style: null,
    paint: 1,
    look: null,
    strength: 1,
    grain: 0,
    vignette: 0,
    part: null,
    cutout: null,
    region: null,
    blur: 0,
    dark: 0,
    blocks: 0,
    bokeh: 0,
    focus: null,
    fog: 0,
    tilt: null,
    flip: false,
    scratches: 0,
    mask: false,
  };
  for (const ask of asks) {
    const [key, value = ""] = ask.split("=");
    if (key === "look") scene.look = value;
    else if (key === "style") scene.style = value;
    else if (
      ["paint", "strength", "grain", "vignette", "blur", "dark", "blocks", "bokeh", "fog", "scratches"].includes(key)
    )
      scene[key] = Number(value);
    else if (key === "part") scene.part = value;
    else if (key === "cutout") scene.cutout = value;
    else if (key === "focus") scene.focus = value;
    else if (key === "region") scene.region = value.split(",").map(Number);
    else if (key === "tilt") scene.tilt = value.split(",").map(Number);
    else if (key === "flip") scene.flip = true;
    else if (key === "mask") scene.mask = value === "none" ? "none" : true;
    else throw new Error(`A scene can't be asked for "${ask}" (${spec}).`);
  }
  return scene;
}

/** The scene as an SVG document: its sky and drawing, painted in a style at its strength (`paint`,
 * 0 to 1), then a look at a strength and finishing touches (grain and a vignette, 0 to 100), the
 * style and the look on all of it or a part; cut out (only a part, on
 * nothing); blurred (a picture only stretched, or shaken); its colours squeezed into `blocks`
 * steps (a JPEG saved small); darkened by `dark` stops; blurred as a lens would but for the part
 * in `focus` (portrait blur, `bokeh` its blur), with a band in focus (tilt-shift, its top and foot
 * as fractions of the height) or hazed with distance (fog, 0 to 100); scratched and dusted as an
 * old print is (`scratches`), or what Mado's detector finds of that as its mask (`mask`, or
 * `mask=none` for nothing found); a region
 * of it (fractions of the picture: x, y, width, height); or mirrored, a scene twice over looking
 * like two. */
export function drawScene(spec) {
  const asked = parseScene(spec);
  const scene = SCENES[asked.name];
  if (!scene) throw new Error(`There's no scene called "${asked.name}" (${spec}).`);
  if (asked.mask) {
    // White where the detector found scratches and dust, grown as it grows them; the dark
    // scratch it missed, as it misses dark ones, left for the brush.
    const found = asked.mask === "none" ? "" : damage({ grown: 1.6, light: "#fff", dark: null });
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300" width="400" height="300" preserveAspectRatio="none"><rect width="400" height="300" fill="#000"/>${found}</svg>`;
  }
  const defs = [skyOf(scene.sky)];
  const part = (name) => {
    const shape = scene.parts[name];
    if (!shape) throw new Error(`The scene "${asked.name}" has no part called "${name}".`);
    return shape;
  };
  const drawing = `<rect width="400" height="300" fill="url(#sky)"/>${scene.body}`;
  let plain = drawing;
  if (asked.style) {
    // A style is painted before the look, so the look grades what's painted.
    const style = STYLES[asked.style.startsWith("yours-") ? "picture" : asked.style];
    if (!style) throw new Error(`There's no style called "${asked.style}" (${spec}).`);
    defs.push(`<filter id="style" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB">${style}</filter>`);
    const paint = asked.paint < 1 ? ` opacity="${asked.paint}"` : "";
    const painted = `<g${paint}><g filter="url(#style)">${drawing}</g></g>`;
    if (asked.part) defs.push(`<clipPath id="part">${part(asked.part)}</clipPath>`);
    plain += asked.part ? `<g clip-path="url(#part)">${painted}</g>` : painted;
  }
  let picture = plain;
  let looked = "";
  if (asked.look) {
    const css = LOOKS[asked.look];
    if (!css) throw new Error(`There's no look called "${asked.look}" (${spec}).`);
    defs.push(`<filter id="look" color-interpolation-filters="sRGB">${filterPrimitives(css)}</filter>`);
    const strength = asked.strength < 1 ? ` opacity="${asked.strength}"` : "";
    looked += `<g${strength}><g filter="url(#look)">${plain}</g></g>`;
  }
  if (asked.vignette > 0) {
    defs.push(
      `<radialGradient id="vignette" cx="200" cy="150" r="250" gradientUnits="userSpaceOnUse"><stop offset=".5" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity="${round(asked.vignette / 100)}"/></radialGradient>`,
    );
    looked += `<rect width="400" height="300" fill="url(#vignette)"/>`;
  }
  if (asked.grain > 0) {
    defs.push(
      `<filter id="grain" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency="1.4" numOctaves="2" seed="7"/><feColorMatrix type="saturate" values="0"/></filter>`,
    );
    looked += `<rect width="400" height="300" filter="url(#grain)" opacity="${round(asked.grain / 250)}"/>`;
  }
  if (looked) {
    if (asked.part && !asked.style) defs.push(`<clipPath id="part">${part(asked.part)}</clipPath>`);
    picture += asked.part ? `<g clip-path="url(#part)">${looked}</g>` : looked;
  }
  if (asked.cutout) {
    defs.push(`<clipPath id="cut">${part(asked.cutout)}</clipPath>`);
    picture = `<g clip-path="url(#cut)">${picture}</g>`;
  }
  if (asked.bokeh > 0) {
    // Portrait blur: all of it blurred, as a lens's would be, but the part in focus.
    defs.push(`<filter id="bokeh" x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation="${asked.bokeh}"/></filter>`);
    let sharp = "";
    if (asked.focus) {
      defs.push(`<clipPath id="focus">${part(asked.focus)}</clipPath>`);
      sharp = `<g clip-path="url(#focus)">${picture}</g>`;
    }
    picture = `<g filter="url(#bokeh)">${picture}</g>${sharp}`;
  }
  if (asked.tilt) {
    // Tilt-shift: a band in focus, the blur growing above and below it, colours a little richer.
    const [top, bottom] = asked.tilt;
    const at = (value) => round(Math.min(1, Math.max(0, value)));
    defs.push(
      `<filter id="tilt" x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation="2.5"/></filter>`,
      `<linearGradient id="band" x1="0" y1="0" x2="0" y2="300" gradientUnits="userSpaceOnUse"><stop offset="${at(top - 0.1)}" stop-color="#fff" stop-opacity="0"/><stop offset="${at(top)}" stop-color="#fff"/><stop offset="${at(bottom)}" stop-color="#fff"/><stop offset="${at(bottom + 0.1)}" stop-color="#fff" stop-opacity="0"/></linearGradient>`,
      `<mask id="band-mask"><rect width="400" height="300" fill="url(#band)"/></mask>`,
      `<filter id="richer" color-interpolation-filters="sRGB"><feColorMatrix type="saturate" values="1.12"/></filter>`,
    );
    picture = `<g filter="url(#richer)"><g filter="url(#tilt)">${picture}</g><g mask="url(#band-mask)">${picture}</g></g>`;
  }
  if (asked.fog > 0) {
    // Fog: haze thickening with distance, which in these scenes is up towards the horizon.
    const thick = (share) => round((share * asked.fog) / 100);
    defs.push(
      `<linearGradient id="fog" x1="0" y1="0" x2="0" y2="300" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#e4e8ec" stop-opacity="${thick(0.85)}"/><stop offset="0.62" stop-color="#e4e8ec" stop-opacity="${thick(0.6)}"/><stop offset="1" stop-color="#e4e8ec" stop-opacity="0"/></linearGradient>`,
    );
    picture += `<rect width="400" height="300" fill="url(#fog)"/>`;
  }
  if (asked.blur > 0) {
    defs.push(`<filter id="soft" x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation="${asked.blur}"/></filter>`);
    picture = `<g filter="url(#soft)">${picture}</g>`;
  }
  if (asked.blocks > 1) {
    // A picture saved small: its colours squeezed into few steps, as a JPEG's blocks flatten them.
    const steps = Array.from({ length: asked.blocks }, (_, at) => round(at / (asked.blocks - 1))).join(" ");
    const funcs = ["R", "G", "B"].map((c) => `<feFunc${c} type="discrete" tableValues="${steps}"/>`).join("");
    defs.push(`<filter id="blocks" color-interpolation-filters="sRGB"><feComponentTransfer>${funcs}</feComponentTransfer></filter>`);
    picture = `<g filter="url(#blocks)">${picture}</g>`;
  }
  if (asked.dark > 0) {
    // An exposure cut in linear light, by stops, as a camera given too little light.
    const slope = round(2 ** -asked.dark);
    const funcs = ["R", "G", "B"].map((c) => `<feFunc${c} type="linear" slope="${slope}" intercept="0"/>`).join("");
    defs.push(`<filter id="dark" color-interpolation-filters="linearRGB"><feComponentTransfer>${funcs}</feComponentTransfer></filter>`);
    picture = `<g filter="url(#dark)">${picture}</g>`;
  }
  if (asked.flip) picture = `<g transform="matrix(-1 0 0 1 400 0)">${picture}</g>`;
  // Scratches lie on the print, over everything its colours went through.
  if (asked.scratches > 0) picture += damage({ grown: 0, light: "#f4efe4", dark: "#2a2219" });
  const [x, y, width, height] = asked.region ?? [0, 0, 1, 1];
  const box = [x * 400, y * 300, width * 400, height * 300].map(round).join(" ");
  // A region is the picture's own pixels, stretched to the box it's shown in; the whole picture
  // keeps its shape.
  const fit = asked.region ? "none" : "xMidYMid slice";
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${box}" width="${round(width * 400)}" height="${round(height * 300)}" preserveAspectRatio="${fit}"><defs>${defs.join("")}</defs>${picture}</svg>`;
}

/** An old print's damage in the scenes' 400 x 300: two light scratches and a crease, a dark
 * scratch, and dust. */
const DAMAGE = {
  light: ["M8 46 C 120 62 262 84 396 72", "M30 214 C 140 206 252 218 392 206"],
  crease: "M302 0 L 297 300",
  dark: "M152 0 C 162 118 142 204 168 300",
  dust: [
    [62, 122, 1.2],
    [232, 140, 0.9],
    [334, 232, 1.1],
    [112, 262, 0.8],
    [190, 40, 1],
  ],
};

/** The damage drawn: `grown` wider (a mask's), the light marks in `light`, the dark ones in `dark`
 * (none: left out). */
function damage({ grown, light, dark }) {
  const line = (d, width, colour) =>
    `<path d="${d}" fill="none" stroke="${colour}" stroke-width="${round(width + grown)}" stroke-linecap="round"/>`;
  const marks = [
    ...DAMAGE.light.map((d) => line(d, 0.9, light)),
    line(DAMAGE.crease, 1.3, light),
    ...DAMAGE.dust.map(([cx, cy, r]) => `<circle cx="${cx}" cy="${cy}" r="${round(r + grown / 2)}" fill="${light}"/>`),
  ];
  if (dark) marks.push(line(DAMAGE.dark, 0.8, dark), `<circle cx="22" cy="92" r="1.4" fill="${dark}"/>`);
  return `<g id="scratches">${marks.join("")}</g>`;
}

function skyOf(sky) {
  const stops = (list) =>
    list
      .map((stop) => {
        const [colour, at] = stop.split(" ");
        return `<stop offset="${at}" stop-color="${colour}"/>`;
      })
      .join("");
  if (Array.isArray(sky))
    return `<linearGradient id="sky" x1="0" y1="0" x2="0" y2="300" gradientUnits="userSpaceOnUse">${stops(sky)}</linearGradient>`;
  const [cx, cy, r] = sky.round;
  return `<radialGradient id="sky" cx="${cx}" cy="${cy}" r="${r}" gradientUnits="userSpaceOnUse">${stops(sky.stops)}</radialGradient>`;
}

/** A scene as an address an image can show. */
export function sceneAddress(spec) {
  return `data:image/svg+xml;base64,${Buffer.from(drawScene(spec)).toString("base64")}`;
}

/** Every scene a page shows ("blob:scene/…", in an attribute or a style), drawn in its place. */
export function placeScenes(html) {
  return html.replace(/blob:scene\/([^"'&)\s]+)/g, (_, spec) => sceneAddress(spec));
}
