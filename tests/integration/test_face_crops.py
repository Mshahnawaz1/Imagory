"""Face crops regenerated in the app from the photo (docs/face-recognition.md, image handling)."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from PIL import Image

from imagory import paths
from imagory.faces.crops import CROP_SIZE, crop_relative_path
from imagory.thumbs import ensure_face_crop
from tests.fs_snapshot import assert_unchanged, snapshot

MODEL = "yunet-2023mar+sface-2021dec"
HASH = "0123456789abcdef0123456789abcdef"
BLUE = (0, 0, 255)
RED = (255, 0, 0)
# Face box in fractions of the oriented photo: x, y, w, h.
BOX = (0.4, 0.25, 0.2, 0.5)


def _photo_with_red_box(path: Path, *, orientation: int | None = None) -> Path:
    """A 300x200 photo, blue except for a red rectangle exactly at BOX (oriented coordinates).

    With ``orientation`` 6 the file stores the pixels rotated, as a camera does, and the EXIF
    tag says how to turn them back; the red box then only shows once orientation is applied.
    """
    displayed = Image.new("RGB", (300, 200), BLUE)
    x, y, w, h = BOX
    displayed.paste(
        RED, (round(x * 300), round(y * 200), round((x + w) * 300), round((y + h) * 200))
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    if orientation is None:
        displayed.save(path, "PNG")
        return path
    stored = displayed.transpose(Image.Transpose.ROTATE_90)
    exif = Image.Exif()
    exif[0x0112] = orientation
    stored.save(path, "PNG", exif=exif.tobytes())
    return path


def _crop_path(root: Path) -> Path:
    return paths.face_crops_dir(root) / crop_relative_path(MODEL, HASH, 0)


def test_regenerated_crop_is_square_and_shows_the_box(tmp_path):
    root = tmp_path / "library"
    photos = tmp_path / "photos"
    photo = _photo_with_red_box(photos / "trip.png")
    before = snapshot(photos)

    crop = ensure_face_crop(root, MODEL, HASH, 0, photo, BOX)

    assert crop == _crop_path(root)
    assert crop.is_relative_to(paths.face_crops_dir(root))
    with Image.open(crop) as img:
        assert img.size == (CROP_SIZE, CROP_SIZE)
        centre = img.convert("RGB").getpixel((CROP_SIZE // 2, CROP_SIZE // 2))
        corner = img.convert("RGB").getpixel((0, 0))
    assert centre[0] > 200 and centre[1] < 60 and centre[2] < 60  # red
    assert corner[2] > 200 and corner[0] < 60  # outside the box: blue
    assert_unchanged(photos, before)


def test_crop_follows_exif_orientation(tmp_path):
    root = tmp_path / "library"
    photo = _photo_with_red_box(tmp_path / "photos" / "rotated.png", orientation=6)

    crop = ensure_face_crop(root, MODEL, HASH, 0, photo, BOX)

    with Image.open(crop) as img:
        centre = img.convert("RGB").getpixel((CROP_SIZE // 2, CROP_SIZE // 2))
    assert centre[0] > 200 and centre[1] < 60 and centre[2] < 60


def test_existing_crop_is_returned_without_reading_the_photo(tmp_path):
    root = tmp_path / "library"
    crop = ensure_face_crop(root, MODEL, HASH, 0, _photo_with_red_box(tmp_path / "a.png"), BOX)
    os.utime(crop, ns=(1_000_000_000, 1_000_000_000))
    before = crop.stat()

    again = ensure_face_crop(root, MODEL, HASH, 0, tmp_path / "missing.png", BOX)

    assert again == crop
    assert crop.stat().st_mtime_ns == before.st_mtime_ns
    assert crop.stat().st_size == before.st_size


def test_unreadable_photo_gives_none_and_logs(tmp_path, caplog):
    root = tmp_path / "library"
    photos = tmp_path / "photos"
    broken = photos / "broken.jpg"
    broken.parent.mkdir(parents=True)
    broken.write_bytes(b"not an image")
    before = snapshot(photos)

    with caplog.at_level(logging.WARNING, logger="imagory.thumbs"):
        result = ensure_face_crop(root, MODEL, HASH, 0, broken, BOX)

    assert result is None
    assert not _crop_path(root).exists()
    assert "broken.jpg" in caplog.text
    assert_unchanged(photos, before)
