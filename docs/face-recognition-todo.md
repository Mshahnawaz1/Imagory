# Face recognition: agent todo

Work breakdown for `docs/face-recognition.md` (the plan holds the decisions; this file holds who
does what, in which order, on which model). Phase 1 (editable people) is done and in 0.3.0. This
file covers phases 0 and 2 to 5 (spikes, install, detection runs, groups and naming, viewer and
polish). It stays live until phase 6 is merged and moves to `docs/archive/` when phase 6 is merged.

Tick a box only when the item is implemented, tested and committed on its branch. Only the lead
edits this file and ticks the **Merged** column.

## Branches

- **`feat/faces`** is the integration branch, made from `release/v0.3.0` on 2026-11-28. Faces ship
  in **1.0.0** (author, 2026-11-28): `main` and `release/v1.0.0` were merged in on 2026-11-28, and
  `feat/faces` merges into `release/v1.0.0` after phase 6.
- Each agent works in its own git worktree on its own branch from `feat/faces`, named in the task
  table. The lead reviews every branch, runs the full tests and ruff, and merges it into
  `feat/faces` (`git merge --no-ff`). Nothing is pushed.
- **Spike branches are not merged.** The lead copies only the findings file
  (`docs/archive/face-spike-<name>.md`) into `feat/faces`. The spike code stays on its branch for
  reference until phase 4 is merged.

## Roles and models

| Role | Model | Use it for |
| --- | --- | --- |
| **Lead** | Opus 5.5, the main session | Contracts, this file, spawning, reviewing every branch, answering agents' questions, merging, plan/PRD/tasks updates |
| **Opus agents** | Opus 5.5 | Data safety and concurrency: archive extraction and install, migration 8, the face pipeline and thread, assignment rules |
| **Sonnet agents** | Sonnet 5.5 | Well-defined modules with a clear contract: spikes, the helper program, Qt dialogs and pages, licence research |
| **Haiku agents** | Haiku 5.5 | Small mechanical tasks with an exact spec: fake helper modes, crop regeneration, benchmarks that record numbers |

## Rules for every agent

1. **Setup:** you start in your own worktree. First `git branch -m <branch from the table>`; if
   `feat/faces` is not an ancestor of `HEAD`, `git merge --ff-only feat/faces`; then `uv sync`. Use a scratch
   `IMAGORY_LIBRARY` of your own for any manual run.
