"""Captions: a picture as Florence-2 takes it, the prompt's tokens, the decoder's next token (the
first forced, no three words repeated, the last place an end), the caption's words cleaned, and
how a caption's words help a search find a picture: the owner's always, Mado's only beside
SigLIP's own score, so a search for what isn't there finds nothing."""

import math

import numpy as np
import pytest
from PIL import Image

from mado.core.captions import (
    BOS,
    EOS,
    MOST_NEW,
    PAD,
    PROMPT_TOKENS,
    SIZE,
    Matched,
    banned,
    cleaned,
    described_with,
    next_token,
    own_query,
    pixels,
    prompt_input,
    readable_size,
    search_terms,
    terms_query,
)
from mado.core.search import BIAS, CUT, SCALE, likeness_for


def test_a_picture_is_squashed_to_768_on_white_less_imagenets_mean():
    picture = Image.new("RGBA", (300, 120), (0, 0, 0, 0))  # all see-through: white
    values = pixels(picture)
    assert values.shape == (1, 3, SIZE, SIZE)
    assert values.dtype == np.float32
    white = (1.0 - np.array([0.485, 0.456, 0.406])) / np.array([0.229, 0.224, 0.225])
    assert np.allclose(values[0, :, 10, 10], white, atol=1e-5)

    red = pixels(Image.new("RGB", (40, 900), (255, 0, 0)))
    expected = (np.array([1.0, 0.0, 0.0]) - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
    assert np.allclose(red[0, :, 400, 400], expected, atol=1e-5)


def test_a_grey_picture_is_read_in_colour():
    values = pixels(Image.new("L", (64, 64), 128))
    assert values.shape == (1, 3, SIZE, SIZE)
    assert np.allclose(values[0, 0, 0, 0] * 0.229 + 0.485, 128 / 255, atol=1e-5)


def test_the_prompt_is_padded_to_sixteen_tokens_the_padding_masked():
    ids, mask = prompt_input([0, 2264, 473, 5, 2274, 6190, 116, 2])
    assert ids.shape == mask.shape == (1, PROMPT_TOKENS)
    assert ids.dtype == mask.dtype == np.int64
    assert ids[0, :8].tolist() == [0, 2264, 473, 5, 2274, 6190, 116, 2]
    assert set(ids[0, 8:].tolist()) == {PAD}
    assert mask[0].tolist() == [1] * 8 + [0] * 8


def test_a_prompt_longer_than_sixteen_tokens_is_refused():
    with pytest.raises(ValueError, match="16"):
        prompt_input(list(range(17)))


def test_no_three_tokens_repeat():
    assert banned([2, 0, 5, 6, 7, 5, 6]) == [7]  # "5 6 7" came before: 7 would repeat it
    assert banned([2, 0, 5, 6, 5, 6]) == [5]
    assert banned([2, 0]) == []
    assert banned([2, 0, 5, 5]) == []  # "5 5 5" isn't there yet
    assert banned([2, 0, 5, 5, 5]) == [5]


def test_the_first_token_is_forced_then_the_likeliest_then_the_end_at_the_last_place():
    logits = np.zeros(10)
    logits[7] = 5.0
    assert next_token([2], logits) == BOS  # whatever the decoder says
    assert next_token([2, 0], logits) == 7
    assert next_token([2, 0, *([3] * (MOST_NEW - 2))], logits) == EOS  # the last place


def test_a_token_that_would_repeat_three_is_never_chosen():
    logits = np.zeros(10)
    logits[7] = 9.0
    logits[4] = 1.0
    assert next_token([2, 0, 5, 6, 7, 5, 6], logits) == 4  # 7 would make "5 6 7" again


def test_the_caption_is_its_words_without_the_tokens_round_them():
    assert cleaned("</s><s>A red kite flying in the sky.</s>") == "A red kite flying in the sky."
    assert cleaned("<s>  A boat   on the\nwater. <pad><pad>") == "A boat on the water."
    assert cleaned("</s></s>") == ""


def test_a_picture_too_small_to_say_what_it_shows():
    assert readable_size(32, 32)
    assert not readable_size(31, 400)
    assert not readable_size(400, 20)
    assert readable_size(None, None)  # not read yet: its thumbnail says


# A search's words in captions.


def test_a_searchs_caption_words_leave_out_the_little_ones():
    assert search_terms("a red kite in the sky") == ["red", "kite", "sky"]
    assert search_terms("A photo of the RED kite!") == ["red", "kite"]
    assert search_terms("a picture of a") is None  # nothing that says what's in it
    assert search_terms("café") == ["café"]


def test_a_searchs_caption_words_become_a_query_of_one_column():
    assert terms_query(["red", "kite"], "short") == 'short : ("red" AND "kite")'
    assert terms_query(["it's"], "own") == 'own : ("it\'s")'
    assert terms_query(['say "hi"'], "short") == 'short : ("say ""hi""")'


def test_the_owners_words_are_searched_in_any_language():
    assert own_query(["red", "kite"]) == 'own : ("red" AND "kite")'
    assert own_query(["夕日"]) == 'own : ("夕 日")'  # its letters in a row, as they're kept
    assert own_query(["mémé", "l'été"]) == 'own : ("meme" AND "l" AND "ete")'
    assert own_query(['"', "!"]) is None  # nothing to look for


def likeness_at(score: float) -> float:
    return likeness_for(score)


def test_siglip_alone_finds_as_it_did():
    likeness = {1: likeness_at(0.5), 2: likeness_at(0.009), 3: likeness_at(0.02)}
    found = described_with(likeness, {})
    assert [each for each, _score in found] == [1, 3]
    assert found[0][1] == pytest.approx(0.5, abs=1e-4)


def test_mados_caption_tips_a_picture_siglip_nearly_found_past_the_cut():
    near = {1: likeness_at(0.003), 2: likeness_at(0.5)}  # SigLIP near the cut, and sure
    found = described_with(near, {1: Matched(short=True)})
    assert [each for each, _score in found] == [2, 1]  # in, after what SigLIP is sure of
    assert described_with(near, {}) == [(2, pytest.approx(0.5, abs=1e-4))]  # SigLIP alone: not


def test_mados_caption_doesnt_outvote_a_siglip_sure_it_isnt():
    far = {1: likeness_for(1e-4)}  # a caption that invents what isn't there stays out
    assert described_with(far, {1: Matched(short=True)}) == []


def test_the_owners_own_words_always_find_it():
    far = {1: likeness_for(1e-9)}
    assert [each for each, _ in described_with(far, {1: Matched(own=True)})] == [1]


def test_only_the_owners_words_find_a_picture_siglip_hasnt_read():
    found = described_with({}, {4: Matched(short=True), 5: Matched(own=True)})
    assert [each for each, _ in found] == [5]  # Mado's guess needs SigLIP beside it


def test_scores_stay_siglips_where_no_caption_says_it():
    likeness = {1: likeness_at(0.7)}
    [(_one, score)] = described_with(likeness, {})
    logit = SCALE * likeness[1] + BIAS
    assert score == pytest.approx(1 / (1 + math.exp(-logit)), abs=1e-6)
    assert score >= CUT
