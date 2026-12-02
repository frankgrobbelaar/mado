"""Faces in a picture, the pure half: YuNet's input and its answer decoded, overlapping finds taken
as one, a picture looked at twice and the finds joined, a face laid onto SFace's template by its
five points, SFace's input, which faces can be read, and the small square a face is shown in."""

import math

import numpy as np
import pytest
from PIL import Image, ImageDraw

from mado.core.faces import (
    CROP,
    SCORE,
    TEMPLATE,
    Found,
    aligned,
    crop_box,
    decoded,
    detector_input,
    joined,
    looks,
    padded,
    readable,
    recogniser_input,
    similarity,
    suppressed,
    unit,
)


def outputs(height: int, width: int) -> dict[str, np.ndarray]:
    """YuNet's twelve answers for a padded picture, every cell sure of nothing."""
    made: dict[str, np.ndarray] = {}
    for stride in (8, 16, 32):
        cells = (height // stride) * (width // stride)
        made[f"cls_{stride}"] = np.zeros((1, cells, 1), np.float32)
        made[f"obj_{stride}"] = np.zeros((1, cells, 1), np.float32)
        made[f"bbox_{stride}"] = np.zeros((1, cells, 4), np.float32)
        made[f"kps_{stride}"] = np.zeros((1, cells, 10), np.float32)
    return made


def test_a_picture_goes_to_yunet_blue_green_red_padded_with_black_to_multiples_of_32():
    rgb = np.zeros((50, 70, 3), np.uint8)
    rgb[..., 0] = 200  # red
    rgb[..., 2] = 10  # blue
    found = detector_input(rgb)
    assert found.shape == (1, 3, 64, 96)
    assert found.dtype == np.float32
    assert found[0, 0, 0, 0] == 10  # blue first
    assert found[0, 2, 0, 0] == 200  # red last
    assert found[0, :, 50:, :].max() == 0  # the bottom padded black
    assert found[0, :, :, 70:].max() == 0  # and the right
    assert padded(64, 96) == (64, 96)
    assert padded(1, 33) == (32, 64)


def test_a_cell_sure_of_a_face_is_decoded_into_its_box_points_and_score():
    found = outputs(64, 64)
    at = 1 * 4 + 2  # stride 16: row 1, column 2 of a 4 x 4 grid
    found["cls_16"][0, at, 0] = 0.95
    found["obj_16"][0, at, 0] = 0.95
    found["bbox_16"][0, at] = [0.5, 0.5, math.log(2), math.log(3)]
    found["kps_16"][0, at] = [0.1, 0.2, 0.9, 0.2, 0.5, 0.6, 0.2, 0.9, 0.8, 0.9]
    faces = decoded(found, 64, 64)
    assert faces.shape == (1, 15)
    x, y, w, h = faces[0, :4]
    assert (x, y, w, h) == pytest.approx((40 - 16, 24 - 24, 32, 48))
    assert faces[0, 4:6] == pytest.approx(((2 + 0.1) * 16, (1 + 0.2) * 16))  # the right eye
    assert faces[0, 12:14] == pytest.approx(((2 + 0.8) * 16, (1 + 0.9) * 16))  # mouth's left
    assert faces[0, 14] == pytest.approx(0.95)


def test_the_score_is_the_root_of_both_scores_each_held_to_one_and_kept_from_09():
    found = outputs(32, 32)
    found["cls_8"][0, 0, 0] = 1.4  # held to 1
    found["obj_8"][0, 0, 0] = 0.81  # so the root of 0.81: 0.9, kept
    found["cls_8"][0, 5, 0] = 0.95
    found["obj_8"][0, 5, 0] = 0.80  # 0.872: left out
    faces = decoded(found, 32, 32)
    assert len(faces) == 1
    assert faces[0, 14] == pytest.approx(0.9)
    assert len(decoded(found, 32, 32, 0.85)) == 2


def test_a_grid_that_doesnt_fit_the_picture_is_refused():
    with pytest.raises(ValueError, match="YuNet"):
        decoded(outputs(64, 64), 64, 96)


def test_boxes_overlapping_by_more_than_03_are_one_face_the_surest_kept():
    boxes = np.array([[0, 0, 10, 10], [1, 0, 10, 10], [50, 50, 10, 10]], np.float32)
    scores = np.array([0.91, 0.97, 0.95], np.float32)
    assert list(suppressed(boxes, scores)) == [1, 2]


def test_an_overlap_of_exactly_the_bar_keeps_both_as_opencv_does():
    # Two 10 x 10 boxes sharing 30 of their 170 pixels (0.18) are two faces; sharing 60 of 140
    # (0.43), one.
    boxes = np.array([[0, 0, 10, 10], [7, 0, 10, 10]], np.float32)
    assert len(suppressed(boxes, np.array([0.9, 0.95], np.float32))) == 2
    boxes = np.array([[0, 0, 10, 10], [4, 0, 10, 10]], np.float32)
    assert len(suppressed(boxes, np.array([0.9, 0.95], np.float32))) == 1


def test_boxes_are_compared_in_whole_pixels():
    # 0.9 of a pixel apart on the left: as whole pixels they're the same box.
    boxes = np.array([[10.9, 0, 10, 10], [10.0, 0, 10, 10]], np.float32)
    assert len(suppressed(boxes, np.array([0.9, 0.95], np.float32))) == 1


def test_a_photo_is_looked_at_with_its_longer_side_at_1280_and_at_320_never_made_bigger():
    assert looks(4000, 3000) == [(0.32, (1280, 960)), (0.08, (320, 240))]
    assert looks(3000, 4000)[0] == (0.32, (960, 1280))
    assert looks(800, 600) == [(1.0, (800, 600)), (0.4, (320, 240))]
    assert looks(200, 100) == [(1.0, (200, 100))]  # once is enough


def test_the_same_face_found_at_both_sizes_is_one_in_the_pictures_own_pixels():
    big = np.array([[640, 320, 128, 160, *[700.0] * 10, 0.95]], np.float32)  # at 1280 (scale .32)
    small = np.array([[160, 80, 32, 40, *[175.0] * 10, 0.93]], np.float32)  # at 320 (scale .08)
    faces = joined([(big, 0.32), (small, 0.08)])
    assert len(faces) == 1
    assert faces[0].box == pytest.approx((2000, 1000, 400, 500))
    assert faces[0].points[0] == pytest.approx((2187.5, 2187.5))
    assert faces[0].score == pytest.approx(0.95)


def test_nothing_found_is_no_faces():
    assert joined([]) == []
    assert joined([(np.zeros((0, 15), np.float32), 1.0)]) == []


def turned_onto(template: np.ndarray, angle: float, scale: float, shift: tuple[float, float]):
    """The template's points turned, scaled and moved, as a face's points in a picture."""
    c, s = math.cos(angle), math.sin(angle)
    rotation = np.array([[c, -s], [s, c]])
    return (template @ rotation.T) * scale + np.array(shift)


def test_the_similarity_lays_a_faces_points_on_the_template_exactly():
    points = turned_onto(TEMPLATE, 0.3, 2.5, (400, 220))
    matrix = similarity(points)
    laid = points @ matrix[:, :2].T + matrix[:, 2]
    assert laid == pytest.approx(TEMPLATE, abs=1e-6)
    assert math.hypot(matrix[0, 0], matrix[0, 1]) == pytest.approx(1 / 2.5)


def test_a_mirrored_face_is_laid_on_by_a_turn_never_a_mirror():
    points = TEMPLATE.copy()
    points[:, 0] = 112 - points[:, 0]  # right and left swapped
    matrix = similarity(points)
    assert np.linalg.det(matrix[:, :2]) > 0


def marked(size: tuple[int, int], points: np.ndarray, radius: float) -> Image.Image:
    """A grey picture with a dot of its own colour at each of five points."""
    picture = Image.new("RGB", size, (90, 90, 90))
    pen = ImageDraw.Draw(picture)
    for (x, y), colour in zip(points, COLOURS, strict=True):
        pen.ellipse([x - radius, y - radius, x + radius, y + radius], fill=colour)
    return picture


COLOURS = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (255, 0, 255)]


