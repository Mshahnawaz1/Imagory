# Face performance pass (F4)

Script: `scripts/bench_faces.py` (synthetic data in a temporary library, one process per
measurement). Run on 2026-11-28 with nothing else running (load average under 1 at the start).

## Machine

AMD Ryzen 3 5300U (4 cores, 8 threads), 7 GB RAM (about 2 GB free), WSL2, Python 3.12, NumPy 2.5.5.

## Commands

    uv run --package imagory-faces python scripts/bench_faces.py            # all three
    uv run --package imagory-faces python scripts/bench_faces.py apply
    uv run --package imagory-faces python scripts/bench_faces.py group 200000

`--package imagory-faces` puts NumPy in the environment; the script starts the real helper from
source (`python -m imagory_faces`, `PYTHONPATH=extensions/faces`) and talks to it through
`client.Helper`, so the numbers include the JSON protocol. Synthetic embeddings are like the
spike's: n/100 Gaussian identities with Zipf sizes holding 70% of the faces, 30% one-offs,
same-identity cosine about 0.55. Thresholds group 0.42, join 0.45.

## Results

| Measurement | Result | Peak memory |
| --- | --- | --- |
| Apply detection results, 100,000 photos (99,667 faces), 3,125 batches of 32, one transaction each | 5.0 s (1.6 ms per batch, about 20,000 photos/s) | app 263 MB |
| Regroup 100,000 faces: helper (send, cluster, reply) | 29.6 s (23.7 s in the first run) | helper 306 MB |
| Regroup 100,000 faces: read faces / plan / `apply_grouping` | 0.6 s / 0.1 s / 3.6 s | app 263 MB |
| Regroup 100,000 faces, end to end | about 34 s | |
| Regroup 200,000 faces: helper | 78.8 s | helper 580 MB |
| Regroup 200,000 faces: read faces / plan / `apply_grouping` | 0.9 s / 0.5 s / 9.7 s | app 485 MB |
| **Regroup 200,000 faces, end to end** | **89.9 s** (target under 180 s: met) | |
| Unnamed groups page data at 100,000 faces (1,175 groups): `list_face_groups` + tiles reads | **296 s before, 1.05 s after the fix below** (0.44 + 0.62) | |
| Same at 200,000 faces (2,640 groups) | 2.8 s after the fix | |

E1 measured 259 s for 200,000 faces on a loaded machine; on a quiet one it is 90 s, so the
clustering pass schedule needed no tuning and the helper is unchanged. Both processes stay under
the 1 GB limit at 200,000 faces (helper 580 MB).

## What changed and why

`db.list_face_groups` computed each group's distinct photo count in a correlated subquery that
sat inside the window query, so SQLite ran it once per face rather than once per group: cost
grew with faces times group size. 296 s at 100,000 faces (4.5 s at 10,000). The count is now one
`GROUP BY group_id` aggregate joined to the window query (same results, the 28 tests in
`tests/integration/test_face_groups_db.py` pass). That file is outside this task's owned list,
so the fix is its own commit for the lead to keep or drop.

## Notes

- The data part of the page is at the 1 s edge at 100,000 faces (1.05 s). Of it, 0.62 s is
  `group_suggestion_photos` (one row per group photo, about 100,000 rows) and 0.44 s the groups
  list. Real libraries have more, smaller groups and Takeout links on photos, which this data
  lacks, so expect the real figure to be somewhat higher. If the page must be under 1 s with
  margin, the next step is reading suggestions only for the tiles on screen.
- Peak memory is read with `ru_maxrss` for the app and `VmHWM` from `/proc` for the helper
  (Linux only).
