"""Florence-2's generation loop with a stand-in decoder (its caches handed back as the merged
decoder needs them: none on the first step, the decoder's own a token longer each step after,
the cross-attention's as the first step made them; the first token forced, the end at the last
place), and the real model on made-up scenes drawn by code, where MADO_FLORENCE_2_BASE_FT_DIR
names a copy on the PC (265 MB is too much to fetch for every run)."""

import math
import os
from collections.abc import Mapping
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from mado.config import DataPaths
from mado.core.captions import BOS, DECODER_START, ENCODED, EOS, MOST_NEW
from mado.directml import Array, ModelError, Sessions
from mado.florence import FLORENCE, PASTS, Florence, generate
from mado.previews import Previews, Source, version
from mado.tools import Tools

VOCABULARY = 64


def embed(ids: np.ndarray) -> np.ndarray:
    return np.full((1, ids.shape[1], 768), float(ids[0, 0]), np.float32)


class Decoder:
    """A merged decoder that says a script of tokens, checking what it's handed each step."""

    def __init__(self, script: list[int]) -> None:
        self.script = script
        self.steps = 0
        self.first_cross: dict[str, Array] = {}

    def __call__(self, feed: Mapping[str, Array]) -> list[Array]:
        step = self.steps
        self.steps += 1
        cached = bool(feed["use_cache_branch"][0])
        assert cached == (step > 0)
        assert feed["inputs_embeds"].shape == (1, 1, 768)
        for name in PASTS:
            past = feed[name]
            if step == 0:
                assert past.shape == (1, 12, 0, 64)
            elif ".encoder." in name:
                assert past is self.first_cross[name]  # kept as the first step made it
            else:
                assert past.shape == (1, 12, step, 64)  # the decoder's own, a token a step
        logits = np.zeros((1, 1, VOCABULARY), np.float32)
        logits[0, 0, self.script[min(step, len(self.script) - 1)]] = 10.0
        presents: list[Array] = []
        for name in PASTS:
            if ".encoder." in name:
                made = np.full((1, 12, ENCODED, 64), float(step), np.float32)
                if step == 0:
                    self.first_cross[name] = made
                presents.append(made)  # the cached branch hands back its own: never used
            else:
                presents.append(np.zeros((1, 12, step + 1, 64), np.float32))
        return [logits, *presents]


def test_a_caption_is_written_a_token_a_step_with_the_caches_handed_back():
    decoder = Decoder([9, 11, 12, 13, EOS])  # the first is forced to <s> whatever it says
    states = np.zeros((1, ENCODED, 768), np.float32)
    mask = np.ones((1, ENCODED), np.int64)

    tokens = generate(embed, decoder, states, mask)

    assert tokens == [DECODER_START, BOS, 11, 12, 13, EOS]
    assert decoder.steps == 5


def test_a_caption_ends_at_the_last_place_whatever_the_decoder_says():
    script = [3 + (step % 50) for step in range(400)]  # never the end, never three repeated
    decoder = Decoder(script)

    tokens = generate(
        embed, decoder, np.zeros((1, ENCODED, 768), np.float32), np.ones((1, ENCODED), np.int64)
    )

    assert len(tokens) == MOST_NEW + 1
    assert tokens[-1] == EOS
    assert decoder.steps == MOST_NEW


def test_a_decoder_answering_otherwise_is_an_error_that_says_so():
    def odd(_feed: Mapping[str, Array]) -> list[Array]:
        return [np.zeros((1, 1, VOCABULARY), np.float32)]

    with pytest.raises(ModelError, match="doesn't know"):
        generate(
            embed, odd, np.zeros((1, ENCODED, 768), np.float32), np.ones((1, ENCODED), np.int64)
        )


def test_florence_says_while_it_isnt_downloaded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("MADO_FLORENCE_2_BASE_FT_DIR", raising=False)
    florence = Florence(Sessions(), Tools(DataPaths(tmp_path)), lambda: "processor")
    assert not florence.ready()
    with pytest.raises(ModelError, match="isn't downloaded"):
        florence.write(Image.new("RGB", (64, 64)))


# The real model, where a copy is on the PC.


