"""Decoding images for display with Pillow (HEIC support, EXIF orientation applied)."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtGui import QImage

from imagory.thumbs import fit_within, register_heif


def load_qimage(
    path: Path, max_size: tuple[int, int] | None = None, *, shrink_to_fit: bool = False
) -> QImage:
    """Read an image file (read-only) into a QImage, oriented as the camera intended.

    ``max_size`` lets JPEGs decode at reduced size. Set ``shrink_to_fit`` to bound the
    returned dimensions for any image format.
    """
    return _decode(path, max_size, shrink_to_fit=shrink_to_fit)[0]


def load_viewer_image(path: Path, max_size: tuple[int, int]) -> tuple[QImage, bool]:
    """Load the viewer's initial image and identify animated sources in the same decode."""
    return _decode(path, max_size, detect_animation=True)


def _decode(
    path: Path,
    max_size: tuple[int, int] | None,
    *,
    shrink_to_fit: bool = False,
    detect_animation: bool = False,
) -> tuple[QImage, bool]:
    register_heif()
    with open(path, "rb") as fh:
        data = fh.read()
    with Image.open(io.BytesIO(data)) as img:
        if max_size and img.format == "JPEG":
            draft_size = (max(max_size),) * 2 if shrink_to_fit else max_size
            img.draft("RGB", fit_within(img.size, *draft_size))
        animated = detect_animation and bool(getattr(img, "is_animated", False))
        img = ImageOps.exif_transpose(img)
        if max_size and shrink_to_fit:
            img.thumbnail(max_size, Image.Resampling.LANCZOS, reducing_gap=3.0)
        return pil_to_qimage(img), animated


def pil_to_qimage(img: Image.Image) -> QImage:
    """Copy pixels from Pillow into an independently owned Qt image."""
    img = img.convert("RGBA")
    width, height = img.size
    raw = img.tobytes("raw", "RGBA")
    return QImage(raw, width, height, width * 4, QImage.Format.Format_RGBA8888).copy()