2. **Stay in your files** (the task's "Owns" line). If you need a change elsewhere, including the
   contracts in `imagory/faces/protocol.py` and `client.py`, ask in your final report instead.
   Never edit `PRD.md`, `README.md`, `CLAUDE.md`, `docs/tasks.md`, `docs/face-recognition.md` or
   this file.
3. **Never change `pyproject.toml` or `uv.lock`** unless your task says so. Spikes use
   `uv run --with <pkg> ...`.
4. **Principles:** never write to photo folders (`test_data/` is read-only for you too), no
   network in app or helper code, every integration test that reads photos asserts the source is
   unchanged with `tests/fs_snapshot.py`. Follow CLAUDE.md "Writing code" and "Testing".
5. **Downloads (spikes only):** model files and sample images go to the shared, git-ignored
   `/home/frontier/projects/imagory/.face-models/` (absolute path, outside your worktree). Never
   commit them, never commit real photos.
6. **Machine:** 8 CPUs and about 2 GB of free RAM shared by all agents. While working, run only
   the tests you touch; run `scripts/test.sh all` once at the end. Keep any one process under
   1 GB.
7. **Finish:** `uv run ruff check .`, `uv run ruff format --check .`, the full tests, then commit
   (Conventional Commits, scope `faces`, `ui` or `scripts`, ending with the `Co-Authored-By`
   line) and stop. Final report: what you did, test results, files changed, decisions you made,
   open questions.

## Waves at a glance

| Wave | Task | Model | Branch | Needs | Merged |
| --- | --- | --- | --- | --- | --- |
| 0 | L0 branch, this file, tasks entry | Lead | `feat/faces` | — | [x] |
| 0 | L1 contracts: `faces/protocol.py`, `faces/client.py` (hello), fake helper | Lead | `feat/faces` | — | [x] |
| 1 | S1 spike: runtime, speed, frozen size (plan spikes 1, 4, 6) | Sonnet | `spike/faces-runtime` | wave 0 | [x] |
| 1 | S2 spike: clustering and storage at scale (spike 4, open question 4) | Sonnet | `spike/faces-clustering` | wave 0 | [x] |
| 1 | S3 spike: licences (spike 5) | Sonnet | `spike/faces-licences` | wave 0 | [x] |
| 1 | A extension format and install | **Opus** | `feat/faces-extension` | wave 0 | [x] |
| 1 | B helper skeleton and packaging | Sonnet | `feat/faces-helper` | wave 0 | [x] |
| 1 | C Face recognition dialog | Sonnet | `feat/faces-dialog` | wave 0 (codes against the A contract) | [x] |
| 2 | S4 eval script for detection size and thresholds (spikes 2, 3) | Sonnet | `spike/faces-eval` | S1 | [x] |
| 2 | L2 runtime decision, plan and PRD updates, author sign-off | Lead | `feat/faces` | S1, S2, S3 | [x] |
| 2 | A2 install checks: other-OS install, Windows reserved names, hello version = manifest | Haiku | `feat/faces-install-checks` | L2 | [x] |
| 2 | G end-to-end install of a packaged helper, real-app check | Sonnet | `feat/faces-install-e2e` | A, B, C | [x] |
| 3 | D2 phase 3 contracts (`protocol.py` detect, `client.Helper`, `faces/crops.py`) | Lead | `feat/faces` | L2 | [x] |
| 3a | D1 migration 8 and `db/faces.py` | **Opus** | `feat/faces-db` | L2 | [x] |
| 3a | D3 real helper `detect` | Sonnet | `feat/faces-helper-detect` | L2 | [x] |
| 3a | D4 fake helper `detect` | Haiku | `feat/faces-fake-detect` | L2, A2 (same file) | [x] |
| 3a | D7 crop regeneration in the app | Haiku | `feat/faces-crops` | L2 | [x] |
| 3b | D5 `faces/pipeline.py` | **Opus** | `feat/faces-pipeline` | D1, D4 | [x] |
| 3c | D6 face thread and wiring | **Opus** | `feat/faces-run` | D5 | [x] |
| 4 | L4 phase 4 contracts (protocol grouping messages, dataclasses, `ui/face_crops.py`) | Lead | `feat/faces` | wave 3 | [x] |
| 4a | E1 helper `cluster` and `similar` | Sonnet | `feat/faces-helper-cluster` | L4 | [x] |
| 4a | E1f fake helper `cluster` and `similar` | Haiku | `feat/faces-fake-cluster` | L4 | [x] |
| 4a | E2 `faces/suggest.py` | Sonnet | `feat/faces-suggest` | L4 | [x] |
| 4a | E3 assignment rules, `db/face_groups.py`, people edits with faces | **Opus** | `feat/faces-assign` | L4 | [x] |
| 4a | E4 Unnamed groups page | Sonnet | `feat/faces-groups-page` | L4 | [x] |
| 4a | E5 person Faces strip, Review suggestions, round covers | Sonnet | `feat/faces-person-faces` | L4 | [x] |
| 4b | E6a grouping step, Re-group, apply lock | **Opus** | `feat/faces-grouping` | E1f, E3 | [x] |
| 4c | E6b wiring the pages | Sonnet | `feat/faces-people-wiring` | E2, E4, E5, E6a | [x] |
| 5 | L5 phase 5 contracts (this file) | Lead | `feat/faces` | phase 4 | [x] |
| 5a | F1 face boxes in the viewer, click menu, Hide this face | **Opus** | `feat/faces-viewer` | L5 | [x] |
| 5a | F2 info panel people origins | Sonnet | `feat/faces-origins` | L5 | [x] |
| 5a | F3 phase 4 polish list | Sonnet | `feat/faces-polish` | L5 | [x] |
| 5b | F4 performance pass (`scripts/bench_faces.py`), on a quiet machine | Sonnet | `feat/faces-bench` | F1, F2, F3 merged | [x] |
| 5c | L6 theme check by eye (run-app, both themes), dialog spacing | Lead | `feat/faces` | F4 | [x] |
| 6 | L7 phase 6 contracts; release checklist and Windows checks in `docs/tasks.md`; PRD §13 | Lead | `feat/faces` | phase 5 | [x] |
| 6a | G1 `faces-build.yml`: build, smoke test, offline check, `SHA256SUMS` (Windows, Linux) | Sonnet | `feat/faces-ci` | L7 | [x] |
| 6a | G2 user docs: README, site docs, `frontend/design.md`, `docs/architecture.md` | Sonnet | `feat/faces-docs` | L7 | [x] |

## Wave 0 (lead, on `feat/faces`)

### L0 branch and docs
- [x] `feat/faces` from `release/v0.3.0`; `.face-models/` git-ignored
- [x] This file; a "Face recognition (V2)" entry in `docs/tasks.md` pointing here

### L1 contracts
- [x] `imagory/faces/protocol.py`: `PROTOCOL_VERSION = 1`, `Hello`, `HelloReply`, `ModelInfo`, `Bye`, `encode`, `decode_request`, `decode_reply`, `supports`, `ProtocolError`. Stdlib only. Phase 3 adds `detect`, `detected`, `cancel`, `progress`; phase 4 adds `cluster`, `similar`
- [x] `imagory/faces/client.py`: `hello(command: list[str], timeout=15.0) -> HelloReply`, raising `HelperError` with a message for the user (start failure, silence, garbage, protocol mismatch)
- [x] `tests/fake_faces_helper.py`: `command(mode="ok")` with modes `ok`, `old`, `silent`, `garbage`; `FAKE_MODEL`
- [x] Tests: `tests/unit/test_faces_protocol.py`, `tests/integration/test_faces_client.py`

## Contracts for wave 1

### Archive and `extension.json`

```
Imagory-Faces-<version>-<platform>.zip   (Windows)   or .tar.gz (Linux)
  extension.json
  imagory-faces/            PyInstaller --onedir output; entry is inside
  models/                   .onnx files (empty in phase 2)
  LICENSES/                 one text file per bundled component
```

```json
{
  "id": "imagory-faces",
  "version": "0.1.0",
  "protocol": {"min": 1, "max": 1},
  "platform": "linux-x86_64",
  "entry": "imagory-faces/imagory-faces",
  "models": [
    {"id": "yunet-2023mar+sface-2021dec", "name": "YuNet + SFace", "embedding_size": 128,
     "speed": "fast", "licence": "MIT (YuNet), Apache-2.0 (SFace)",
     "files": ["models/face_detection_yunet_2023mar.onnx",
               "models/face_recognition_sface_2021dec.onnx"],
     "thresholds": {"group": 0.40, "join": 0.45, "suggest": 0.33}}
  ],
  "files": {"imagory-faces/imagory-faces": "<sha256 hex>", "LICENSES/onnxruntime.txt": "<sha256>"}
}
```

- `platform` is `windows-x64` or `linux-x86_64`. `entry` ends in `.exe` on Windows.
- `files` lists every file in the archive except `extension.json`, with `/` separators. Folders are
  not listed. `models` may be `[]` (phase 2 skeleton).

### `imagory/faces/extension.py` (task A implements, task C calls)

```python
EXTENSION_ID = "imagory-faces"
DOWNLOAD_PAGE = "https://github.com/Mshahnawaz1/Imagory/releases"

class ExtensionError(Exception): ...           # message is shown to the user as is

@dataclass(frozen=True)
class ModelEntry:
    id: str; name: str; embedding_size: int; speed: str; licence: str
    files: tuple[str, ...]; thresholds: Mapping[str, float]

@dataclass(frozen=True)
class Manifest:
    id: str; version: str; protocol_min: int; protocol_max: int; platform: str; entry: str
    models: tuple[ModelEntry, ...]; files: Mapping[str, str]   # relative path -> sha256

@dataclass(frozen=True)
class ArchiveInfo:                               # what the install confirmation shows
    manifest: Manifest; archive_sha256: str; unpacked_size: int

@dataclass(frozen=True)
class Installed:
    manifest: Manifest; folder: Path             # <data folder>/extensions/faces/<version>

def current_platform() -> str | None             # None on an unsupported OS or CPU
def inspect_archive(archive: Path) -> ArchiveInfo   # every check, nothing written; ExtensionError
def install(archive: Path, root: Path) -> Installed # inspect, extract, client.hello, swap in
def installed(root: Path) -> Installed | None    # None if nothing installed
def entry_exists(inst: Installed) -> bool        # cheap check on each dialog open
def helper_command(inst: Installed) -> list[str]
def verify(inst: Installed) -> list[str]         # relative paths missing or changed; [] = ok
def uninstall(root: Path) -> None                # removes extensions/faces/ only
```

- **Installed state lives on disk, not in `settings`** (lead decision, a change from the plan's
  "settings records the installed version"): `installed()` reads the one version folder under
  `<root>/extensions/faces/`. One source of truth; uninstall can't leave a stale row.
  `faces.active_model` stays a setting, from phase 3.
- `install` and `verify` are slow (hashing about 100 MB, starting the helper). The dialog runs
  them off the main thread.

## Wave 1 tasks

### S1 spike: runtime, speed, frozen size (Sonnet, `spike/faces-runtime`)
Plan spikes 1, 4 (photo speed) and 6 (Linux part). Owns `spikes/faces/runtime/` and
`docs/archive/face-spike-runtime.md`. Throwaway code, committed on the spike branch only.
- [x] Download YuNet (`face_detection_yunet_2023mar.onnx`) and SFace
  (`face_recognition_sface_2021dec.onnx`) from the OpenCV model zoo, plus a few freely licensed
  sample images with faces (OpenCV samples or the zoo's examples), into `.face-models/`. Record
  URLs, sizes and SHA-256
- [x] Pipeline A: ONNX Runtime + NumPy. YuNet pre- and post-processing (priors, decode, NMS),
  5-point similarity transform to the 112x112 template, SFace embedding, L2-normalised. Pillow
  decode with draft mode and `exif_transpose`
- [x] Pipeline B: `opencv-python-headless` `FaceDetectorYN` + `FaceRecognizerSF` on the same input
- [x] Agreement: same faces found (box IoU), embedding cosine between A and B on the same face,
  and the same-person vs different-person cosine on the samples
- [x] Speed: photos per second for decode + detect + align + embed at max edge 1,024, 1,600 and
  2,048, single process with 1 and 7 intra-op threads, on `test_data/test_plain` (read-only) and
  the samples. Record `lscpu` model name
- [x] Frozen size on Linux: PyInstaller `--onedir` hello-world helper for A (onnxruntime, numpy,
  Pillow, pi-heif) and for B (opencv-headless, numpy, Pillow, pi-heif): folder size, `.tar.gz`
  size, cold and warm start time. Note what must be checked on Windows
- [x] Findings: a table per measure, a recommendation (A or B) with reasons, the effort of
  porting A into the helper, and the code paths phase 3 can reuse

### S2 spike: clustering and storage at scale (Sonnet, `spike/faces-clustering`)
Plan spike 4 (clustering) and open question 4. Owns `spikes/faces/clustering/` and
`docs/archive/face-spike-clustering.md`. NumPy only, via `uv run --with numpy`.
- [x] Synthetic data: 200,000 L2-normalised 128-d vectors: about 2,000 identities with
  Zipf-like sizes, intra-identity cosine around SFace's (mean about 0.55, spread 0.1), plus 30%
  one-off faces. Seeded
- [x] Exact kNN graph with block matrix products (block size chosen to stay under 600 MB), edges
  above the group threshold, Chinese Whispers with a fixed seed. Time and peak memory
  (`resource.getrusage`) at 50k, 100k and 200k
- [x] Quality against ground truth (pairwise precision and recall, or ARI) across group
  thresholds 0.35 to 0.50
- [x] Step 1 join: top-k mean cosine against 500 people with 20 confirmed faces each; time for
  20,000 new faces
- [x] Stable keys: add 10% new faces, re-cluster, and show a rule that keeps a group's key when
  it keeps most of its faces. Measure how many keys change
- [x] Transfer and storage: base64 encode and decode time for 200k float32 embeddings; SQLite
  file size for 200k face rows in the plan's `faces` shape with its indexes, float32 vs float16,
  and cosine error from float16
- [x] Findings with numbers, a recommended k, block size, and float32 or float16

### S3 spike: licences (Sonnet, `spike/faces-licences`)
Plan spike 5. Owns `docs/archive/face-spike-licences.md` only. Web research; cite a URL for every
claim.
- [x] YuNet and SFace: licence of the weights and code in the OpenCV model zoo, the training data
  each was trained on, and that data's terms (for example WIDER FACE, CASIA-WebFace, MS-Celeb-1M).
  Say plainly whether training-data terms limit redistribution alongside Imagory
- [x] ONNX Runtime, NumPy (and its bundled OpenBLAS and gfortran runtime), opencv-python-headless
  (and what its wheel bundles, such as FFmpeg), Pillow, pi-heif (libheif, libde265), and the
  PyInstaller bootloader: licence, bundled third-party binaries, notice files the archive must
  carry
- [x] AuraFace (the possible later model): licence and training-data terms, briefly
- [x] A verdict table (OK / OK with notices / not OK) and the list of files `LICENSES/` must hold

### A extension format and install (Opus, `feat/faces-extension`)
Owns `imagory/faces/extension.py`, `imagory/paths.py` (add `extensions_dir(root)` only),
`tests/unit/test_faces_extension.py`, `tests/integration/test_faces_install.py`. Implements the
contract above exactly.
- [x] Manifest parsing and validation into the dataclasses: wrong id, bad version, missing keys,
  unknown platform, `entry` not in `files`, model files not in `files`
- [x] `inspect_archive` for `.zip` and `.tar.gz`: right platform, protocol range includes
  `PROTOCOL_VERSION`, every archive file listed in `files` and every listed file present, hashes
  match, no absolute paths or `..` (zip-slip), no symlinks, hard links or devices, at most 5,000
  members and 1 GB unpacked. Each failure is an `ExtensionError` with a plain message
- [x] `install`: extract into a staging folder under `extensions/faces/`, make `entry` executable
  on Linux, run `client.hello(helper_command(...))`, then swap it in and remove the previous
  version folder only after the new one answered. Any failure removes the staging folder and
  leaves the old install working. Never writes outside `<root>/extensions/faces/`
- [x] `installed`, `entry_exists`, `helper_command`, `verify`, `uninstall` (removes the program
  only; nothing else in the data folder changes)
- [x] Tests build archives in code (zip and tar) with a small entry script that runs
  `tests/fake_faces_helper.py`, or monkeypatch `client.hello`. Cover: good install, upgrade
  replaces the old version, failed hello keeps the old version, each rejection above, `verify`
  finds a changed file, uninstall leaves `imagory.db`, `thumbs/` and `logs/` untouched

### B helper skeleton and packaging (Sonnet, `feat/faces-helper`)
Owns `extensions/faces/` (new), the root `pyproject.toml` workspace lines and `uv.lock` (via
`uv` only, never by hand), and `.gitignore` additions for build output.
- [x] `extensions/faces/` as a uv workspace member: its own `pyproject.toml` (package
  `imagory_faces`; dependencies kept to what the skeleton needs now). The main app's
  dependencies stay unchanged; check `uv sync` and `uv run python -m imagory` still work
- [x] `imagory_faces/__main__.py`: the protocol loop over stdin and stdout using the **same**
  `imagory/faces/protocol.py` (one copy; the helper imports it, and the build bundles it, not a
  copy in the repo). Answers `hello` (version, protocol range, `models: []` for now, threads),
  exits on `bye` or end of input, logs to stderr, sets below-normal priority
- [x] Tests in `extensions/faces/tests/` (run by `uv run pytest extensions/faces/tests`), with
  sockets blocked: hello round trip through `imagory.faces.client.hello` with `[sys.executable,
  "-m", "imagory_faces"]`, end of input, unknown message logged and skipped
- [x] PyInstaller `--onedir` spec and `extensions/faces/package.py`: builds the helper, copies
  `models/` and `LICENSES/` if present, writes `extension.json` (contract above) with SHA-256s,
  and writes the `.zip` or `.tar.gz` for the current platform. Build once on Linux and check
  `client.hello` against the frozen entry
- [x] A short `extensions/faces/README.md`: build steps, layout, and that it must be built on the
  target OS

### C Face recognition dialog (Sonnet, `feat/faces-dialog`)
Owns `imagory/ui/faces_dialog.py`, the Help menu line in `imagory/ui/main_window/window.py`,
`tests/ui/test_faces_dialog.py`. Codes against the `extension.py` contract; until A merges, tests
monkeypatch those functions (`monkeypatch.setattr(extension, "installed", ...)`). If
`extension.py` isn't on your branch yet, create a stub with the contract's signatures that raise
`NotImplementedError`, and say so in your report (the lead drops it at merge).
- [x] Help menu: **Face recognition…** opens the dialog
- [x] Not installed: what the extension is, its size (about 80 MB), that it runs on this computer
  only and stores face data in the data folder; **Open download page** (`QDesktopServices` with
  `DOWNLOAD_PAGE`; the only link out) and **Install extension from file…** (`.zip`, `.tar.gz`)
- [x] Install flow: `inspect_archive` off the main thread, then a confirmation showing name,
  version, models, licences, unpacked size, the archive's SHA-256, and "Download only from the
  official release page". `install` off the main thread with a busy state; errors shown as is
- [x] Installed: version, models and licences, **Verify** (off the main thread; lists changed
  files), **Uninstall** (confirm: "Face data and names stay"). Entry missing: says so and offers
  install again. No **Find faces** yet (phase 3)
- [x] Theme tokens from `ui/theme.py` like the other dialogs; both themes. UI tests for each state
  and flow with `qtbot`; then the `run-app` check with a screenshot of the dialog in both themes

## Wave 2 tasks

### S4 eval script (Sonnet, `spike/faces-eval`), after S1
- [x] A local script, from S1's pipeline A (or B), that the author runs on their own photos:
  writes face crops and a labelling sheet (CSV) to a folder outside the repo, then reads the
  filled-in labels and reports faces found per detection size (1,024 / 1,600 / 2,048) and time,
  and precision and recall for the join, group and suggest thresholds. Instructions in its
  findings file. Never reads or writes inside photo folders except to read photos

### L2 decisions (lead)
- [x] Read S1 to S3; pick the runtime; fill numbers into the plan's **(proposed)** rows; ask the
  author to confirm before the plan changes
- [x] Copy the findings files into `feat/faces`; update `docs/face-recognition.md`, PRD §13, §16,
  §17 for what was decided
- [x] Split phase 3 into tasks here

### G end-to-end install (Sonnet, `feat/faces-install-e2e`), after A, B, C
- [x] Package the real helper skeleton with B's script, install it through the dialog's code path
  into a scratch library, check status, Verify and Uninstall; an integration test that builds the
  archive from the non-frozen helper (no PyInstaller in tests)
- [x] `run-app` check: open Help → Face recognition… in both states, screenshots in both themes

## Phase 3: detection runs

Waves: **3a** D1, D3, D4, D7 in parallel; **3b** D5 after D1 and D4; **3c** D6 after D5.
Detection uses one pass at 1,024 px until the author's eval run says otherwise (the app passes
`max_edge`, so a second pass is a helper change only).

### D2 contracts (lead, done)
- [x] `protocol.py`: `DetectItem`, `Detect` (batch id, model id, `max_edge`, `crops_dir`, items), `Face` (box, landmarks, score, quality, float16 embedding as bytes, base64 in JSON), `DetectedItem` (faces or `error`), `Detected`. No `cancel` message: Pause stops sending batches, the in-flight batch finishes and is committed; closing the app kills the helper and the next run redoes that batch
- [x] `client.Helper(command, log_path)`: start with stderr to the log, shake hands (`.info`), `send`, `receive`, `close` (bye, then kill after a timeout), `kill` (from another thread too)
- [x] `faces/crops.py`: `crop_relative_path(model_id, content_hash, index)` and `crop_rect(box, width, height)`, `CROP_SIZE = 160`, `CROP_QUALITY = 85`. Helper and app both use it

### Contract: `imagory/db/faces.py` (D1 implements; D5, D6 call)

```python
@dataclass(frozen=True)
class FaceWork:
    photo_id: int; path: Path; content_hash: str   # path: the photo's primary file, absolute

@dataclass(frozen=True)
class FaceCounts:
    photos: int; done: int; errors: int; faces: int   # photos = all photos with an ok file

def face_work(conn, model_id: str, limit: int, after_id: int = 0) -> list[FaceWork]
    # photos with an ok primary file on an online source and no face_scans row for model_id,
    # by photo id after after_id (pass the last id handed out to queue the next batch
    # before saving; start each run from 0); resume needs no saved state
def save_detected(conn, model_id: str, items: Sequence[protocol.DetectedItem]) -> None
    # per item: replace that photo's faces and face_scans row for the model ('ok' + face_count,
    # or 'error' + message). Caller commits (one transaction per batch)
def clear_face_errors(conn, model_id: str) -> int        # Retry failed
def face_counts(conn, model_id: str) -> FaceCounts
def start_face_run(conn, model_id: str, kind: str) -> int
def finish_face_run(conn, run_id: int, status: str, photos: int, faces: int, errors: int) -> None
def delete_all_face_data(conn) -> list[str]
    # every face table, photo_people rows with origin 'face', and people left with no photos
    # that only faces created; returns those people's names. Caller commits and removes
    # thumbs/faces/
```

### Contract: `imagory/faces/pipeline.py` (D5 implements; D6 calls)

```python
BATCH_SIZE = 32

@dataclass(frozen=True)
class RunResult:
    photos: int; faces: int; errors: int; stopped: bool

def run_detection(conn, helper: client.Helper, model_id: str, crops_dir: Path, max_edge: int,
                  should_stop: Callable[[], bool],
                  on_progress: Callable[[FaceCounts], None]) -> RunResult
    # keeps one batch queued ahead; commits each Detected batch; checks should_stop between
    # batches, then drains what's in flight and returns stopped=True. HelperError propagates
    # with the in-flight batch uncommitted
```

### D1 migration 8 and `db/faces.py` (**Opus**, `feat/faces-db`)
Owns `imagory/db/schema.py` (migration 8 only), `imagory/db/faces.py`, `imagory/db/__init__.py`
(re-exports), `tests/integration/test_faces_db.py`, `tests/unit/` migration tests if any.
- [x] Migration 8 exactly as the plan's "Migration 8" (float16 embeddings, `people.cover_face_id`, indexes), run in a transaction after the `.bak` copy like any migration. Tests: a baseline-7 library with data migrates, data kept; a new library gets 8
- [x] The contract functions above, all SQL in `db/faces.py`. `delete_all_face_data` never touches Takeout or manual links, or people that have them
- [x] Tests: work list skips scanned, missing, offline-source photos and resumes; duplicates (same hash, two files) processed once; a moved file keeps its faces; `save_detected` twice replaces; errors and Retry failed; counts; delete-all keeps Takeout/manual people and names face-only ones

### D3 real helper `detect` (Sonnet, `feat/faces-helper-detect`)
Owns `extensions/faces/` (and its `pyproject.toml`/`uv.lock` changes through `uv` only), and a
`face_model` pytest marker line in the root `pyproject.toml`.
- [x] Port S1's pipeline A from `spike/faces-runtime` (`spikes/faces/runtime/pipelines.py`): Pillow decode with draft mode and `exif_transpose` (pi-heif for HEIC, GIF first frame), patched dynamic-shape YuNet, NMS, half-pixel-correct similarity alignment, SFace embedding, L2-normalised, sent as float16
- [x] Coordinates normalised to the oriented image; `quality` documented (for example face size and detector score); crops written with `imagory.faces.crops` (bundled like `protocol.py`)
- [x] A decode thread pool feeding the models in one process; ONNX Runtime threads = the hello `threads`; below-normal priority kept. One bad photo gives an item `error`, never stops the batch
- [x] `hello` lists the model found in `models/` (id `yunet-2023mar+sface-2021dec`)
- [x] `extensions/faces/build_models.py`: fetch the two zoo files at build time (pinned URLs and SHA-256), patch YuNet's input shape (`onnx` as a build-only dependency), write `models/` (git-ignored). `package.py` adds the model entry to `extension.json` (thresholds group 0.42, join 0.45, suggest 0.33) and a `LICENSES/` folder per `docs/archive/face-spike-licences.md`
- [x] Main app unchanged: its runtime dependencies and its own PyInstaller build must not gain numpy or onnxruntime; say how helper tests get their dependencies (for example `uv sync --all-packages`) and keep `scripts/test.sh all` working
- [x] Tests: decode and orientation on generated images, alignment maths, protocol loop with `detect` (no faces in a blank image; an unreadable file gives `error`), crops written where `crop_relative_path` says; real-model tests on `.face-models/samples/` under `-m face_model`, skipped when models are absent
- [x] Linux frozen size and `.tar.gz` size with models; time per photo at 1,024 px

### D4 fake helper `detect` (Haiku, `feat/faces-fake-detect`)
Owns `tests/fake_faces_helper.py` and `tests/integration/test_faces_client.py`.
- [x] `detect` in the fake helper, deterministic and model-free: a file whose name contains `person-<k>` gets one face with identity k (a fixed float16 unit vector per k plus small noise seeded by the content hash); `nobody` gets no face; a name containing `bad` gets an item `error`; anything else gets faces from the hash (0 to 2). Boxes and landmarks fixed and valid. Writes a small JPEG crop per face at `crop_relative_path` using Pillow
- [x] Modes for tests: `crash-after-<n>` exits without answering the n-th `detect`; existing modes unchanged
- [x] Client tests: `Helper` sends two batches ahead and receives both in order; a crash mid-run raises `HelperError`; `kill` from another thread unblocks `receive`

### D7 crop regeneration in the app (Haiku, `feat/faces-crops`)
Owns `imagory/thumbs.py` (one function), `imagory/paths.py` (`face_crops_dir(root)` =
`thumbs/faces`), `tests/unit/` or `tests/integration/test_face_crops.py`.
- [x] `thumbs.ensure_face_crop(root, model_id, content_hash, index, primary_path, box) -> Path | None`: returns the crop path, regenerating it if missing from the original with Pillow (orientation applied, `crop_rect`, resized to `CROP_SIZE`, JPEG `CROP_QUALITY`), reading the photo read-only; None if the photo can't be read (logged). Never writes outside `thumbs/faces/`
- [x] Tests: regenerated crop has the right size and the region expected on a generated image with a coloured square at the box; rotated EXIF; existing crop is reused; source folder unchanged

### D5 `faces/pipeline.py` (**Opus**, `feat/faces-pipeline`, after D1 and D4)
- [x] The contract above. Tests with the fake helper on a generated library: batching and one ahead, commit per batch, stop and resume, one bad image, helper crash mid-batch (that batch is redone next run), duplicates once, source unchanged

### D6 face thread and wiring (**Opus**, `feat/faces-run`, after D5)
- [x] Helper option `--threads N` (parsed in `extensions/faces/imagory_faces/__main__.py`, overriding CPU count minus one; hello reports it) and the app passing half the threads for **Low impact**
- [x] `ui/faces_thread.py` (the only writer of face data during a run), **Find faces** with an estimate, status-bar progress and **Pause**, **Retry failed**, **Low impact** (half the threads), **Delete all face data** (confirm, names face-only people), automatic run after a completed scan once the first run has finished, Scan pausing and then resuming the run, no run during cleanup and no cleanup during a run, closing the app during a run; `faces.active_model` setting; helper log in `logs/faces-helper.log`
- [x] UI tests with the fake helper; `run-app` check in both themes

## Phase 4: groups, naming and suggestions

Waves: **4a** E1, E1f, E2, E3, E4, E5 in parallel; **4b** E6a after E1f and E3; **4c** E6b after
E2, E4, E5 and E6a. Thresholds stay group 0.42, join 0.45, suggest 0.33 (from the model entry in
`extension.json`; the app passes them to the helper) until the author's eval run replaces them.

**Setup for every phase 4 agent** (replaces rule 1, because worktrees start from an old
commit): `git branch -m <branch>`; then, with no commits of your own yet,
`git reset --hard feat/faces` and check `git log -1` shows the commit named in your prompt; then
`uv sync --all-packages`. Qt tests run alone need `QT_QPA_PLATFORM=offscreen`.

### L4 contracts (lead, done)
- [x] `protocol.py`: `FaceVector`, `Cluster`, `Similar`, `FaceChunk` (`faces`), `FacesEnd` (`end`), `Clustered`, `Ranked`, `CHUNK_FACES = 1000`, `chunks()`; tests in `tests/unit/test_faces_protocol.py`. Still protocol 1 (nothing released)
- [x] `db/face_groups.py` dataclasses `FaceCrop`, `FaceGroup`, `PersonFace` (re-exported by `db`); `faces/suggest.py` dataclasses `GroupPhoto`, `Suggestion`
- [x] `ui/face_crops.py`: `FaceCrops`, a `PooledThumbnailProvider` for `FaceCrop` items (regenerates missing crops with `thumbs.ensure_face_crop`); test in `tests/ui/test_face_crops_ui.py`

### Contract: `imagory/faces/assign.py` (E3 implements; E6a calls). Pure, no database

```python
REGROUP_GROWTH = 1.10    # a full re-group once unassigned faces reach 110% of the last one's

@dataclass(frozen=True)
class FacePlacement:
    face_id: int
    person_id: int | None   # the auto person, or None
    group: int | None       # an existing face_groups id, a new group (-1, -2, ...), or None

@dataclass(frozen=True)
class GroupingPlan:
    regroup: bool
    placements: tuple[FacePlacement, ...]
    new_groups: int         # keys -1 .. -new_groups

def should_regroup(unassigned: int, at_last_regroup: int | None) -> bool
    # True when there was no full re-group yet, or unassigned >= at_last_regroup * 1.10
    # and unassigned > at_last_regroup
def stable_keys(old: Mapping[int, int], new: Mapping[int, int]) -> dict[int, int]
    # old: face id -> group id before; new: face id -> label from the helper. Returns
    # label -> old group id it keeps: an old group's id goes to the label holding more than
    # half of the old group's faces, largest overlaps first, each id and label used once
def plan_grouping(sent: Sequence[FaceVector], reply: Clustered, regroup: bool) -> GroupingPlan
    # one placement per face the step may move: with regroup every sent face without a
    # person_id, otherwise those with no group_id either. person = its join, else None;
    # a joined face has no group; with regroup a label keeps its stable key or becomes a new
    # group; without it the label is the existing group id
```

### Contract: `imagory/db/face_groups.py` (E3 implements; E6a and E6b call)

```python
REFERENCE_FACES = 50     # confirmed faces per person sent as references

# --- grouping run (face thread; the caller commits apply_grouping in one transaction) ---
def grouping_faces(conn, model_id: str, regroup: bool) -> list[FaceVector]
    # references: each person's confirmed, unhidden faces of the model, at most 50 (highest
    # quality, then lowest id), with person_id. regroup: also every unhidden face that isn't
    # confirmed (person_id None, its group_id and rejections). Otherwise: also the unhidden
    # faces with no person and a group, and those with no person and no group created at or
    # after the start of the last finished group step (all of them if there was none)
def unassigned_faces(conn, model_id: str) -> int          # no person, not hidden
def last_regroup_faces(conn, model_id: str) -> int | None
    # `faces` of the newest face_runs row with kind 'group' and status 'done'
def apply_grouping(conn, model_id: str, plan: GroupingPlan) -> None
    # writes the placements, creates the new groups, deletes groups left with no face, and
    # syncs face links on the photos touched. Safe against edits made while the helper
    # worked: never changes a face now confirmed, hidden or gone; never joins a face to a
    # person who is gone or rejected for it; a kept key whose group is gone gets a new group

# --- people edits from the UI (each its own transaction) ---
def confirm_faces(conn, person_id: int, face_ids: Iterable[int]) -> None
    # confirmed, group cleared; drops that person's rejection of these faces and the photo's
    # tombstone for the person (the user said so, like Add to person); links
def reject_faces(conn, person_id: int, face_ids: Iterable[int]) -> None
    # face_rejections; the person's faces among them lose person, assignment and group
def name_group(conn, group_id: int, person_id: int) -> None
    # confirm_faces for every unhidden face of the group with no person; delete the group
def reject_group(conn, group_id: int, person_id: int) -> None      # "Is this Ana? No"
def set_group_hidden(conn, group_id: int, hidden: bool) -> None    # Not a person / Unhide
def set_cover_face(conn, person_id: int, face_id: int | None) -> None

# --- reads for the UI ---
def list_face_groups(conn, model_id: str) -> list[FaceGroup]
    # groups with at least one unhidden face that has no person, hidden ones included,
    # most faces first; cover = best face (quality, then lowest id)
def group_suggestion_photos(conn, model_id: str) -> dict[int, list[GroupPhoto]]
    # per group: its distinct photos, each with the model's face count and Takeout people
def group_rejected_people(conn, model_id: str) -> dict[int, set[int]]
def person_faces(conn, person_id: int, model_id: str) -> list[PersonFace]
    # unhidden faces with that person: confirmed first, then auto; each by quality
def cover_faces(conn, model_id: str) -> dict[int, FaceCrop]
    # per person: cover_face_id if it is still theirs and unhidden, else the best confirmed
    # face, else the best auto face
def review_faces(conn, person_id: int, model_id: str) -> list[FaceVector]
    # the person's references (as in grouping_faces) and the candidates: unhidden faces with
    # no person and no rejection for this person (person_id None)
def face_crops(conn, face_ids: Sequence[int]) -> list[FaceCrop]   # in the order given
```

`db/people.py` edits that touch faces (E3): **merge** moves the source's faces (assignment
kept), its face and group rejections (dropped where the face is confirmed for the target), and
its cover if the target has none; **delete** clears its faces' person and assignment;
**Remove from person** also writes `face_rejections` for the person's faces on those photos and
clears them. `db/faces.py`: one `sync_face_links(conn, photo_ids)` replaces
`_drop_faceless_links`: a `face` link for each person a face on the photo has, unless a
tombstone exists, and none for anyone else.

