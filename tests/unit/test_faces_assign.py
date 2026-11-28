"""Group step rules (docs/face-recognition.md, "Clustering"): when to re-group, stable group
keys, and where each face goes."""

from __future__ import annotations

import pytest

from imagory.faces.assign import (
    FacePlacement,
    GroupingPlan,
    plan_grouping,
    should_regroup,
    stable_keys,
)
from imagory.faces.protocol import Clustered, FaceVector


def vector(face_id, person_id=None, group_id=None):
    return FaceVector(face_id, b"\0\0", person_id=person_id, group_id=group_id)


# --- should_regroup -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("unassigned", "at_last", "expected"),
    [
        (0, None, True),  # no full re-group yet
        (500, None, True),
        (110, 100, True),  # exactly 110%
        (109, 100, False),
        (100, 100, False),
        (90, 100, False),
        (11, 10, True),
        (1, 1, False),  # 2 would be 200%, but 1 is no growth
        (2, 1, True),
        (0, 0, False),
        (1, 0, True),
    ],
)
def test_should_regroup_boundaries(unassigned, at_last, expected):
    assert should_regroup(unassigned, at_last) is expected


# --- stable_keys --------------------------------------------------------------------------


def test_a_group_keeps_its_id_where_most_of_its_faces_went():
    old = {1: 10, 2: 10, 3: 10, 4: 20, 5: 20}
    new = {1: 0, 2: 0, 3: 1, 4: 1, 5: 1, 6: 1}
    assert stable_keys(old, new) == {0: 10, 1: 20}


def test_a_split_without_a_majority_keeps_no_id():
    old = {1: 10, 2: 10, 3: 10, 4: 10}
    new = {1: 0, 2: 0, 3: 1, 4: 1}  # exactly half is not more than half
    assert stable_keys(old, new) == {}


def test_faces_that_left_the_groups_still_count_in_the_old_size():
    old = {1: 10, 2: 10, 3: 10}
    new = {1: 0}  # 2 and 3 joined a person or were left alone
    assert stable_keys(old, new) == {}
    assert stable_keys(old, {1: 0, 2: 0}) == {0: 10}


def test_on_a_merge_the_largest_overlap_keeps_its_id():
    old = {1: 10, 2: 10, 3: 20, 4: 20, 5: 20}
    new = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    assert stable_keys(old, new) == {0: 20}


def test_equal_overlaps_go_to_the_lowest_group_id():
    old = {1: 20, 2: 20, 3: 10, 4: 10}
    new = {1: 0, 2: 0, 3: 0, 4: 0}
    assert stable_keys(old, new) == {0: 10}


def test_each_label_and_each_id_is_used_once():
    old = {1: 10, 2: 10, 3: 10, 4: 20, 5: 30}
    new = {1: 0, 2: 0, 3: 1, 4: 0, 5: 2}
    keys = stable_keys(old, new)
    assert keys == {0: 10, 2: 30}  # 20 overlaps label 0 fully but 10 holds it
    assert len(set(keys.values())) == len(keys)


def test_new_faces_alone_keep_no_id():
    assert stable_keys({}, {1: 0, 2: 0}) == {}


# --- plan_grouping ------------------------------------------------------------------------


def test_regroup_places_every_face_without_a_person():
    sent = [
        vector(1, person_id=7),  # a reference: never moved
        vector(2, group_id=10),
        vector(3, group_id=10),
        vector(4, group_id=10),
        vector(5),
        vector(6),
        vector(7, group_id=20),
        vector(8),
        vector(9, group_id=20),
    ]
    reply = Clustered(1, joins=((8, 7),), groups=((2, 0), (3, 0), (5, 0), (6, 1), (7, 1)))
    plan = plan_grouping(sent, reply, regroup=True)
    assert plan == GroupingPlan(
        regroup=True,
        placements=(
            FacePlacement(2, None, 10),
            FacePlacement(3, None, 10),
            FacePlacement(4, None, None),  # left alone: no group of one face
            FacePlacement(5, None, 10),
            FacePlacement(6, None, -1),  # holds one of 20's two faces: no majority
            FacePlacement(7, None, -1),
            FacePlacement(8, 7, None),
            FacePlacement(9, None, None),
        ),
        new_groups=1,
    )


def test_new_keys_follow_the_label_order():
    sent = [vector(i) for i in range(1, 5)]
    reply = Clustered(1, joins=(), groups=((1, 1), (2, 1), (3, 0), (4, 0)))
    plan = plan_grouping(sent, reply, regroup=True)
    assert [p.group for p in plan.placements] == [-2, -2, -1, -1]
    assert plan.new_groups == 2


def test_a_joined_face_has_no_group_even_if_labelled():
    reply = Clustered(1, joins=((1, 7),), groups=((1, 0), (2, 0), (3, 0)))
    plan = plan_grouping([vector(1), vector(2), vector(3)], reply, regroup=True)
    assert plan.placements[0] == FacePlacement(1, 7, None)
    assert plan.new_groups == 1


def test_incremental_moves_only_new_faces_into_existing_groups():
    sent = [
        vector(1, person_id=7),
        vector(2, group_id=10),  # grouped: an anchor, not moved
        vector(3, group_id=20),
        vector(4),
        vector(5),
        vector(6),
    ]
    reply = Clustered(1, joins=((5, 7),), groups=((4, 10),))
    plan = plan_grouping(sent, reply, regroup=False)
    assert plan == GroupingPlan(
        regroup=False,
        placements=(
            FacePlacement(4, None, 10),
            FacePlacement(5, 7, None),
            FacePlacement(6, None, None),
        ),
        new_groups=0,
    )


def test_an_empty_step_plans_nothing():
    plan = plan_grouping([], Clustered(1, (), ()), regroup=True)
    assert plan == GroupingPlan(True, (), 0)
