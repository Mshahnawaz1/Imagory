"""A group step: the helper groups the faces and joins them to known people, and the app
applies where they go (docs/face-recognition.md, "Clustering"), plus the ranking behind
Review suggestions.

Run on the face thread, the only writer of face data during a run. The helper is asked
first and the results are applied in one transaction afterwards, so people edits are locked
only while that transaction runs (``on_apply``).
"""

from __future__ import annotations

import itertools
import logging
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from imagory import db
from imagory.faces import assign, client
from imagory.faces.protocol import Cluster, Clustered, FaceVector, Ranked, Similar, chunks

log = logging.getLogger(__name__)

_request_ids = itertools.count(1)


@dataclass(frozen=True)
class GroupingResult:
    regrouped: bool  # a full re-group, not an incremental step
    joined: int  # faces given to a person
    grouped: int  # faces placed in a group
    groups: int  # the groups they were placed in


def run_grouping(
    conn: sqlite3.Connection,
    helper: client.Helper,
    model_id: str,
    thresholds: Mapping[str, float],
    force_regroup: bool,
    on_apply: Callable[[bool], None],
) -> GroupingResult:
    """Group the model's faces and record the step in ``face_runs``: a full re-group when
    forced or when :func:`assign.should_regroup` says so, else an incremental step for the
    new faces. ``on_apply(True)`` comes just before the results are written in one
    transaction and ``on_apply(False)`` once that has ended. A ``HelperError`` propagates
    with nothing applied and the run recorded as failed."""
    run_id = db.start_face_run(conn, model_id, "group")
    try:
        regroup = force_regroup or assign.should_regroup(
            db.unassigned_faces(conn, model_id), db.last_regroup_faces(conn, model_id)
        )
        sent = db.grouping_faces(conn, model_id, regroup)
        request = Cluster(
            next(_request_ids),
            model_id,
            group=_threshold(thresholds, "group"),
            join=_threshold(thresholds, "join"),
            regroup=regroup,
        )
        reply = _ask(helper, request, sent, Clustered)
        plan = assign.plan_grouping(sent, reply, regroup)
        status = "done" if regroup else "joined"
        on_apply(True)
        try:
            with db.transaction(conn):
                db.apply_grouping(conn, model_id, plan)
                # In the same transaction, so a finished step always has its results.
                unassigned = db.unassigned_faces(conn, model_id)
                db.finish_face_run(conn, run_id, status, 0, unassigned, 0)
        finally:
            on_apply(False)
    except Exception:
        db.finish_face_run(conn, run_id, "failed", 0, 0, 0)
        log.info("Group step failed with %s", model_id)
        raise
    result = _result(plan)
    log.info("Group step %s with %s: %s, unassigned=%d", status, model_id, result, unassigned)
    return result


def rank_similar(
    helper: client.Helper, model_id: str, faces: Sequence[FaceVector], min_score: float
) -> list[tuple[int, float]]:
    """(face id, score) for the candidates among ``faces`` (those with no person) that match
    the reference faces (those with one) at least ``min_score``, best first."""
    request = Similar(next(_request_ids), model_id, min_score)
    return list(_ask(helper, request, faces, Ranked).matches)


def review_suggestions(
    conn: sqlite3.Connection, faces: Sequence[FaceVector], matches: Sequence[tuple[int, float]]
) -> list[db.FaceSuggestion]:
    """Use each group's highest-ranked match as the preview for all of its faces."""
    if not matches:
        return []
    groups = defaultdict(list)
    group_of = {}
    for face in faces:
        if face.group_id is not None:
            groups[face.group_id].append(face.face_id)
            group_of[face.face_id] = face.group_id
    members = {group_id: tuple(ids) for group_id, ids in groups.items()}
    seen_groups = set()
    previews = {}
    for face_id, _score in matches:
        group_id = group_of.get(face_id)
        if group_id is not None:
            if group_id in seen_groups:
                continue
            seen_groups.add(group_id)
        previews[face_id] = (members.get(group_id, (face_id,)), group_id)
    return [
        db.FaceSuggestion(crop, *previews[crop.face_id])
        for crop in db.face_crops(conn, list(previews))
    ]


def _ask(
    helper: client.Helper, request: Cluster | Similar, faces: Sequence[FaceVector], kind: type
):
    """Send the request and its faces, and return the helper's answer to it; anything else
    breaks the protocol."""
    helper.send(request)
    for message in chunks(request.request_id, faces):
        helper.send(message)
    reply = helper.receive()
    if not isinstance(reply, kind) or reply.request_id != request.request_id:
        raise client.HelperError(client.UNREADABLE_ANSWER)
    return reply


def _threshold(thresholds: Mapping[str, float], name: str) -> float:
    try:
        return thresholds[name]
    except KeyError:
        raise ValueError(
            f"The face recognition extension has no {name} threshold for this model. "
            "Install the extension again."
        ) from None


def _result(plan: assign.GroupingPlan) -> GroupingResult:
    groups = {p.group for p in plan.placements if p.group is not None}
    return GroupingResult(
        regrouped=plan.regroup,
        joined=sum(p.person_id is not None for p in plan.placements),
        grouped=sum(p.group is not None for p in plan.placements),
        groups=len(groups),
    )
