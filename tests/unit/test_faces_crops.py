import pytest

from imagory.faces.crops import crop_rect, crop_relative_path


def test_crop_path_is_sharded_by_hash_under_the_model():
    assert crop_relative_path("m1", "abcdef", 2) == "m1/ab/cd/abcdef-2.jpg"


def test_crop_is_a_square_with_margin_around_the_face():
    assert crop_rect((0.4, 0.4, 0.1, 0.1), 1000, 1000) == (370, 370, 530, 530)


@pytest.mark.parametrize(
    ("box", "expected"),
    [
        ((0.0, 0.0, 0.1, 0.1), (0, 0, 160, 160)),  # pushed in from the top-left corner
        ((0.95, 0.9, 0.05, 0.1), (840, 840, 1000, 1000)),  # and from the bottom-right
        ((0.0, 0.0, 1.0, 1.0), (0, 0, 1000, 1000)),  # never larger than the image
    ],
)
def test_crop_stays_inside_the_image(box, expected):
    assert crop_rect(box, 1000, 1000) == expected


def test_crop_of_a_wide_image_uses_the_shorter_side_at_most():
    left, top, right, bottom = crop_rect((0.0, 0.0, 1.0, 1.0), 400, 100)
    assert (right - left, bottom - top) == (100, 100)