@pytest.mark.parametrize(("scale", "radius"), [(1.6, 5.0), (9.0, 26.0)])
def test_a_face_is_laid_onto_the_112_square_with_its_points_on_the_templates(
    scale: float, radius: float
):
    # Each point's dot lands where the template has it, at a size (9 times) that's first made
    # smaller smoothly, and at one that isn't.
    points = turned_onto(TEMPLATE, -0.2, scale, (300, 260))
    picture = marked((1600, 1400), points, radius)
    face = aligned(picture, points)
    assert face.size == (CROP, CROP)
    pixels = np.asarray(face, np.int32)
    for (x, y), colour in zip(TEMPLATE, COLOURS, strict=True):
        assert pixels[round(y), round(x)] == pytest.approx(colour, abs=40)


def test_a_face_at_the_edge_is_laid_on_with_black_where_the_picture_ends():
    points = turned_onto(TEMPLATE, 0.0, 1.0, (-30, 0))
    face = aligned(marked((200, 200), points, 3.0), points)
    assert np.asarray(face)[60, 2].tolist() == [0, 0, 0]


def test_sface_takes_a_face_red_green_blue_0_to_255_as_they_are():
    face = Image.new("RGB", (CROP, CROP), (200, 100, 7))
    found = recogniser_input(face)
    assert found.shape == (1, 3, 112, 112)
    assert found.dtype == np.float32
    assert found[0, :, 5, 5].tolist() == [200, 100, 7]


