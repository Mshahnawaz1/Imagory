import numpy as np
import pytest
from imagory_faces import cluster

from imagory.faces import protocol

DIM = 64
GROUP, JOIN = 0.42, 0.45


def unit(a: np.ndarray) -> np.ndarray:
    return a / np.linalg.norm(a, axis=-1, keepdims=True)


def make_data(identities: int, per_identity: int, singles: int, seed: int = 1):
    """Gaussian identities (two faces of one have cosine about 0.67) plus one-off faces.
    Returns float32 vectors and the true identity of each (-1 for a one-off)."""
    rng = np.random.default_rng(seed)
    centres = unit(rng.standard_normal((identities, DIM)))
    ident = np.repeat(np.arange(identities), per_identity)
    a = np.clip(rng.normal(0.82, 0.03, len(ident)), 0.75, 0.9)[:, None]
    noise = unit(rng.standard_normal((len(ident), DIM)))
    members = unit(a * centres[ident] + np.sqrt(1 - a * a) * noise)
    alone = unit(rng.standard_normal((singles, DIM)))
    x = np.vstack([members, alone]).astype(np.float16).astype(np.float32)
    return x, np.concatenate([ident, np.full(singles, -1)])


def face(face_id: int, vector, **fields) -> protocol.FaceVector:
    return protocol.FaceVector(face_id, np.asarray(vector, "<f2").tobytes(), **fields)


def faces_of(x, **fields) -> list[protocol.FaceVector]:
    """Faces with ids 1, 2, ... in row order."""
    return [face(i + 1, v, **fields) for i, v in enumerate(x)]


def request(regroup: bool = True) -> protocol.Cluster:
    return protocol.Cluster(1, "m", GROUP, JOIN, regroup)


def with_references(x, rows, person: int = 7) -> list[protocol.FaceVector]:
    return [face(i + 1, x[i], person_id=person if i in rows else None) for i in range(len(x))]


def test_groups_match_the_truth_and_labels_follow_smallest_face_id():
    x, truth = make_data(5, 20, 10)
    reply = cluster.cluster(request(), faces_of(x))
    groups = dict(reply.groups)
    for identity in range(5):
        ids = [i + 1 for i in np.nonzero(truth == identity)[0]]
        assert len({groups[i] for i in ids}) == 1
    assert len(set(groups.values())) == 5
    assert not reply.joins
    first_seen = []
    for _, label in sorted(groups.items()):
        if label not in first_seen:
            first_seen.append(label)
    assert first_seen == [0, 1, 2, 3, 4]


def test_single_faces_get_no_label():
    x, truth = make_data(3, 15, 12)
    groups = dict(cluster.cluster(request(), faces_of(x)).groups)
    assert not any(i + 1 in groups for i in np.nonzero(truth == -1)[0])


def test_result_is_repeatable():
    x, _ = make_data(4, 25, 20)
    assert cluster.cluster(request(), faces_of(x)) == cluster.cluster(request(), faces_of(x))


def test_references_never_get_a_label_or_a_join_and_others_join_them():
    x, truth = make_data(4, 20, 5)
    refs = set(np.nonzero(truth == 0)[0][:5])
    reply = cluster.cluster(request(), with_references(x, refs))
    ref_ids = {i + 1 for i in refs}
    joined = {face_id for face_id, person in reply.joins if person == 7}
    others_of_zero = {i + 1 for i in np.nonzero(truth == 0)[0]} - ref_ids
    assert not ref_ids & (set(dict(reply.groups)) | {face_id for face_id, _ in reply.joins})
    assert joined == others_of_zero
    assert not joined & set(dict(reply.groups))


def test_rejection_stops_a_join():
    x, truth = make_data(2, 20, 0)
    refs = set(np.nonzero(truth == 0)[0][:5])
    faces = [
        face(i + 1, x[i], person_id=7) if i in refs else face(i + 1, x[i], rejected=(7,))
        for i in range(len(x))
    ]
    reply = cluster.cluster(request(), faces)
    assert not reply.joins
    assert len(reply.groups) == len(x) - len(refs)  # grouped instead


