"""Faces in a picture, the pure half of people (mado/faces.py runs the models;
docs/stack/people.md).

YuNet finds faces. It takes a picture blue, green and red, 0 to 255 as they are, its sides padded
with black on the bottom and right to multiples of 32, and answers, for each cell of three grids
(every 8, 16 and 32 pixels), how sure it is that a face is there (the root of two scores, each held
to 0..1), the face's box (its middle as a shift within the cell, its size as e to a power, times
the cell) and its five points (the right eye, the left eye, the nose tip, and the mouth's right and
left corners, right and left as the face's own). Finds of 0.9 and more are kept, and boxes
overlapping by more than 0.3, compared in whole pixels, are one face, the surest kept. It sees
faces of about 10 to 300 pixels, so a picture is looked at twice, its longer side at 1280 and at
320, and the finds joined.

Each face is laid onto SFace's template, 112 x 112, by the turn, single scale and shift that best
lay its five points on the template's (Umeyama's similarity), a face more than twice the template's
size first made smaller smoothly, as a plain warp would alias. SFace reads it, red, green and blue,
0 to 255, into 128 numbers; made one long, two faces of the same person have a cosine of 0.363 or
more (OpenCV Zoo's sface.py).

The decoding, the suppression and the template follow OpenCV's FaceDetectorYN and FaceRecognizerSF
(modules/objdetect/src/face_detect.cpp and face_recognize.cpp; Apache-2.0, LICENSE-OpenCV.txt beside
this file), written again in NumPy and Pillow: no OpenCV. Pure: arrays and pictures in, out.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
import numpy.typing as npt
from PIL import Image

type Pixels = npt.NDArray[np.uint8]  # a picture's RGB, height x width x 3
type Tensor = npt.NDArray[np.float32]
type Rows = npt.NDArray[np.float32]  # faces as rows: x, y, w, h, the points' x and y, the score

STRIDES = (8, 16, 32)
DIVISOR = 32  # YuNet's sides are multiples of this
SCORE = 0.9  # a face is kept from this sure (OpenCV Zoo's)
OVERLAP = 0.3  # boxes overlapping by more than this are one face
TOP = 5000  # finds compared at most, the surest first
LOOKS = (1280, 320)  # a picture's longer side, each time YuNet looks at it
# SFace's template: where the right eye, left eye, nose tip and the mouth's right and left corners
# go in its 112 x 112 square (right as the face's own, so on the picture's left).
TEMPLATE = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    np.float64,
)
CROP = 112  # SFace's square
NUMBERS = 128  # what SFace reads a face into
SAME = 0.363  # two faces' numbers with a cosine of this or more are the same person (OpenCV Zoo)
EYES = 16.0  # a face's eyes this many pixels apart at least, in the picture it's read from
EDGE = 0.25  # a face with more than this share of its box outside the picture is cut off
TURNED = 0.4  # a nose this far from the eyes' middle, along them, over their gap: turned away
ROOM = 1.6  # the square a face is shown in, over its box's longer side

type Readable = Literal["ok", "small", "edge", "turned"]


@dataclass(frozen=True)
class Found:
    """A face YuNet found: its box (x, y, width, height) and five points (x, y) in the picture's
    own pixels, and how sure it is."""

    box: tuple[float, float, float, float]
    points: tuple[tuple[float, float], ...]
    score: float


def padded(height: int, width: int) -> tuple[int, int]:
    """A picture's sides as YuNet takes them: each up to a multiple of 32."""
    return (
        ((height - 1) // DIVISOR + 1) * DIVISOR,
        ((width - 1) // DIVISOR + 1) * DIVISOR,
    )


def detector_input(rgb: Pixels) -> Tensor:
    """A picture (RGB) as YuNet takes it: blue, green, red as OpenCV reads pictures, 0..255 as
    they are, the bottom and right padded with black to multiples of 32; NCHW."""
    height, width = rgb.shape[:2]
    tall, wide = padded(height, width)
    made = np.zeros((1, 3, tall, wide), np.float32)
    made[0, :, :height, :width] = rgb[:, :, ::-1].transpose(2, 0, 1)
    return made


def decoded(
    outputs: Mapping[str, npt.NDArray[np.float32]], height: int, width: int, score: float = SCORE
) -> Rows:
    """YuNet's twelve answers, for a picture padded to `height` x `width`, as faces (rows of x, y,
    w, h, the five points' x and y, and the score), in that picture's pixels, overlaps taken as
    one."""
    found: list[Rows] = []
    for stride in STRIDES:
        cols = width // stride
        cells = (height // stride) * cols
        sure = np.clip(np.asarray(outputs[f"cls_{stride}"], np.float32).reshape(-1), 0.0, 1.0)
        there = np.clip(np.asarray(outputs[f"obj_{stride}"], np.float32).reshape(-1), 0.0, 1.0)
        if sure.size != cells:
            raise ValueError(f"YuNet answered for {sure.size} cells where the picture has {cells}.")
        scores = np.sqrt(sure * there)
        keep = np.nonzero(scores >= score)[0]
        if keep.size == 0:
            continue
        box = np.asarray(outputs[f"bbox_{stride}"], np.float32).reshape(-1, 4)[keep]
        marks = np.asarray(outputs[f"kps_{stride}"], np.float32).reshape(-1, 10)[keep]
        row, col = np.divmod(keep, cols)
        middle_x = (col + box[:, 0]) * stride
        middle_y = (row + box[:, 1]) * stride
        wide = np.exp(box[:, 2]) * stride
        tall = np.exp(box[:, 3]) * stride
        points = np.empty((keep.size, 10), np.float32)
        points[:, 0::2] = (marks[:, 0::2] + col[:, None]) * stride
        points[:, 1::2] = (marks[:, 1::2] + row[:, None]) * stride
        found.append(
            np.column_stack(
                [middle_x - wide / 2, middle_y - tall / 2, wide, tall, points, scores[keep]]
            ).astype(np.float32)
        )
    if not found:
        return np.zeros((0, 15), np.float32)
    faces = np.concatenate(found)
    return faces[suppressed(faces[:, :4], faces[:, 14])]


def suppressed(
    boxes: npt.NDArray[np.float32], scores: npt.NDArray[np.float32], overlap: float = OVERLAP
) -> npt.NDArray[np.int64]:
    """Which boxes (x, y, w, h) are faces of their own, the surest first: one overlapping a surer
    one by more than `overlap` (shared over joined area) is the same face. As OpenCV's NMSBoxes,
    the boxes in whole pixels."""
    whole = np.trunc(np.asarray(boxes, np.float64))
    left, top = whole[:, 0], whole[:, 1]
    right, bottom = left + whole[:, 2], top + whole[:, 3]
    area = whole[:, 2] * whole[:, 3]
    order = np.argsort(-np.asarray(scores), kind="stable")[:TOP]
    kept: list[int] = []
    while order.size:
        first = int(order[0])
        kept.append(first)
        rest = order[1:]
        shared = np.clip(
            np.minimum(right[first], right[rest]) - np.maximum(left[first], left[rest]), 0, None
        ) * np.clip(
            np.minimum(bottom[first], bottom[rest]) - np.maximum(top[first], top[rest]), 0, None
        )
        both = area[first] + area[rest] - shared
        overlaps = np.where(both > 0, shared / np.maximum(both, 1e-12), 0.0)
        order = rest[overlaps <= overlap]  # as OpenCV, a box overlapping by the bar itself stays
    return np.array(kept, np.int64)


def looks(width: int, height: int) -> list[tuple[float, tuple[int, int]]]:
    """How YuNet looks at a picture: its longer side at 1280 and at 320 (never made bigger), each
    as the scale and the size it's made; a small picture once."""
    made: list[tuple[float, tuple[int, int]]] = []
    for side in LOOKS:
        scale = min(1.0, side / max(width, height))
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        if all(size != each for _, each in made):
            made.append((scale, size))
    return made


def joined(finds: Sequence[tuple[Rows, float]]) -> list[Found]:
    """What each look found (its rows, and the scale it looked at), in the picture's own pixels,
    the same face found twice taken as one."""
    rows = [each[:, :14] / np.float32(scale) for each, scale in finds if len(each)]
    if not rows:
        return []
    scores = np.concatenate([each[:, 14] for each, _ in finds if len(each)])
    faces = np.column_stack([np.concatenate(rows), scores]).astype(np.float32)
    kept = faces[suppressed(faces[:, :4], faces[:, 14])]
    return [
        Found(
            (float(row[0]), float(row[1]), float(row[2]), float(row[3])),
            tuple((float(row[4 + 2 * at]), float(row[5 + 2 * at])) for at in range(5)),
            float(row[14]),
        )
        for row in kept
    ]


def similarity(
    points: npt.ArrayLike, template: npt.NDArray[np.float64] = TEMPLATE
) -> npt.NDArray[np.float64]:
    """The 2 x 3 turn, single scale and shift that best lay five points (5 x 2) on the template,
    least squares (Umeyama, 1991, as OpenCV's getSimilarityTransformMatrix)."""
    source = np.asarray(points, np.float64).reshape(-1, 2)
    target = np.asarray(template, np.float64)
    source_mean, target_mean = source.mean(0), target.mean(0)
    source_off, target_off = source - source_mean, target - target_mean
    covariance = target_off.T @ source_off / len(source)
    signs = np.ones(2)
    if np.linalg.det(covariance) < 0:
        signs[1] = -1.0
    u, singular, vt = np.linalg.svd(covariance)
    rank = int((singular > singular.max() * 2 * np.finfo(np.float32).tiny).sum())
    if rank == 1 and np.linalg.det(u) * np.linalg.det(vt) > 0:
        turn = u @ vt
    elif rank == 1:
        turn = u @ np.diag([1.0, -1.0]) @ vt
    else:
        turn = u @ np.diag(signs) @ vt
    spread = float((source_off**2).sum()) / len(source)
    scale = float((singular * signs).sum()) / spread if spread else 1.0
    matrix = np.zeros((2, 3))
    matrix[:, :2] = scale * turn
    matrix[:, 2] = target_mean - scale * (turn @ source_mean)
    return matrix


def aligned(picture: Image.Image, points: npt.ArrayLike, *, smooth: bool = True) -> Image.Image:
    """The face onto SFace's 112 x 112 template by its five points (in the picture's pixels),
    black where the picture ends. `smooth`: a face more than twice the template's size is first
    cut out and made smaller with Pillow's antialiased resize, as a plain warp would alias (as
    OpenCV's warpAffine does)."""
    marks = np.asarray(points, np.float64).reshape(5, 2)
    matrix = similarity(marks)
    scale = float(np.hypot(matrix[0, 0], matrix[0, 1]))
    if smooth and scale < 0.5:
        low, high = marks.min(0), marks.max(0)
        span = float(max(high[0] - low[0], high[1] - low[1]))
        box = (
            int(max(0.0, low[0] - span * 1.5)),
            int(max(0.0, low[1] - span * 1.5)),
            int(min(picture.width, high[0] + span * 1.5)),
            int(min(picture.height, high[1] + span * 1.5)),
        )
        if box[2] > box[0] and box[3] > box[1]:
            part = picture.crop(box)
            shrink = min(1.0, 2.0 * scale)
            size = (max(1, round(part.width * shrink)), max(1, round(part.height * shrink)))
            part = part.resize(size, Image.Resampling.LANCZOS)
            across = size[0] / max(1, box[2] - box[0])
            down = size[1] / max(1, box[3] - box[1])
            moved = (marks - np.array([box[0], box[1]])) * np.array([across, down])
            return aligned(part, moved, smooth=False)
    # OpenCV puts pixel centres at whole numbers, Pillow's transform at halves: moved by a half
    # either side.
    whole = np.vstack([matrix, [0.0, 0.0, 1.0]])
    to_half = np.array([[1.0, 0.0, 0.5], [0.0, 1.0, 0.5], [0.0, 0.0, 1.0]])
    from_half = np.array([[1.0, 0.0, -0.5], [0.0, 1.0, -0.5], [0.0, 0.0, 1.0]])
    back = np.linalg.inv(to_half @ whole @ from_half)  # the square's pixel to the picture's
    a, b, c, d, e, f = (float(each) for each in back[:2].ravel())
    return picture.convert("RGB").transform(
        (CROP, CROP),
        Image.Transform.AFFINE,
        (a, b, c, d, e, f),
        resample=Image.Resampling.BILINEAR,
        fillcolor=(0, 0, 0),
    )


def recogniser_input(face: Image.Image) -> Tensor:
    """A face laid on the template, as SFace takes it: red, green, blue, 0..255 as they are (it
    takes off 127.5 and divides by 128 itself); NCHW."""
    pixels = np.asarray(face.convert("RGB"), np.float32)
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])


def unit(numbers: npt.ArrayLike) -> npt.NDArray[np.float32]:
    """Numbers made one long (nothing stays nothing)."""
    made = np.asarray(numbers, np.float32)
    length = float(np.linalg.norm(made))
    return made / length if length > 0 else made


def readable(found: Found, width: int, height: int) -> Readable:
    """Whether a face can be read for who it is, in a picture `width` x `height` (the one its
    points are in): "edge" when the picture cuts it off (a point outside it, or more than a
    quarter of its box), "small" when its eyes are under 16 pixels apart, "turned" when it's
    turned well away (its nose far to one side of its eyes); else "ok"."""
    x, y, wide, tall = found.box
    inside_x = max(0.0, min(x + wide, width) - max(x, 0.0))
    inside_y = max(0.0, min(y + tall, height) - max(y, 0.0))
    if wide * tall <= 0 or inside_x * inside_y < (1 - EDGE) * wide * tall:
        return "edge"
    if any(not (0 <= px < width and 0 <= py < height) for px, py in found.points):
        return "edge"
    (rx, ry), (lx, ly), (nx, ny) = found.points[0], found.points[1], found.points[2]
    gap = math.hypot(lx - rx, ly - ry)
    if gap < EYES:
        return "small"
    along = ((nx - (rx + lx) / 2) * (lx - rx) + (ny - (ry + ly) / 2) * (ly - ry)) / gap
    if abs(along) / gap > TURNED:
        return "turned"
    return "ok"


def crop_box(
    box: tuple[float, float, float, float], width: int, height: int
) -> tuple[int, int, int, int]:
    """The square a face is shown in (left, top, right, bottom): round its box, its side the box's
    longer side and some room, moved in to lie inside the picture, no bigger than it."""
    x, y, wide, tall = box
    side = min(round(max(wide, tall) * ROOM), width, height)
    left = round(x + wide / 2 - side / 2)
    top = round(y + tall / 2 - side / 2)
    left = min(max(left, 0), width - side)
    top = min(max(top, 0), height - side)
    return left, top, left + side, top + side
