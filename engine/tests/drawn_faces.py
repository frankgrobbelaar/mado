"""Faces drawn by code, for the people pipeline's test with the real models: never a real person
or a photo. Each made-up "person" is a set of drawing numbers (skin, hair, face shape, eye
spacing, nose, mouth), drawn as a shaded cartoon with its five points known exactly (right eye,
left eye, nose tip, the mouth's right and left corners, right as the face's own, on the picture's
left). YuNet finds such faces; SFace calls them all alike (report-4's item 13), so grouping is
tested with made-up numbers instead (tests/people_vectors.py)."""

import math
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from PIL import Image, ImageDraw, ImageFilter

SKIN = [(241, 205, 178), (224, 172, 140), (198, 140, 104), (160, 106, 72), (118, 76, 52)]
HAIR = [(30, 24, 20), (70, 45, 25), (140, 90, 45), (200, 170, 110), (110, 110, 110)]
IRIS = [(70, 50, 30), (60, 100, 150), (80, 120, 70), (40, 30, 25)]

type Points = npt.NDArray[np.float64]  # five points, x and y


@dataclass(frozen=True)
class MadeUp:
    """A made-up person's drawing numbers: shares of their face's width or height."""

    skin: tuple[int, int, int]
    hair: tuple[int, int, int]
    iris: tuple[int, int, int]
    aspect: float  # width over height
    eye_gap: float
    eye_y: float
    eye_w: float
    nose_y: float
    mouth_y: float
    mouth_w: float
    fringe: float


def made_up(seed: int) -> MadeUp:
    rng = np.random.default_rng(1000 + seed)
    numbers = [float(rng.uniform(low, high)) for low, high in _RANGES]
    return MadeUp(
        SKIN[seed % len(SKIN)], HAIR[(seed * 3) % len(HAIR)], IRIS[(seed * 5) % len(IRIS)], *numbers
    )


# The aspect, eye gap, eyes' height and width, nose's and mouth's heights, mouth's width, fringe.
_RANGES = (
    (0.70, 0.84), (0.36, 0.46), (0.40, 0.46), (0.15, 0.20),
    (0.62, 0.68), (0.78, 0.83), (0.30, 0.40), (0.10, 0.24),
)  # fmt: skip


def _soft(
    size: int, centre: tuple[float, float], radii: tuple[float, float]
) -> npt.NDArray[np.float32]:
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    return np.exp(-0.5 * (((x - centre[0]) / radii[0]) ** 2 + ((y - centre[1]) / radii[1]) ** 2))