### Contract: `imagory/faces/suggest.py` (E2 implements; E6b calls)

```python
MIN_SHARE, MIN_PHOTOS, MIN_LEAD = 0.60, 3, 0.20
def suggest_person(photos: Sequence[GroupPhoto], excluded: Collection[int]) -> Suggestion | None
    # weight 2 for a photo with one face, else 1; share = weighted photos with the person /
    # all weighted photos. Suggest the best person when share >= 0.60, on >= 3 photos, and
    # every other person (excluded ones too) is at least 20 points lower. Never an excluded
    # person (rejected for the group, hidden); deleted names have no person, so never appear
```

### Contract: UI widgets (no database access; the window passes data in and listens)

```python
# imagory/ui/face_groups_page.py (E4)
GroupTile = tuple[FaceGroup, tuple[int, str] | None]   # the group and its suggestion (person id, name)

class FaceGroupsPage(QScrollArea):
    nameEntered = Signal(list, str)          # group ids (one, or the selection), the name typed
    suggestionAnswered = Signal(int, int, bool)  # group id, person id, yes
    hideRequested = Signal(list)             # group ids: Not a person / Hide
    unhideRequested = Signal(int)
    def __init__(self, crops: ThumbnailProvider, parent=None)
    def set_groups(self, tiles: Sequence[GroupTile]) -> None
        # 3+ faces in the main grid, 2-face groups under a closed "Other faces", hidden groups
        # under a closed "Hidden groups"; an empty state when there are none
    def set_people_names(self, names: Sequence[str]) -> None   # completer of the name boxes
    def set_actions_enabled(self, enabled: bool) -> None       # off while results are applied

# imagory/ui/person_faces.py (E5)
class FacesStrip(QWidget):                   # above a person's grid; hidden with no faces
    rejectRequested = Signal(list)           # face ids: "Not <name>"
    coverRequested = Signal(int)             # face id: "Use as cover"
    reviewRequested = Signal()               # "Review suggestions"
    def __init__(self, crops: ThumbnailProvider, parent=None)
    def set_person(self, name: str, faces: Sequence[PersonFace]) -> None
    def set_actions_enabled(self, enabled: bool) -> None

class ReviewSuggestionsDialog(QDialog):
    answered = Signal(list, list)            # confirmed face ids, rejected face ids (one page)
    def __init__(self, name: str, crops: ThumbnailProvider, parent=None)
    def set_busy(self, text: str | None) -> None     # while the helper ranks
    def set_candidates(self, faces: Sequence[FaceCrop]) -> None   # best first, pages of 50
```

