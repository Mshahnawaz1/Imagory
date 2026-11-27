"""Where face crops live and which part of a photo they show.

Standard library only: the helper writes crops with these rules and the app regenerates missing
ones with the same rules (docs/face-recognition.md, "Image handling in the helper").
"""

from __future__ import annotations

CROP_SIZE = 160  # pixels, square
CROP_QUALITY = 85  # JPEG quality
_MARGIN = 1.6  # crop side as a multiple of the face box's longer side


def crop_relative_path(model_id: str, content_hash: str, index: int) -> str:
    """The crop's path under the face crops folder (``thumbs/faces``), with ``/`` separators.

    ``index`` is the face's position in the helper's reply for that photo.
    """
    return f"{model_id}/{content_hash[:2]}/{content_hash[2:4]}/{content_hash}-{index}.jpg"


def crop_rect(
    box: tuple[float, float, float, float], width: int, height: int
) -> tuple[int, int, int, int]:
    """A square (left, top, right, bottom) around a face box, in pixels of a ``width`` x
    ``height`` image, moved to stay inside it. The box is in fractions of the oriented image."""
    x, y, w, h = box
    side = max(1, min(round(_MARGIN * max(w * width, h * height)), width, height))
    left = round((x + w / 2) * width - side / 2)
    top = round((y + h / 2) * height - side / 2)
    left = min(max(left, 0), width - side)
    top = min(max(top, 0), height - side)
    return left, top, left + side, top + side
