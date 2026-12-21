"""Where the viewer draws a face box: image fractions to widget points, at fit and zoomed."""

import pytest

from imagory.ui.viewer import face_rect, image_rect


def test_a_fitted_image_is_centred():
    assert image_rect((400, 200), (800, 600), 2.0, (0, 0)) == (0, 100, 800, 400)


def test_zoom_and_pan_move_the_image_rect():
    # 4x zoom of the same fit, panned 100 points right and 50 up.
    assert image_rect((400, 200), (800, 600), 8.0, (100, -50)) == (-1100, -550, 3200, 1600)


@pytest.mark.parametrize(
    ("image", "expected"),
    [
        ((0, 100, 800, 400), (80, 180, 160, 80)),  # fit
        ((-1100, -550, 3200, 1600), (-780, -230, 640, 320)),  # zoomed and panned
    ],
)
def test_face_boxes_follow_the_image(image, expected):
    assert face_rect((0.1, 0.2, 0.2, 0.2), image) == pytest.approx(expected)


def test_the_whole_image_box_is_the_image_rect():
    assert face_rect((0, 0, 1, 1), (5, 6, 70, 80)) == (5, 6, 70, 80)
