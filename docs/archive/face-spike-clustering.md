# Face spike S2: clustering and storage at scale

Plan: `docs/face-recognition.md` (Clustering, Migration 8, Performance targets, Open question 4).
Code: `spikes/faces/clustering/` (throwaway, NumPy only, run with `uv run --with numpy python <script>`).
Raw results: `spikes/faces/clustering/results*.json*`. Everything is seeded (`SEED = 20261128`).

## Setup

- CPU: AMD Ryzen 3 5300U with Radeon Graphics (4 cores, 8 threads), WSL2, NumPy from `uv run --with numpy`, BLAS limited to 4 threads.
- **The machine was shared with 5 other agents** (load average 5 to 12 during the runs, recorded per run in `results.jsonl`). Timings are therefore upper bounds, and repeated runs of the same size varied by up to 1.7x. Peak memory (`resource.getrusage` `ru_maxrss`, one process per measurement) is not affected.
- Synthetic data: 200,000 L2-normalised 128-d float32 vectors. 70% belong to `n/100` identities (2,000 at 200k) with Zipf sizes (1/rank, so the largest identity has 17,000 faces); 30% are one-off faces. Same-identity cosine measured at mean 0.55, std 0.096 (SFace-like). Different identities are random in 128-d (cosine mean 0, std 0.09).
- **Caveat:** this data is cleaner than real photos (no children, profiles, old photos, no identity overlap). Absolute quality numbers are optimistic. The timings, memory and the shape of the threshold curve carry over; the thresholds must still be tuned on real faces with `scripts/eval_faces.py`.

## 1. Grouping time and memory

Exact kNN graph by blocked matrix products, then Chinese Whispers (CW) at the group threshold 0.40, k = 10, block 1024.

| Faces | kNN graph | CW (0.40) | Total | Peak RSS | Load avg |
| --- | --- | --- | --- | --- | --- |
| 50,000 | 5.7 s | 1 s | about 7 s | 132 MB | 6 |
| 100,000 | 30.9 s (block 2048) | 2.6 s | about 34 s | 227 MB | 8 |
| 200,000 | **91 s** | 4 s | **about 95 s** | **429 MB** | 7 |

- **Target: 200,000 faces in under 3 minutes: met**, with block 1024: about 95 s while 5 other agents ran. With block 2048 the same run took 159 s (load 7.6), so the block size matters.
- The plan's guess ("about a minute") was close for the matrix products alone; the cost that dominated my first version was selecting the top-k neighbours, not the 10 TFLOP of dot products. Techniques that mattered:
  1. Only the upper triangle of block pairs is multiplied; each hit feeds both of its nodes (halves the work).
  2. Only products at or above the floor (0.35) are kept (`flatnonzero`), then at most k per node per block.
  3. Hits that cannot enter a node's current top-k (`sim <= k-th best so far`) are dropped before sorting. This was the big win (about 3x), because the large groups (a family with 17,000 faces) otherwise produce hundreds of millions of candidate edges.
  4. Candidates are merged into the per-node top-k every `8 * n` entries.
- **Block size.** Square blocks of B x B float32, so one product is `4 * B^2` bytes: **B = 1024 is 4 MB** (B = 2048 is 16 MB). B = 512, 1024, 2048, 4096 at 50k: 7.3 s, 5.7 s, 8.1 s, 12.1 s. 1024 is fastest (the product stays in cache). Peak RSS is dominated by the 102 MB embedding matrix and the CW edge arrays, not the blocks: the whole 200k run peaks at 429 MB, far below the 1 GB limit and the 600 MB the todo asked for.
- The kNN is exact: results are identical for every block size and compaction setting (checked on the similarity arrays).
- CW is vectorised in NumPy (a random half of the nodes updates per pass, 30 passes at most, fixed seed). This is a damped variant of the sequential algorithm; with a real helper that has no NumPy-free constraint, a sequential implementation is not needed.

## 2. Quality against ground truth (200,000 faces, k = 10)

Pairwise precision, recall, ARI over all faces (one-off faces are their own cluster):

| Group threshold | Precision | Recall | ARI | Groups of 3+ | Largest group |
| --- | --- | --- | --- | --- | --- |
| 0.35 | 0.752 | 1.000 | 0.857 | 4,175 | 19,155 |
| 0.375 | 0.870 | 0.996 | 0.928 | 3,192 | 18,072 |
| 0.40 | 0.954 | 1.000 | 0.976 | 2,131 | 17,434 |
| 0.425 | 0.987 | 1.000 | 0.993 | 2,008 | 17,202 |
| 0.45 | 0.997 | 1.000 | 0.999 | 2,003 | 17,120 |
| 0.475 | 0.999 | 1.000 | 1.000 | 2,003 | 17,110 |
| 0.50 | 1.000 | 0.999 | 1.000 | 2,000 | 17,108 |

