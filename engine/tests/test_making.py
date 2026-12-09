"""Making pictures: what a job in the queue may use of what Mado downloads, read from its
recipe alone, so a model it may need is never taken off the PC under it."""

from mado.making import may_use

PART = {"clicks": [{"x": 0.5, "y": 0.5}]}  # a part picked with one click
STROKE = {"points": [[0.1, 0.1], [0.2, 0.2]], "size": 0.05}  # a line painted with the brush


def test_a_recipe_with_nothing_to_make_uses_no_download():
    assert may_use({}) == set()
    assert may_use({"size": {"size": "tv-4k", "kind": "drawing", "quality": "best"}}) == set()


def test_making_a_photo_bigger_may_use_best_and_extending_its_edges_lama():
    assert may_use({"size": {"size": "tv-4k"}}) == {"realesrgan-x4plus"}  # Best, where it starts
    assert may_use({"size": {"size": "tv-4k", "quality": "fast"}}) == set()
    assert may_use({"size": {"size": "tv-4k", "quality": "fast", "shape": "extend"}}) == {"lama"}
    # Mado 0.1 kept the size step flat.
    assert may_use({"size": "tv-4k", "kind": "photo", "quality": "best"}) == {"realesrgan-x4plus"}


def test_edits_use_what_picks_erases_and_cuts_out():
    picked = {"kind": "erase", "quality": "fast", "parts": [PART]}
    painted = {"kind": "erase", "quality": "best", "strokes": [STROKE]}

    assert may_use({"edit": {"edits": [picked, painted]}}) == {
        "sam2.1-hiera-tiny",
        "mi-gan",
        "lama",
    }
    assert may_use({"edit": {"edits": [{"kind": "subject"}]}}) == {"birefnet-lite"}  # Best or Fast
    assert may_use({"edit": {"edits": [{"kind": "subject", "quality": "fast"}]}}) == set()


def test_fixes_restoring_depth_painting_and_a_look_on_a_part_use_their_models():
    assert may_use({"fix": {"noise": {"strength": 0.5}}}) == {"scunet"}
    assert may_use({"fix": {"jpeg": {"strength": 0.5}}}) == {"scunet", "fbcnn"}  # Fast or Best
    assert may_use({"fix": {"blur": {"strength": 0.5}}}) == {"nafnet"}
    assert may_use({"restore": {"colour": {"strength": 0.8}}}) == {"ddcolor-tiny"}
    assert may_use({"restore": {"scratches": {"strokes": [STROKE]}}}) == {
        "oldphoto-scratch-detector",
        "lama",
    }
    assert may_use({"depth": {"fog": {"density": 0.5}}}) == {"depth-anything-v2-small"}
    assert may_use({"depth": {"portrait": {"quality": "fast"}}}) == {"depth-anything-v2-small"}
    assert may_use({"depth": {"portrait": {}}}) == {"depth-anything-v2-small", "birefnet-lite"}
    assert may_use({"paint": {"style": "hokusai"}}) == {"style-hokusai-great-wave"}
    assert may_use({"paint": {"style": "yours-3"}}) == {"microast"}  # one of the owner's
    assert may_use({"paint": {"style": "picture", "code": "..."}}) == {"microast"}
    assert may_use({"paint": {"style": "pencil"}}) == set()  # classic: drawn by code
    assert may_use({"look": {"look": "warm", "parts": [PART]}}) == {"sam2.1-hiera-tiny"}


def test_a_step_mado_cant_read_uses_nothing():
    assert may_use({"edit": "not an edit", "fix": [1, 2], "depth": 3, "restore": "x"}) == set()
