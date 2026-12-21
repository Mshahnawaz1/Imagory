import numpy as np
import pytest
from imagory_faces import images
from PIL import Image

from tests.imaging import make_image

pytest.importorskip("onnxruntime")  # the helper's own dependencies: uv run --all-packages
from imagory_faces import recognition  # noqa: E402


def test_decode_applies_orientation(tmp_path):
    path = make_image(tmp_path / "turned.jpg", size=(80, 40), orientation=6)  # rotate 90 clockwise
    assert images.decode(path, 1024).size == (40, 80)


def test_decode_shrinks_to_max_edge_and_keeps_proportions(tmp_path):
    path = make_image(tmp_path / "big.jpg", size=(3000, 2000))
    assert images.decode(path, 1000).size == (1000, 667)


def test_decode_never_enlarges(tmp_path):
    path = make_image(tmp_path / "small.png", size=(50, 30))
    assert images.decode(path, 1024).size == (50, 30)


def test_decode_gif_uses_first_frame(tmp_path):
    path = tmp_path / "anim.gif"
    first, second = Image.new("RGB", (20, 20), (255, 0, 0)), Image.new("RGB", (20, 20), (0, 0, 255))
    first.save(path, save_all=True, append_images=[second])
    assert images.decode(path, 1024).getpixel((5, 5))[0] > 200


def test_decode_unreadable_file_raises(tmp_path):
    path = tmp_path / "broken.jpg"
    path.write_bytes(b"not a picture")
    with pytest.raises(OSError):
        images.decode(path, 1024)


def test_nms_keeps_the_best_of_overlapping_boxes():
    boxes = np.array([[0, 0, 10, 10], [1, 1, 10, 10], [50, 50, 10, 10]], dtype=float)
    assert recognition.nms(boxes, np.array([0.8, 0.95, 0.9]), 0.3) == [1, 2]


def test_similarity_transform_recovers_scale_rotation_and_shift():
    angle, scale, shift = 0.3, 2.0, np.array([10.0, -5.0])
    rotation = scale * np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    src = recognition.TEMPLATE
    matrix = recognition.similarity_transform(src, src @ rotation.T + shift)
    np.testing.assert_allclose(matrix[:, :2], rotation, atol=1e-9)
    np.testing.assert_allclose(matrix[:, 2], shift, atol=1e-9)


def test_align_with_template_landmarks_returns_the_image_itself():
    """Landmarks already on the template mean no movement; the half-pixel fix keeps pixels put."""
    gradient = np.add.outer(np.arange(112), np.arange(112) * 2).astype(np.uint8)
    image = Image.fromarray(np.dstack([gradient] * 3))
    aligned = recognition.align(image, recognition.TEMPLATE)
    assert np.abs(aligned.astype(int) - np.asarray(image).astype(int)).max() <= 1


def test_align_follows_a_shifted_face():
    image = Image.new("RGB", (200, 200))
    image.paste((255, 255, 255), (60, 40, 160, 140))
    aligned = recognition.align(image, recognition.TEMPLATE + (60, 40))
    assert aligned[10:100, 10:100].mean() > 250  # the white square sits where the face was
