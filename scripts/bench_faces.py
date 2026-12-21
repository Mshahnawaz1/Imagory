"""Time the face recognition data paths on synthetic data (docs/face-recognition-todo.md, F4).

Three measurements, each in its own process in a throwaway library so the peak memory of one
does not hide the next (nothing outside a temporary folder is written):

  apply  Saving detection results for 100,000 photos (about 1 face each) the way a
         detection run does: one transaction of 32 photos per batch, db.save_detected.
  group  A full regroup of N synthetic faces (Gaussian identities with Zipf sizes, like the
         clustering spike) with the real helper from source, over the real protocol. Times
         reading the faces, the helper's answer (send + cluster + reply), planning and
         db.apply_grouping, then the Unnamed groups page's data reads (db.list_face_groups
         and what FaceGroupsController.tiles reads).
  all    Everything above: apply, group 100,000 and group 200,000.

Run it from the repository root with the helper's dependencies (NumPy) in the environment,
and nothing else running:

    uv run --package imagory-faces python scripts/bench_faces.py            # all
    uv run --package imagory-faces python scripts/bench_faces.py apply
    uv run --package imagory-faces python scripts/bench_faces.py group 200000
"""

from __future__ import annotations

import os
import random
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
HELPER_FOLDER = ROOT / "extensions" / "faces"
sys.path.insert(0, str(ROOT))

from imagory import db  # noqa: E402
from imagory.faces import assign, client, protocol  # noqa: E402
from imagory.faces.suggest import suggest_person  # noqa: E402

MODEL = "yunet-2023mar+sface-2021dec"
DIMENSIONS = 128
PHOTOS = 100_000
BATCH = 32  # pipeline.BATCH_SIZE
FACES_PER_PHOTO = 2  # for the grouping stage, to keep the photo count down
GROUP, JOIN = (
    0.42,
    0.45,
)  # thresholds from the clustering spike (docs/archive/face-spike-clustering.md)
SPREAD_SQUARED = 0.82  # same-identity cosine of about 0.55, like SFace
SEED = 20261128


def peak_mb(who: int = resource.RUSAGE_SELF) -> float:
    return resource.getrusage(who).ru_maxrss / 1024  # kilobytes on Linux


def helper_peak_mb(helper: client.Helper) -> float:
    """The helper's peak resident memory, read from /proc while it is still running."""
    for line in Path(f"/proc/{helper._process.pid}/status").read_text().splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1]) / 1024
    return float("nan")


