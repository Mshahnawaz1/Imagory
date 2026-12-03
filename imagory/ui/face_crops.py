"""Face crops for the UI, loaded off the main thread and cached like thumbnails. A missing
crop is regenerated from the photo (read-only) into ``thumbs/faces/``."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtGui import QImage

from imagory import thumbs
from imagory.db import FaceCrop
from imagory.ui.photo_grid import PooledThumbnailProvider


class FaceCrops(PooledThumbnailProvider):
    """Crops of ``FaceCrop`` items, cached by face id. Ask with ``thumbnail(index, crop)``."""

    def __init__(
        self, library_root: Path, *, device_pixel_ratio: float = 1.0, parent: QObject | None = None
    ) -> None:
        super().__init__(
            self._load_crop,
            _face_id,
            device_pixel_ratio=device_pixel_ratio,
            parent=parent,
        )
        self._root = library_root

    def _load_crop(self, item: object) -> QImage:
        crop: FaceCrop = item  # type: ignore[assignment]
        path = thumbs.ensure_face_crop(
            self._root, crop.model_id, crop.content_hash, crop.index, crop.path, crop.box
        )
        return QImage(str(path)) if path is not None else QImage()


def _face_id(item: object) -> int:
    return item.face_id  # type: ignore[attr-defined]