People page (E5, `people_page.py`): round face avatars with the name under them (author,
2026-11-28). `PersonCover = tuple[Person, FaceCrop | GridPhoto | None]`: a face crop when the
person has one, else their newest photo cropped round, else their initial. The person bar's
avatar the same way. `PeoplePage` and `PersonBar` take a second provider for face crops.

### Contract: `imagory/faces/grouping.py` (E6a implements; the face thread calls)

```python
@dataclass(frozen=True)
class GroupingResult:
    regrouped: bool; joined: int; grouped: int; groups: int

def run_grouping(conn, helper: client.Helper, model_id: str, thresholds: Mapping[str, float],
                 force_regroup: bool, on_apply: Callable[[bool], None]) -> GroupingResult
    # record a face_runs 'group' row; regroup if forced or should_regroup; send Cluster and
    # chunks; check the Clustered request id; plan; on_apply(True), apply in one transaction,
    # on_apply(False) (in a finally); finish the run 'done' (faces = unassigned after) or
    # 'joined'. HelperError propagates with nothing applied
def rank_similar(helper: client.Helper, model_id: str, faces: Sequence[FaceVector],
                 min_score: float) -> list[tuple[int, float]]
```

### E1 helper `cluster` and `similar` (Sonnet, `feat/faces-helper-cluster`)
Owns `extensions/faces/imagory_faces/cluster.py` (new), `extensions/faces/imagory_faces/__main__.py`,
`extensions/faces/tests/test_cluster.py` (new), `extensions/faces/tests/test_helper.py`.
- [x] Port S2 (`git show spike/faces-clustering:spikes/faces/clustering/common.py`): exact blocked kNN (k = 10, 1,024 blocks, upper triangle, k-th best pruning, floor = the group threshold), damped Chinese Whispers with a fixed seed; groups of one face get no label; labels 0, 1, ... by smallest face id
- [x] Step 1 join: top-3 mean cosine against each person's references, rejected people skipped, float32 maths on float16 input; step 2 as the `Cluster` docstring says for `regroup` true and false; `Similar` ranking with the same score
- [x] `__main__.py`: `Cluster`/`Similar`, then `FaceChunk`s, then `FacesEnd`, then one reply; a chunk or end for another request id is logged and the request dropped; the detector is released before clustering so the process stays under 1 GB
- [x] Tests: synthetic Gaussian clusters (port `make_data`, small and seeded): groups match the truth, references never moved, rejections held, incremental joins the nearest group, ranking order; the protocol loop with `cluster` and `similar`; sockets stay blocked
- [x] Once at the end: time and peak memory for 100k (200k if over 1.5 GB is free) faces, in the report

