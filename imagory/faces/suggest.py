"""Takeout name suggestions for face groups (docs/face-recognition.md, "Takeout name
suggestions"). Pure rules: no database, no Qt."""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass

MIN_SHARE, MIN_PHOTOS, MIN_LEAD = 0.60, 3, 0.20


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


def suggest_person(photos: Sequence[GroupPhoto], excluded: Collection[int]) -> Suggestion | None:
    """Suggest the one person most of the group's photos are linked to, or None.

    A photo with exactly one face weighs 2, any other 1. The best person needs a weighted
    share of at least MIN_SHARE, MIN_PHOTOS photos, and a lead of MIN_LEAD over every other
    person. People in `excluded` are never suggested but still count as rivals.
    """
    total = 0
    weight_of: Counter[int] = Counter()
    count_of: Counter[int] = Counter()
    for photo in photos:
        weight = 2 if photo.faces == 1 else 1
        total += weight
        for person in photo.people:
            weight_of[person] += weight
            count_of[person] += 1
    ranked = weight_of.most_common(2)
    if not ranked:
        return None
    best, best_weight = ranked[0]
    runner_up = ranked[1][1] if len(ranked) > 1 else 0
    if best in excluded or count_of[best] < MIN_PHOTOS:
        return None
    # Compare in whole percent points of the weighted total so the exact boundaries pass.
    if best_weight * 100 < round(MIN_SHARE * 100) * total:
        return None
    if (best_weight - runner_up) * 100 < round(MIN_LEAD * 100) * total:
        return None
    return Suggestion(best, best_weight / total, count_of[best])
