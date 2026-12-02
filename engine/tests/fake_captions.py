"""Florence-2 as the tests have it: a 265 MB download CI never has, so this stands in for it.

The stand-in writes what a picture's colour is (tests/fake_search.py draws flat ones): "A red
wall.", or what `shorts` says for its colour.
"""

from collections.abc import Mapping

from PIL import Image

from mado.core.hardware import Place
from mado.directml import ModelError
from mado.florence import Written
from tests.fake_search import colour_of, nearest_name


class FakeFlorence:
    def __init__(
        self,
        *,
        ready: bool = True,
        place: Place = "processor",
        shorts: Mapping[str, str] | None = None,
        card: float = 0.0,
    ) -> None:
        self.is_ready = ready
        self._place: Place = place
        self.shorts = dict(shorts or {})  # colour's name → its short caption ("A red wall.")
        self.card = card  # seconds a caption takes on the card, said back as Florence-2 does
        self.written: list[str] = []  # the colours written, in order
        self.fetched = 0  # times it was fetched as what needs it asks by itself
        self.got = 0  # times the owner asked for it (Get it, Try again, turning captions on)
        self.broken: str | None = None  # a ModelError it raises, when set

    def ready(self) -> bool:
        return self.is_ready

    def fetch(self) -> None:
        self.fetched += 1

    def get(self) -> None:
        self.got += 1

    def place(self) -> Place:
        return self._place

    def write(self, picture: Image.Image) -> Written:
        if self.broken is not None:
            raise ModelError(self.broken)
        colour = nearest_name(colour_of(picture))
        self.written.append(colour)
        return Written(
            self.shorts.get(colour, f"A {colour} wall."),
            self._place,
            self.card if self._place == "card" else 0.0,
            0.01,
        )
