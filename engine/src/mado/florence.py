"""Florence-2 base ft, which writes a caption saying what a picture shows (docs/stack/captions.md):
Microsoft's model (MIT), as onnx-community's ONNX conversion, a 265 MB download from Mado's
`models-4`, in five files that work together.

- The vision encoder reads the picture once into 577 picture tokens (its matrix products in four
  bits), and the encoder reads them with a task's prompt: both on the graphics card when DirectX
  says this process has room for what they keep there (about 850 MB) beside the queue's heaviest
  model, else the processor.
- The token embeddings turn the prompt's and the caption's tokens into vectors, and the merged
  decoder writes the caption a token at a time with its cached keys and values: always on the
  processor (report-4 item 3: on DirectML its cached steps come back as garbage unless the caches
  stay on the card through I/O binding, and the processor is quicker for it anyway).
- It writes the short caption ("What does the image describe?"), shown on a picture's page and
  found by search: the paragraph it can also write found nothing in search that the short caption
  and SigLIP didn't, and would take more than half the time (docs/stack/captions.md).
"""

import threading
import time
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import numpy.typing as npt
from PIL import Image

from mado.core.captions import (
    DECODER_START,
    ENCODED,
    EOS,
    HEAD_DIM,
    HEADS,
    LAYERS,
    PICTURE_TOKENS,
    SHORT,
    SIZE,
    cleaned,
    next_token,
    pixels,
    prompt_input,
)
from mado.core.hardware import Place
from mado.directml import Array, ModelError, Session, Sessions
from mado.tools import Tools

if TYPE_CHECKING:
    from tokenizers import CompiledTokenizer

FLORENCE = "florence-2-base-ft"  # the download (downloads.json)
VISION = "vision-encoder-q4.onnx"
EMBED = "embed-tokens-int8.onnx"
ENCODER = "encoder-int8.onnx"
DECODER = "decoder-merged-int8.onnx"
TOKENIZER = "tokenizer.json"
# Of the processor's, for its parts there: two, as SigLIP reads the library, leaving the rest to
# the owner and the queue (docs/stack/captions.md measures what more would give).
THREADS = 2
_VISION_SIZES = {"batch_size": 1, "height": SIZE, "width": SIZE}
_ENCODER_SIZES = {"batch_size": 1, "encoder_sequence_length": ENCODED}
# The decoder's cached keys and values, in the order it takes and gives them: each layer's own
# (they grow a token a step) and the cross-attention's (made on the first step, then kept).
PASTS = tuple(
    f"past_key_values.{layer}.{kind}.{part}"
    for layer in range(LAYERS)
    for kind in ("decoder", "encoder")
    for part in ("key", "value")
)
_CROSS = frozenset(name for name in PASTS if ".encoder." in name)

type Floats = npt.NDArray[np.float32]
type Ids = npt.NDArray[np.int64]
type Embed = Callable[[Ids], Floats]
type Decode = Callable[[Mapping[str, Array]], list[Array]]


@dataclass(frozen=True)
class Written:
    """What Florence-2 wrote of a picture: its caption, where the picture was read, and how long
    it took on the card (for reading's turns while the queue has it) and in all."""

    short: str
    place: Place
    card: float  # seconds the card was used
    seconds: float