def test_numbers_are_made_one_long():
    assert np.linalg.norm(unit(np.array([3.0, 4.0], np.float32))) == pytest.approx(1)
    assert unit(np.zeros(4, np.float32)).tolist() == [0, 0, 0, 0]


def face(
    points: list[tuple[float, float]],
    box: tuple[float, float, float, float] = (0.0, 0.0, 100.0, 100.0),
) -> Found:
    return Found(box, tuple(points), 0.95)


FRONT = [(30.0, 40.0), (70.0, 40.0), (50.0, 60.0), (35.0, 80.0), (65.0, 80.0)]


def test_a_face_square_on_well_inside_the_picture_can_be_read():
    assert readable(face(FRONT), 200, 200) == "ok"


def test_a_face_with_its_eyes_under_16_pixels_apart_is_too_small():
    small = [(x / 3, y / 3) for x, y in FRONT]
    assert readable(face(small, (0, 0, 33, 33)), 200, 200) == "small"


def test_a_face_cut_off_by_the_pictures_edge_cant_be_read():
    assert readable(face(FRONT, (-60, 0, 100, 100)), 200, 200) == "edge"
    outside = [(x - 40, y) for x, y in FRONT]  # its right eye outside the picture
    assert readable(face(outside, (-40, 0, 100, 100)), 200, 200) == "edge"


def test_a_face_turned_well_away_cant_be_read():
    turned = [(30.0, 40.0), (70.0, 40.0), (70.0, 60.0), (40.0, 80.0), (70.0, 80.0)]
    assert readable(face(turned), 200, 200) == "turned"
    slightly = [(30.0, 40.0), (70.0, 40.0), (58.0, 60.0), (37.0, 80.0), (67.0, 80.0)]
    assert readable(face(slightly), 200, 200) == "ok"


def test_a_face_is_shown_in_a_square_round_it_inside_the_picture():
    assert crop_box((100, 100, 50, 60), 1000, 800) == (77, 82, 173, 178)
    assert crop_box((0, 0, 50, 60), 1000, 800) == (0, 0, 96, 96)  # moved in from the corner
    assert crop_box((0, 0, 900, 900), 1000, 800) == (50, 0, 850, 800)  # no bigger than it


def test_the_score_kept_is_opencv_zoos():
    assert SCORE == 0.9
