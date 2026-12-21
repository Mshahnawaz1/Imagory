# Face spike S4: eval script for detection size and thresholds

Branch `spike/faces-eval`, code in `spikes/faces/eval/` (throwaway, builds on S1's `spikes/faces/runtime/pipelines.py`). Plan spikes 2 (detection size) and 3 (thresholds). Written 2026-11-28.

The script is finished and self-tested. **The real numbers come from running it on the author's own photos**; nothing below the "Self-test" heading says anything about real libraries.

## What you run

Pipeline A needs the models in `/home/frontier/projects/imagory/.face-models/` (already there from S1: `yunet-dynamic.onnx` and `face_recognition_sface_2021dec.onnx`). The script never touches `pyproject.toml` or `uv.lock`; use `--no-project` so `uv` doesn't even sync the project:

```
cd /home/frontier/projects/imagory/.claude/worktrees/agent-afc91c6a95a36656f   # or the checkout of spike/faces-eval
RUN="uv run --no-project --with onnxruntime --with numpy --with pillow --with pi-heif python spikes/faces/eval/faces_eval.py"

# 1. Detect. PHOTOS is read only. OUT must be outside the photo folder and outside the repo.
$RUN detect /path/to/photos ~/faces-eval-out --sample 400

# 2. Label ~/faces-eval-out/labels.csv (below), with ~/faces-eval-out/index.html open in a browser.

# 3. Report.
$RUN report ~/faces-eval-out
```

(`--with pi-heif` only matters for HEIC photos; leave it out otherwise. On Windows, run it in WSL or adapt the paths.)

Options: `--sample N` takes a random sample of N photos (same sample each time, `--seed` changes it), `--threads N` for ONNX Runtime (default 1, so the times are per core), `--force` to overwrite an existing `labels.csv` (without it, `detect` refuses, so a labelled sheet is never lost). `report --k 3` is the top-k used for the join score.

What `detect` does: for each photo it decodes at 1,024, 1,600 and 2,048 px (draft mode, EXIF orientation applied, as in the plan) and runs YuNet at each size. From those it builds five **schemes**:

| Scheme | Meaning |
|---|---|
| `s1024`, `s1600`, `s2048` | one pass at that max edge |
| `two1600` | the 1,024 pass, plus faces from a 1,600 pass that overlap no 1,024 face (IoU below 0.4) |
| `two2048` | the same with a 2,048 pass |

Per photo it records faces found and seconds (decode + detect) for each scheme; a two-pass scheme's time is the sum of its two passes. Every distinct face any size found (merged by IoU 0.4) becomes one row to label, with a 160 px crop, taken from the decode size where that face scored highest.

Written to OUT: `labels.csv`, `index.html`, `crops/`, `detections.json` (boxes, landmarks, scores; needed by `report`), `detect.csv` (per photo faces and seconds per scheme). `report` adds `embeddings.npz` (cache: later runs only embed new faces), `report.txt`, `report_detection.csv`, `report_pairs.csv`, `report_join.csv`.

## How to label

Open `index.html` (a plain grid of crops with the file name and which schemes found each face) next to `labels.csv` in a spreadsheet. Rows are in photo order, so the same people tend to sit close together. Fill the `person` column:

- a **name** (any spelling, matched ignoring case: `Anna`, `anna` are the same person; use one consistent name per person, children and the same person at different ages under one name);
- **blank** = a real face you don't know or don't want to label (counts for detection recall, skipped for thresholds);
- **`x`** = not a face (counts as a detection false positive).

Don't delete rows or edit other columns. Save as CSV (UTF-8) with the same name.

### How many faces are enough

- About **300 to 500 faces, of 15 or more named people**, at least **5 faces per person**, and 10 to 20 for the people you most want right. Pairwise numbers at the strict end (precision above 0.99) need thousands of different-person pairs, which 300 faces already give, but recall per person needs several faces each.
- Cover what makes faces hard, because the average hides it: **children** (the same child at 2, 5 and 9), **old and scanned photos**, profiles and half-turned faces, sunglasses and hats, small faces in groups, indoor low light. Two people who look alike (siblings, parent and child) are the most valuable test of the group threshold.
- `--sample 400` of a normal library gives roughly 400 to 1,000 faces, too many to label. Either label only the first 400 to 500 rows, or point `detect` at a folder of photos you picked by hand (one trip, one family event, a scanned album). The sheet is a sample of faces, not of photos, so a biased sheet is fine as long as it is mixed.
- Unlabelled (blank) rows cost nothing, so label the people you recognise quickly and leave the rest blank.
- Detection recall is measured **against the union of the three sizes**: a face that none of them found is invisible. A few photos you know contain faces nobody found are worth a note by hand.

## What the numbers mean

`report` prints and saves four things.

**Detection table** (per scheme). `found` is real faces (labelled with a name or blank, not `x`) that scheme found; `recall` is found divided by all real faces in the sheet; `false_pos` is `x` rows the scheme found. `faces/photo` is the mean faces per photo for that scheme (all faces, true or not). `sec/photo` is mean and 95th percentile of decode + detect on one thread; the last column projects the mean to 100,000 photos on one core, and on 7 workers assuming perfect scaling (the plan's target is under 3 hours for the whole run, which also includes embedding, see below). Look for the cheapest scheme with recall within about 1 point of the best.

**Embedding cost**: milliseconds per face for alignment and SFace. Multiply by faces per photo for the full per-photo cost.

**Same-person pairs** (`report_pairs.csv`, the **group** threshold). Every pair of named faces is "same person" or "different people". At threshold T a pair is linked if its cosine similarity is at least T. `precision` = linked pairs that really are the same person; `recall` = same-person pairs that are linked. The grouping step only links faces above the group threshold, so this is the quantity to keep clean: a wrong link can merge two people into one group. The script recommends the **lowest T with precision at least 0.95**, as precision rises with T and the lowest such T keeps the most recall. Pairwise precision is stricter than group purity in practice (Chinese Whispers needs several links to merge groups), so treat 0.95 as a safe starting point.

**Join and suggest** (`report_join.csv`). This follows the plan: a person's labelled faces are their confirmed faces; for each labelled face (leave that face out) the score against a person is the mean of the top-k cosine similarities to that person's other faces, and the best-scoring person wins. A face "joins" if the best score is at least T. `picked` = faces that reached T, `correct` = those whose best person is the right one, `precision` = correct / picked, `recall` = correct / faces whose person has another labelled face. Faces of people with only one labelled face can never be right, so they act as strangers that must not join anyone. Same table, two targets: **join** (automatic assignment, must be clean) recommends the lowest T with precision at least 0.99; **suggest** (the user confirms, so some wrong ones are fine) the lowest T with precision at least 0.80. If a target isn't reached anywhere, the line says so and gives the most precise threshold: that means the model can't meet that target on your photos at all, which is itself the finding. Targets are constants at the top of the script (`TARGET_PRECISION`).

The plan's starting values for comparison: group 0.40, join 0.45, suggest 0.33. Also check that join is at or above suggest, and that the recommended group threshold is not far below the suggest one.

Caveats to carry into L2: the gallery here is every other labelled face of the person, bigger than what a user has just after confirming a few; the join recall will be lower early on. Faces below the planned quality gate (about 40 px) are included here, so numbers are slightly pessimistic for the gated set. SFace's separation on children and old photos is exactly what the sheet should cover; read the `person` groups with the worst scores by eye if the numbers disappoint.

## Self-test (NOT representative)

`python faces_eval.py selftest` runs `detect` and `report` end to end on the 7 sample images in `/home/frontier/projects/imagory/.face-models/samples/` in a temp folder (removed afterwards; `--keep` keeps it). Labels are filled in from file names: the largest face of each portrait gets the name without its digit (`obama`, `biden`, `merkel`, `macron`), the other faces are blank, and the **smallest face of the Solvay group photo is marked `x`** purely to exercise that path (it is probably a real face, so the one false positive below is fake). Four people, two with two faces each: **the threshold tables are meaningless** (the join table has four faces in it). This only proves the pipeline runs.

Run on the shared, busy machine (load 6 to 12), 2026-11-28:

```
34 faces in 7 photos
Labelled rows: 34  real faces: 33  not a face (x): 1  named: 6  people: 4

scheme   found  recall  false_pos  faces/photo  sec/photo mean   p95   hours/100k photos: 1 core, 7 workers
s1024       25   0.758          0         3.57          0.151  0.229   4.2, 0.6
s1600       30   0.909          0         4.29          0.252  0.395   7.0, 1.0
s2048       30   0.909          1         4.43          0.347  0.515   9.6, 1.4
two1600     32   0.970          0         4.57          0.402  0.620   11.2, 1.6
two2048     33   1.000          1         4.86          0.498  0.726   13.8, 2.0

Embedding cost: 101 ms per face
Mean similarity: same person 0.884, different people 0.136
Recommended group threshold: 0.26  (precision 1.000, recall 1.000)
Recommended join threshold: 0.25 / suggest threshold: 0.25 (precision 1.000)
```

The detection counts match S1's (25, 30, 31 faces at 1,024 / 1,600 / 2,048 on this set; the 31st at 2,048 shows as `found 30` plus the one face marked `x`). The group photo (29 people) dominates the face count, which is why the larger sizes and the two-pass schemes look better than they would on family photos. The similarity separation (same 0.88, different 0.14) is in line with S1.

**Memory:** one process holding both models, detecting at three sizes and embedding, peaked at **about 500 MB** (`/usr/bin/time -v`: 498 to 506 MB; the script's own `ru_maxrss` 494 MB), 7 photos at up to 1,600 px. Under the 1 GB limit. A 12 MP photo decoded to 2,048 px adds only a few tens of MB; detect holds three decoded sizes of one photo at a time. Wall clock 8 to 12 s for the whole self-test.

## Notes and open points

- OUT is refused if it is inside the photo folder or the repo, or contains the photo folder; `detect` also refuses to overwrite `labels.csv` without `--force`. Photos are only opened for reading; the script never writes next to them.
- A photo that fails to decode is skipped with a message and does not stop the run.
- Windows: the script has no Windows-only code (`ru_maxrss` is reported as nan without the `resource` module) but was only run on Linux/WSL.
- `index.html` is a plain grid, no JavaScript and no inline editing. Labelling by editing the CSV was judged simpler than building an editor.
- The two-pass scheme here is the simplest one: always run both passes. The plan could instead run the large pass only on photos where the 1,024 pass found few faces; that saves time but the sheet cannot show it. Compare `two1600`/`two2048` recall with `s1024` and decide if the extra pass is worth its time.
- Worker memory for the real helper (about 500 MB per process with both models) is unchanged by this spike.
