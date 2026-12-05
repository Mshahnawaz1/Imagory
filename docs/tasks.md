# Imagory tasks

Scope and design are in `PRD.md`. A task is done only when it is implemented, tested, and
committed. Completed work is listed at the end, one line per task.

## Next: V1 wave 2

Waves 1 and 2 are merged. Remaining V1 work:

- [x] Rerun the 100k bench on Windows and judge scrolling by eye. Judged smooth by eye on Windows 11 (.exe, 100,000 plain photos, full scan about 10 minutes); `scripts/bench.py` numbers not yet taken on Windows
- [x] Retest "Show in Explorer" on Windows: the first Windows 11 test opened a default folder instead of the photo's (paths with spaces); fixed, untested on Windows

## Data folder (0.3, plan: `docs/archive/data-folder.md`)

Implemented and tested on WSL (unit, integration, offscreen UI and an end-to-end run with screenshots). Still to check on real Windows, not WSL:

- [x] First start of the `.exe` with no `config.json`: the dialog shows, the choice is kept, a second start doesn't ask
- [x] A data folder on a removable drive: unplug it, start, check Retry and Choose another; plug it back in
- [x] A data folder inside OneDrive shows the warning; `C:\` and `C:\Windows` are refused
- [x] Takeout cleanup default output (`takeout-cleanup\`) on a long path, and a pick on another drive
- [x] Website docs (`frontend/`) updated after the version is complete, on request only

## Face recognition (V2, `docs/face-recognition.md`)

Ships in 0.4.0 (decided 2026-11-28). Built on branch `feat/faces`, merged into `release/v0.4.0` on 2026-12-03. Agent breakdown and status: `docs/face-recognition-todo.md`.

- [x] Phase 0: spikes (runtime, clustering, licences). Thresholds and detection size still wait for the author's labelled photos (`docs/archive/face-spike-eval.md`)
- [x] Phase 2: extension format and install (manifest, install from file, Face recognition dialog, helper skeleton). Windows run still open
- [x] Phase 3: detection runs (migration 8, real helper detect, pipeline, face thread, Find faces, Pause, Low impact, Delete all face data). Windows run and real-model run on a real library still open
- [x] Phase 4: groups, naming and suggestions (helper `cluster`/`similar`, assignment rules, migration 9, Unnamed groups page, Takeout name chips, person Faces strip, Review suggestions, round face avatars, Re-group, people-edit lock while results are applied). Thresholds wait for the author's eval run; Windows run still open
- [x] Phase 5: viewer face boxes (`F`), info panel origins, phase 4 polish, performance pass (grouping 200k faces in 90 s, `docs/archive/face-bench.md`), theme check by eye. Hover tooltips and the viewer on real Windows still open
- [x] Phase 6: extension build in CI for Windows and Linux (`.github/workflows/faces-build.yml`, smoke test, offline check, `SHA256SUMS`), user docs (README, site, architecture), release steps below. Never run on GitHub yet; the Windows checks and the release are below

Before faces ship, by the author:

- [ ] Run the eval script (branch `spike/faces-eval`, `docs/archive/face-spike-eval.md`) on your own labelled photos and confirm the detection size and the grouping thresholds (1,024 px; 0.55, 0.50, 0.36, set from weak Takeout labels on 2026-12-03)
- [ ] SFace training data and its terms (`docs/face-recognition.md` open question 2): ask upstream, record the answer in PRD §17

### Face recognition: Windows checks

On real Windows, not WSL, with the `.exe` and the Windows extension archive from **Faces build**:

- [ ] Install from file: the confirmation shows the archive's SHA-256; Verify; antivirus or SmartScreen behaviour with the unsigned helper (note what appears)
- [ ] A full Find faces run on a real library: speed with and without Low impact, the machine stays usable, Pause and resume, closing the app mid-run and starting again
- [ ] A scan during a run pauses it and the run resumes after
- [ ] Unnamed groups, naming, Takeout suggestions, the Faces strip, Review suggestions and the viewer boxes (F and the Faces button), in light and dark theme by eye
- [ ] The info panel's hover on a name shows where it came from
- [ ] Re-group, Delete all face data, then Uninstall: the extension folder is gone and the photos are untouched

### Release faces-v0.1.0 (with 0.4.0)

The extension is released apart from the app, under its own tag, and must be published before or with 0.4.0.

- [ ] Versions match in `extensions/faces/pyproject.toml` and `imagory_faces/__init__.py` (a test checks)
- [ ] Push the branch (this runs **Faces extension build** in Actions, Windows and Linux); both smoke tests pass
- [ ] Tag `faces-v0.1.0`, publish a GitHub release with both archives and `SHA256SUMS` in its notes (mark it not latest, so the app's release stays the latest)
- [ ] Install each published archive once (Windows and Linux) and check the SHA-256 the dialog shows matches `SHA256SUMS`

## UI revamp (0.4.0, `docs/ui-revamp.md`)

Redesign of the window, navigation, grid and pages (decided with the author on 2026-12-03). All waves were built on `feat/ui-revamp` and merged into `release/v0.4.0` on 2026-12-05. The agent breakdown is in `docs/archive/ui-revamp-todo.md`.

- [x] Plan and HTML mock-up reviewed by the author (2026-12-03)
- [x] Waves 1–5 merged into `feat/ui-revamp`, docs updated (2026-12-04)
- [x] Merged into `release/v0.4.0` at the author's request (2026-12-05, `991d046`); todo moved to `docs/archive/`
- [ ] Windows checks (real display): rendering in both themes, display scaling at 125–200 % with each interface size, bundled fonts and icons in the packaged `.exe`
- [ ] Windows checks: Tab through every page (dashed ring on primary buttons), the Filter popover by keyboard and mouse, the Review suggestions dialog
- [ ] Windows: re-measure the grid at 100,000 photos (scroll, resize with large thumbnails, a running scan)

## Release 0.4.0

Steps in order, on `release/v0.4.0`. Notes: `docs/changelog/v0.4.0.md`.

- [ ] All Windows checks above done, or listed as known limits in the notes
- [x] `feat/faces` merged into `release/v0.4.0` (after phase 6), full tests pass
- [ ] `faces-v0.1.0` published (see above)
- [x] Bump the version to 0.4.0 in `pyproject.toml` and `imagory/__init__.py` (`76b9038`)
- [ ] Check every bullet in `docs/changelog/v0.4.0.md` has its commit hash; date it and update its summary in `docs/CHANGELOG.md`
- [ ] Site: `release` in `frontend/src/site.ts`, a `frontend/src/content/changelog/0.4.0.md` entry (the notes without hashes), and the site docs
- [ ] Push the branch (this runs **Windows build** and **Linux build** in Actions), smoke test both
- [ ] Merge into `main`, tag `v0.4.0`, push, publish the GitHub release with both files
- [ ] Start the next release branch and point CLAUDE.md at it

## Takeout cleanup: Windows checks

The feature is merged (see Completed). Still to check on real Windows, not WSL:

- [x] Paths near 250 characters, and reserved names (`CON`, `NUL`, …) in the output
- [x] Copies' modified time on NTFS (set to the taken time; 1 µs tolerance on resume)
- [x] The wizard in light and dark theme, by eye
- [x] A full cleanup and Add to library from the `.exe`, and closing the app during a copy
- [x] `scripts/bench_cleanup.py` at 100,000 photos (only 50,000 on WSL so far)
- [x] A real Takeout export: title quirks and video sidecar matching (PRD §18 question 9)

## Open from V0

- [x] Verify the Windows 10/11 `.exe` and its size (PRD §7.5 item 7). Must be done on real Windows, not WSL. Windows 11 done (49.4 MB, starts, scans plain and Takeout folders); Windows 10 still to test

## Completed

### V0
- [x] Project scaffolding: `pyproject.toml`, `uv.lock`, ruff/pytest config, MIT licence, package skeleton
- [x] Library folder resolution and rotating logs (`paths.py`, `logs.py`)
- [x] Database: connection pragmas, migrations with backup, V1 core schema, queries (`db.py`)
- [x] Walk and scan diff (`scanner.py`)
- [x] Metadata, date fallback, and thumbnails (`metadata.py`, `thumbs.py`)
- [x] Scan coordinator: worker pool, batched commits, progress, cancel and resume
- [x] UI: main window, scan thread, thumbnail grid, viewer, reopen from the database
- [x] Fake library generator, benchmark, and 100k results (`docs/archive/v0-results.md`)
- [x] PyInstaller spec and third-party licences (validated on Linux)
- [x] README and PRD kept in sync

### V1
- [x] §8.4 date rules as pure functions: filename dates, priority, time zones, best date across copies (`dates.py`)
- [x] §8.6 virtualized grid prototype with month headers, selection, and a 100k benchmark (`ui/photo_grid.py`)
- [x] Synthetic Takeout export with all sidecar quirks and a ground-truth manifest (`make_fake_library.py --takeout`)
- [x] PRD and README updated for the three items above
- [x] §8.1 Sources: source type and detection, rename, relocate, remove, per-source thumbnails, multi-source scan, Add source and Sources dialogs, grid crash fix (`docs/archive/issues.md` issue 1)
  - deferred: recompute dates on type change (wave 2); album memberships now go with removed photos (cascade)
- [x] Wave 1 (five parallel agents, `docs/archive/v1-agents.md`):
  - §8.5 duplicates: BLAKE2b in the worker, photo identity by hash, primary file, thumbnails keyed by hash (migration 3); V0 databases are replaced instead of migrated
  - §8.2 moved-file detection, missing-photo rule, "Remove missing…" per source
  - §8.4 dates wired into the scan for plain folders (EXIF with offset, filename, mtime, best date across copies)
  - §8.3 Takeout sidecar matching, reading, Trash rule, matching report (`takeout.py`, not yet used by the scan)
  - §8.6 `PhotoGrid` in the app: month counts, DB data source, thumbnail provider, bench on WSL
  - §8.7 filter queries and `FilterBar` widget (not yet in the main window)
  - §8.8 albums schema (migration 2), queries, Albums and Add-to-album dialogs (not yet in the main window)
- [x] Wave 2 (three parallel agents, branches merged into `main`):
  - §8.3/§8.4 Takeout in the scan: sidecars matched per folder, Trash skipped, takeout timestamp and photo location stored, edited copies inherit date and location, matching report logged
  - §8.1/§8.4 `sources.change_source_type` recomputes dates; "Change type…" in the Sources dialog uses it (atomic, warns if a Takeout folder is unavailable)
  - §8.7 filter bar wired into the main window; filtered count in the status bar
  - §8.8 Albums menu, "Add to album" (right-click; it left the toolbar in 0.3.0), album view, "Remove from album", disabled during scans
  - §8.6 viewer zoom/pan, info panel, Show in Explorer, "Open in viewer" in the right-click menu
- [x] People from Takeout: people, caption, favourite, upload time read from sidecars; People sidebar section, person filter and search, info panel rows (`docs/archive/people-tasks.md`, PRD §8.9). Theme check by eye still open
- [x] Editable people (PRD §8.9, `docs/face-recognition.md` phase 1): baseline schema 7 with older databases kept aside; rename, merge, hide, delete, add to and remove from person; Reset people (per source) and Reset all people to Takeout; People menu, sidebar person menu and Hidden list. Theme check by eye and the Windows run still open
- [x] People page (PRD §8.9): person tiles with the newest photo as cover, Hidden people list, ⋮ and right-click edit menu, person bar above a person's photos. Windows run still open
- [x] Toolbar filters (PRD §8.7 Layout): search and the source, folder, person and date filters in the toolbar row, wrapping to a row above the photos in narrow windows; Only photos with duplicates and Only missing photos in View. Windows run still open
- [x] Takeout cleanup (PRD §8.10, `docs/takeout-cleanup.md`, four agent waves): migration 5 and `cleaned` sources, planning, verified copy, `metadata.json` and report, fake Takeout cases, wizard, pipeline, main window wiring, benchmark (50,000 photos on WSL in about 6 minutes)

### Releases
- [x] 0.2.0 (2026-11-12) and 0.2.1 (2026-11-13) published on GitHub
- [ ] 0.3.0 (2026-11-28): merged into `main` and tagged `v0.3.0`; publish the GitHub release with `Imagory-0.3.0.exe` and `Imagory-0.3.0-linux-x86_64.tar.gz`

### Maintenance
- [x] Refactor (2026-11-09): one baseline schema instead of development migrations, dead code removed, `db/`, `cleanup/` and `ui/main_window/` packages, `GLOSSARY.md`, docs reorganised (`docs/setup.md`, `docs/takeout-cleanup.md`, `docs/archive/`)
