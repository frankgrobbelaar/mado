"""People's models as the tests have them: never a real face. YuNet and SFace are downloads CI
fetches only for their own test (tests/test_people_models.py), and SFace calls every face drawn by
code alike, so these stand in for them.

A made-up person is a colour (`PEOPLE`): the stand-in YuNet finds a face wherever a picture has a
patch of a person's colour, its box round the patch and its five points where a face's would be in
it, and the stand-in SFace reads the face laid on its template (by Mado's own alignment) as its
person: the colour at the template's middle, each person a direction of their own, so faces of one
person group and two people never do."""

import numpy as np
from PIL import Image, ImageDraw

from mado.core.faces import CROP, Found
from mado.directml import ModelError
from mado.faces import Vector

PEOPLE: dict[str, tuple[int, int, int]] = {
    "ana": (220, 40, 40),
    "bea": (40, 90, 220),
    "cai": (40, 170, 70),
    "dev": (230, 200, 40),
    "eli": (170, 60, 200),
    "fen": (240, 140, 40),
}
BACKGROUND = (128, 128, 128)


def drawn(
    people: dict[str, tuple[int, int, int, int]], size: tuple[int, int] = (640, 480)
) -> Image.Image:
    """A grey picture with a patch of each person's colour where their face is (left, top,
    width, height)."""
    picture = Image.new("RGB", size, BACKGROUND)
    pen = ImageDraw.Draw(picture)
    for who, (x, y, w, h) in people.items():
        pen.rectangle([x, y, x + w - 1, y + h - 1], fill=PEOPLE[who])
    return picture


class FakeFaces:
    def __init__(self, ready: bool = True) -> None:
        self.is_ready = ready
        self.fetched = 0  # times the owner's turning on asked for the models
        self.fetched_by_itself = 0
        self.found = 0  # pictures looked at
        self.read = 0  # faces read
        self.failing: str | None = None  # a model that can't run, saying this

    def ready(self) -> bool:
        return self.is_ready

    def fetch(self, *, by_itself: bool = False) -> None:
        if by_itself:
            self.fetched_by_itself += 1
        else:
            self.fetched += 1

    def find(self, picture: Image.Image) -> list[Found]:
        if self.failing:
            raise ModelError(self.failing)
        self.found += 1
        pixels = np.asarray(picture.convert("RGB"), np.int32)
        faces: list[Found] = []
        for colour in PEOPLE.values():
            near = np.all(np.abs(pixels - np.array(colour)) <= 12, axis=2)
            rows, cols = np.nonzero(near)
            if rows.size < 16:
                continue
            x, y = float(cols.min()), float(rows.min())
            w, h = float(cols.max() - x + 1), float(rows.max() - y + 1)
            points = (
                (x + 0.3 * w, y + 0.4 * h),
                (x + 0.7 * w, y + 0.4 * h),
                (x + 0.5 * w, y + 0.6 * h),
                (x + 0.35 * w, y + 0.8 * h),
                (x + 0.65 * w, y + 0.8 * h),
            )
            faces.append(Found((x, y, w, h), points, 0.95))
        return faces

    def numbers(self, face: Image.Image) -> Vector:
        if self.failing:
            raise ModelError(self.failing)
        assert face.size == (CROP, CROP)
        self.read += 1
        middle = np.asarray(face.convert("RGB"), np.float32)[48:64, 48:64].reshape(-1, 3).mean(0)
        made = np.zeros(128, np.float32)
        nearest = min(
            range(len(PEOPLE)),
            key=lambda at: float(np.sum((np.array(list(PEOPLE.values())[at]) - middle) ** 2)),
        )
        made[nearest] = 1.0
        return made