(Ground truth has 2,000 identities.) Below 0.40 one-off faces and small identities start to glue onto big groups (2,131 groups at 0.40 against 2,000 real ones; 4,175 at 0.35, where whole identities merge). Precision falls with N at a fixed threshold, because the number of impostor pairs grows with N squared: at 0.40, 0.983 (50k), 0.972 (100k), 0.954 (200k). So **the group threshold has to grow slowly with library size**, or groups must be sanity-checked.

**Recommendation on this data: group threshold 0.42 to 0.45**, not 0.40. The plan's 0.40 is at the edge where precision starts to fall at 200k; real faces have a fatter impostor tail than random 128-d vectors, so expect the right value on real data to be at least as high. Keep it per-model in `extension.json` as planned, and tune with `eval_faces.py`.

**k (neighbours per face), 50,000 faces, threshold 0.40:**

| k | Recall | Precision | kNN time | Edges per node |
| --- | --- | --- | --- | --- |
| 5 | 0.367 | 0.981 | 8.4 s | 3.8 |
| 10 | 1.000 | 0.983 | 5.7 to 11 s | 7.3 |
| 20 | 1.000 | 0.983 | 7.6 s | 14.0 |

k = 5 fragments large groups (the graph falls into small disconnected pieces; recall 0.37). k = 10 and 20 give the same result. **Recommend k = 10, with 15 as a safety margin if real data shows fragmentation.** Memory for the neighbour arrays is `n * k * 8` bytes (16 MB at k = 10, n = 200k).

## 3. Step 1: join known people

500 people with 20 confirmed faces each (10,000 vectors); 20,000 new faces (9,676 belong to those people, the rest are other identities or one-offs). Score = mean of a face's top-m cosines against each person's confirmed faces; best person wins. Block of 1,000 new faces x 10,000 confirmed = 40 MB.

| Score | Join at | Precision | Recall (of known faces) | Wrong joins of unknown faces | Time for 20,000 faces |
| --- | --- | --- | --- | --- | --- |
| top-1 (max) | 0.45 | 0.9998 | 0.996 | 2 | 2.0 s |
| top-1 | 0.40 | 0.986 | 1.000 | 133 | 2.0 s |
| **top-3 mean** | 0.45 | **1.000** | **0.996** | 0 | **2.2 s** |
| top-3 | 0.40 | 0.9995 | 0.999 | 5 | 2.2 s |
| top-5 mean | 0.45 | 1.000 | 0.993 | 0 | 2.2 s |
| top-5 | 0.50 | 1.000 | 0.967 | 0 | 2.2 s |

- 20,000 new faces against 500 x 20 confirmed faces takes about 2 s and 234 MB peak. Cost is linear in new faces times confirmed faces: **100,000 confirmed faces would take about 20 s per 20,000 new faces**, so cap confirmed faces per person used for matching (for example the 50 best) if people get large.
- **top-3 mean at join 0.45** has no wrong joins in this data and loses 0.4% recall. top-1 is the noisiest (133 wrong joins at 0.40). The suggest band (0.33 to 0.45) is noisy on this synthetic data (mostly faces of unknown people), which is expected: suggestions are for the user to confirm.

## 4. Stable group keys

100,000 faces clustered, then 10,000 new faces added (110,000 total, re-clustered from scratch, same seed). Groups of 3 or more faces count as "groups the user sees".

**Rule A (recommended): overlap inheritance.** After a re-group, count for each (old group, new group) pair the faces they share. An old group's key goes to the new group that holds **more than 50% of the old group's faces**. Serve the biggest overlaps first; a new group takes at most one key (the biggest overlap wins, ties go to the older key); every other new group gets a fresh key. This needs the old membership (the `faces.group_id` column already holds it) and one pass.

| Run | Old groups of 3+ | Kept key (rule A, 50%) | Changed | Rule B (lowest face id) changed |
| --- | --- | --- | --- | --- |
| threshold 0.40 | 1,118 | 1,118 | **0 (0%)** | 110 (9.8%) |
| threshold 0.35 (noisy graph) | 2,106 | 2,020 | **86 (4.1%)** | 271 (12.9%) |

- At 0.40 on this data all old groups kept at least 90% of their faces in one new group, so nothing changes. At 0.35, where groups merge and split, 152 groups lost between 10% and 50% of their faces and 11 split in half; rule A changed 86 keys (4.1%), which are the real merges and splits.
- A stricter share costs keys without helping: 0.6 gives 87 changes, 0.75 gives 164 (7.8%). 0.5 is the right cut: "keeps most of its faces".
- **Rule B** (key = smallest face id in the group, no state) changes 10 to 13% of keys because the lowest face often moves; it also needs no saved state. Rejected for being noisy, but it is the fallback if keys must be stateless.
- When a group the user has already named or touched merges into a bigger one, the key rule only decides the key. The confirmed-face constraints stay with the people, so naming is not lost by a key change.