### E1f fake helper `cluster` and `similar` (Haiku, `feat/faces-fake-cluster`)
Owns `tests/fake_faces_helper.py`, `tests/integration/test_faces_client.py`.
- [x] Pure Python (no NumPy), same rules as the `Cluster` and `Similar` docstrings, except step 2 with `regroup` uses connected components of edges at or above `group` instead of Chinese Whispers; labels 0, 1, ... by smallest face id, groups of one unlisted
- [x] Mode `crash-on-cluster`: exits with code 5 on `FacesEnd` of a `Cluster` without answering
- [x] Client tests: a cluster round trip through `client.Helper` with three fake identities (two groups plus one join to a reference), a similar round trip, the crash mode raises `HelperError`

### E2 `faces/suggest.py` (Sonnet, `feat/faces-suggest`)
Owns `imagory/faces/suggest.py` (keep the dataclasses), `tests/unit/test_faces_suggest.py`.
- [x] `suggest_person` and the three constants as the contract says
- [x] Tests: each rule at its boundary (exactly 60%, 3 photos, a 20-point lead), single-face photos count double, excluded people never suggested but still rivals, no photos, ties

### E3 assignment rules and `db/face_groups.py` (**Opus**, `feat/faces-assign`)
Owns `imagory/faces/assign.py` (new), `imagory/db/face_groups.py`, `imagory/db/faces.py`,
`imagory/db/people.py`, `imagory/db/__init__.py`, `tests/db_helpers.py` (face helpers only),
`tests/unit/test_faces_assign.py`, `tests/integration/test_face_groups_db.py`,
`tests/integration/test_people_faces.py` (new).
- [x] `assign.py` as its contract; unit tests: stable keys (majority kept, split, merge, ties by size, one key per label), plans for regroup and incremental, `should_regroup` boundaries
- [x] `db/face_groups.py` as its contract, all SQL there; `sync_face_links` in `db/faces.py`, used by `save_detected` too
- [x] `db/people.py` face rules (merge, delete, Remove from person) as the contract says
- [x] Integration tests: confirmed faces never move in a regroup; rejections hold; `auto` joins write face links and a tombstone blocks them; Remove from person writes rejections; delete clears assignment; merge carries faces, rejections and cover; apply after edits made while the helper worked (confirmed, rejected, deleted person, hidden face, gone group); name, merge and reject followed by a re-group undoes none of them; the 50-reference cap; Delete all face data still keeps Takeout and manual people

### E4 Unnamed groups page (Sonnet, `feat/faces-groups-page`)
Owns `imagory/ui/face_groups_page.py` (new), `tests/ui/test_face_groups_page.py` (new).
- [x] The widget contract: round crops (reuse `people_page.draw_cover` with a round radius), face count under each, a name box with a completer (Enter emits `nameEntered`), the chip "Is this **Ana**? Yes / No", a menu with Not a person / Hide (Unhide in Hidden groups), Ctrl-click and Shift-click selection with a **Name these…** button for the selection
- [x] Theme tokens from `ui/theme.py`; keyboard reachable; tests with `qtbot` for every signal and section; screenshots in both themes from a small test harness (the window wiring comes in E6b)

### E5 person Faces strip, Review suggestions, round covers (Sonnet, `feat/faces-person-faces`)
Owns `imagory/ui/person_faces.py` (new), `imagory/ui/people_page.py`,
`tests/ui/test_person_faces.py` (new), `tests/ui/test_people_page.py`.
- [x] `FacesStrip` and `ReviewSuggestionsDialog` as the contract says: multi-select crops, **Not <name>**, **Use as cover** in the right-click menu, auto faces marked subtly; the dialog pages 50 at a time, each face Yes / No / skip, **Done** emits one page
- [x] People page round avatars and the person bar's avatar (contract above); the window keeps passing `GridPhoto` covers until E6b, so nothing else changes. Keep `draw_cover`'s signature: E4 uses it
- [x] Tests with `qtbot`; screenshots in both themes from a test harness

### E6a grouping step, Re-group and the apply lock (**Opus**, `feat/faces-grouping`, after E1f and E3)
Owns `imagory/faces/grouping.py` (new), `imagory/ui/faces_thread.py`, `imagory/ui/faces_dialog.py`,
`imagory/ui/main_window/faces.py`, `imagory/ui/main_window/people.py` (the lock check only),
`tests/integration/test_faces_grouping.py` (new), `tests/ui/test_faces_run.py`, `tests/ui/test_faces_dialog.py`.
- [x] `grouping.py` as its contract, thresholds from the installed model entry
- [x] The face thread runs a group step after every detection run that wasn't paused (none after a pause, a failure or a kill), on the same helper; `applying` signal; `FacesThread(regroup=True)` for **Re-group** in the dialog (detection first if there is work)
- [x] People edits (the People menu, person menus, the person bar) are disabled only while results are applied; a `SimilarThread` (own connection, read-only, own helper) for Review suggestions returning `FaceCrop`s best first with their scores
- [x] Status text for the group step ("Grouping faces…"), failures as for detection; tests with the fake helper: a first run groups, an incremental run joins, a forced re-group, crash on cluster applies nothing, pause skips grouping, the lock is on only during apply, source unchanged

### E6b wiring the pages (Sonnet, `feat/faces-people-wiring`, after E2, E4, E5 and E6a)
Owns `imagory/ui/main_window/window.py`, `imagory/ui/main_window/people.py`,
`imagory/ui/main_window/face_groups.py` (new controller), `imagory/ui/sidebar.py`,
`scripts/drive_app.py`, `tests/ui/test_face_groups_wiring.py` (new), `tests/ui/test_people_page.py` if needed.
- [x] Sidebar **Unnamed groups** entry inside People (shown only when the model has groups) opening the groups page; chips from `suggest_person` with excluded = group rejections and hidden people
- [x] Name box: an existing name asks to join that person (confirm), a new name creates the person (`find_or_create_person`), then `name_group`; **Name these…** names each selected group; Yes = `name_group`, No = `reject_group`; Hide and Unhide
- [x] Person view: the Faces strip above the grid (Not <name> = `reject_faces`, Use as cover), **Review suggestions** (runs `SimilarThread`, then `confirm_faces` / `reject_faces`), **Choose cover face** in the person actions; People page and person bar use `cover_faces`
- [x] Pages refresh after a face run, a group step and every edit; all edits off while results are applied
- [x] `drive_app.py` and the `run-app` check: fake helper run, groups page, naming, person strip, screenshots in both themes

## Phase 5: viewer and polish

Plan: `docs/face-recognition.md`, "Viewer" and "Phase 5". Wave 5a runs F1, F2 and F3 side by
side (each owns different files; where two touch one file it is noted). F4 measures speed, so it
runs alone after 5a is merged.

### Contract: viewer faces (F1)

```python
# imagory/db/face_groups.py
@dataclass(frozen=True)
class PhotoFace:
    face_id: int
    box: tuple[float, float, float, float]  # fractions of the oriented photo, like FaceCrop.box
    person_id: int | None  # None: unnamed; hidden people count as unnamed
    name: str | None
    assignment: str | None  # 'auto', 'confirmed' or None


def photo_faces(conn, photo_id: int, model_id: str) -> list[PhotoFace]:
    """The photo's unhidden faces of the model, left to right."""


def hide_faces(conn, face_ids: Iterable[int]) -> None:
    """Hide this face: hidden, out of its person and group, its photo's face links re-synced
    (one transaction). Grouping already skips hidden faces."""
```

- `ImageCanvas` draws boxes over the image at fit and at any zoom or pan (one mapping from
  image fractions to widget points, unit-tested), with the name, or "Unnamed", under each box.
  Auto names are drawn lighter than confirmed ones. Colours come from the theme palette.
- `PhotoViewer`: `F` toggles boxes (off by default; the choice stays while the viewer is open,
  across photos). Signals `photoShown(int photo_id)` and `faceClicked(int face_id, QPoint
  global_pos)`; `set_faces(list[PhotoFace])`. The viewer never reads face data itself.
- Window side, in `ui/main_window/face_groups.py`, section "the viewer": on `photoShown` it
  passes `photo_faces` (none without a model). On a click it opens a menu: **Name this face…**
  (a name box with people completion; an existing name asks to join, as on the groups page,
  then `confirm_faces`), **Not <name>** (only with a person, `reject_faces`) and **Hide this
  face** (`hide_faces`). Every action respects `window.people_locked` and ends with
  `window.people.changed(...)`, then re-reads the viewer's faces.
