"""Captions: a sentence saying what a picture shows, written on the PC by Florence-2 base ft
(MIT, Microsoft's; docs/stack/captions.md), and how a caption's words help a search find a
picture. Pure: a picture, tokens and the decoder's scores come in; what to feed the model, the
next token and the caption's words go out (mado/florence.py runs the model, mado/captions.py
reads the library and keeps what it wrote).

- The picture: RGB, what's see-through laid on white, squashed to SIZE × SIZE with Pillow's
  bicubic, its colours less ImageNet's mean, over its spread (Florence-2's preprocessor_config).
- The prompt: the task's words, as its tokenizer reads them (`<s>` … `</s>`), padded with `<pad>`
  to PROMPT_TOKENS and those masked, as report-4's chosen set read them, so the encoder has one
  length, pinned on the card.
- The decoder: from DECODER_START, `<s>` forced first, then the likeliest token that doesn't
  repeat three in a row already written (generation_config's no_repeat_ngram_size), the end
  forced at the last of MOST_NEW places, stopping at `</s>` (greedy: beam search read no better
  with the chosen files, and costs a third more; report-4 item 7).
- Search: a search's words that say what's in a picture (the little words left out) are matched
  against the captions' words, stemmed as English is. The owner's own words find a picture
  always, in any language (kept as the words index keeps a picture's words, each Chinese and
  Japanese letter a word of its own); Mado's caption, in English as Florence-2 writes it, only
  for a search in English, raises SigLIP's own score for the picture (as odds), and the picture
  is found when that passes SigLIP's cut, so what SigLIP is sure isn't there stays out, and a
  picture SigLIP hasn't read is never found by Mado's guess alone.
"""

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
import numpy.typing as npt
from PIL import Image

from mado.core.search import BIAS, CUT, SCALE, fts_tokens, index_terms, unspaced, words_of

SIZE = 768  # Florence-2 reads a picture squashed to this square
_MEAN = np.array([0.485, 0.456, 0.406], np.float32)  # preprocessor_config.json, ImageNet's
_STD = np.array([0.229, 0.224, 0.225], np.float32)
# The task's words (preprocessor_config.json's task_prompts_without_inputs): the short caption.
# The detailed caption ("In this image we can see…") names the subject least, and the paragraph
# found nothing in search the short caption and SigLIP didn't (docs/stack/captions.md), so neither
# is written.
SHORT = "What does the image describe?"
BOS, PAD, EOS = 0, 1, 2  # generation_config.json
DECODER_START = 2
LAYERS, HEADS, HEAD_DIM = 6, 12, 64  # the decoder's: its caches are [1, HEADS, t, HEAD_DIM]
PICTURE_TOKENS = 577  # what the vision encoder reads a picture into
PROMPT_TOKENS = 16  # every prompt padded to this many (the longest is 14)
ENCODED = PICTURE_TOKENS + PROMPT_TOKENS  # the encoder's one length
NO_REPEAT = 3  # no three tokens in a row written twice
MOST_NEW = 256  # tokens a caption has at most (the longest paragraph measured had 144)
SMALLEST = 32  # pixels on a picture's shorter side, below which it says too little to read

type Pixels = npt.NDArray[np.float32]
type Ids = npt.NDArray[np.int64]


def pixels(picture: Image.Image) -> Pixels:
    """A picture as the vision encoder takes it: RGB, see-through parts on white, squashed to
    SIZE × SIZE (bicubic), 0 to 1 less ImageNet's mean over its spread, as 1 × 3 × SIZE × SIZE."""
    if picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info:
        backed = Image.new("RGBA", picture.size, (255, 255, 255, 255))
        backed.alpha_composite(picture.convert("RGBA"))
        picture = backed
    squashed = picture.convert("RGB").resize((SIZE, SIZE), Image.Resampling.BICUBIC)
    values = (np.asarray(squashed, np.float32) / 255.0 - _MEAN) / _STD
    return np.ascontiguousarray(values.transpose(2, 0, 1)[None], dtype=np.float32)


def prompt_input(ids: Sequence[int]) -> tuple[Ids, Ids]:
    """A prompt's tokens (with `<s>` and `</s>`, as the tokenizer gives them) padded with `<pad>`
    to PROMPT_TOKENS, and its mask (the padding 0), each 1 × PROMPT_TOKENS."""
    if len(ids) > PROMPT_TOKENS:
        raise ValueError(f"A prompt has at most {PROMPT_TOKENS} tokens, not {len(ids)}.")
    pad = PROMPT_TOKENS - len(ids)
    padded = [*ids, *([PAD] * pad)]
    mask = [1] * len(ids) + [0] * pad
    return np.array([padded], np.int64), np.array([mask], np.int64)


def banned(tokens: Sequence[int], n: int = NO_REPEAT) -> list[int]:
    """The tokens that would write again `n` tokens in a row already written (as
    no_repeat_ngram_size does): those that came after the last n - 1 before."""
    if len(tokens) + 1 < n:
        return []
    last = tuple(tokens[len(tokens) - n + 1 :])
    return [
        tokens[at + n - 1]
        for at in range(len(tokens) - n + 1)
        if tuple(tokens[at : at + n - 1]) == last
    ]


