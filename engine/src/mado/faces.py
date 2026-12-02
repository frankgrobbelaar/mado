"""The models that find and read faces, for people (docs/stack/people.md): YuNet 2026may (MIT,
Shiqi Yu's) finds each face with its five points, and SFace 2021dec (Apache-2.0) reads a face laid
on its template into 128 numbers. Both are OpenCV Zoo's own files, byte for byte, downloads from
Mado's `models-4`, fetched the first time the owner turns people on, never in Setup.

Both run on the processor, on two of its threads, as SigLIP reads the library: a 12-megapixel
picture takes 0.09 to 0.34 s there (report-4), and on the card it would be at most a tenth of a
second quicker while keeping a session's share of the card's memory for good (YuNet takes every
picture's own shape, and a card session is pinned to one size, so it would keep one a shape) and
taking the card's one lock from the queue and edits for work that's in the background anyway.
The pure half (YuNet's input and answer, the template) is mado/core/faces.py.
"""

from contextlib import suppress
from pathlib import Path
from typing import Protocol

import numpy as np
import numpy.typing as npt
from PIL import Image

from mado.core.faces import Found, decoded, detector_input, joined, looks, recogniser_input, unit
from mado.directml import ModelError, Sessions
from mado.tools import Tools

YUNET = "yunet"  # the downloads (downloads.json)
SFACE = "sface"
MODELS = (YUNET, SFACE)
DETECTOR = "face-detection-yunet-2026may.onnx"
RECOGNISER = "face-recognition-sface-2021dec.onnx"
THREADS = 2  # of the processor's, as SigLIP reads the library
# YuNet's answers, in the order its file gives them.
OUTPUTS = tuple(
    f"{kind}_{stride}" for kind in ("cls", "obj", "bbox", "kps") for stride in (8, 16, 32)
)

type Vector = npt.NDArray[np.float32]


class FaceModels(Protocol):
    """What finds faces in a picture and reads each into its numbers (tests stand in for it)."""

    def ready(self) -> bool: ...

    def fetch(self, *, by_itself: bool = ...) -> None: ...

    def find(self, picture: Image.Image) -> list[Found]: ...

    def numbers(self, face: Image.Image) -> Vector: ...


class Faces:
    """YuNet and SFace, once they're downloaded, on the processor."""

    def __init__(self, sessions: Sessions, tools: Tools) -> None:
        self._sessions = sessions
        self._tools = tools

    def _folder(self, tool: str) -> Path | None:
        try:
            return self._tools.folder(tool)
        except KeyError:  # a list without it
            return None

    def ready(self) -> bool:
        return all(self._folder(each) is not None for each in MODELS)

    def fetch(self, *, by_itself: bool = False) -> None:
        """Starts fetching both: as the owner turns people on, or, `by_itself`, as reading asks
        again (never after a download that didn't match the list)."""
        for each in MODELS:
            with suppress(KeyError):
                self._tools.start(each, by_itself=by_itself)

    def find(self, picture: Image.Image) -> list[Found]:
        """Every face YuNet finds in a picture (RGB), in its own pixels: looked at with its longer
        side at 1280 and at 320, the finds joined. Raises ModelError while YuNet isn't
        downloaded, or when it can't run."""
        session = self._sessions.get(
            self._needed(YUNET) / DETECTOR, None, "processor", threads=THREADS
        )
        finds: list[tuple[npt.NDArray[np.float32], float]] = []
        for scale, size in looks(picture.width, picture.height):
            small = (
                picture
                if size == picture.size
                else picture.resize(size, Image.Resampling.BILINEAR, reducing_gap=2.0)
            )
            given = detector_input(np.asarray(small.convert("RGB")))
            answer = session.run({"input": given})
            if len(answer) != len(OUTPUTS):
                raise ModelError("YuNet answered with numbers Mado doesn't know how to use.")
            outputs = dict(zip(OUTPUTS, answer, strict=True))
            try:
                finds.append((decoded(outputs, given.shape[2], given.shape[3]), scale))
            except ValueError as error:
                raise ModelError(str(error)) from error
        return joined(finds)

    def numbers(self, face: Image.Image) -> Vector:
        """A face laid on SFace's template, read into its 128 numbers, made one long. Raises
        ModelError while SFace isn't downloaded, or when it can't run."""
        session = self._sessions.get(
            self._needed(SFACE) / RECOGNISER, None, "processor", threads=THREADS
        )
        found = np.asarray(session.run({"data": recogniser_input(face)})[0], np.float32)
        if found.size != 128:
            raise ModelError("SFace answered with numbers Mado doesn't know how to use.")
        return unit(found.reshape(-1))

    def _needed(self, tool: str) -> Path:
        folder = self._folder(tool)
        if folder is None:
            name = "YuNet, which finds faces," if tool == YUNET else "SFace, which reads faces,"
            raise ModelError(f"{name} isn't downloaded yet.")
        return folder
