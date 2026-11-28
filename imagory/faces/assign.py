"""Where a group step puts each face (docs/face-recognition.md, "Clustering"). Pure rules:
no database, no Qt.

The helper is stateless, so group ids stay stable here: after a full re-group, an old
group's id goes to the new group that holds most of its faces.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from imagory.faces.protocol import Clustered, FaceVector

REGROUP_GROWTH = 1.10  # a full re-group once unassigned faces reach 110% of the last one's


@dataclass(frozen=True)
class FacePlacement:
    face_id: int
    person_id: int | None  # the auto person, or None
    group: int | None  # an existing face_groups id, a new group (-1, -2, ...), or None


@dataclass(frozen=True)
class GroupingPlan:
    regroup: bool
    placements: tuple[FacePlacement, ...]
    new_groups: int  # keys -1 .. -new_groups


def should_regroup(unassigned: int, at_last_regroup: int | None) -> bool:
    """Whether the next group step is a full re-group: there was none yet, or unassigned
    faces grew past the last one's count by :data:`REGROUP_GROWTH`."""
    if at_last_regroup is None:
        return True
    if unassigned <= at_last_regroup:
        return False
    # Dividing keeps 110 / 100 exactly equal to 1.10, where 100 * 1.10 would not be.
    return at_last_regroup == 0 or unassigned / at_last_regroup >= REGROUP_GROWTH


def stable_keys(old: Mapping[int, int], new: Mapping[int, int]) -> dict[int, int]:
    """Label -> the old group id it keeps. ``old`` maps face id -> group id before, ``new``
    face id -> label from the helper. An old group's id goes to the label holding more than
    half of its faces; largest overlaps first (then the lowest group id), each id and label
    used once."""
    sizes = Counter(old.values())
    overlaps = Counter((old[face], label) for face, label in new.items() if face in old)
    keys: dict[int, int] = {}
    ranked = sorted(overlaps.items(), key=lambda item: (-item[1], item[0][0]))
    for (group, label), shared in ranked:
        if 2 * shared > sizes[group] and label not in keys:
            keys[label] = group  # a majority is unique, so each group is used once
    return keys


def plan_grouping(sent: Sequence[FaceVector], reply: Clustered, regroup: bool) -> GroupingPlan:
    """One placement per face the step may move: with ``regroup`` every sent face without a
    person, otherwise only those with no group either. A joined face has no group."""
    movable = [f for f in sent if f.person_id is None and (regroup or f.group_id is None)]
    joins = dict(reply.joins)
    labels = {face: label for face, label in reply.groups if face not in joins}
    if regroup:
        keys = stable_keys(
            {f.face_id: f.group_id for f in movable if f.group_id is not None}, labels
        )
        fresh = sorted({label for label in labels.values() if label not in keys})
        keys.update({label: -n for n, label in enumerate(fresh, 1)})
        labels = {face: keys[label] for face, label in labels.items()}
    else:
        fresh = []
    placements = tuple(
        FacePlacement(f.face_id, joins.get(f.face_id), labels.get(f.face_id)) for f in movable
    )
    return GroupingPlan(regroup, placements, len(fresh))