## 5. Transfer and storage

**Base64 over the pipe, 200,000 float32 embeddings** (512 bytes each, JSON line per face, 1,000 faces per batch; 364 MB peak RSS in the whole process including the 102 MB matrix):

| | float32 | float16 |
| --- | --- | --- |
| JSON lines total | 142.9 MB | 74.9 MB |
| encode (per face) | 0.77 s | 0.50 s |
| `json.dumps` | 1.9 s | 1.5 s |
| `json.loads` | 1.3 s | 1.0 s |
| decode (per face) | 1.6 s | 1.2 s |
| one blob: encode / decode | 0.77 s / 0.68 s | 0.30 s / 0.33 s |

A full round trip for 200,000 faces is **about 6 s** (float32), so transfer is not a concern. These timings are with 5 other agents running. A per-face JSON line (about 715 bytes with the id) is fine; a first version holding all 200,000 lines in memory at once reached 1.3 GB, so **stream in batches** (done here at 1,000 faces).

**SQLite file size**, 200,000 rows in the plan's `faces` shape (box 4 REAL, landmarks JSON of 5 points, score, quality, person/assignment/group, `created_at`) with its three indexes (`photo_id`, `person_id`, `model_id + group_id`), after `VACUUM`, default 4 KB pages:

| Embedding | File size | Bytes per face | Insert (200k rows) | Read all embeddings |
| --- | --- | --- | --- | --- |
| none | 56.5 MB | 282 | 8 to 16 s | n/a |
| float16 | 114.7 MB | 573 | 10 to 21 s | 0.3 to 0.7 s |
| float32 | 176.3 MB | 881 | 18 to 19 s | 0.4 to 0.9 s |

The plan's estimate of "about 600 bytes per face, 120 MB" is right for float16 and **about 50% low for float32** (881 bytes, 176 MB with indexes).

**float16 cosine error** (50,000 vectors, 2,000,000 random pairs, and the 365,577 kNN edges):

| | Mean abs error | p99 | Max |
| --- | --- | --- | --- |
| random pairs | 2.1e-5 | 6.8e-5 | 1.9e-4 |
| kNN edges | 2.8e-5 | 9.2e-5 | 1.8e-4 |

Only 4 of 365,577 edges changed side of the 0.40 threshold (2 at 0.45). Grouping the float16-rounded vectors gives **identical** precision, recall and ARI to float32, and the identical clustering (ARI against the float32 result 1.0). Re-normalising after loading is not needed (error 2.0e-5 either way).

## Verdict and recommendations

- **float16 for stored embeddings** is safe for this use: error below 2e-4 per cosine, no change in grouping, 35% smaller database (61 MB less at 200k faces), half the pipe traffic. Convert to float32 on load (`np.frombuffer(blob, np.float16).astype(np.float32)`) before every matrix product. The cost is a change to the plan's `embedding BLOB -- float32` comment and the protocol field; the blob layout must record the dtype (add it to the model id or an `embedding_dtype` setting). If keeping float32 is preferred for simplicity, 176 MB at 200k faces is still acceptable; this is a judgment call for the lead (open question 4).
- **Algorithm:** exact blocked kNN, k = 10 (15 as margin), block 1024 x 1024 float32 (4 MB per product), floor 0.35, per-node top-k merge with k-th best pruning, then Chinese Whispers with a fixed seed. 200,000 faces: about 95 s and 429 MB peak (so grouping runs fine in a helper process with a 1 GB limit).
- **Thresholds on synthetic SFace-like data:** group 0.42 to 0.45, join 0.45 with top-3 mean, suggest 0.33 to 0.45. All three must be confirmed on real faces.
- **Stable keys:** rule A, overlap greater than 50% of the old group, biggest overlap first, one key per new group.

## Open questions for the lead

1. Real SFace impostor distribution: this spike assumes random 128-d impostors. Real faces (siblings, similar ages, twins, children) have a fatter tail, so check the group threshold on the author's labelled photos.
2. Memory in the real helper: embeddings 102 MB (float32) or 51 MB (float16) plus about 300 MB working set at 200k; fine under 1 GB. Confirm whether the helper may hold the whole matrix, or whether the app should stream (the plan says the app streams embeddings to the helper).
3. CW is a vectorised half-update variant here. The helper may be NumPy-only or ship OpenCV; neither needs a different algorithm, but the plan should say "damped Chinese Whispers" rather than the textbook version.
4. Cap on confirmed faces per person used in join matching (suggested 50), to keep step 1 linear in the number of new faces.
5. Whether to store the embedding dtype per row/model (float16 on disk) in migration 8.
