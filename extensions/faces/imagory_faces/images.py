"""Reading a photo for face detection. Photos are only ever opened for reading."""

from __future__ import annotations

from pathlib import Path

import pi_heif
from PIL import Image, ImageOps

pi_heif.register_heif_opener()


def decode(path: Path, max_edge: int) -> Image.Image:
    """The photo as an upright RGB image whose longer side is at most ``max_edge``.

    JPEGs are decoded at a reduced size (draft mode), which is the largest saving. A GIF gives its
    first frame; a HEIC file goes through pi-heif.
    """
    with Image.open(path) as image:
        if image.format == "JPEG":
            image.draft("RGB", (max_edge, max_edge))
        image = ImageOps.exif_transpose(image).convert("RGB")
    if max(image.size) > max_edge:
        scale = max_edge / max(image.size)
        size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        image = image.resize(size, Image.BILINEAR, reducing_gap=2.0)
    return image