- Owns: `imagory/ui/viewer.py`, `db/face_groups.py` (the two functions), the viewer section of
  `ui/main_window/face_groups.py`, window wiring for the two signals, tests.

### Contract: people origins (F2)

- `PhotoInfo.people` becomes `tuple[PhotoPerson, ...]`, with `PhotoPerson(name: str, origins:
  tuple[str, ...])`, where origins are drawn from `takeout`, `manual` and `face` in that order.
  Hidden people stay out, as today.
- The info panel lists names as today. Hovering a name shows where it came from: "From
  Takeout", "Added by hand", "From faces", joined with " · ". Nothing more is shown without a
  hover (plan: "labelled by origin only on hover").
- Owns: `db/photo_info.py`, `people_for_photo` in `db/people.py` (or a new query next to it),
  `ui/info_panel.py`, their tests.

### F3 phase 4 polish list

From the phase 4 reviews (Decisions log, last row):
1. Review suggestions: in dark mode its default button looks like Close; make Done the clear
   default. In the Face recognition dialog, Verify shows as highlighted; only the main action
   should be.
2. A typed name that is only an alias of a person, or a person with no visible photos, joins
   without the confirmation. Add a public `db` lookup ("the person this typed name means", alias
   aware) in `db/people.py` and use it in `name_groups`. F1's Name this face reuses it.
3. The Faces strip loses its selection when the grid reloads; keep the selected faces that are
   still there.
4. Refresh the face pages right after a group step's apply, not only when the run ends.
5. "1 photos match the filter" (`ui/main_window/window.py`): singular for one.
- Owns: `ui/person_faces.py`, `ui/faces_dialog.py`, `ui/face_groups_page.py`, the groups-page
  and strip sections of `ui/main_window/face_groups.py`, `ui/main_window/faces.py`, the status
  text in `ui/main_window/window.py`, the lookup in `db/people.py`, tests. F1 shares
  `main_window/face_groups.py`: add the lookup as its own function so the lead merges both.

### F4 performance pass

