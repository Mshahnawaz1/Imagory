# Plan: face recognition as an extension (V2)

Status: phase 1 shipped in 0.3.0. Phase 0 spikes are done (findings in `docs/archive/face-spike-*.md`) except a hand-labelled threshold run (thresholds were set from weak Takeout labels on 2026-12-03). Phases 2 to 6 are built and merged into `release/v1.0.0`; the Windows checks and the extension release in `docs/tasks.md` are left. Work breakdown in `docs/face-recognition-todo.md`. Decisions marked **(agreed)** were made with the author on 2026-11-24, 2026-11-26 and 2026-11-28. Decisions marked **(proposed)** still need a yes. The PRD changes this plan needs are listed in [PRD and docs impact](#prd-and-docs-impact); nothing here changes the PRD until they are applied.

## Goal

Group the user's photos by the people in them, like Google Photos, fully offline. Face recognition ships as a **separate extension** that the user downloads and installs into an existing Imagory, so the main app stays small (about 50 MB today) for people who don't want faces.

The results join the existing **People** section (PRD §8.9). They add to the person names read from Takeout sidecars and never replace them. Faces found by the model and names from Google can meet in one Person, and only the user confirms that.

## Summary of decisions

| Topic | Decision |
| --- | --- |
| Roadmap | **(agreed)** Faces stay V2. Phase 1 (editable people) needs no extension and ships **in 0.3.0**, built before the phase 0 spikes (which can run in parallel later) |
| Schema for 0.3.0 | **(agreed)** No users depend on earlier schemas, so 0.3.0 drops its unreleased migration 6 and ships one **baseline 7** (camera columns + editable people) with no migrations. An older database (0.2.x at 5, a dev build at 6) is renamed to `imagory.db.old-v<N>`, never deleted, and a fresh one is created, with a log line and a one-line notice. Face tables come later as migration 8 |
| Takeout originals and reset | **(agreed)** The sidecars, and for cleaned sources the cleanup output database, stay the untouched originals for Takeout names. All people edits happen in `imagory.db` only. **Reset to Takeout people** per source restores that source's Takeout links; **Reset all people to Takeout** undoes name-level edits library-wide (see [Reset to Takeout](#reset-to-takeout)) |
| Locking during a face run | **(agreed)** Album edits stay allowed. People edits are blocked only while clustering results are applied. **Scan** pauses the face run, which resumes after the scan. Cleanup needs the run paused (see [Process and threads](#process-and-threads)) |
| Remove from person | **(agreed)** Also rejects that person's faces on the photo, and the tombstone blocks `auto` assignment there |
| Delete person | **(agreed)** Keeps the name as a deleted alias, so scans never recreate it. Typing the name again by hand clears the alias and creates the person afresh. Groups that re-form are shown unnamed, never suggested as the deleted name |
| Auto-joined faces | **(agreed)** Faces joined by the model (`auto`, at or above the join threshold) count in the person's grid, filter and search without confirmation |
| Undo | **(agreed)** None in the first version: confirm dialogs for merge, delete and reset; merges kept in `person_aliases` so names are never lost |
| Cleanup output | **(agreed)** Takeout cleanup output databases never carry face data |
| Unfinished cleanups across a schema bump | **(agreed 2026-11-28)** A cleanup output made at an older schema version still can't be continued (`cleanup/checks.py`); outputs are not migrated. The user starts that cleanup again (the originals are untouched), and the release notes say so |
| Getting the extension | **(agreed)** Manual install from a file. The user downloads a zip from GitHub releases or the website, then uses **Install extension from file…**. An **Open download page** button opens the system browser. The app itself never makes a network call (principle 2 holds) |
| Model licences | **(agreed)** Use models the project may redistribute alongside Imagory. First model: **YuNet** (detection, MIT) + **SFace** (recognition, Apache-2.0). Non-commercial models (InsightFace `buffalo_*`, `antelopev2`, most ArcFace weights) are out |
| Number of models | **(agreed)** One model in the first version. The design supports several, chosen by the user per device |
| Takeout names | **(agreed)** Face groups start unnamed. When most of a group's photos carry the same Takeout name, the app suggests that name. The user accepts or rejects; nothing is named automatically |
| Editable people | **(agreed)** Phase 1 of this plan: rename, merge, add and remove photos, hide and delete people, for Takeout names too. Faces build on it, so the merge and rename UI is built once (PRD §14 open question) |
| When it runs | **(agreed)** **(changed 2026-12-01)** A run starts only from **Find faces**, on the **source** picked in the dialog. Nothing runs by itself, not even after a scan: the user picks the source again to cover new photos. Pause and resume work at any time |
| Platforms | **(agreed)** Windows x64 (main) and Linux x86_64 (best effort), like the app |
| Uninstall | **(agreed)** Removes only the extension program. Face data and names stay and remain browsable. **Delete all face data** is a separate action that asks for confirmation (principle 4) |
| Process model | **(agreed 2026-11-28)** The extension is a separate helper program, launched once per run, talking JSON lines over stdin/stdout. It never opens the database. The app's face thread is the only database writer. One helper process (about 500 MB with both models loaded) with a decode thread pool, not several worker processes, so it fits 8 GB laptops |
| Runtime | **(agreed 2026-11-28)** ONNX Runtime (MIT) + NumPy (BSD) in the helper. The spike found the same faces as OpenCV's `FaceDetectorYN`/`FaceRecognizerSF` (embedding cosine 0.9999) at about half the download (about 88 MB with models against 137 MB) and without FFmpeg, at about 10 to 25% more time per photo. The main app gains no new dependency |
| Where vector math runs | **(agreed 2026-11-28)** Only in the helper: detection, embeddings, clustering and similarity search. The main app stores vectors as BLOBs and never needs NumPy |
| Embedding precision | **(agreed 2026-11-28)** float16 in the database and over the pipe: groups identical to float32 in the spike, 573 against 881 bytes per face. The model entry fixes the format |
| Installed state | **(agreed 2026-11-28)** The version folder under `extensions/faces/` is the only record of what is installed, not a `settings` row. An install for another OS counts as not installed |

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
- Face settings beyond the Face recognition card on the Settings page.

## Principles check

- **Read-only originals:** the helper opens photo files read-only to decode them, exactly like scan workers. It writes only under the data folder. Every face integration test asserts the source folder is unchanged.
- **Offline:** neither the app nor the helper uses the network. The helper's build must not include packages that phone home. CI checks the frozen helper for socket use (see [Testing](#testing)). "Open download page" hands a URL to the system browser and is the only link out, triggered by a click.
- **Disposable cache:** face crop images live under `thumbs/faces/` and regenerate from the original plus the stored box. Embeddings are **not** disposable cache, because recomputing them takes hours, so they live in the database.
- **Hide, never destroy:** face runs never delete people, names or links. Removing a wrong face from a person records a rejection, and nothing else is deleted. Deleting a person, deleting face data and uninstalling all need an explicit, confirmed action.
- **Single writer:** during a face run, the face thread is the only writer of face and people data, like the scan coordinator for scan data. Album edits are small separate transactions that touch neither, so they stay allowed; scans, cleanup and (while results are applied) people edits are not. See [Process and threads](#process-and-threads).

## User experience

Since the UI revamp (`docs/ui-revamp.md`), "the dialog" below is the **Face recognition** card on the Settings page, progress shows in the sidebar footer instead of a status bar, Unnamed groups and Hidden people are tabs of the People page, and a person's Faces strip is a collapsible section under a breadcrumb header.

### Without the extension

Phase 1 adds editing to the existing People section (see [Phase 1](#phase-1-editable-people-in-030)). **Settings › Face recognition** explains what the extension is, how big it is, and that it runs on this computer only. It offers **Open download page** and **Install extension from file…**.

### Installing

1. The user downloads `Imagory-Faces-<version>-windows-x64.zip` (or `-linux-x86_64.tar.gz`) from the release page.
2. **Install extension from file…** picks the archive. The app checks it (see [Install and integrity](#install-and-integrity)), shows name, version, model, licences and size, and asks for confirmation.
3. The app extracts it into `<data folder>/extensions/faces/<version>/`, runs the helper's `hello` handshake to prove it starts, and records it as installed.
4. The dialog now shows **Find faces** with an estimate ("About 12,000 photos. This can take several hours. You can keep using Imagory, and pause at any time.").

### First run

- **Find faces** starts a background face run. The sidebar footer shows progress and offers a pause control.
- Pause gives the batch in progress a moment to finish. If the helper is still busy, Imagory stops it. **Resume** starts from the last saved batch and retries any unfinished photos.
- After detection and grouping finish, **View face results** in the sidebar opens People. It opens **Unnamed groups** when the run produced groups.
- Closing the app during a run stops the helper at once; the batch it was working on is not saved and the next run does it again (changed 2026-11-28, so closing never waits).

### Afterwards

- **Per source:** the **Source** picker shows detection progress for each source, including completed sources with errors. **Find faces**, **Retry failed**, the counts and the estimate cover the selected source. Grouping covers every face in the library. The user starts face detection for each source.
- Settings: `faces.active_model` (the model the face data comes from, set on the first run), `faces.first_run_done` (set when a run ends without being paused), `faces.low_impact`. **Delete all face data** clears the first two.
- A photo is processed once per model, by content hash, so duplicates and moved files are never redone.
- Edited files (`-edited`) are separate photos and are processed separately (their faces usually match the original's).

### People section

The sidebar's People section (closed by default) lists:

1. **Named people**, most photos first, as today. A person's photo count includes photos linked by Takeout, by hand and through faces (confirmed and auto).

On the People page each person is a **round face avatar** with the name under it (agreed 2026-11-28): the chosen cover face, else their best confirmed face, else their best auto face. A person with no faces shows their newest photo cropped round, then their initial. The person bar uses the same avatar.
2. **Unnamed groups** (one entry, shown only with the extension's data present): opens a page of face groups.
3. **Hidden people** at the bottom, collapsed.

**Unnamed groups page** (a new view in the main area, not a dialog):
- A grid of round face crops, one per group, largest groups first, with the face count under each. Groups of 2 faces wait under a closed **Other faces**; hidden groups are listed under a closed **Hidden groups**, with Unhide.
- Each group shows a name box. Typing a name that exists offers to join that person (merge). Typing a new name creates the person.
- A **suggestion chip** appears when Takeout names point to one name: "Is this **Ana**? Yes / No". Yes joins the group to Ana. No records a rejection, so it is not suggested again.
- **Not a person / Hide** hides the group (for strangers in the background, statues, posters).
- Ctrl-click several groups, then **Name these…** gives them all one person (a merge).
- Naming a group confirms each of its faces for the person and removes the group.

**Person view** (opening a person):
- The usual month-grouped grid, filtered to the person, combined with the other filters as today.
- A **Faces** strip above the grid (only for people with faces) to review the person's face crops. Below 15 confirmed faces it suggests confirming more (2026-12-03). Selecting crops and pressing **Not Ana** removes them from the person (a rejection). Each removed face goes back to unassigned.
- **Review suggestions** uses a named person's confirmed faces to find possible matches. The helper ranks faces on demand, and the app shows the best match from each unnamed group with its face count. One answer applies to the whole group. Ungrouped faces are shown individually. Suggestions come in pages of 50 and require the extension.
- Actions: Rename, Merge with…, Hide, Delete person (confirm), Choose cover face.

**Viewer**:
- `F` or the **Faces** button (shown while the photo has faces) toggles face boxes on the photo, with the name under each box (or "Unnamed"). Clicking a box opens a small menu: Name this face, Not this person, Hide this face.
- The info panel lists the photo's people as today, labelled by origin only on hover (Takeout, added by hand, faces).

**Search and filters:** unchanged. The person filter and text search already use `photo_people`, which faces will feed (see [Data model](#data-model)).

## Architecture

### Components

```
Main app (frozen, no NumPy)                       Faces helper (separate frozen program)
--------------------------------                  --------------------------------------
ui/faces_section.py  install, status, run         imagory_faces/__main__.py  protocol loop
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

- **FaceThread** (one `QThread`, like the scan coordinator) starts the helper with `subprocess.Popen` (no console window on Windows: `CREATE_NO_WINDOW`), feeds it batches, reads results, and commits each batch of 32 photos in its own transaction (`imagory/faces/pipeline.py`). It is the **only writer of face and people data** during a face run.
- **What stays usable during a face run (agreed):**
  - Album edits: allowed. They are tiny transactions on `album_photos` and `albums`; SQLite serialises them against the face thread's batch commits.
  - People edits: allowed during detection, which writes only `faces` and `face_scans`. Blocked only during the short apply step after clustering, when assignments and `photo_people` face links are written.
  - **Scan:** clicking it pauses the face run, starts the scan once the face thread has stopped, and then resumes the face run by itself on the same source, including any new photos. A run the user had paused stays paused.
  - Cleanup: needs the face run paused, and a face run can't start during cleanup.
- **Helper:** one process. Inside, a small decode thread pool (Pillow decoding releases the GIL) feeds the model; ONNX Runtime uses its own intra-op threads. Decoding is the largest single cost per photo, so the pool matters more than model threads. One process uses about 500 MB. Default thread count is CPU count minus one, or half with **Low impact** chosen in the dialog, passed as the helper's `--threads N` option when a run starts. The helper sets its own priority to below normal.
- The helper **never opens the database.** It receives absolute file paths and, for clustering, embeddings over the pipe, and returns plain results.
- Main thread: UI only. Face crops for the UI load through the existing `QThreadPool` thumbnail loader with its memory cache.

### Protocol (JSON lines over stdin and stdout)

Each message is one line of UTF-8 JSON. Embeddings are base64 of little-endian float16. stderr goes to `logs/faces-helper.log` (the app keeps one older file, `.1`, once it passes 1 MB).

| Direction | Message | Content |
| --- | --- | --- |
| app → helper | `hello` | protocol version the app speaks |
| helper → app | `hello` | helper version, protocol versions supported, models available (id, embedding size, licence), threads |
| app → helper | `detect` | batch id, model id, max decode edge, face crops folder, items: `{photo_id, path, content_hash}` |
| helper → app | `detected` | per item, in order: faces `[{box, landmarks, score, quality, embedding}]` (embedding float16, base64), or `{error}` |
| app → helper | `cluster` | request id, model id, group and join thresholds, `regroup`; then the faces `{face_id, embedding, person_id (confirmed only), group_id, rejected person ids}` in `faces` chunks of 1,000, then `end` |
| helper → app | `clustered` | step 1 joins `(face id, person id)` and step 2 labels `(face id, label)` |
| app → helper | `similar` | request id, model id, minimum score; then one person's reference faces and the candidates in `faces` chunks, then `end` |
| helper → app | `ranked` | `(face id, score)` for the candidates, best first (for Review suggestions) |
| app → helper | `bye` | exit |

- Versioned: the app refuses a helper whose protocol range doesn't include its own, and says which version to download.
- Batches of 32 photos, one with the helper at a time. Queuing a second one deadlocked on Windows: the app blocked writing it while the helper blocked writing its reply into a 4 KB pipe (changed 2026-12-05).
- **Pause:** the app stops sending batches and gives the helper a short time to finish the current one before stopping it. Closing the app stops the helper immediately. The next run redoes any uncommitted batch. The app counts finished batches, and the helper logs to stderr.
- Message types live in `imagory/faces/protocol.py`, the shared crop rule in `imagory/faces/crops.py`; the helper bundles both (one copy each).
- One bad image returns an error for that item, is logged and counted, and never stops the run (CLAUDE.md rule). Its photo is recorded as `error` so it is not retried on every run; **Retry failed** in the dialog clears those.
- If the helper exits unexpectedly, the in-flight batch is not committed, the run ends with an error message, and the next run redoes that batch.

### Image handling in the helper

- Decode from the **original file** (thumbnails are 320 px, too small for faces in group photos), with Pillow draft mode for JPEGs and `ImageOps.exif_transpose`, down to a maximum edge of 1,024 px for detection, plus a second, larger pass if the author's photos show it is worth the time. The spike found that large close-up faces are missed at 1,600 px and above, while group photos gain faces there; the phase 0 eval on the author's photos decides (`docs/archive/face-spike-eval.md`).
- Coordinates are stored **normalised to the oriented image** (0..1), so they don't depend on the decode size and line up with the viewer, which also applies orientation.
- Alignment: a similarity transform from the 5 YuNet landmarks to the standard 112×112 template (with Pillow's half-pixel offset corrected, so it matches OpenCV's `alignCrop`), then SFace's embedding (128 floats), L2-normalised.
- YuNet's ONNX file from the zoo only accepts 640×640 in ONNX Runtime. The build patches its declared input shape once (a build step using the `onnx` package); results are identical to OpenCV's.
- Face crops for the UI (160 px, JPEG 85) are written in the same pass to `thumbs/faces/ab/cd/<content_hash>-<n>.jpg`. This is app data in the data folder, not a photo folder. Missing crops regenerate on demand **in the main app** with Pillow (no model needed): decode the primary file, apply orientation, cut the stored box with a margin.
- GIF: first frame. HEIC: pi-heif, as in the app.

### Install and integrity

- Archive layout: `extension.json` at the top, the helper folder (PyInstaller `--onedir`), `models/`, `LICENSES/`.
- `extension.json`: `id` (`imagory-faces`), `version`, `protocol` (range), `platform` (`windows-x64` or `linux-x86_64`), `entry` (relative path of the helper executable), `models` (id, name, version, files, embedding size, speed tier, licence), and `files` with a SHA-256 for every file.
- Checks before installing: right platform, protocol range overlaps, every file listed and matching its hash, no path escaping the target folder (zip-slip), no symlinks, total size sane. Any failure refuses the install with a plain message.
- The hash list proves the archive is complete, not who made it (there is no code signing, PRD §4). The release page publishes `SHA256SUMS`, and the install confirmation shows the archive's SHA-256 so a careful user can compare. The install dialog says to download only from the official release page.
- Installed to `<data folder>/extensions/faces/<version>/`; that folder is the record of what is installed. One version at a time; installing a newer one replaces the old folder after the new one passes `hello` and reports the manifest's version.
- Archive paths must be plain portable names: no absolute paths, `..`, links, devices or Windows reserved names (`CON`, `NUL`, …). At most 5,000 files and 1 GB unpacked.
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

- Runs in the helper after a detection run. **Re-group** in Settings runs this step directly on the faces already found across the library. The app streams the active model's embeddings to the helper. At 100,000 photos with about 2 faces each that is about 100 MB over the pipe, a few seconds.
- **Constraints first:** faces the user confirmed for a person stay with that person. Rejections (face × person) are never broken. Clustering only places faces that have no confirmed person.
- **Step 1, join known people:** each unconfirmed face is compared with each person's confirmed faces (mean of the top 3 cosine similarities, against at most 50 confirmed faces per person, the best quality ones, chosen by the app). At or above the **join threshold** it is assigned to that person as `auto`. Between the join and the **suggest threshold** it can be offered in **Review suggestions**, which ranks the candidates on demand with the helper's `similar` (agreed 2026-11-28: always fresh, no stored suggestions).
- **Step 2, group the rest:** build an exact k-nearest-neighbour graph (k = 10, 1,024 × 1,024 blocks of matrix products in NumPy, upper triangle only, discarding hits that can't beat a face's current k-th best), keep edges above the group threshold, then run damped Chinese Whispers with a fixed seed. Measured: 200,000 faces in about 95 s with a 429 MB peak on the author's Ryzen 3 5300U under load. Groups get stable keys: after a re-group, an old group's key goes to the new group holding more than half of its faces (largest overlaps first, one key per group); other groups get new keys. In the spike, 10% new faces changed no keys. The helper stays stateless: the app sends each face's current group and works out the keys itself (`faces/assign.py`), so a hidden or rejected group keeps its state. Groups of one face get no group row.
- Thresholds for SFace cosine similarity: group 0.55, join 0.50, suggest 0.36 (2026-12-03; they started at 0.42, 0.45 and 0.33 from synthetic data). Measured on a sample of the author's Takeout photos (about 1,100 photos, 3,100 faces), with weak labels from photos carrying one face and one name, and pairs of faces on one photo as different people; no face was labelled by hand. At the old values 77 faces shared a group with another face of their own photo (5 now), and with 30 confirmed faces per person about 7% of automatic joins put one person twice on a photo (under 1% now). A margin over the second-best person changed nothing, and a face-size gate did no better than the stricter group threshold. They are stored in the model's entry in `extension.json`, so a new model brings its own thresholds.
- **No quality gate (2026-12-03):** the planned gate (small or poor faces not used as group seeds) was never built, and the threshold run showed it isn't needed at group 0.55. Face quality only picks covers and reference faces.
- **Incremental runs:** unassigned faces awaiting their first grouping pass go through step 1. Those left join the group of their most similar grouped face if it is at or above the group threshold. A full re-group runs when there was none yet, when unassigned faces reach 110% of the count at the last one, or on **Re-group** in the Face recognition dialog. Each group step is a `face_runs` row of kind `group` (status `done` for a full re-group, `joined` for an incremental one).
- **When it runs (2026-11-28):** after every detection run that wasn't paused, on the same helper, which releases its models first so the process stays under 1 GB.
- **Applying results:** one transaction that re-checks each face against edits made while the helper worked: a face confirmed, hidden or deleted since is left alone, a person deleted or rejected since is not joined. People edits are locked only during this step.

### Takeout name suggestions

Pure function in `faces/suggest.py`, tested without Qt or a database:

- For a face group, count the Takeout names (`photo_people` rows with origin `takeout`) on its photos.
- Suggest name N when N is on at least 60% of the group's photos, on at least 3 photos, and no other name is within 20 percentage points. Photos with exactly one detected face count double (their name almost surely belongs to that face).
- Never suggest a person the group was already rejected for, or a hidden person. Those still count as rivals, so a mixed group gets no suggestion (2026-11-28).
- Accepting confirms every face in the group for N (`confirmed`) and joins the group to the existing person. The person keeps its Takeout links.

## Reset to Takeout

The originals for Takeout names are never edited: the sidecars of a Takeout source, and the cleanup output database (`extra_files.people` and its `photo_people`) of a cleaned source. Every rename, merge, hide, removal and deletion lives only in `imagory.db`, so it can be undone from the originals.

- **Reset to Takeout people** (right-click a Takeout or cleaned source, confirmed): for that source's photos, clears `photo_people_removed` tombstones for Takeout links and re-adds the original names as `takeout` links, **through the current aliases**. Name-level edits are global, so a photo of "Ana" rejoins "Ana Smith" if Ana was renamed. Manual links and faces are untouched.
- **Reset all people to Takeout** (People section menu, confirmed): library-wide. It undoes renames, merges, hides and deletes of people that have Takeout links, by dropping their aliases and tombstones and re-deriving names and links from every Takeout and cleaned source. People made only by hand or only through faces, manual links and face assignments stay. When a merged person splits back, its confirmed faces stay with the person that keeps the id and become suggestions for the other.
- Both are pure re-derivations from data already read, so they need no rescan. Rules for routing names through aliases live in one pure function, tested on its own.

## Data model

Phase 1 is part of 0.3.0. 0.3.0 drops its unreleased migration 6 and creates every new database from **baseline 7**: today's baseline, the camera columns and the people changes below. There are no migrations. A database below 7 (0.2.x at 5, a dev build at 6) is renamed to `imagory.db.old-v<N>` (never deleted) and a fresh one is created, with a log line and a one-line notice. This replaces today's silent delete of databases below the baseline. The face tables come later as **migration 8**, which runs in a transaction after the `imagory.db.bak` backup (PRD §9).

### Baseline 7: editable people (phase 1)

```
people            + hidden INTEGER NOT NULL DEFAULT 0              -- cover_face_id: migration 8

photo_people      + origin TEXT NOT NULL                            -- 'takeout' | 'manual' (CHECK);
                                                                    -- 'face' added by migration 8
                  PRIMARY KEY becomes (photo_id, person_id, origin)

photo_people_removed  photo_id, person_id, removed_at               -- user removed this link;
                      PRIMARY KEY (photo_id, person_id)              -- scans and faces never re-add it

person_aliases    name TEXT PRIMARY KEY COLLATE NOCASE,              -- old or merged name
                  person_id INTEGER NULL REFERENCES people(id),      -- NULL: a deleted name,
                  created_at                                         -- never recreated by a scan
```

- A scan that reads a Takeout name looks it up in `person_aliases` first, so a merged or renamed name lands on the right person and a deleted one is not recreated.
- A link listed in `photo_people_removed` is not re-added by a scan or by faces. Adding the photo to the person by hand clears the tombstone. Once faces exist, **Remove from person** also writes `face_rejections` for that person's faces on the photo, so clustering can't re-assign them.
- **Delete person** removes the person and its links and keeps its names in `person_aliases` with `person_id NULL`. Creating a person with that name by hand (new person, rename, or a group's name box) deletes the alias first. Takeout suggestions never offer a deleted name.
- Queries that list or filter people use `DISTINCT` on (photo, person) across origins and exclude hidden people. The grid and search keep working through `photo_people`.

### Migration 8: faces (phase 3)

Also adds `people.cover_face_id INTEGER NULL REFERENCES faces ON DELETE SET NULL`, and rebuilds `photo_people` so its origin CHECK allows `'face'` (SQLite can't change a CHECK in place; rows and the `person_id` index are kept). Built on 2026-11-28 (`imagory/db/schema.py`, SQL in `imagory/db/faces.py`).

```
faces          id, photo_id REFERENCES photos ON DELETE CASCADE, model_id TEXT,
               box_x, box_y, box_w, box_h REAL,           -- normalised to the oriented image
               landmarks TEXT,                            -- JSON, 5 points, normalised
               score REAL, quality REAL,
               embedding BLOB,                            -- float16 little-endian, L2-normalised
               person_id INTEGER NULL REFERENCES people ON DELETE SET NULL,
               assignment TEXT NULL,                      -- 'auto' | 'confirmed' | NULL
               group_id INTEGER NULL REFERENCES face_groups ON DELETE SET NULL,
               hidden INTEGER NOT NULL DEFAULT 0,
               created_at TEXT

face_groups    id, model_id, created_at, hidden INTEGER NOT NULL DEFAULT 0

face_rejections  face_id REFERENCES faces ON DELETE CASCADE,
                 person_id REFERENCES people ON DELETE CASCADE,
                 created_at,  PRIMARY KEY (face_id, person_id)

group_rejections group_id REFERENCES face_groups ON DELETE CASCADE,       -- "Is this Ana? No"
                 person_id REFERENCES people ON DELETE CASCADE,
                 PRIMARY KEY (group_id, person_id)

face_scans     photo_id REFERENCES photos ON DELETE CASCADE, model_id TEXT,
               status TEXT,                               -- 'ok' | 'error'
               face_count INTEGER, error TEXT NULL, scanned_at TEXT,
               PRIMARY KEY (photo_id, model_id)

face_runs      id, model_id, started_at, finished_at, status,
               photos, faces, errors, kind ('detect' | 'group')
```

- **Indexes:** `faces(photo_id)`, `faces(person_id)`, `faces(model_id, group_id)`, `face_rejections(person_id)`, and `faces(group_id)`, added by **migration 9** (2026-11-28): deleting emptied groups scanned every face twice per group without it, 390 s instead of 3 s for a re-group at 100,000 faces. It is a migration of its own because development libraries were already at version 8.
- **Migration 11** adds `faces.pending_grouping`. A successful grouping pass clears the flag for each face it processed in the same transaction that applies the results. Upgrading makes eligible faces available for one more pass, including faces missed after the system clock changed.
- **Link to People:** whenever a face gets a person (auto or confirmed), the photo gets a `photo_people` row with origin `face`, unless a tombstone says otherwise. `auto` links count like confirmed ones in the grid, filter and search (agreed). It goes away when no face of that person remains on the photo. This one rule keeps every existing grid, filter and search query unchanged.
- **Resume needs no saved state:** the work list is "photos with an ok primary file on the chosen source (when reachable) and no `face_scans` row for the active model", read in photo-id order with an `after_id` cursor so the next batch can be queued before the last one is saved. A stopped run simply runs again. A photo that fails is recorded as `error` and replaces any earlier faces of that model on it.
- **Photo identity is the content hash,** so a face row survives moves, renames and rescans. A photo deleted by Remove source or Remove missing loses its faces by cascade; people stay.
- **Size (measured):** about 573 bytes per face with indexes in float16 (881 in float32). 200,000 faces is about 115 MB in `imagory.db`.
- **Delete all face data** (confirmed) deletes `faces`, `face_groups`, rejections, `face_scans`, `face_runs` and `photo_people` rows with origin `face`, plus `thumbs/faces/`. People created only through faces and left with no photos are deleted in the same transaction and named in the confirmation. Takeout and manual links are untouched. Nothing records how a person was created, so "only through faces" means: the person had a face or a face link, and has no other link, no removed link (`photo_people_removed`) and no Takeout name (their own or an alias's). When in doubt the person is kept (decided 2026-11-28).
- When a face loses its person (person deleted, face rejected), its `assignment` is cleared too, by the phase 4 assignment code; the schema only nulls `person_id`.

## Phases

Each phase ends implemented, tested and committed, with docs in sync, before the next starts. Items go into `docs/tasks.md` when the phase starts. Phase 1 comes first and ships in 0.3.0; phase 0 can run in parallel in its own worktree whenever Windows time is free.

### Phase 0: spikes (done 2026-11-28 except items 2 and 3 on the author's photos; findings in `docs/archive/face-spike-*.md`)

1. **Runtime:** YuNet + SFace through ONNX Runtime + NumPy versus OpenCV headless. Compare frozen size on Windows, speed per photo, and the effort of YuNet's post-processing and alignment. Pick one.
2. **Detection size:** 1,024, 1,600 and 2,048 px maximum edge on the author's group photos: faces found versus time.
3. **Thresholds:** label a few hundred faces from the author's own library locally, measure precision and recall for join, group and suggest thresholds.
4. **Speed and scale:** photos per second on the author's Ryzen 3 5300U and on Windows. Clustering time at 200,000 synthetic embeddings.
5. **Licences:** confirm YuNet, SFace, ONNX Runtime, NumPy and their bundled binaries are permissive or LGPL, including model training-data terms.
6. **Frozen helper:** PyInstaller `--onedir` of a hello-world helper with ONNX Runtime on Windows; check start time and antivirus reactions.

Exit: the proposed decisions above are confirmed or changed, with numbers.

### Phase 1: editable people (in 0.3.0)

Branch `feat/editable-people` from `release/v0.3.0`, after this plan is merged there.

- Baseline 7 (drop migration 6, fold its camera columns in) and the rename-aside of older databases with its notice. Update the 0.3.0 changelog ("schema version 7") and CLAUDE.md's "baseline schema (version 5)".
- `db/people.py` editing queries, scanner use of aliases and tombstones, cleanup **Add to library** use of them too.
- Rename (renaming to an existing name asks to merge), Merge with…, Add to person… (People menu and right-click, like Add to album), Remove from person, Hide and Unhide, Delete person (confirm, links only), all in full.
- Reset to Takeout people (per source) and Reset all people to Takeout (library-wide), both confirmed.
- Person view actions in the sidebar menu and the grid header.
- Disabled during scans and cleanup, like albums.
- Tests: unit (alias resolution, tombstones, reset re-derivation), integration (rescan after rename, merge, remove and delete restores nothing it shouldn't; both resets restore exactly the Takeout state; an old database is renamed, not deleted; source folder unchanged), UI.
- Docs: PRD §5, §8.9, §9, §14, §16, glossary (Person), `docs/tasks.md`, changelog, README, site docs.

### Phase 2: extension format and install

- `faces/extension.py`, `faces/protocol.py`, the Face recognition dialog (status, Open download page, Install from file, Verify, Uninstall, Delete all face data).
- A **fake helper** for tests (`tests/fake_faces_helper.py`): speaks the protocol and returns deterministic fake faces from image pixels, so app-side tests need no model.
- A helper skeleton in `extensions/faces/` that answers `hello`, its PyInstaller spec, and a packaging script that writes `extension.json` with hashes.
- Tests: manifest validation, zip-slip, wrong platform, protocol mismatch, corrupt file, replace on upgrade, uninstall keeps data.

### Phase 3: detection runs

- Migration 8, `db/faces.py`, `faces/pipeline.py`, `ui/faces_thread.py`, the real helper's `detect`.
- Find faces, progress, Pause, resume, Retry failed, Low impact, Scan pausing and resuming the run, exclusion with cleanup and with people edits during apply, closing during a run.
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
| Single-writer rule broken | The face thread is the only writer of face and people data; scans pause the run, cleanup and people edits during apply are blocked, album edits are small separate transactions; the helper never opens the database |
| Scope creep (pets, objects, GPU) | Listed as out of scope; the model format leaves room for them later |

## PRD and docs impact

When phase 1 starts, the PRD changes in the same change (CLAUDE.md "Keeping docs in sync"):

- **§3:** non-goals line on faces now points to this plan for V2; principle 1 note that the helper only reads photos.
- **§5:** editable people in 0.3.0 (phase 1); V2 row filled in from this plan.
- **§6.2 (with phase 3):** the face thread is the only writer of face and people data; album edits stay allowed during a face run and Scan pauses it.
- **§8.9 / §14:** editable people and the two resets move out of "needs planning" into requirements; the V2 sketch is replaced by a pointer to this plan.
- **§9:** baseline 7 with the people changes, the rename-aside of older databases, and the faces tables (migration 8, phase 3). The existing note "V2 adds a face-to-person link" stays true.
- **§11:** face data is biometric, local only.
- **§13:** the extension's build, release assets and licences.
- **§16:** decisions log entries for every **(agreed)** row, and for **(proposed)** rows once confirmed.
- **§17 / §18:** face model licence risk updated; question 5 ("V2 details") answered by this plan, new open questions below.
- **GLOSSARY.md:** update **Person** (no longer only from Takeout; drop "Avoid: Face"), add **Face**, **Face group**, **Extension**, **Face model**, **Face run**.
- **README, `frontend/src/content/docs/`, `frontend/design.md`:** only when the feature ships.
- **`docs/architecture.md`:** the helper and the face thread.

## Open questions

1. **Detection size and thresholds:** set from weak Takeout labels on 2026-12-03 (detection stays at 1,024 px: 1,600 px found 12% more faces, with slightly worse join precision and 50% more time). A hand-labelled set with more people, children and old photos would confirm them.
2. **SFace training data:** which dataset the zoo's SFace weights were trained on, and its terms (`docs/archive/face-spike-licences.md`). Ask upstream before the first release.
3. **Higher-accuracy model:** which one, and its licence and training-data terms, once the first version is out.

Settled on 2026-11-26: undo (none; confirm dialogs, merges kept as aliases), unnamed groups placement (an entry inside the People section, as described above), and faces in the cleanup output (never). Settled on 2026-11-28 from the spikes: runtime (ONNX Runtime + NumPy), embedding precision (float16), one helper process.
