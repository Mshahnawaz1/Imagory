from pathlib import Path

from PIL import Image

from imagory import paths
from imagory.db import FaceCrop
from imagory.faces.crops import CROP_SIZE
from imagory.ui.face_crops import FaceCrops


def test_missing_crop_is_regenerated_and_cached(qtbot, tmp_path: Path):
    photo = tmp_path / "photos" / "a.jpg"
    photo.parent.mkdir()
    Image.new("RGB", (400, 300), "red").save(photo)
    library = tmp_path / "library"
    crop = FaceCrop(1, 1, "m", "ab" * 16, 0, photo, (0.25, 0.25, 0.25, 0.25))
    crops = FaceCrops(library)
    assert crops.thumbnail(0, crop) is None  # queued
    with qtbot.waitSignal(crops.ready, timeout=5000):
        pass
    pixmap = crops.thumbnail(0, crop)
    assert pixmap is not None and pixmap.width() == CROP_SIZE
    assert any(paths.face_crops_dir(library).rglob("*.jpg"))
    assert sorted(p.name for p in photo.parent.iterdir()) == ["a.jpg"]