- `scripts/bench_faces.py`: a synthetic library of 100,000 photos with the fake helper (a
  detection run's apply rate per batch), then grouping at 100,000 and 200,000 synthetic faces
  with the real helper's `cluster` from source (`extensions/faces`). Record wall time and peak
  memory in `docs/archive/face-bench.md`.
- Target: grouping 200,000 faces in under 3 minutes (E1 measured 259 s under load). If it
  misses on a quiet machine, tune the pass schedule in the helper's clustering and record the
  before and after numbers. Unnamed groups page first screen within 1 second at 100,000 faces.
- Run nothing else at the same time (the lead holds other agents back).

## Phase 6: builds, release and docs

Plan: `docs/face-recognition.md`, "Phase 6", "Install and integrity", "Privacy". G1 and G2 run
side by side (no shared files). The author pushes branches, runs Actions and publishes releases;
agents never push.

### G1 extension build in CI

- `.github/workflows/faces-build.yml`, in the style of `windows-build.yml` and `linux-build.yml`:
  `workflow_dispatch` and `push` to `build/faces-**`; a matrix of `windows-latest` and
  `ubuntu-22.04` (the oldest glibc, like the app). Steps: `uv sync --all-packages --frozen`, the
  helper tests (`extensions/faces/tests`, sockets blocked as they already are), `build_models.py`,
  `package.py`, then the checks below, then upload the archive plus a `SHA256SUMS` line for it
  as one artifact per platform (retention 14 days).
- **Smoke test** (a small stdlib-only script, e.g. `extensions/faces/smoke.py`, using
  `imagory/faces/protocol.py`): unpack the archive into a temp folder, run the app's own checks on
  it (`imagory.faces.extension.inspect_archive`, then `install` into a temp data folder), start
  the installed entry, `hello` (version = manifest), one `detect` on a generated image (any
  well-formed reply, faces or none), then quit. Exit code non-zero on any failure.
- **Offline check:** list the frozen helper's bundled modules (PyInstaller's TOC / `xref` or the
  `_internal` folder) and fail if networking modules that the helper doesn't need are present
  (`http`, `urllib.request`, `ssl`, `socket` unless only pulled in by the standard library's
  internals: record what is found and decide a precise allow-list, don't guess).
- Owns: the workflow, the smoke script, small fixes in `extensions/faces/package.py` or the spec if
  the CI build needs them, tests for the smoke script's pure parts. Cannot run Actions: validate
  the YAML (`uv run --with pyyaml` or `actionlint` if present) and run every step that can run on
  Linux locally (build, package, smoke, offline check), and report the numbers (archive size).

### G2 user docs

- **README:** a short Face recognition section: optional, a separate download, runs on this
  computer only, nothing uploaded, face data in the library folder and in its backups, Delete all
  face data, antivirus may flag the unsigned helper. Keep the offline promise prominent (PRD §11).
- **Site (`frontend/src/content/docs/`):** a new `face-recognition.md` page (install from file,
  Find faces, Low impact, Unnamed groups, naming, Takeout suggestions, Faces strip, Review
  suggestions, viewer boxes with F or the Faces button, Re-group, Delete all face data, privacy);
  links from `getting-started.md`, `faq.md`, `troubleshooting.md` (helper blocked by antivirus,
  "Database is locked" no longer expected), `windows-warnings.md`, `backup-imagory-library.md`
  (face data is in the backup). Follow `frontend/design.md` and the existing pages' frontmatter;
  run the site build if Node is available.
- **`frontend/design.md`:** the "planned" rule for faces becomes "ships in 1.0.0 as an optional
  extension"; any site copy that says faces are planned is updated to match.
- **`docs/architecture.md`:** the helper program, the face thread, the group step and its apply
  lock, and where face data lives.
- Owns those files only. Wording: GLOSSARY terms (Face, Face group, Extension, Face model, Face
  run, Person). No release links that don't exist yet: link the releases page.

## Lead review checklist (every branch)

1. `git log feat/faces..<branch>` and `git diff feat/faces...<branch> --stat`: only owned files.
2. In the worktree: `scripts/test.sh all`, `uv run ruff check .`, `uv run ruff format --check .`.
3. Read the diff in full (Haiku and Sonnet branches get the same review), then `/code-review`.
4. Safety grep (principle 1): `grep -rnE "os\.(remove|unlink|rename|replace)|shutil\.(move|rmtree)|\.unlink\(|\.rename\(|open\([^)]*['\"][wa]" imagory/ extensions/`. Hits are allowed only under the data folder (`extensions/`, `thumbs/faces/`), and the code must show it.
5. Network grep on app and helper code: `socket|urllib|http|requests`. Only `DOWNLOAD_PAGE` handed to `QDesktopServices` may appear.
6. Merge with `--no-ff`, rerun the tests on `feat/faces`, tick **Merged**.

## Progress log (lead)

Important steps, newest last, with the commit on `feat/faces` where it landed. Decisions and their
reasons are in the next section; the plan (`docs/face-recognition.md`) and PRD §16 hold the
settled ones.

| Date | Step | Commit |
| --- | --- | --- |
| 2026-11-28 | Wave 0: `feat/faces` from `release/v0.3.0`; protocol, hello client, fake helper; this file | `e03ec0a` |
| 2026-11-28 | Wave 1 started: S1, S2, S3, A, B, C (six agents in worktrees) | — |
| 2026-11-28 | S3 licences findings copied in | `9110ae8` |
| 2026-11-28 | B helper skeleton merged; helper tests join the main suite | `b19dcf8`, `d269a6a` |
| 2026-11-28 | A extension install merged, then C dialog (A's `extension.py` kept over C's stub) | `d636443`, `903d634` |
| 2026-11-28 | G end-to-end install merged; S4 eval started | `aa772d9` |
| 2026-11-28 | S1 runtime and S2 clustering findings copied in | `d088a50`, `11980e6` |
| 2026-11-28 | L2: author chose runtime, process model, float16, install defaults; plan and PRD updated; S4 findings copied in | `62b7fef` |
| 2026-11-28 | D2 phase 3 contracts (detect messages, `client.Helper`, `faces/crops.py`); phase 3 split into tasks | `8296c4d` |
| 2026-11-28 | Wave 3a started: A2 (Haiku), D1 (Opus), D3 (Sonnet), D7 (Haiku); D4 waits for A2 | — |
| 2026-11-28 | Plan protocol table updated: no `cancel`, `progress` or `log` messages | `8a5602f` |
| 2026-11-28 | A2 install checks merged (other-OS installs ignored, Windows reserved names refused, hello version must match); full suite 834 passed | `b4e7452` |
| 2026-11-28 | D4 fake helper detect started (Haiku), now that A2 changed the same file | — |
| 2026-11-28 | D7 face crop regeneration merged (`thumbs.ensure_face_crop`, shared atomic JPEG write); suite 838 passed | `dc2ca6d` |
| 2026-11-28 | D1 migration 8 and `db/faces.py` merged; plan, PRD §9 and this file's contract updated (`after_id`) | `d758226` |
| 2026-11-28 | D4 fake helper `detect` and D3 real helper `detect` merged; D1 suite 852 passed | `5cb07f3`, `84ce222` |
| 2026-11-28 | Lead fixes: helper exit code in errors; app spec excludes numpy and onnxruntime | `4d4c979` |
| 2026-11-28 | Full suite on `feat/faces` with helper tests (`scripts/test.sh all`): 871 passed, 4 skipped (real-model tests skip without `IMAGORY_FACE_SAMPLES`) | `b7aa356` |
| 2026-11-28 | Wave 3b started: D5 pipeline (Opus) | — |
| 2026-11-28 | D5 pipeline merged (agent's suite: 877 passed); shared "can't read" message constant; plan says per-batch commits | `f7f0421` |
| 2026-11-28 | Full suite on `feat/faces` after D5: 877 passed, 4 skipped | `68d69d0` |
| 2026-11-28 | Wave 3c started: D6 face thread and wiring (Opus) | — |
| 2026-11-28 | D6 face thread and wiring merged (agent's suite: 893 passed); lead fix: a failed automatic run reports only in the status bar; full suite 894 passed, 4 skipped | `6dd385c` |
| 2026-11-28 | Phase 3 done. Phase 4 to start in a new lead session (prompt given to the author) | — |
| 2026-11-28 | Phase 4 lead session: full suite on `feat/faces` 894 passed, 4 skipped | `cda6e13` |
| 2026-11-28 | L4 phase 4 contracts (grouping protocol messages, `FaceCrop`/`FaceGroup`/`PersonFace`, `GroupPhoto`/`Suggestion`, `ui/face_crops.py`); phase 4 split into tasks; plan and PRD §16 updated | `6404d58` |
| 2026-11-28 | Wave 4a started: E1 (Sonnet), E1f (Haiku), E2 (Sonnet), E3 (Opus), E4 (Sonnet), E5 (Sonnet) | — |
| 2026-11-28 | E2 Takeout suggestions merged (agent's suite: 919 passed, 4 skipped); exact boundaries compared as whole percent points | `86a6ee5` |
| 2026-11-28 | E1f fake helper `cluster`/`similar` merged (agent's suite: 913 passed, 4 skipped) | `f1b7921` |
| 2026-11-28 | E4 Unnamed groups page merged (agent's suite: 919 passed, 4 skipped, 1 flaky face-run timing test that passed on rerun); screenshots checked in both themes. Lead fix: hidden groups can't be selected | `1d96bac`, `983c232` |
| 2026-11-28 | E5 person Faces strip, Review suggestions dialog, round avatars merged (agent's suite: 929 passed, 4 skipped); screenshots checked. Lead fix: the dialog escapes the name; one `MENU_STYLE` for both pages | `9121354`, `c6ad9a0` |
| 2026-11-28 | E1 helper `cluster`/`similar` merged (agent's suite: 925 passed, 4 skipped) | `8547e88` |
| 2026-11-28 | E3 assignment rules, `db/face_groups.py`, people edits with faces merged (agent's suite: 963 passed, 4 skipped). Lead fix: a merge resyncs the target's face photos too (a target auto face the source rejected kept a stale link) | `ca66fcb`, `a71bd2f` |
| 2026-11-28 | Wave 4a merged. Wave 4b started: E6a grouping step, Re-group, apply lock (Opus) | — |
| 2026-11-28 | Full suite on `feat/faces` after E2, E1f, E4, E5: 958 passed, 4 skipped, 1 failed (`test_scan_after_the_user_paused_does_not_resume`). Lead diagnosis: a test race, not an app bug (the paused run stops and the tiny scan starts and ends within one `waitUntil` poll); reproduced 1 in 12. Handed to E6a, which owns that test file | `43af959` |
| 2026-11-28 | E6a grouping step, Re-group, apply lock, `SimilarThread` merged (agent's suite: 1050 passed, 4 skipped); the scan test race fixed (20 runs each). Lead: migration 9 adds `faces(group_id)`; `db.transaction` uses `BEGIN IMMEDIATE` | `24bb96d`, `e27e1ac` |
| 2026-11-28 | Full suite on `feat/faces` after wave 4b: 1051 passed, 4 skipped | `8c38b07` |
| 2026-11-28 | Wave 4c started: E6b wiring the pages (Sonnet) | — |
| 2026-11-28 | E6b wiring merged (agent's suite: 1066 passed, 4 skipped; `run-app` faces scenario in both themes, 0 failed checks; lead looked at the groups page and person strip). Safety and network greps clean | `2fb8dd8` |
| 2026-11-28 | Phase 4 done: full suite 1066 passed, 4 skipped; `docs/tasks.md`, PRD §5, §6.2, §8.9, §16 and `GLOSSARY.md` (Person, Extension, Face model, Face, Face group, Face run) updated | `e977fae` |
| 2026-11-28 | Lead: removed the phase 0-4 worktrees and branches (kept `spike/faces-eval`, whose eval script is not on `feat/faces`); merged `main` and `release/v1.0.0` (faces ship in 1.0.0); full suite and ruff pass; phase 5 contracts written | `ac3d8b0` |
| 2026-11-28 | Wave 5a started (F1 Opus, F2 and F3 Sonnet). F2 origins merged: names are anchors whose hover shows the origins; explicit text colour because a styled QLabel ignores the palette link colour (agent's suite 1068 passed, 4 skipped, real-app check in both themes). Hover tooltip not seen offscreen: check by hand on Windows | `733d9e5` |
| 2026-11-28 | F3 polish merged (`376c7fa`): `db.person_meant_by` (alias aware, finds hidden and photo-less people), Done is the only default in Review suggestions, no default button in the Face recognition dialog, strip keeps its selection, pages refresh when apply is written, singular photo text. F1 viewer merged (`792b012`): `photo_faces`, `hide_faces`, boxes with F, click menu; lead switched its name lookup to `person_meant_by`. Open: a visible Faces toggle next to Info, a Face recognition dialog screenshot in `drive_app.py`, light theme viewer background is the paper colour (L6) | — |
| 2026-11-28 | F4 bench merged (`ee147b0`, numbers in `docs/archive/face-bench.md`, quiet 4-core Ryzen on WSL): apply 100k photos 5 s; regroup 200k faces 90 s end to end (target 180 s; E1's 259 s was load), no helper tuning. Found and fixed `list_face_groups` running its photo count per face: page data at 100k faces 296 s → 1.05 s (`9eeb90d`). Still at the 1 s edge: reading Takeout suggestions only for visible tiles is the next step if real libraries are slower | `9eeb90d` |
| 2026-11-28 | L6 theme check (run-app `faces` in both themes, 14 checks each, plus the Face recognition dialog rendered installed and not installed): the viewer canvas was the light page colour in the light theme since 0.3.0 (the app stylesheet overrode the window's palette), now painted from the viewer colours, boxes lime in both themes (`9ac9c59`); dialog spacing (`85dd307`). Groups page, strip, avatars, Review dialog fine. One unexplained full-suite failure in one run, three clean runs after. Phase 5 done except the author's eval run | `85dd307` |
| 2026-11-28 | Phase 5 extra (author asked): a Faces button next to Info in the viewer, shown while the photo has faces (`4fcc64f`). Phase 6 started: G1 CI build and G2 user docs (Sonnet); L7 faces Windows checks and the `faces-v0.1.0` release steps in `docs/tasks.md`, PRD §13 and §14 | `2bee52f` |
| 2026-11-28 | G2 docs merged: README section 4, site page `/docs/face-recognition` and links, home/FAQ/compare copy, `frontend/design.md` rule, `docs/architecture.md` (site build: 22 pages). Open: the site deploys from the release branch, so its face copy goes live when `feat/faces` merges into `release/v1.0.0`, before the extension is downloadable | `bf0cfb1` |
| 2026-11-28 | G1 CI merged (`55822e3`): `faces-build.yml` (Windows, Ubuntu 22.04), `smoke.py`, `offline_check.py`. The local Linux run found PyInstaller's library links (the app refuses them: now copied, archive 99 MB) and bundled network modules (`ssl`, `http`, `urllib.request`, … now excluded in the spec; `socket` stays for multiprocessing). Lead fixed the archive-finding step, which would have failed on both OSes (`2a724b7`). Never run on GitHub; Windows untested. Phase 6 code and docs done; left: the author's Actions run, Windows checks, eval run, `faces-v0.1.0` release | `2a724b7` |

## Decisions log (lead)

| Date | Decision |
| --- | --- |
| 2026-11-28 | Face work lives on `feat/faces` from `release/v0.3.0`, not merged into 0.3.0 (author) |
| 2026-11-28 | Phases 0 and 2 run now, phases 3 and 4 after; the lead merges agent branches after review (author) |
| 2026-11-28 | Dev-time downloads allowed into git-ignored `.face-models/`; threshold and detection-size spikes wait for the author's labelled photos (author) |
| 2026-11-28 | Installed extension state is read from `extensions/faces/<version>/`, not `settings` (lead; confirm at L2) |
| 2026-11-28 | S3: no licence blocker for YuNet + SFace; SFace's training data is undocumented (medium risk, ask upstream before release); prefer onnxruntime + NumPy + Pillow over OpenCV if S1 agrees (drops FFmpeg/LGPL and about 80 MB) |
| 2026-11-28 | B: helper tests (`extensions/faces/tests`) run with the main suite via `testpaths`; the Linux skeleton archive is 14 MB (40 MB unpacked), hello takes about 0.15 s; `LICENSES/` filled at packaging time from S3's list (phase 3) |
| 2026-11-28 | Agent worktrees start from an older commit, not `feat/faces`; agents reset or fast-forward to `feat/faces` first (rule 1) |
| 2026-11-28 | A: archives are unpacked by one checked streaming loop (no `tarfile`/`zipfile` extraction); member names must match `files` exactly (no `./`). Open: ignore an install for another platform in `installed()`? refuse Windows device names (`CON`, `NUL`)? compare hello's version with the manifest's? (decide in G) |
| 2026-11-28 | C: errors show inline in the dialog; the "about 80 MB" in its intro is a placeholder until S1's size |
| 2026-11-28 | S1: recommends ONNX Runtime + NumPy (Linux frozen 143 MB, about 88 MB download with models) over OpenCV (286 MB, about 137 MB). Same detections; embeddings agree to cosine 0.9999. Needs a patched YuNet with dynamic input size (one-time build step) and a half-pixel alignment fix. Large close-up faces are missed at 1,600 px and above while group photos gain faces: S4 tests a two-pass scheme. One process with both models uses about 500 MB, so worker count must follow free memory (decide at L2) |
| 2026-11-28 | G: the real Linux skeleton archive (14 MB, 42 MB unpacked) passes A's checks unchanged; dialog hides empty status/error labels. Dialog spacing between text and buttons is tight: fix in the phase 5 theme pass |
| 2026-11-28 | S2: 200k faces grouped in about 95 s, 429 MB peak (exact kNN, k=10, 1024 blocks, damped Chinese Whispers). Synthetic data suggests group 0.42–0.45, join 0.45 on top-3 mean. float16 embeddings: identical groups, 573 B/face vs 881 B. Stable keys by majority overlap: 0 changes at 0.40. Thresholds still to be set on real photos (S4) |
| 2026-11-28 | S4: `spikes/faces/eval/faces_eval.py` on `spike/faces-eval` (detect → label CSV → report); self-test only so far. **Author action:** run it on a few hundred of your own faces (commands in `docs/archive/face-spike-eval.md`) to set detection size and thresholds |
| 2026-11-28 | L2 (author): ONNX Runtime + NumPy; one helper process with decode threads; float16 embeddings; installed state on disk; other-OS installs ignored; Windows reserved names refused; hello version must equal the manifest's; join = top-3 mean over at most 50 confirmed faces; group threshold starts at 0.42. Plan and PRD §5, §13, §16, §17, §18 updated |
| 2026-11-28 | D1 (lead): migration 8 rebuilds `photo_people` for the `face` origin instead of changing baseline 7 on the 0.3.0 branch, so any version-7 library (including dev ones) upgrades the same way. `face_work` gains `after_id` so a batch can be queued ahead (5 ms against 700 ms at 100k photos). "Created only through faces" is inferred (no other link, no removed link, no Takeout name), keeping people when in doubt; no origin column on `people`. A failed photo replaces earlier faces of that model. Phase 4 clears `assignment` with `person_id`. `face_counts` costs about 330 ms at 100k photos: don't call it per batch |
| 2026-11-28 | D3: real helper on Linux: 87 MB `.tar.gz` (174 MB unpacked, 39 MB of models), about 350–460 ms per 12 MP photo at 1,024 px under heavy load, 360–470 MB peak; decode pool capped at 3 threads (7 reached 750 MB). Crops are cut from the decoded image (at most `max_edge`); the app regenerates from the original. `quality` = detector score scaled down below 80 px faces. `scripts/test.sh all` uses `uv run --all-packages` so helper tests get numpy and onnxruntime; without it those tests skip. Real-model tests need `IMAGORY_FACE_SAMPLES` |
| 2026-11-28 | Lead: Low impact is a helper command-line option `--threads N` (set when a run starts), not a protocol field: the thread count is fixed for a helper's life. Added to D6. The app's PyInstaller spec excludes numpy and onnxruntime as a safeguard |
| 2026-11-28 | D5: the pipeline records its own `face_runs` row ('done', 'stopped', 'failed'), like the scanner records `scan_runs`. Commits are per batch of 32, not about 200 photos. Closing the app kills the helper; the run then ends 'failed' and the thread must treat that as an expected stop. Progress comes from one `face_counts` call plus per-batch updates |
| 2026-11-28 | D6: a scan waits for the paused face run to stop before it starts, so two writers never overlap (no SQLite busy errors); a run the user paused isn't resumed after the scan. Closing kills the helper (the plan said "waits for the batch"; changed so closing is instant). Settings `faces.active_model`, `faces.first_run_done`, `faces.low_impact`; Delete all face data clears the first two and runs off the main thread, also offered when the program is missing. `db.face_only_people` holds the "made by faces" rule for both the confirmation and the delete. Face runs show status text and Pause, no progress bar. Lead: an automatic run that fails reports in the status bar only. Open for later: switching models (`faces.active_model` naming a model the extension lacks); the estimate's 0.4 s per photo until the author's eval |
| 2026-11-28 | Protocol: `decode_request` and `decode_reply` are separate, so both `hello` messages keep the plan's name (lead) |
| 2026-11-28 | Phase 4 (author): the Unnamed groups page is an entry in the People section (as planned); thresholds stay 0.42 / 0.45 / 0.33 until the eval run; People page tiles become **round face avatars** with the name under them; Review suggestions are computed **on demand** by the helper's `similar` (needs the extension; always fresh; no schema change); group chips come from **Takeout names only** (similarity to known people works per face through auto joins and Review suggestions) |
| 2026-11-28 | L4 (lead): the grouping messages join protocol 1, since no protocol is released. Faces go in chunks of 1,000 (`faces`) ended by `end`, after a `cluster` or `similar` header. `clustered` holds step 1 joins and step 2 labels only. The helper stays stateless: stable group keys are worked out in the app (`faces/assign.py`) from the group ids it sent. The app picks each person's references (at most 50 confirmed faces, best quality first); the helper scores with the top-3 mean |
| 2026-11-28 | L4 (lead): **incremental** step = step 1 plus "join the group of the most similar grouped face" for new faces (no person, no group, created since the last group step); **full re-group** when there was none yet, unassigned faces reached 110% of the last one's count, or on Re-group. Group steps are `face_runs` rows of kind `group`, status `done` (full, `faces` = unassigned faces after it) or `joined` (incremental), so no schema change. Every detection run that wasn't paused is followed by a group step on the same helper, which releases its models first to stay under 1 GB. Re-group is a face run with a forced full re-group |
| 2026-11-28 | L4 (lead): the apply step is one transaction that re-checks every face against edits made while the helper worked (never overrides a confirmed or hidden face, a rejection, or a deleted person), so people edits are locked only during apply. Naming a group confirms its faces and deletes the group row. Groups of one face get no row; groups of two wait under **Other faces**; hidden groups are listed closed for Unhide. Confirming a face clears that person's rejection of it and the photo's tombstone (the user said so, like Add to person). Merge moves faces, rejections and the cover; delete clears assignments; Remove from person writes face rejections |
| 2026-11-28 | L4 (lead): Takeout suggestions count every name as a rival, rejected and hidden ones too, so a mixed group gets no chip. A person with no faces keeps their newest photo as a round cover, then their initial, so libraries without the extension keep their covers (lead's reading of "round face avatar"; the author confirmed it on 2026-11-28) |
| 2026-11-28 | E4: hidden groups show only Unhide (no name box or chip); every tile keeps the chip's space so rows line up; a plain click selects one tile (the Shift anchor). Lead: hidden groups can't be selected. `_MENU_STYLE` is duplicated from `people_page.py`: the lead merges the two after E5 |
| 2026-11-28 | E5: `PeoplePage` and `PersonBar` take `face_crops=` as a keyword (the window passes `self` second today); tiles are 130–180 px avatars with the name and count under them; the Review dialog has **Close** besides **Done** (unanswered faces stay suggestions); `set_candidates([])` shows the empty state, so the window calls `set_busy` before ranking |
| 2026-11-28 | E1: a full regroup of 100k synthetic faces took 74 s at 336 MB peak, 200k took 259 s at 628 MB, on a loaded machine (S2 measured about 95 s for 200k). Chinese Whispers now stops only when no face wants another label (the spike could stop early and leave stray one-face groups), which costs passes. **Phase 5 performance pass:** time 200k on a quiet machine against the 3-minute target and tune the pass schedule if needed. A mismatched chunk drops the request without a reply; the app never sends one |
| 2026-11-28 | E3: the face-link rule holds everywhere (a `face` link exactly when a face has the person and no tombstone), so Add to person and both resets resync face links after clearing tombstones; face assignments themselves stay. Merge: a confirmed face beats a rejection, a rejection beats an auto face. Only face rejections go to the helper; group rejections only block chips. Stable-key ties go to the lowest old group id. Groups an edit leaves empty are deleted by the next group step (they don't list). `json_each` passes id lists (SQLite 3.38+, in Python 3.12's builds). SQLite reuses a deleted group's id, so `apply_grouping` reads existing ids before creating any |
| 2026-11-28 | Lead (E3 questions): an incremental step places only new faces, so a grouped face or a face whose person was deleted joins a person named later only at the next full re-group (110% growth or **Re-group**). Accepted: incremental steps stay cheap, and naming a group confirms its own faces at once. Apply runs about three statements per placement: E6a measures it at 100k faces |
| 2026-11-28 | E6a: thresholds come from the model's manifest entry (a missing one fails the step with "install the extension again"). Any pause, even during the last batch, skips the group step. Pause is ignored during a group step; a scan waits for it. Re-group runs detection first (an empty `detect` run when there's nothing new). The group run's finish is written in the apply transaction. `SimilarThread` uses its own helper (two helpers can run at once; ranking loads no models). Input dialogs check the lock only before opening; apply re-checks every face, so that stays safe |
| 2026-11-28 | Lead (E6a findings): apply took 38 s for a first re-group and 390 s for a second at 100k faces, because deleting emptied groups scanned `faces` twice per group (query and `ON DELETE SET NULL`). **Migration 9** adds `faces(group_id)`: about 3 s. A new migration rather than an edit of 8, because development libraries are already at 8. And `db.transaction` now starts with `BEGIN IMMEDIATE`: a deferred transaction that reads first failed at once with "database is locked" when another connection committed in between (both the face thread and the main thread write); now it waits up to the busy timeout. Every `transaction` in the code writes, so taking the lock at the start costs nothing |
| 2026-11-28 | Lead, open for the author: any schema bump refuses to continue a cleanup output made at an older version (`cleanup/checks.py`), so an unfinished 0.3.0 cleanup (version 7) can't be continued once faces ship (already true with migration 8). Decide before faces are released whether outputs should be migrated too. **Author, 2026-11-28: accept it**; the user starts that cleanup again (originals are untouched), and the faces release notes say so |
| 2026-11-28 | E6b: a `FaceGroupsController` (`window.face_groups`) owns one `FaceCrops`, the groups page and the strip; pages refresh when a run ends (`faces.changed`), not right after apply. Review suggestions refuses to start without the extension or during a face run (keeps to one helper's memory); closing the dialog kills the ranking. **Choose cover face…** uses the one face selected in the strip, else says how. `drive_app.py faces` builds its own `person-<k>` photos (the fake Takeout has no stable identities) |
| 2026-11-28 | Phase 5 polish list (from phase 4 reviews): the Review dialog's default button looks like Close in dark mode and Verify is highlighted in the Face recognition dialog; a typed name that is only an alias, or a person with no visible photos, joins without the confirmation (needs a public `db` name lookup); the strip loses its selection on grid reloads; refresh pages right after apply; "1 photos match" wording; time grouping at 200k on a quiet machine; the cleanup-output version question above. This file stays live for phases 5 and 6 |
| 2026-12-01 | Author: face runs are **per source**. The dialog has a Source box; `face_work`, `face_counts`, `clear_face_errors`, `run_detection`, `FacesThread` and `FacesController.start(source_id)` take a source, the group step stays library-wide, and the automatic run after a scan (and `_has_work`, `_auto`, `scan._completed`) is removed. Re-group runs detection for the picked source first. Tests and docs updated | `81b9871` |
| 2026-12-03 | Thresholds calibrated on a sample of the author's Takeout photos (weak labels, no hand labelling; method and numbers in the plan, "Clustering"): group 0.55, join 0.50, suggest 0.36; detection stays at 1,024 px; no margin rule, no quality gate. **Re-group** applies them to an existing library | `14cc5c4` |
| 2026-12-03 | Author: `feat/faces` merged into `release/v1.0.0` (full tests pass, not pushed) | `8e3635d` |