class Florence:
    """Florence-2 base ft, once it's downloaded."""

    def __init__(self, sessions: Sessions, tools: Tools, place: Callable[[], Place]) -> None:
        """`place` says where the vision encoder and encoder run now (the card while it has
        room, mado/ai.py's `edit_place`)."""
        self._sessions = sessions
        self._tools = tools
        self._place = place
        self._tokenizer: CompiledTokenizer | None = None
        self._prompts: dict[str, list[int]] = {}
        self._lock = threading.Lock()

    def folder(self) -> Path | None:
        try:
            return self._tools.folder(FLORENCE)
        except KeyError:  # a list without it
            return None

    def ready(self) -> bool:
        return self.folder() is not None

    def fetch(self) -> None:
        """Starts fetching it, as what needs it asks by itself: not again after a download that
        didn't match the list."""
        with suppress(KeyError):
            self._tools.start(FLORENCE, by_itself=True)

    def get(self) -> None:
        """Starts fetching it as the owner asks (Get it, Try again, turning captions on): even
        after a download that didn't match the list, as their Try again does for any tool."""
        with suppress(KeyError):
            self._tools.start(FLORENCE)

    def vision(self) -> Path | None:
        """The vision encoder's file once it's downloaded: where the picture's read goes by
        whether its session was made on the card already."""
        folder = self.folder()
        return folder / VISION if folder is not None else None

    def place(self) -> Place:
        return self._place()

    def write(self, picture: Image.Image) -> Written:
        """A picture's caption. Raises ModelError while it isn't downloaded, or when it can't
        run."""
        began = time.perf_counter()
        folder = self._needed()
        place = self._place()
        card = 0.0
        vision = self._session(folder / VISION, place, _VISION_SIZES)
        took = time.perf_counter()
        features = _run(vision, {"pixel_values": pixels(picture)})[0]
        if place == "card":
            card += time.perf_counter() - took
        if features.shape[1] != PICTURE_TOKENS:
            raise ModelError("The caption writer read the picture into numbers Mado can't use.")
        embed_session = self._session(folder / EMBED, "processor")
        encoder = self._session(folder / ENCODER, place, _ENCODER_SIZES)
        decoder = self._session(folder / DECODER, "processor")

        def embed(ids: Ids) -> Floats:
            return np.asarray(_run(embed_session, {"input_ids": ids})[0], np.float32)

        def decode(feed: Mapping[str, Array]) -> list[Array]:
            return _run(decoder, feed)

        ids, mask = prompt_input(self._prompt(folder, SHORT))
        joined = np.ascontiguousarray(
            np.concatenate([np.asarray(features, np.float32), embed(ids)], axis=1)
        )
        full = np.concatenate([np.ones((1, PICTURE_TOKENS), np.int64), mask], axis=1)
        took = time.perf_counter()
        states = _run(encoder, {"inputs_embeds": joined, "attention_mask": full})[0]
        if place == "card":
            card += time.perf_counter() - took
        tokens = generate(embed, decode, np.asarray(states, np.float32), full)
        return Written(self._text(folder, tokens), place, card, time.perf_counter() - began)

    def _session(self, file: Path, place: Place, fixed: Mapping[str, int] | None = None) -> Session:
        threads = THREADS if place == "processor" else None
        return self._sessions.get(file, None, place, fixed=fixed, threads=threads)

    def _needed(self) -> Path:
        folder = self.folder()
        if folder is None:
            raise ModelError("Florence-2, which writes captions, isn't downloaded yet.")
        return folder

    def _tokens(self, folder: Path) -> CompiledTokenizer:
        with self._lock:
            if self._tokenizer is None:
                from tokenizers import Tokenizer  # loaded when first needed

                try:  # read, then made ready to use (compiled)
                    self._tokenizer = Tokenizer.from_file(str(folder / TOKENIZER)).compile()
                except Exception as error:  # the package raises its own kinds
                    raise ModelError(
                        f"Mado couldn't read the caption writer's tokens ({error})."
                    ) from error
            return self._tokenizer

    def _prompt(self, folder: Path, task: str) -> list[int]:
        tokenizer = self._tokens(folder)
        with self._lock:
            if task not in self._prompts:
                self._prompts[task] = list(tokenizer.encode(task).ids)  # with <s> and </s>
            return self._prompts[task]

    def _text(self, folder: Path, tokens: list[int]) -> str:
        return cleaned(self._tokens(folder).decode(tokens, skip_special_tokens=False))


def generate(embed: Embed, decode: Decode, states: Floats, mask: Ids) -> list[int]:
    """A caption's tokens from the encoder's states over the picture and prompt: from the
    decoder's start, a token a step through the merged decoder, greedy (mado/core/captions.py's
    `next_token`), till its end. The first step has no caches (`use_cache_branch` false, each
    empty); each step after hands back the decoder's own, a token longer, and the
    cross-attention's as the first step made them."""
    empty = np.zeros((1, HEADS, 0, HEAD_DIM), np.float32)
    tokens = [DECODER_START]
    past: dict[str, Array] | None = None
    while True:
        feed: dict[str, Array] = {
            "inputs_embeds": embed(np.array([[tokens[-1]]], np.int64)),
            "encoder_hidden_states": states,
            "encoder_attention_mask": mask,
            "use_cache_branch": np.array([past is not None]),
        }
        for name in PASTS:
            feed[name] = empty if past is None else past[name]
        found = decode(feed)
        if len(found) != len(PASTS) + 1:
            raise ModelError("The caption writer answered with numbers Mado doesn't know.")
        presents = dict(zip(PASTS, found[1:], strict=True))
        if past is not None:  # the cross-attention's, as the first step made them
            for name in _CROSS:
                presents[name] = past[name]
        past = presents
        chosen = next_token(tokens, np.asarray(found[0])[0, -1])
        tokens.append(chosen)
        if chosen == EOS:
            return tokens


def _run(session: Session, feed: Mapping[str, Array]) -> list[Array]:
    try:
        return session.run(feed)
    except ModelError:
        raise
    except Exception as error:  # ONNX Runtime raises its own kinds, all plain Exceptions
        raise ModelError(f"The caption writer couldn't run ({error}).") from error
