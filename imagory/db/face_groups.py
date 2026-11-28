"""Face groups, faces given to people, and rejections (docs/face-recognition.md,
"Clustering" and "Link to People").

A face's person comes from the user (``confirmed``) or from grouping (``auto``). Whenever a
face has a person, its photo has a ``photo_people`` link with origin ``face``, unless the
user removed that person from the photo.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class FaceCrop:
    """What the UI needs to show one face."""

    face_id: int
    photo_id: int
    model_id: str
    content_hash: str
    index: int  # the face's position among its photo's faces of the model, by face id
    path: Path  # the photo's primary file, absolute
    box: tuple[float, float, float, float]  # fractions of the oriented photo


@dataclass(frozen=True)
class FaceGroup:
    id: int
    faces: int  # faces in it with no person, not hidden
    photos: int
    cover: FaceCrop  # its best face
    hidden: bool


@dataclass(frozen=True)
class PersonFace:
    crop: FaceCrop
    assignment: str  # 'auto' or 'confirmed'