def face(
    seed: int, height: int, *, turn: float = 0.0, background: tuple[int, int, int] = (120, 140, 160)
) -> tuple[Image.Image, Points]:
    """One made-up face `height` pixels tall on a square of its own, and its five points."""
    p = made_up(seed)
    ss = 2  # drawn twice the size, then made smaller, for smooth edges
    fh = height * ss
    fw = fh * p.aspect
    side = round(height * 3.5) * ss
    cx = cy = side / 2
    top = cy - fh / 2
    skin, hair = p.skin, p.hair
    img = Image.new("RGB", (side, side), background)
    pen = ImageDraw.Draw(img)
    pen.ellipse([cx - fw * 1.6, cy + fh * 0.62, cx + fw * 1.6, cy + fh * 1.9], fill=(70, 80, 110))
    pen.rectangle([cx - fw * 0.22, cy + fh * 0.25, cx + fw * 0.22, cy + fh * 0.75], fill=skin)
    pen.ellipse([cx - fw * 0.62, top - fh * 0.10, cx + fw * 0.62, top + fh * 0.80], fill=hair)
    pen.ellipse([cx - fw / 2, top, cx + fw / 2, top + fh], fill=skin)
    pen.chord(
        [cx - fw * 0.55, top - fh * 0.12, cx + fw * 0.55, top + fh * p.fringe * 2.2],
        180, 360, fill=hair,
    )  # fmt: skip
    eye_y = top + fh * p.eye_y
    eye_dx = fw * p.eye_gap / 2
    ew = fw * p.eye_w
    eh = ew * 0.45
    nose_y = top + fh * p.nose_y
    mouth_y = top + fh * p.mouth_y
    mw = fw * p.mouth_w
    points = np.array(
        [
            [cx - eye_dx, eye_y],
            [cx + eye_dx, eye_y],
            [cx, nose_y],
            [cx - mw / 2, mouth_y],
            [cx + mw / 2, mouth_y],
        ]
    )
    # shading: rounder at the edges, eye sockets, under the nose
    pixels = np.asarray(img, np.float32).copy()
    mask = Image.new("L", (side, side), 0)
    ImageDraw.Draw(mask).ellipse([cx - fw / 2, top, cx + fw / 2, top + fh], fill=255)
    inside = np.asarray(mask.filter(ImageFilter.GaussianBlur(fh * 0.01)), np.float32) / 255.0
    shade = 1 - 0.22 * (1 - _soft(side, (cx, cy), (fw * 0.42, fh * 0.48)))
    for sign in (-1, 1):
        shade -= 0.20 * _soft(side, (cx + sign * eye_dx, eye_y - eh * 0.2), (ew * 0.75, eh * 1.6))
    shade -= 0.22 * _soft(side, (cx, nose_y + fh * 0.03), (fw * 0.12, fh * 0.025))
    pixels = pixels * (1 - inside[..., None]) + pixels * (shade * inside)[..., None]
    img = Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))
    pen = ImageDraw.Draw(img)
    iris = p.iris
    for px, py in points[:2]:
        pen.ellipse([px - ew / 2, py - eh / 2, px + ew / 2, py + eh / 2], fill=(245, 245, 240))
        r = eh * 0.48
        pen.ellipse([px - r, py - r, px + r, py + r], fill=iris)
        pen.ellipse([px - r * 0.45, py - r * 0.45, px + r * 0.45, py + r * 0.45], fill=(10, 10, 10))
        by = py - eh * 1.6
        brow = [
            (px - ew * 0.6, by + eh * 0.3),
            (px, by - eh * 0.1),
            (px + ew * 0.6, by + eh * 0.25),
        ]
        pen.line(brow, fill=hair, width=max(1, int(fh * 0.03)))
    nw = fw * 0.07
    for sign in (-1, 1):
        left, right = cx + sign * nw - nw * 0.35, cx + sign * nw + nw * 0.35
        nostril = (int(skin[0] * 0.45), int(skin[1] * 0.45), int(skin[2] * 0.45))
        pen.ellipse([left, nose_y - nw * 0.2, right, nose_y + nw * 0.25], fill=nostril)
    (lx, ly), (rx, _ry) = points[3], points[4]
    pen.chord([lx, ly - fh * 0.035, rx, ly + fh * 0.035], 180, 360, fill=(180, 80, 85))
    pen.chord([lx, ly - fh * 0.045, rx, ly + fh * 0.055], 0, 180, fill=(195, 86, 92))
    if turn:
        img = img.rotate(
            turn, resample=Image.Resampling.BICUBIC, center=(cx, cy), fillcolor=background
        )
        t = math.radians(turn)
        c, s = math.cos(t), math.sin(t)
        middle = np.array([cx, cy])
        rel = points - middle
        turned = [rel[:, 0] * c + rel[:, 1] * s, -rel[:, 0] * s + rel[:, 1] * c]
        points = np.column_stack(turned) + middle
    small = img.resize((side // ss, side // ss), Image.Resampling.LANCZOS)
    return small, (points + 0.5) / ss - 0.5


def scene(
    faces: list[tuple[int, int, tuple[int, int]]], size: tuple[int, int] = (2400, 1600)
) -> tuple[Image.Image, list[Points]]:
    """A made-up room with faces in it: each (person, face height, where its square goes)."""
    w, h = size
    pixels = np.zeros((h, w, 3), np.float32)
    pixels[:] = np.array([170, 160, 140], np.float32)
    pixels *= (0.75 + 0.35 * np.linspace(0, 1, h, dtype=np.float32))[:, None, None]
    canvas = Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))
    pen = ImageDraw.Draw(canvas)
    pen.rectangle([0, int(h * 0.72), w, h], fill=(110, 80, 60))
    found: list[Points] = []
    for seed, height, (x, y) in faces:
        drawn, points = face(seed, height, background=(170, 160, 140))
        mask = Image.new("L", drawn.size, 0)
        ImageDraw.Draw(mask).ellipse(
            [drawn.width * 0.08, drawn.height * 0.02, drawn.width * 0.92, drawn.height * 1.3],
            fill=255,
        )
        canvas.paste(drawn, (x, y), mask.filter(ImageFilter.GaussianBlur(6)))
        found.append(points + np.array([x, y]))
    return canvas, found