def next_token(tokens: Sequence[int], logits: npt.NDArray[np.floating]) -> int:
    """The decoder's next token, greedy: `<s>` after the start whatever it says, the end at the
    last of MOST_NEW places, else its likeliest that doesn't repeat NO_REPEAT in a row."""
    if len(tokens) == 1:
        return BOS  # forced_bos_token_id
    if len(tokens) >= MOST_NEW:
        return EOS  # forced_eos_token_id, at the last place
    scores = np.asarray(logits, np.float64)
    ban = banned(tokens)
    if ban:
        scores = scores.copy()
        scores[ban] = -np.inf
    return int(np.argmax(scores))


_SPECIALS = re.compile(r"</?s>|<pad>")


def cleaned(decoded: str) -> str:
    """A caption's words as the tokenizer decoded them (its special tokens kept), without them:
    `<s>`, `</s>` and `<pad>` taken out, spaces made single."""
    return " ".join(_SPECIALS.sub(" ", decoded).split())


def readable_size(width: int | None, height: int | None) -> bool:
    """Whether a picture is big enough for a caption: SMALLEST pixels on its shorter side at
    least (an icon squashed up to 768 says nothing). One not read yet is judged by its
    thumbnail."""
    if width is None or height is None:
        return True
    return min(width, height) >= SMALLEST


# Search.

# Words that don't say what's in a picture: left out of what's matched in captions (a search for
# "a photo of a red kite" wants a caption with "red" and "kite").
_LITTLE = frozenset(
    {
        "a", "an", "the", "of", "with", "in", "on", "at", "and", "or", "by", "from", "to", "into",
        "onto", "under", "over", "near", "is", "are", "was", "were", "be", "it", "its", "this",
        "that", "these", "those", "some", "my", "our", "your", "his", "her", "their", "there",
        "picture", "pictures", "photo", "photos", "image", "images", "shot", "shows", "showing",
    }
)  # fmt: skip
type Column = Literal["own", "short"]

# How much a caption that says what was searched for raises SigLIP's score, as odds (added to its
# logit), measured on the made-up library with real captions (docs/stack/captions.md). The
# owner's own words find a picture always. Mado's caption names the subject in 84% of pictures but
# invents something in 17% (a person in 3%): raised by 2 it found the most right pictures with the
# fewest others (from 2 to 4 just as many, more others; from 5, "a person" found pictures of
# none), so it tips a picture SigLIP nearly found, and never one SigLIP is sure isn't it.
OWN = 60.0
SHORT_SAYS = 2.0
_CUT_LOGIT = math.log(CUT / (1.0 - CUT))
_FLOOR = -60.0  # SigLIP's logit for a picture it hasn't read


def search_terms(search: str) -> list[str] | None:
    """The words of a search that say what's in a picture, lower case: the little words and
    punctuation round them left out. None when there's none."""
    found = [each.lower() for each in words_of(search) if each.lower() not in _LITTLE]
    return found or None


def terms_query(terms: Sequence[str], column: Column) -> str:
    """An FTS5 query of the captions' index for every term in one column, each a phrase (its
    quotes doubled), stemmed by the index as it was written."""
    quoted = " AND ".join('"' + term.replace('"', '""') + '"' for term in terms)
    return f"{column} : ({quoted})"


def own_index(text: str) -> str:
    """The owner's own words as the captions' index keeps them, in any language: as the words
    index keeps a picture's words (folded, each Chinese and Japanese letter a word of its own, as
    FTS5 would take a whole run of them for one word)."""
    return index_terms(text)


def own_query(terms: Sequence[str]) -> str | None:
    """An FTS5 query of the owner's own words for every term, in any language: a Chinese or
    Japanese one its letters in a row, any other its words, each stemmed by the index as it was
    written. None when no term has a word in it."""
    wanted: list[str] = []
    for term in terms:
        tokens = fts_tokens(own_index(term))
        if not tokens:
            continue
        if any(unspaced(letter) for letter in term):
            wanted.append('"' + " ".join(tokens) + '"')
        else:
            wanted.extend(f'"{token}"' for token in tokens)
    return f"own : ({' AND '.join(wanted)})" if wanted else None


@dataclass(frozen=True)
class Matched:
    """Where a picture's captions have every word a search names: the owner's own words, Mado's
    caption."""

    own: bool = False
    short: bool = False


def raised(matched: Matched | None) -> float:
    """How much a picture's captions raise SigLIP's logit for a search."""
    if matched is None:
        return 0.0
    if matched.own:
        return OWN
    if matched.short:
        return SHORT_SAYS
    return 0.0


def described_with(
    likeness: Mapping[int, float], matched: Mapping[int, Matched]
) -> list[tuple[int, float]]:
    """The pictures that look like what a search describes, the likeliest first, with how sure
    Mado is: SigLIP's own score from each picture's likeness to the search (its vectors'
    product), raised by its captions where they say it; found past SigLIP's cut. A picture
    SigLIP hasn't read (or SigLIP that isn't here) is found only by the owner's words: Mado's
    guess tips SigLIP's score, and alone would let in what it invents."""
    found: list[tuple[float, int]] = []
    for picture in likeness.keys() | matched.keys():
        alike = likeness.get(picture)
        says = matched.get(picture)
        if alike is None:
            if says is None or not says.own:
                continue
            logit = _CUT_LOGIT + OWN
        else:
            logit = SCALE * alike + BIAS + raised(says)
        if logit >= _CUT_LOGIT:
            found.append((logit, picture))
    found.sort(key=lambda each: (-each[0], each[1]))
    return [(picture, _sigmoid(logit)) for logit, picture in found]


def _sigmoid(logit: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(min(logit, 60.0), _FLOOR)))