def embeddings(n: int, rng: np.random.Generator) -> np.ndarray:
    """n float16 embeddings: 70% in n/100 Gaussian identities with Zipf sizes, 30% one-offs."""
    identities = max(1, n // 100)
    members = int(n * 0.7)
    size = 1 / np.arange(1, identities + 1)
    counts = np.maximum(1, np.floor(size / size.sum() * members)).astype(int)
    owner = np.repeat(np.arange(identities), counts)
    centres = rng.standard_normal((identities, DIMENSIONS)).astype(np.float32)
    centres /= np.linalg.norm(centres, axis=1, keepdims=True)
    x = rng.standard_normal((n, DIMENSIONS)).astype(np.float32) / np.sqrt(DIMENSIONS)
    x *= np.sqrt(SPREAD_SQUARED)
    x[: len(owner)] += centres[owner]
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    return x[rng.permutation(n)].astype("<f2")


def new_library(tmp: str, photos: int):
    """An open database with a source and ``photos`` photos that each have an ok file."""
    conn = db.open_database(Path(tmp) / "imagory.db")
    source = db.create_source(conn, "/x/bench", "Bench", "plain").id
    with db.transaction(conn):
        conn.executemany(
            "INSERT INTO photos (id, content_hash) VALUES (?, ?)",
            [(i, f"{i:032x}") for i in range(1, photos + 1)],
        )
        conn.executemany(
            "INSERT INTO files (id, source_id, photo_id, relative_path, size, modified_time, "
            "content_hash, status, first_seen_at, last_seen_at) "
            "VALUES (?, ?, ?, ?, 1, 1, ?, 'ok', 'z', 'z')",
            [(i, source, i, f"p/{i}.jpg", f"{i:032x}") for i in range(1, photos + 1)],
        )
        conn.execute("UPDATE photos SET primary_file_id = id")
    return conn


def bench_apply() -> None:
    rng = np.random.default_rng(SEED)
    counts = random.Random(SEED).choices([0, 1, 2], weights=[1, 2, 1], k=PHOTOS)  # mean 1.0
    vectors = embeddings(sum(counts), rng)
    with tempfile.TemporaryDirectory() as tmp:
        conn = new_library(tmp, PHOTOS)
        items, used = [], 0
        for photo_id, n in enumerate(counts, 1):
            faces = tuple(
                protocol.Face(
                    (0.1, 0.1, 0.2, 0.2),
                    (0.1,) * 10,
                    0.95,
                    0.5,
                    vectors[used + k].tobytes(),
                )
                for k in range(n)
            )
            used += n
            items.append(protocol.DetectedItem(photo_id, faces))
        t0 = time.perf_counter()
        for start in range(0, PHOTOS, BATCH):
            with db.transaction(conn):
                db.save_detected(conn, MODEL, items[start : start + BATCH])
        seconds = time.perf_counter() - t0
        conn.close()
    batches = -(-PHOTOS // BATCH)
    print(
        f"apply: {PHOTOS:,} photos, {used:,} faces, {batches:,} batches: {seconds:.1f} s "
        f"({PHOTOS / seconds:,.0f} photos/s, {seconds / batches * 1000:.1f} ms per batch), "
        f"peak {peak_mb():.0f} MB"
    )


def timed(label: str, results: dict[str, float], work):
    t0 = time.perf_counter()
    value = work()
    results[label] = time.perf_counter() - t0
    return value


def bench_group(faces: int) -> None:
    rng = np.random.default_rng(SEED)
    vectors = embeddings(faces, rng)
    photos = faces // FACES_PER_PHOTO
    seconds: dict[str, float] = {}
    with tempfile.TemporaryDirectory() as tmp:
        conn = new_library(tmp, photos)
        with db.transaction(conn):
            conn.executemany(
                "INSERT INTO faces (photo_id, model_id, box_x, box_y, box_w, box_h, landmarks, "
                "score, quality, embedding, created_at) "
                "VALUES (?, ?, 0.1, 0.1, 0.2, 0.2, '[]', 0.95, ?, ?, 'z')",
                (
                    (i % photos + 1, MODEL, 0.5 + (i % 50) / 100, vectors[i].tobytes())
                    for i in range(faces)
                ),
            )
        del vectors
        os.environ["PYTHONPATH"] = str(HELPER_FOLDER)  # the helper is its own workspace package
        helper = client.Helper([sys.executable, "-m", "imagory_faces"], Path(tmp) / "helper.log")
        run = db.start_face_run(conn, MODEL, "group")
        sent = timed("read faces", seconds, lambda: db.grouping_faces(conn, MODEL, True))
        request = protocol.Cluster(1, MODEL, GROUP, JOIN, True)

        def ask() -> protocol.Clustered:
            helper.send(request)
            for message in protocol.chunks(1, sent):
                helper.send(message)
            return helper.receive()

        reply = timed("helper (send + cluster + reply)", seconds, ask)
        helper_mb = helper_peak_mb(helper)
        helper.close()
        plan = timed("plan", seconds, lambda: assign.plan_grouping(sent, reply, True))

        def apply() -> None:
            with db.transaction(conn):
                db.apply_grouping(conn, MODEL, plan)
                db.finish_face_run(conn, run, "done", 0, db.unassigned_faces(conn, MODEL), 0)

        timed("apply_grouping", seconds, apply)
        groups = timed("list_face_groups", seconds, lambda: db.list_face_groups(conn, MODEL))
        timed("tiles reads", seconds, lambda: tile_reads(conn, groups))
        conn.close()
    grouped = len(plan.placements)
    print(f"group: {faces:,} faces, {len(groups):,} groups (>= 1 face), {grouped:,} placements")
    for label, value in seconds.items():
        print(f"  {label:34} {value:7.2f} s")
    end_to_end = sum(seconds[k] for k in list(seconds)[:4])
    page = seconds["list_face_groups"] + seconds["tiles reads"]
    print(f"  {'end to end (read..apply)':34} {end_to_end:7.2f} s")
    print(f"  {'page data (list + tiles)':34} {page:7.2f} s")
    print(f"  peak: app {peak_mb():.0f} MB, helper {helper_mb:.0f} MB")


def tile_reads(conn, groups) -> None:
    """The data FaceGroupsController.tiles reads, and the suggestion per group."""
    photos = db.group_suggestion_photos(conn, MODEL)
    rejected = db.group_rejected_people(conn, MODEL)
    hidden = {p.id for p in db.list_people(conn) if p.hidden}
    for group in groups:
        suggest_person(photos.get(group.id, []), rejected.get(group.id, set()) | hidden)


def main() -> None:
    stage = sys.argv[1] if len(sys.argv) > 1 else "all"
    if stage == "apply":
        bench_apply()
    elif stage == "group":
        bench_group(int(sys.argv[2]))
    else:
        here = [sys.executable, str(Path(__file__))]
        for args in (["apply"], ["group", "100000"], ["group", "200000"]):
            subprocess.run([*here, *args], check=True)


if __name__ == "__main__":
    main()
