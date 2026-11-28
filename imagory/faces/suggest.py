"""Takeout name suggestions for face groups (docs/face-recognition.md, "Takeout name
suggestions"). Pure rules: no database, no Qt."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GroupPhoto:
    """One photo of a face group."""

    faces: int  # faces the model found on the photo; a photo with one counts double
    people: frozenset[int]  # the people its Takeout links point to


@dataclass(frozen=True)
class Suggestion:
    person_id: int
    share: float  # of the group's photos, weighted, 0..1
    photos: int  # photos carrying the name, not weighted
