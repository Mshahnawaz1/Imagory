# Plan: face recognition as an extension (V2)

Status: planning only, no code yet. Decisions marked **(agreed)** were made with the author on 2026-11-24. Decisions marked **(proposed)** are recommendations the plan rests on and still need a yes. The PRD changes this plan needs are listed in [PRD and docs impact](#prd-and-docs-impact); nothing here changes the PRD until they are applied.

## Goal

Group the user's photos by the people in them, like Google Photos, fully offline. Face recognition ships as a **separate extension** that the user downloads and installs into an existing Imagory, so the main app stays small (about 50 MB today) for people who don't want faces.

The results join the existing **People** section (PRD §8.9). They add to the person names read from Takeout sidecars and never replace them. Faces found by the model and names from Google can meet in one Person, and only the user confirms that.

## Summary of decisions

| Topic | Decision |
| --- | --- |
| Roadmap | **(agreed)** Stays V2. The open V1 and Windows checks come first. Phase 1 (editable people) needs no extension and can ship earlier as V1.x |
| Getting the extension | **(agreed)** Manual install from a file. The user downloads a zip from GitHub releases or the website, then uses **Install extension from file…**. An **Open download page** button opens the system browser. The app itself never makes a network call (principle 2 holds) |
| Model licences | **(agreed)** Only models we may redistribute alongside an MIT app. First model: **YuNet** (detection, MIT) + **SFace** (recognition, Apache-2.0). Non-commercial models (InsightFace `buffalo_*`, `antelopev2`, most ArcFace weights) are out |
| Number of models | **(agreed)** One model in the first version. The design supports several, chosen by the user per device |
| Takeout names | **(agreed)** Face groups start unnamed. When most of a group's photos carry the same Takeout name, the app suggests that name. The user accepts or rejects; nothing is named automatically |
| Editable people | **(agreed)** Phase 1 of this plan: rename, merge, add and remove photos, hide and delete people, for Takeout names too. Faces build on it, so the merge and rename UI is built once (PRD §14 open question) |
| When it runs | **(agreed)** The first run starts from **Find faces**. After that, new photos are processed automatically after each completed scan. Pause and resume work at any time |
| Platforms | **(agreed)** Windows x64 (main) and Linux x86_64 (best effort), like the app |
| Uninstall | **(agreed)** Removes only the extension program. Face data and names stay and remain browsable. **Delete all face data** is a separate action that asks for confirmation (principle 4) |
| Process model | **(proposed)** The extension is a separate helper program, launched once per run, talking JSON lines over stdin/stdout. It never opens the database. The app's face thread is the only database writer |
| Runtime | **(proposed)** ONNX Runtime (MIT) + NumPy (BSD) in the helper, after a spike against OpenCV's `FaceDetectorYN`/`FaceRecognizerSF` (Apache-2.0). The main app gains no new dependency |
| Where vector math runs | **(proposed)** Only in the helper: detection, embeddings, clustering and similarity search. The main app stores vectors as BLOBs and never needs NumPy |

## Scope

**In scope**
- Editable people (phase 1), usable without the extension.
- The extension format: manifest, install from file, integrity check, compatibility check, uninstall.
- The helper program: detect faces, align them, compute embeddings, cluster, answer similarity queries.
- Face runs: background, batched, cancellable, resumable with no saved state, mutually exclusive with scans and cleanup.
- Storing faces, face groups and their links to People in the library database (new migrations).
- UI: Face recognition dialog, unnamed face groups, naming, merging, removing wrong faces, Takeout name suggestions, face boxes in the viewer.
- Builds of the extension for Windows and Linux in CI, release assets, docs.

**Out of scope (first version)**
- In-app downloads or update checks (principle 2).
- Non-permissive models.
- GPU acceleration (DirectML or CUDA). Kept possible by the runtime choice.
- A second model. The format supports it; shipping one is later work.
- Faces in videos, RAW files, or the Takeout cleanup output database.
- Writing face regions into photo files (XMP, MWG regions). Never: principle 1.
- Reading face regions that cameras or other apps stored in XMP. A possible later feature.
- Object, pet, text or scene recognition.
- Sharing or syncing face data between computers.
- A general settings screen. The Face recognition dialog is a feature dialog, like the cleanup wizard (CLAUDE.md excludes settings screens).

## Principles check

- **Read-only originals:** the helper opens photo files read-only to decode them, exactly like scan workers. It writes only under the data folder. Every face integration test asserts the source folder is unchanged.
- **Offline:** neither the app nor the helper uses the network. The helper's build must not include packages that phone home. CI checks the frozen helper for socket use (see [Testing](#testing)). "Open download page" hands a URL to the system browser and is the only link out, triggered by a click.
- **Disposable cache:** face crop images live under `thumbs/faces/` and regenerate from the original plus the stored box. Embeddings are **not** disposable cache, because recomputing them takes hours, so they live in the database.
- **Hide, never destroy:** face runs never delete people, names or links. Removing a wrong face from a person records a rejection, and nothing else is deleted. Deleting a person, deleting face data and uninstalling all need an explicit, confirmed action.
- **Single writer:** during a face run, the face thread is the only database writer, like the scan coordinator. Scans, cleanup, album and people edits are disabled while it runs, and the other way round.

## User experience

### Without the extension

Phase 1 adds editing to the existing People section (see [Phase 1](#phase-1-editable-people)). The Help menu gets **Face recognition…**, which explains what the extension is, how big it is, and that it runs on this computer only. It offers **Open download page** and **Install extension from file…**.

### Installing

1. The user downloads `Imagory-Faces-<version>-windows-x64.zip` (or `-linux-x86_64.tar.gz`) from the release page.
2. **Install extension from file…** picks the archive. The app checks it (see [Install and integrity](#install-and-integrity)), shows name, version, model, licences and size, and asks for confirmation.
3. The app extracts it into `<data folder>/extensions/faces/<version>/`, runs the helper's `hello` handshake to prove it starts, and records it as installed.
4. The dialog now shows **Find faces** with an estimate ("About 12,000 photos. This can take several hours. You can keep using Imagory, and pause at any time.").

### First run

- **Find faces** starts a background face run. The status bar shows progress ("Finding faces: 3,214 of 12,000 photos") with **Pause**.
- Pause cancels the run cleanly; **Find faces** later resumes where it stopped, because each finished photo is committed.
- When detection is done, clustering runs (seconds to a couple of minutes), then the People section shows **Unnamed groups**.
- Closing the app during a run waits for the current batch and stops the helper.

### Afterwards

- After each completed scan, if the extension is installed and the first run has finished once, a face run starts by itself for photos that have no face data yet. A status-bar note says so and offers Pause. **(agreed)**
- A photo is processed once per model, by content hash, so duplicates and moved files are never redone.
- Edited files (`-edited`) are separate photos and are processed separately (their faces usually match the original's).

### People section

The sidebar's People section (closed by default) lists:

1. **Named people**, most photos first, as today. A person's photo count includes photos linked by Takeout, by hand and through confirmed faces.
2. **Unnamed groups** (one entry, shown only with the extension's data present): opens a page of face groups.
3. **Hidden people** at the bottom, collapsed.

**Unnamed groups page** (a new view in the main area, not a dialog):
- A grid of round face crops, one per group, largest groups first, with the photo count under each. Groups smaller than 3 faces are not listed there; they wait under **Other faces**.
- Each group shows a name box. Typing a name that exists offers to join that person (merge). Typing a new name creates the person.
- A **suggestion chip** appears when Takeout names point to one name: "Is this **Ana**? Yes / No". Yes joins the group to Ana. No records a rejection, so it is not suggested again.
- **Not a person / Hide** hides the group (for strangers in the background, statues, posters).
- Ctrl-click several groups, then **Merge** combines them into one person.

**Person view** (opening a person):
- The usual month-grouped grid, filtered to the person, combined with the other filters as today.
- A **Faces** strip above the grid (only for people with faces) to review the person's face crops. Selecting crops and pressing **Not Ana** removes them from the person (a rejection). Each removed face goes back to unassigned.
- **Review suggestions**: faces the model thinks are this person (similar but below the auto-join threshold). Confirm or reject each, in pages of 50.
- Actions: Rename, Merge with…, Hide, Delete person (confirm), Choose cover face.

**Viewer**:
- `F` toggles face boxes on the photo, with the name under each box (or "Unnamed"). Clicking a box opens a small menu: Name this face, Not this person, Hide this face.
- The info panel lists the photo's people as today, labelled by origin only on hover (Takeout, added by hand, faces).

**Search and filters:** unchanged. The person filter and text search already use `photo_people`, which faces will feed (see [Data model](#data-model)).

## Architecture

### Components

```
Main app (frozen, no NumPy)                       Faces helper (separate frozen program)
--------------------------------                  --------------------------------------
ui/faces_dialog.py   install, status, run         imagory_faces/__main__.py  protocol loop
ui/faces_thread.py   FaceThread (QThread),        imagory_faces/decode.py    Pillow + pi-heif,
                     only DB writer during run                               EXIF orientation
faces/extension.py   find, verify, install,       imagory_faces/models/      one module per model:
                     uninstall                                               detect, align, embed
faces/client.py      start helper, send/receive   imagory_faces/cluster.py   graph clustering
faces/protocol.py    message types, versions      imagory_faces/search.py    similarity queries
                     (stdlib only, shared)        imagory_faces/protocol.py  same file as the app's
faces/pipeline.py    pick work, apply results,
                     assignments
faces/suggest.py     Takeout name suggestions
                     (pure)
db/faces.py          all face SQL
db/people.py         grows editing queries
ui/people_view.py    unnamed groups, person faces
```

- `imagory/faces/protocol.py` holds only dataclasses, constants and JSON encoding (stdlib), so both programs can use one copy. The helper build includes it.
- The helper lives in the same repository under `extensions/faces/`, as a **uv workspace member** with its own `pyproject.toml` (ONNX Runtime, NumPy, Pillow, pi-heif). The main app's dependencies and `uv.lock` resolution for the app stay unchanged. **(proposed)**

### Why a separate program

- A PyInstaller-frozen app cannot import new Python packages at runtime (PRD §14), and NumPy plus ONNX Runtime would add 40 MB or more to every download.
- A separate process also isolates crashes: a native crash in the model runtime kills the helper, not the app. The app logs it and offers to retry.
- The helper can run at below-normal priority, so the laptop stays usable.

### Process and threads

- **FaceThread** (one `QThread`, like the scan coordinator) starts the helper with `subprocess.Popen` (no console window on Windows: `CREATE_NO_WINDOW`), feeds it batches, reads results, and commits about 200 photos per transaction. It is the **only database writer** during a face run.
- **Helper:** one process. Inside, a small decode thread pool (Pillow decoding releases the GIL) feeds the model; ONNX Runtime uses its own intra-op threads. Default thread count is CPU count minus one, or half with **Low impact** chosen in the dialog. The helper sets its own priority to below normal.
- The helper **never opens the database.** It receives absolute file paths and, for clustering, embeddings over the pipe, and returns plain results.
- Main thread: UI only. Face crops for the UI load through the existing `QThreadPool` thumbnail loader with its memory cache.

### Protocol (JSON lines over stdin and stdout)

Each message is one line of UTF-8 JSON. Large vectors are base64 of little-endian float32. stderr goes to `logs/faces-helper.log` (rotated by the app).

| Direction | Message | Content |
| --- | --- | --- |
| app → helper | `hello` | protocol version the app speaks |
| helper → app | `hello` | helper version, protocol versions supported, models available (id, embedding size, licence), threads |
| app → helper | `detect` | batch id, model id, options (max decode edge, min face size, thumbs dir), items: `{photo_id, path, content_hash}` |
| helper → app | `detected` | per item: faces `[{box, landmarks, score, quality, embedding}]`, or `{error}` |
| app → helper | `cluster` | model id, thresholds, faces `{face_id, embedding, person_id or null, rejected person ids}` streamed in chunks, then `end` |
| helper → app | `clustered` | `{face_id → group key}`, plus suggested person per group with its similarity |
| app → helper | `similar` | one person's embeddings and candidate face ids; returns ranked candidates (for Review suggestions) |
| either | `cancel`, `bye` | stop after the current item; exit |
| helper → app | `progress`, `log` | optional |

- Versioned: the app refuses a helper whose protocol range doesn't include its own, and says which version to download.
- Batches of 32 photos. The app always has one batch queued ahead so the helper never idles.
- One bad image returns an error for that item, is logged and counted, and never stops the run (CLAUDE.md rule). Its photo is recorded as `error` so it is not retried on every run; **Retry failed** in the dialog clears those.
- If the helper exits unexpectedly, the in-flight batch is not committed, the run ends with an error message, and the next run redoes that batch.

### Image handling in the helper

- Decode from the **original file** (thumbnails are 320 px, too small for faces in group photos), with Pillow draft mode for JPEGs and `ImageOps.exif_transpose`, down to a maximum edge of about 1,600 px for detection (the spike decides the size).
- Coordinates are stored **normalised to the oriented image** (0..1), so they don't depend on the decode size and line up with the viewer, which also applies orientation.
- Alignment: a similarity transform from the 5 YuNet landmarks to the standard 112×112 template, then SFace's embedding (128 floats), L2-normalised.
- Face crops for the UI (160 px, JPEG 85) are written in the same pass to `thumbs/faces/ab/cd/<content_hash>-<n>.jpg`. This is app data in the data folder, not a photo folder. Missing crops regenerate on demand **in the main app** with Pillow (no model needed): decode the primary file, apply orientation, cut the stored box with a margin.
- GIF: first frame. HEIC: pi-heif, as in the app.

### Install and integrity

- Archive layout: `extension.json` at the top, the helper folder (PyInstaller `--onedir`), `models/`, `LICENSES/`.
- `extension.json`: `id` (`imagory-faces`), `version`, `protocol` (range), `platform` (`windows-x64` or `linux-x86_64`), `entry` (relative path of the helper executable), `models` (id, name, version, files, embedding size, speed tier, licence), and `files` with a SHA-256 for every file.
- Checks before installing: right platform, protocol range overlaps, every file listed and matching its hash, no path escaping the target folder (zip-slip), no symlinks, total size sane. Any failure refuses the install with a plain message.
- The hash list proves the archive is complete, not who made it (there is no code signing, PRD §4). The release page publishes `SHA256SUMS`, and the install confirmation shows the archive's SHA-256 so a careful user can compare. The install dialog says to download only from the official release page.
- Installed to `<data folder>/extensions/faces/<version>/`, then `settings` records the installed version and path. One version at a time; installing a newer one replaces the old folder after the new one passes `hello`.
- On each start of the dialog or a run, the app re-checks that the entry file still exists. It does not re-hash every time (too slow for 100 MB); **Verify** in the dialog does.
- Antivirus may flag an unsigned helper. The dialog's error text and the docs explain this, as the README does for the app.

### Models

- A model is one detector plus one recognizer, with an id such as `yunet-2023mar+sface-2021dec`. Embeddings from different models are not comparable, so every face row stores its model id (PRD §9).
- **First model (agreed):** YuNet (ONNX, about 0.3 MB, MIT) and SFace (ONNX, about 37 MB, Apache-2.0), from the OpenCV model zoo. Fast on CPU, accuracy good enough on frontal and near-frontal faces, weaker on children, profiles and old photos.
- **Possible later model (proposed):** a "High accuracy" tier with AuraFace (an ArcFace-style recognizer published under Apache-2.0, about 250 MB) for faster machines. Its licence and training-data terms need checking before it is offered.
- Licences of every model file go into the extension's `LICENSES/` and `THIRD_PARTY_LICENSES.txt`. Before each release, check each model's licence and the terms of its training data, not only the code licence (PRD §17).
- **Active model:** one per library (`settings` key `faces.active_model`). In the first version there is only one; with more, the dialog lists the installed models with a speed and size hint and lets the user switch.
- **Switching models later:** the new model runs over all photos again. Names carry over without user work: a new face that overlaps (box IoU ≥ 0.5) a confirmed face of the old model on the same photo inherits its person. Old-model faces are kept until the user chooses **Remove data from <old model>** (confirmed).

### Clustering

- Runs in the helper after a detection run (and after **Re-group** in the dialog). The app streams the active model's embeddings to it. At 100,000 photos with about 2 faces each that is about 100 MB over the pipe, a few seconds.
- **Constraints first:** faces the user confirmed for a person stay with that person. Rejections (face × person) are never broken. Clustering only places faces that have no confirmed person.
- **Step 1, join known people:** each unconfirmed face is compared with each person's confirmed faces (top-k mean cosine similarity). At or above the **join threshold** it is assigned to that person as `auto`. Between the join and the **suggest threshold**, it becomes a suggestion for that person.
- **Step 2, group the rest:** build a k-nearest-neighbour graph (block matrix products in NumPy, exact; about 200,000² dot products of 128 floats takes on the order of a minute on a laptop CPU, measured in the spike), keep edges above the group threshold, then run Chinese Whispers with a fixed seed for stable results. Groups get stable keys: a group that keeps most of its faces between runs keeps its id, so the UI doesn't reshuffle.
- Starting thresholds for SFace cosine similarity: group about 0.40, join about 0.45, suggest about 0.33 (OpenCV's SFace reference threshold is 0.363). They are tuned on the author's own labelled photos with `scripts/eval_faces.py` (run locally, never committed) and stored in the model's entry in `extension.json`, so a new model brings its own thresholds.
- **Quality gate:** faces below a minimum size (about 40 px on the decoded image), detection score, or sharpness are stored but not used as group seeds. They can still join a person in step 1.
- **Incremental runs:** after a scan, new faces go through step 1 against existing people and groups. A full re-group runs only when unassigned faces have grown by about 10% since the last one, or on **Re-group**.

### Takeout name suggestions

Pure function in `faces/suggest.py`, tested without Qt or a database:

- For a face group, count the Takeout names (`photo_people` rows with origin `takeout`) on its photos.
- Suggest name N when N is on at least 60% of the group's photos, on at least 3 photos, and no other name is within 20 percentage points. Photos with exactly one detected face count double (their name almost surely belongs to that face).
- Never suggest a person the group was already rejected for, or a hidden person.
- Accepting confirms every face in the group for N (`confirmed`) and joins the group to the existing person. The person keeps its Takeout links.

## Data model

Two numbered migrations after the baseline (numbers assigned when they are written; today they would be 6 and 7). Each runs in a transaction after the `imagory.db.bak` backup (PRD §9).

### Migration A: editable people (phase 1)

```
people            + hidden INTEGER NOT NULL DEFAULT 0,
                  + created_at TEXT, + cover_face_id INTEGER NULL   -- set by migration B

photo_people      + origin TEXT NOT NULL DEFAULT 'takeout'          -- 'takeout' | 'manual' | 'face'
                  PRIMARY KEY becomes (photo_id, person_id, origin)

photo_people_removed  photo_id, person_id, removed_at               -- user removed this link;
                      PRIMARY KEY (photo_id, person_id)              -- scans and faces never re-add it

person_aliases    name TEXT PRIMARY KEY COLLATE NOCASE,              -- old or merged name
                  person_id INTEGER NULL REFERENCES people(id),      -- NULL: a deleted name,
                  created_at                                         -- never recreated by a scan
```

- A scan that reads a Takeout name looks it up in `person_aliases` first, so a merged or renamed name lands on the right person and a deleted one is not recreated.
- A link listed in `photo_people_removed` is not re-added by a scan or by faces. Adding the photo to the person by hand clears the tombstone.
- Queries that list or filter people use `DISTINCT` on (photo, person) across origins and exclude hidden people. The grid and search keep working through `photo_people`.

### Migration B: faces

```
faces          id, photo_id REFERENCES photos ON DELETE CASCADE, model_id TEXT,
               box_x, box_y, box_w, box_h REAL,           -- normalised to the oriented image
               landmarks TEXT,                            -- JSON, 5 points, normalised
               score REAL, quality REAL,
               embedding BLOB,                            -- float32 little-endian, L2-normalised
               person_id INTEGER NULL REFERENCES people ON DELETE SET NULL,
               assignment TEXT NULL,                      -- 'auto' | 'confirmed' | NULL
               group_id INTEGER NULL REFERENCES face_groups ON DELETE SET NULL,
               hidden INTEGER NOT NULL DEFAULT 0,
               created_at TEXT

face_groups    id, model_id, created_at, hidden INTEGER NOT NULL DEFAULT 0

face_rejections  face_id REFERENCES faces ON DELETE CASCADE,
                 person_id REFERENCES people ON DELETE CASCADE,
                 created_at,  PRIMARY KEY (face_id, person_id)

group_rejections group_id, person_id, PRIMARY KEY (group_id, person_id)   -- "Is this Ana? No"

face_scans     photo_id REFERENCES photos ON DELETE CASCADE, model_id TEXT,
               status TEXT,                               -- 'ok' | 'error'
               face_count INTEGER, error TEXT NULL, scanned_at TEXT,
               PRIMARY KEY (photo_id, model_id)

face_runs      id, model_id, started_at, finished_at, status,
               photos, faces, errors, kind ('detect' | 'group')
```

- **Indexes:** `faces(photo_id)`, `faces(person_id)`, `faces(model_id, group_id)`, `face_rejections(person_id)`.
- **Link to People:** whenever a face gets a person (auto or confirmed), the photo gets a `photo_people` row with origin `face`, unless a tombstone says otherwise. It goes away when no face of that person remains on the photo. This one rule keeps every existing grid, filter and search query unchanged.
- **Resume needs no saved state:** the work list is "photos with an ok file and no `face_scans` row for the active model". A cancelled run simply runs again.
- **Photo identity is the content hash,** so a face row survives moves, renames and rescans. A photo deleted by Remove source or Remove missing loses its faces by cascade; people stay.
- **Size:** about 600 bytes per face with indexes. 200,000 faces is about 120 MB in `imagory.db`, which is acceptable; float16 would halve it if needed (decide after measuring).
- **Delete all face data** (confirmed) deletes `faces`, `face_groups`, rejections, `face_scans`, `face_runs` and `photo_people` rows with origin `face`, plus `thumbs/faces/`. People created only through faces and left with no photos are deleted in the same transaction and named in the confirmation. Takeout and manual links are untouched.

## Phases

Each phase ends implemented, tested and committed, with docs in sync, before the next starts. Items go into `docs/tasks.md` when the phase starts.

### Phase 0: spikes (throwaway code, findings written up in `docs/archive/`)

1. **Runtime:** YuNet + SFace through ONNX Runtime + NumPy versus OpenCV headless. Compare frozen size on Windows, speed per photo, and the effort of YuNet's post-processing and alignment. Pick one.
2. **Detection size:** 1,024, 1,600 and 2,048 px maximum edge on the author's group photos: faces found versus time.
3. **Thresholds:** label a few hundred faces from the author's own library locally, measure precision and recall for join, group and suggest thresholds.
4. **Speed and scale:** photos per second on the author's Ryzen 3 5300U and on Windows. Clustering time at 200,000 synthetic embeddings.
5. **Licences:** confirm YuNet, SFace, ONNX Runtime, NumPy and their bundled binaries are permissive or LGPL, including model training-data terms.
6. **Frozen helper:** PyInstaller `--onedir` of a hello-world helper with ONNX Runtime on Windows; check start time and antivirus reactions.

Exit: the proposed decisions above are confirmed or changed, with numbers.

### Phase 1: editable people (no extension, can ship as V1.x)

- Migration A, `db/people.py` editing queries, scanner use of aliases and tombstones.
- Rename (renaming to an existing name asks to merge), Merge with…, Add to person… (toolbar and right-click, like Add to album), Remove from person, Hide and Unhide, Delete person (confirm, links only).
- Person view actions in the sidebar menu and the grid header.
- Disabled during scans and cleanup, like albums.
- Tests: unit (alias resolution, tombstones), integration (rescan after rename, merge, remove and delete restores nothing it shouldn't; source folder unchanged), UI.
- Docs: PRD §8.9 and §14, glossary (Person), README, site docs.

### Phase 2: extension format and install

- `faces/extension.py`, `faces/protocol.py`, the Face recognition dialog (status, Open download page, Install from file, Verify, Uninstall, Delete all face data).
- A **fake helper** for tests (`tests/fake_faces_helper.py`): speaks the protocol and returns deterministic fake faces from image pixels, so app-side tests need no model.
- A helper skeleton in `extensions/faces/` that answers `hello`, its PyInstaller spec, and a packaging script that writes `extension.json` with hashes.
- Tests: manifest validation, zip-slip, wrong platform, protocol mismatch, corrupt file, replace on upgrade, uninstall keeps data.

### Phase 3: detection runs

- Migration B, `db/faces.py`, `faces/pipeline.py`, `ui/faces_thread.py`, the real helper's `detect`.
- Find faces, progress, Pause, resume, Retry failed, Low impact, the automatic run after a completed scan, mutual exclusion with scans and cleanup, closing during a run.
- Face crops written by the helper and regenerated on demand by the app.
- Tests with the fake helper: batching, commit per batch, cancel and resume, one bad image, helper crash mid-batch, duplicates processed once, moved files keep faces, source unchanged. Real-model tests are opt-in (see [Testing](#testing)).

### Phase 4: groups, naming and suggestions

- Helper `cluster` and `similar`. The app's assignment rules, the `photo_people` face links, `faces/suggest.py`.
- Unnamed groups page, naming, merge, hide, Takeout suggestions, the person's Faces strip, Review suggestions, cover face.
- Tests: clustering on synthetic Gaussian clusters (stable keys, constraints held, rejections held), suggestion rules (pure), and integration of name, merge and reject followed by a re-group that undoes none of them.

### Phase 5: viewer and polish

- Face boxes in the viewer (`F`), the click menu, info panel origins.
- Performance pass at 100,000 photos (`scripts/bench_faces.py`), light and dark theme check by eye.

### Phase 6: builds, release and docs

- `.github/workflows/faces-build.yml` for Windows and Linux: build the helper, package it, smoke-test `hello` and one `detect` on a generated image, and upload the archives plus `SHA256SUMS`.
- Separate release tag scheme `faces-v<version>`, so the extension can be released without the app (the protocol range keeps them compatible).
- Docs (see below). Windows checks on real Windows, not WSL: install from file, a full run on a real library, antivirus behaviour, pause and close, uninstall.

## Testing

- **Unit (no Qt, no database):** manifest checks, protocol encoding, suggestion rules, assignment rules, IoU carry-over, alias and tombstone logic.
- **Integration (database, no Qt):** face runs against a generated fixture library and the fake helper in a temp library (`tmp_path` + `IMAGORY_LIBRARY`). Every run asserts the **source folder is unchanged** (same files, sizes, mtimes, no new files) using `tests/fs_snapshot.py`.
- **Helper tests (in `extensions/faces/tests/`):** decode and orientation on generated images, alignment maths, clustering on synthetic embeddings, protocol loop.
- **Real-model tests:** opt-in marker (`-m face_model`) that runs the real helper on a local folder named by `IMAGORY_FACE_SAMPLES`. Real photos are never committed (CLAUDE.md). CI's smoke test only checks the helper starts and returns well-formed output for a generated image.
- **Offline check:** the helper's tests run with sockets blocked, and a CI step scans the frozen helper's imports for networking modules that shouldn't be there.
- **UI tests:** dialog states, sidebar entries, unnamed groups page, naming and merge flows, with the fake helper.

## Performance targets (to confirm in phase 0)

- First full run: **100,000 photos in under 3 hours** on a mid-range laptop CPU, with the UI responsive and the machine usable in Low impact mode.
- Incremental run after a scan: proportional to new photos only.
- Grouping 200,000 faces: under 3 minutes.
- Unnamed groups page: first screen within 1 second, using the face crop cache.
- Extension download: aim for under 80 MB compressed, measured in phase 0.

## Privacy

- Face embeddings are biometric data. They stay in `imagory.db` in the user's data folder and are never sent anywhere. Logs never contain embeddings or names.
- The Face recognition dialog says this before the first run, and that a backup of the data folder includes face data.
- **Delete all face data** gives the user a complete way out.
- README and website: say clearly that face recognition is optional, offline, and an extension. Until it ships, the site keeps saying it is planned (`frontend/design.md` rule).

## Risks

| Risk | Mitigation |
| --- | --- |
| Accuracy of SFace on children, profiles, old scans | Suggestions instead of automatic names, rejections that stick, Review suggestions, a higher-accuracy model later |
| Wrong merges spreading names | Only confirmed faces define a person; `auto` joins need the stricter threshold; nothing named without the user |
| Licence of model weights or training data | Phase 0 check, permissive-only rule, licences shipped in the archive |
| Antivirus flags the unsigned helper | Onedir build, clear docs, SHA-256 shown at install |
| Running a downloaded program | Install only from a file the user picked, integrity hashes, docs point to the official release page only |
| Long first run on slow PCs | Pause and resume with no saved state, Low impact mode, estimate shown first |
| Database growth | Measure; float16 embeddings as a fallback |
| Helper and app versions drifting | Protocol range in the manifest and the `hello` handshake, clear "download version X" message |
| Single-writer rule broken | Face runs are mutually exclusive with scans, cleanup and edits; the helper never opens the database |
| Scope creep (pets, objects, GPU) | Listed as out of scope; the model format leaves room for them later |

## PRD and docs impact

When phase 1 starts, the PRD changes in the same change (CLAUDE.md "Keeping docs in sync"):

- **§3:** non-goals line on faces now points to this plan for V2; principle 1 note that the helper only reads photos.
- **§5:** V1.x editable people marked planned (phase 1); V2 row filled in from this plan.
- **§8.9 / §14:** editable people moves out of "needs planning" into requirements; the V2 sketch is replaced by a pointer to this plan.
- **§9:** the people changes (migration A) and the faces tables (migration B). The existing note "V2 adds a face-to-person link" stays true.
- **§11:** face data is biometric, local only.
- **§13:** the extension's build, release assets and licences.
- **§16:** decisions log entries for every **(agreed)** row, and for **(proposed)** rows once confirmed.
- **§17 / §18:** face model licence risk updated; question 5 ("V2 details") answered by this plan, new open questions below.
- **GLOSSARY.md:** update **Person** (no longer only from Takeout; drop "Avoid: Face"), add **Face**, **Face group**, **Extension**, **Face model**, **Face run**.
- **README, `frontend/src/content/docs/`, `frontend/design.md`:** only when the feature ships.
- **`docs/architecture.md`:** the helper and the face thread.

## Open questions

1. **Runtime:** ONNX Runtime + NumPy or OpenCV (phase 0, spike 1).
2. **Detection size and thresholds:** set from the spikes on the author's photos.
3. **Undo:** is a confirm dialog enough for merge and delete, or is an undo for the last people edit needed? PRD §14 asks this too. Proposed: confirm dialogs only in the first version, and merges recorded in `person_aliases` so names are never lost.
4. **Unnamed groups placement:** a sidebar entry as planned, or a tab inside the People section?
5. **Faces in the Takeout cleanup output:** should a cleaned output's database ever carry face data? Proposed: no (it would duplicate the library's).
6. **Higher-accuracy model:** which one, and its licence and training-data terms, once the first version is out.
7. **Embeddings precision:** float32 or float16, after measuring database size.