def test_a_person_with_fewer_than_three_references_scores_the_mean_of_all():
    x, _ = make_data(1, 10, 0)
    ranked = cluster.rank(
        protocol.Similar(1, "m", -1.0), [face(1, x[0], person_id=3), face(2, x[1])]
    )
    assert ranked.matches[0][1] == pytest.approx(float(x[0] @ x[1]), abs=1e-3)


def test_score_is_the_mean_of_the_top_three():
    probe = np.zeros(DIM, np.float32)
    probe[0] = 1
    refs = []
    for i, cosine in enumerate([0.9, 0.6, 0.3, 0.0, -0.5]):
        v = np.zeros(DIM, np.float32)
        v[0], v[1] = cosine, np.sqrt(1 - cosine**2)
        refs.append(face(i + 1, v, person_id=1))
    ranked = cluster.rank(protocol.Similar(1, "m", -1.0), [*refs, face(99, probe)])
    assert ranked.matches[0][1] == pytest.approx(0.6, abs=1e-3)


def test_incremental_joins_the_nearest_group():
    x, truth = make_data(3, 20, 0)
    grouped = [face(i + 1, x[i], group_id=100 + int(truth[i])) for i in range(len(x)) if i % 4]
    new = [face(i + 1, x[i]) for i in range(len(x)) if i % 4 == 0]
    stray = face(500, unit(np.random.default_rng(9).standard_normal(DIM)))
    groups = dict(cluster.cluster(request(regroup=False), [*grouped, *new, stray]).groups)
    for f in new:
        assert groups[f.face_id] == 100 + int(truth[f.face_id - 1])
    assert 500 not in groups
    assert not {f.face_id for f in grouped} & set(groups)


def test_incremental_without_groups_places_nothing():
    x, _ = make_data(2, 10, 0)
    assert cluster.cluster(request(regroup=False), faces_of(x)).groups == ()


def test_regroup_ignores_old_group_ids():
    x, _ = make_data(2, 15, 0)
    reply = cluster.cluster(request(), faces_of(x, group_id=999))
    assert set(dict(reply.groups).values()) == {0, 1}


def test_ranking_is_best_first_and_respects_min_score():
    x, truth = make_data(3, 20, 10)
    refs = [face(i + 1, x[i], person_id=1) for i in range(5)]  # identity 0
    candidates = [face(i + 1, x[i]) for i in range(5, len(x))]
    ranked = cluster.rank(protocol.Similar(2, "m", 0.33), refs + candidates)
    scores = [s for _, s in ranked.matches]
    assert scores == sorted(scores, reverse=True)
    assert all(s >= 0.33 for s in scores)
    assert {i for i, _ in ranked.matches[:15]} <= {i + 1 for i in np.nonzero(truth == 0)[0]}
    assert ranked.request_id == 2


def test_ranking_skips_rejected_people():
    x, _ = make_data(1, 10, 0)
    refs = [face(i + 1, x[i], person_id=1) for i in range(3)]
    candidate = face(50, x[5], rejected=(1,))
    assert cluster.rank(protocol.Similar(1, "m", 0.0), [*refs, candidate]).matches == ()


def test_empty_and_tiny_inputs():
    assert cluster.cluster(request(), []) == protocol.Clustered(1, (), ())
    assert cluster.cluster(request(regroup=False), []) == protocol.Clustered(1, (), ())
    assert cluster.rank(protocol.Similar(1, "m", 0.0), []) == protocol.Ranked(1, ())
    x, _ = make_data(1, 1, 0)
    assert cluster.cluster(request(), faces_of(x)).groups == ()
    assert cluster.rank(protocol.Similar(1, "m", 0.0), faces_of(x)).matches == ()


def test_neighbour_graph_is_exact_across_blocks(monkeypatch):
    monkeypatch.setattr(cluster, "BLOCK", 7)
    x, _ = make_data(4, 12, 6)
    index, score = cluster.neighbour_graph(x, 0.3)
    full = x @ x.T
    np.fill_diagonal(full, -2)
    for row in range(len(x)):
        expected = np.sort(full[row][full[row] >= 0.3])[::-1][: cluster.NEIGHBOURS]
        found = score[row][index[row] >= 0]
        assert len(set(index[row][index[row] >= 0])) == len(found)
        assert found == pytest.approx(expected, abs=1e-5)
