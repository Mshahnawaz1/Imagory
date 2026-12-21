"""Answering ``cluster`` and ``similar``: join faces to people, then group the rest.

Exact maths on float32 copies of the float16 embeddings, NumPy only. The memory peak is the
embeddings plus one 1,024 x 1,024 block of cosines, so 200,000 faces stay well under 1 GB.
"""

from __future__ import annotations

import numpy as np

from imagory.faces import protocol

NEIGHBOURS = 10
BLOCK = 1024
TOP_MATCHES = 3  # a face's score for a person is the mean of this many best cosines
WHISPER_SEED = 0
WHISPER_PASSES = 30
SCORE_BATCH_CELLS = 4_000_000  # bounds the (faces, people, references) array while scoring


def to_matrix(faces: list[protocol.FaceVector]) -> np.ndarray:
    """The faces' embeddings as one float32 matrix, a row per face."""
    if not faces:
        return np.zeros((0, 0), np.float32)
    return np.stack([np.frombuffer(f.embedding, dtype="<f2") for f in faces]).astype(np.float32)


def person_scores(
    x: np.ndarray, refs: list[protocol.FaceVector], rejected: list[tuple[int, ...]]
) -> tuple[np.ndarray, np.ndarray]:
    """For each row of ``x``: the best person's id and score, skipping the people in its
    ``rejected``. A person's score is the mean of the top 3 cosines with their reference
    faces (all of them if fewer). Rows with no allowed person get person -1 and score -inf."""
    best_person = np.full(len(x), -1, np.int64)
    best_score = np.full(len(x), -np.inf, np.float32)
    if not refs or not len(x):
        return best_person, best_score
    by_person: dict[int, list[int]] = {}
    for row, ref in enumerate(refs):
        by_person.setdefault(ref.person_id, []).append(row)
    people = np.array(list(by_person))
    column = {int(p): i for i, p in enumerate(people)}
    width = max(len(rows) for rows in by_person.values())
    sentinel = len(refs)  # padding points at an extra column that is -inf
    padded = np.full((len(people), width), sentinel)
    for i, rows in enumerate(by_person.values()):
        padded[i, : len(rows)] = rows
    counts = np.minimum([len(rows) for rows in by_person.values()], TOP_MATCHES)
    ref_matrix = to_matrix(refs)
    batch = max(1, SCORE_BATCH_CELLS // padded.size)
    for start in range(0, len(x), batch):
        part = x[start : start + batch]
        cosines = np.empty((len(part), sentinel + 1), np.float32)
        cosines[:, :sentinel] = part @ ref_matrix.T
        cosines[:, sentinel] = -np.inf
        top = cosines[:, padded]
        if width > TOP_MATCHES:
            top = np.partition(top, width - TOP_MATCHES, axis=2)[:, :, -TOP_MATCHES:]
        scores = np.where(np.isfinite(top), top, 0).sum(axis=2) / counts
        for row in range(len(scores)):
            for person in rejected[start + row]:
                if person in column:
                    scores[row, column[person]] = -np.inf
        winner = scores.argmax(axis=1)
        best_person[start : start + batch] = people[winner]
        best_score[start : start + batch] = scores[np.arange(len(scores)), winner]
    return best_person, best_score


def neighbour_graph(x: np.ndarray, floor: float) -> tuple[np.ndarray, np.ndarray]:
    """Each row's exact ``NEIGHBOURS`` most similar other rows with cosine at least ``floor``.

    Block pairs on and above the diagonal are multiplied and each hit feeds both of its rows.
    A hit that can't beat a row's current k-th best is dropped at once. Returns indices (-1 =
    none) and cosines, both (n, k), best first.
    """
    n, k = len(x), NEIGHBOURS
    best_index = np.full((n, k), -1, np.int32)
    best_score = np.full((n, k), -2, np.float32)
    pending: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    pending_hits = 0
    for r0 in range(0, n, BLOCK):
        r1 = min(r0 + BLOCK, n)
        for c0 in range(r0, n, BLOCK):
            c1 = min(c0 + BLOCK, n)
            cosines = x[r0:r1] @ x[c0:c1].T
            if c0 == r0:
                diagonal = np.arange(r1 - r0)
                cosines[diagonal, diagonal] = -2
            flat = np.flatnonzero(cosines >= floor)
            r, c = np.divmod(flat, cosines.shape[1])
            hits = cosines.ravel()[flat]
            kth = best_score[:, k - 1]
            directions = [(r, c, r0, c0)]
            if c0 != r0:  # a diagonal block is symmetric, so one direction has every hit
                directions.append((c, r, c0, r0))
            for line, other, line_base, other_base in directions:
                useful = hits > kth[line + line_base]
                if useful.any():
                    line, other, kept = _best_per_line(line[useful], other[useful], hits[useful])
                    pending.append((line + line_base, other + other_base, kept))
                    pending_hits += len(kept)
            if pending_hits >= 8 * n:
                _merge_hits(best_index, best_score, pending)
                pending, pending_hits = [], 0
    if pending:
        _merge_hits(best_index, best_score, pending)
    return best_index, best_score


def _merge_hits(best_index, best_score, pending) -> None:
    """Fold the buffered (row, neighbour, cosine) hits into every row's top k."""
    n, k = best_index.shape
    held = best_index >= 0
    rows = np.concatenate([p[0] for p in pending] + [np.nonzero(held)[0]])
    neighbours = np.concatenate([p[1] for p in pending] + [best_index[held]])
    cosines = np.concatenate([p[2] for p in pending] + [best_score[held]])
    order = np.argsort(rows + (1.0 - cosines.astype(np.float64)) * 0.5, kind="stable")
    rows, neighbours, cosines = rows[order], neighbours[order], cosines[order]
    rank = np.arange(len(rows)) - np.searchsorted(rows, np.arange(n))[rows]
    keep = rank < k
    best_index[:] = -1
    best_score[:] = -2
    best_index[rows[keep], rank[keep]] = neighbours[keep]
    best_score[rows[keep], rank[keep]] = cosines[keep]


def _best_per_line(line, other, hits):
    """Keep only the ``NEIGHBOURS`` largest hits of each row of this block."""
    crowded = np.bincount(line)[line] > NEIGHBOURS
    if not crowded.any():
        return line, other, hits
    li, ot, hh = line[crowded], other[crowded], hits[crowded]
    order = np.lexsort((-hh, li))
    li, ot, hh = li[order], ot[order], hh[order]
    first = np.concatenate([[0], np.nonzero(li[1:] != li[:-1])[0] + 1])
    rank = np.arange(len(li)) - np.repeat(first, np.diff(np.append(first, len(li))))
    top = rank < NEIGHBOURS
    return (
        np.concatenate([line[~crowded], li[top]]),
        np.concatenate([other[~crowded], ot[top]]),
        np.concatenate([hits[~crowded], hh[top]]),
    )


def whisper(n: int, index: np.ndarray, score: np.ndarray, threshold: float) -> np.ndarray:
    """Chinese Whispers on the neighbour graph (edges at least ``threshold``, both ways).

    Damped for determinism: each pass a random half of the faces that want a new label, from a
    fixed seed, adopt the one with the largest summed edge weight among their neighbours.
    Returns a label per face.
    """
    edge = (index >= 0) & (score >= threshold)
    source = np.repeat(np.arange(n, dtype=np.int64), index.shape[1]).reshape(index.shape)[edge]
    target = index[edge].astype(np.int64)
    weight = score[edge]
    key, first = np.unique(
        np.concatenate([source * n + target, target * n + source]), return_index=True
    )
    source, target, weight = key // n, key % n, np.concatenate([weight, weight])[first]
    labels = np.arange(n, dtype=np.int64)
    rng = np.random.default_rng(WHISPER_SEED)
    for _ in range(WHISPER_PASSES):
        pair = source * n + labels[target]
        order = np.argsort(pair, kind="stable")
        distinct, start = np.unique(pair[order], return_index=True)
        total = np.add.reduceat(weight[order], start)
        node, label = distinct // n, distinct % n
        best = np.lexsort((-total, node))
        node, label = node[best], label[best]
        leading = np.ones(len(node), bool)
        leading[1:] = node[1:] != node[:-1]
        node, label = node[leading], label[leading]
        wants = labels[node] != label
        if not wants.any():  # judged for every face, so no unlucky half can end the run early
            break
        move = wants & (rng.random(len(node)) < 0.5)
        labels[node[move]] = label[move]
    return labels


def group_labels(x: np.ndarray, face_ids: np.ndarray, threshold: float) -> np.ndarray:
    """A group number per row: 0, 1, ... ordered by each group's smallest face id; -1 for a
    face that ended up alone."""
    if len(x) < 2:
        return np.full(len(x), -1, np.int64)
    index, score = neighbour_graph(x, threshold)
    _, group = np.unique(whisper(len(x), index, score, threshold), return_inverse=True)
    smallest = np.full(group.max() + 1, np.iinfo(np.int64).max)
    np.minimum.at(smallest, group, face_ids)
    alone = np.bincount(group) < 2
    smallest[alone] = np.iinfo(np.int64).max
    number = np.empty(len(smallest), np.int64)
    number[np.argsort(smallest, kind="stable")] = np.arange(len(smallest))
    return np.where(alone[group], -1, number[group])


def join_nearest_group(
    x: np.ndarray, grouped: np.ndarray, grouped_ids: np.ndarray, threshold: float
) -> np.ndarray:
    """The group id of each row's most similar grouped face if that is at least ``threshold``,
    else -1."""
    best = np.full(len(x), -1, np.int64)
    if not len(grouped):
        return best
    for start in range(0, len(x), BLOCK):
        cosines = x[start : start + BLOCK] @ grouped.T
        nearest = cosines.argmax(axis=1)
        close = cosines[np.arange(len(cosines)), nearest] >= threshold
        best[start : start + BLOCK] = np.where(close, grouped_ids[nearest], -1)
    return best


def cluster(request: protocol.Cluster, faces: list[protocol.FaceVector]) -> protocol.Clustered:
    refs = [f for f in faces if f.person_id is not None]
    others = [f for f in faces if f.person_id is None]
    x = to_matrix(others)
    person, score = person_scores(x, refs, [f.rejected for f in others])
    joined = score >= request.join
    joins = tuple((f.face_id, int(p)) for f, p, j in zip(others, person, joined, strict=True) if j)
    left = [f for f, j in zip(others, joined, strict=True) if not j]
    x = x[~joined]
    if request.regroup:
        ids = np.array([f.face_id for f in left], np.int64)
        labels = group_labels(x, ids, request.group)
    else:
        has_group = np.array([f.group_id is not None for f in left], bool)
        group_ids = np.array([f.group_id or 0 for f in left], np.int64)
        labels = join_nearest_group(
            x[~has_group], x[has_group], group_ids[has_group], request.group
        )
        left = [f for f, g in zip(left, has_group, strict=True) if not g]
    groups = tuple((f.face_id, int(g)) for f, g in zip(left, labels, strict=True) if g >= 0)
    return protocol.Clustered(request.request_id, joins, groups)


def rank(request: protocol.Similar, faces: list[protocol.FaceVector]) -> protocol.Ranked:
    refs = [f for f in faces if f.person_id is not None]
    candidates = [f for f in faces if f.person_id is None]
    _, score = person_scores(to_matrix(candidates), refs, [f.rejected for f in candidates])
    order = np.argsort(-score, kind="stable")
    matches = tuple(
        (candidates[i].face_id, float(score[i])) for i in order if score[i] >= request.min_score
    )
    return protocol.Ranked(request.request_id, matches)