def kite(size: tuple[int, int] = (800, 600)) -> Image.Image:
    """A made-up scene: a red kite in a blue sky over a green field (report-4's kite, drawn by
    code)."""
    width, height = size
    rows = np.linspace(0, 1, height)[:, None, None]
    top, bottom = np.array((90, 150, 230), float), np.array((190, 220, 250), float)
    sky = top + (bottom - top) * rows
    picture = Image.fromarray(np.broadcast_to(sky, (height, width, 3)).astype(np.uint8))
    pen = ImageDraw.Draw(picture)
    ground = int(height * 0.82)
    pen.rectangle([0, ground, width, height], fill=(110, 170, 80))
    x, y, side = width * 0.5, height * 0.32, min(width, height) * 0.13
    pen.polygon(
        [(x, y - side), (x + side * 0.7, y), (x, y + side * 1.2), (x - side * 0.7, y)],
        fill=(240, 60, 50),
    )
    pen.polygon([(x, y - side), (x + side * 0.7, y), (x, y)], fill=(250, 200, 40))
    pen.polygon([(x, y + side * 1.2), (x - side * 0.7, y), (x, y)], fill=(250, 200, 40))
    tail = [(x + math.sin(t / 2.0) * 18, y + side * 1.2 + t * 12) for t in range(14)]
    pen.line(tail, fill=(60, 60, 60), width=2)
    pen.line([(x, y + side * 0.2), (width * 0.15, ground)], fill=(80, 80, 80), width=1)
    return picture


def _tools() -> Tools:
    folder = os.environ.get("MADO_FLORENCE_2_BASE_FT_DIR")
    if not folder or not Path(folder).is_dir():
        pytest.skip("MADO_FLORENCE_2_BASE_FT_DIR doesn't name a copy of Florence-2 on this PC")
    tools = Tools(DataPaths(Path(folder).parent / "data"))
    assert tools.folder(FLORENCE) == Path(folder)
    return tools


@pytest.fixture(scope="module")
def real() -> Florence:
    return Florence(Sessions(), _tools(), lambda: "processor")


@pytest.fixture(scope="module")
def on_card() -> Florence:
    """Florence-2 with its vision encoder and encoder on the card, at their pinned sizes, where
    this PC's card runs DirectML."""
    tools = _tools()
    import onnxruntime as ort

    if "DmlExecutionProvider" not in ort.get_available_providers():
        pytest.skip("This PC has no DirectML to run Florence-2 on a card")
    return Florence(Sessions(), tools, lambda: "card")


def scan_thumbnail(picture: Image.Image, folder: Path) -> Image.Image:
    """The picture as the scan's thumbnail has it, made by Mado's own previews (512 pixels on its
    longer side, WebP at quality 80): what captions read."""
    path = folder / "Kite.png"
    picture.save(path)
    stat = path.stat()
    source = Source(1, path, "picture", "PNG", version(stat.st_mtime_ns, stat.st_size))
    with Image.open(Previews(DataPaths(folder / "data"), lambda: None).thumbnail(source)) as made:
        made.load()
        return made.copy()


def test_the_real_model_says_what_a_made_up_scene_shows(real: Florence):
    written = real.write(kite())

    assert "kite" in written.short.lower()
    assert written.place == "processor"
    assert written.short[0].isupper()
    assert written.short.endswith(".")


def test_the_real_model_reads_the_scans_thumbnail_as_the_picture(real: Florence, tmp_path: Path):
    whole = real.write(kite((1600, 1200)))
    thumbnail = scan_thumbnail(kite((1600, 1200)), tmp_path)
    assert max(thumbnail.size) == 512

    small = real.write(thumbnail)

    assert "kite" in whole.short.lower()
    assert "kite" in small.short.lower()


def test_the_real_model_runs_on_the_card_and_names_the_kite_as_the_processor_does(
    on_card: Florence, real: Florence, tmp_path: Path
):
    thumbnail = scan_thumbnail(kite(), tmp_path)

    card = on_card.write(thumbnail)
    processor = real.write(thumbnail)

    assert card.place == "card"
    assert card.card > 0
    assert "kite" in card.short.lower()
    assert "kite" in processor.short.lower()
