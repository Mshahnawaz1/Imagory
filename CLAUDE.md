# Imagory: Guidelines for Claude

Imagory is an offline Windows desktop app (Python 3.12, PySide6, SQLite) for browsing local photo folders and Google Takeout exports.

`PRD.md` is the source of truth for scope, architecture and the data model. Read the relevant section before designing or changing anything. If a request conflicts with the PRD, say so instead of quietly changing course.

## Non-negotiable principles (PRD §3)
- **Read-only by default.** Imagory reads source media. The confirmed **Move to trash** action is the exception that moves and renames selected media. Imagory never edits media contents or writes app data into source photo folders.
- **No network access.** No telemetry, update checks or remote calls, and no dependencies that phone home.
- **Thumbnails are disposable.** They must regenerate on demand. The database is the durable store.
- **Hide, never destroy.** Never delete the user's files: their photos, or the cleaned copies Imagory made for them. Library rows that describe them (sources, files, photos, albums) are removed only through an explicit, confirmed user action. Data Imagory generates for its own use (logs, the thumbnail cache, leftover `.part` files, temporary working rows such as a cleanup run's temporary source) may be deleted automatically.

## Current focus: V1
- V0 (PRD §7) is implemented. Its Windows `.exe` checks in §7.5 are still pending.
- V1 is PRD §8, broken into tasks in `docs/tasks.md`. Work section by section, and tick a box only once the item is implemented, tested and committed.
- **Release branch: `release/v0.4.0`** (the only place this name is set). Until 0.4.0 is released, all work branches from and merges into it, not `main`. At release it merges into `main` and is tagged; `docs/tasks.md` has the release checklist.
- Face recognition (`docs/face-recognition.md`, todo in `docs/face-recognition-todo.md`) ships in 0.4.0. It is built and merged into the release branch; what is left before it ships is in `docs/tasks.md`.
- Out of scope (PRD §3, §14): Takeout zips (V1.5), portable mode, moving the data folder from the app.

## Project structure
`imagory/` is the application package, one module per job (PRD §6.1). Add modules as the work needs them.

| Path | Job |
|---|---|
| `__main__.py` | Entry point. Calls `multiprocessing.freeze_support()` first |
| `app.py` | Application start-up: data folder, logging, database, main window |
| `paths.py` | Data folder resolution (`config.json`, `IMAGORY_LIBRARY`), where `ui.json` lives, and the bundled-resource helper (`sys._MEIPASS`) |
| `preferences.py` | Interface preferences in `ui.json` (theme, font, size, sidebar, thumbnails) |
| `data_folder.py` | The user-chosen data folder: first-run choice, validation, start-up state |
| `logs.py` | Rotating log file in `logs/` |
| `db/` | **All SQL**, one module per area (`connection`, `schema`, `sources`, `files`, `photos`, `grid`, `albums`, `people`, `photo_info`, `cleanup`, `cleaned`, `settings`, `faces`, `face_groups`). `db/__init__.py` re-exports every public name, so callers write `from imagory import db` and `db.<name>` |
| `scanner.py` | Walk, diff, queue work, apply results |
| `metadata.py` | Dimensions, format, and EXIF date, orientation, GPS and camera details |
| `thumbs.py` | Generating and locating cached thumbnails |
| `sources.py` | Source checks, relocation, removal |
| `takeout.py` | Takeout detection, sidecar matching and reading (PRD §8.3) |
| `dates.py` | Date rules (PRD §8.4), pure functions |
| `cleanup/` | Takeout cleanup (PRD §8.10): `types`, `checks`, `inventory`, `planning` (pure rules), `hashing`, `copying`, `export` and `pipeline` (the stages, run by `ui/cleanup_thread.py`). Its `__init__.py` imports nothing, so `db` can import `cleanup.types` without a cycle |
| `faces/` | Face recognition (`docs/face-recognition.md`): `extension` (install, verify, remove), `protocol` and `client` (the helper program), `crops`, `pipeline` (detection runs), `grouping`, and the pure rules `assign` and `suggest` |
| `ui/` | Main window, sidebar pages, grid, viewer, dialogs (`docs/ui-revamp.md`). Colours only from `ui/theme.py`, icons only from `ui/icons.py`. `ui/main_window/` holds `MainWindow` (layout, shortcuts, grid, viewer, sidebar) and the seven controllers it owns: `window.source_actions`, `window.scan`, `window.cleanup`, `window.people`, `window.faces` (face runs), `window.face_groups` (the face pages) and `window.albums` |

Outside the package:
- `tests/`: pytest, in `unit/` (pure logic, no database or Qt), `integration/` (database, scans and cleanup runs, no Qt) and `ui/` (Qt widgets and window wiring). Shared helpers (`conftest.py`, `db_helpers.py`, `fs_snapshot.py`, `imaging.py`) stay in `tests/`.
- `extensions/faces/`: the optional faces helper program (built separately, run by `faces/client.py`), its model build and licences.
- `scripts/`: dev tools, such as the fake library generator `make_fake_library.py` (PRD §10), `test.sh`, and `drive_app.py` (the real-app check, see the `run-app` skill).
- `frontend/`: the project website (static Astro, deployed on Vercel to `imagory.mshahnawaz.me`). Separate from the app, with its own `package.json` and no Python. Plan and design in `frontend/design.md`.
- `pyproject.toml`, the committed `uv.lock`, and `LICENSE` (MIT).

## Architecture rules
- **Threads (PRD §6.2):** the main thread runs the Qt UI only. One scan coordinator `QThread` is the **only database writer** during a scan, committing about 200 files per transaction. Worker processes (`ProcessPoolExecutor`, CPU count minus one) read metadata and make thumbnails in one pass, return plain picklable results, and **never touch the database**. Grid thumbnails load through a `QThreadPool` with a size-limited memory cache.
- **Layers:** SQL lives only in `db/`. The UI never touches files or the database directly during a scan.
- **Scan pipeline (PRD §6.3):** walk (`os.scandir`, no file opens), diff against `files`, process new and changed files, apply, mark missing, record `scan_runs`. Cancel and resume need no saved state; keep it that way.
- **Walk rules (PRD §7.2):** don't follow symlinks or junctions. Skip folders starting with `.` or `$`, `System Volume Information`, and the data folder if it sits inside the source. Match extensions case-insensitively: `.jpg .jpeg .png .gif .heic .heif`.
- **Errors:** one bad image must never stop a scan. Log it, count it as an error and move on.

## Data conventions (PRD §9)
- **Paths** are relative to the source root, use `/` separators, keep on-disk case and use `COLLATE NOCASE`.
- **Times:** `modified_time` is integer nanoseconds (`st_mtime_ns`). `taken_at_local` is ISO 8601 with no offset (`2019-01-31T23:59:59`), plus milliseconds (`.120`) only from EXIF `SubSecTimeOriginal`. UTC timestamps are ISO 8601 ending in `Z`.
- **Schema:** the version lives in `PRAGMA user_version`. A new database is created from one baseline schema (version 7); an older one is renamed to `imagory.db.old-v<N>`, never deleted. Each later change is a numbered migration that runs in a transaction, after `imagory.db` is copied to `imagory.db.bak`. Never edit a released migration; add a new one.
- **Thumbnails:** `thumbs/ab/cd/<content_hash>.jpg` (BLAKE2b, 16 bytes, shared across sources), 320 px longest edge, JPEG quality 85, EXIF orientation applied, Pillow draft mode for JPEGs.

## Data folder (PRD §6.4)
- The user picks it on first run. It holds `imagory.db`, `thumbs/`, `logs/` and `takeout-cleanup/`.
- Only `config.json`, which points to it, and `ui.json` (interface preferences) live in app data: `%LOCALAPPDATA%\Imagory\` on Windows, `$XDG_DATA_HOME/imagory` (default `~/.local/share/imagory`) elsewhere.
- `IMAGORY_LIBRARY` overrides it and skips `config.json` (`ui.json` then sits inside that folder). **Always set it in tests and dev runs** so the real library is never touched.
- Never write data next to the executable.

## Development environment
- Development happens on Linux (WSL). The main target is Windows 10/11, and a best-effort Linux x86_64 binary is also released (PRD §13). Avoid Windows-only code where it costs nothing, and keep Windows behaviour correct (case-insensitive paths, junctions, `%LOCALAPPDATA%`).
- PyInstaller `--onefile` builds and the `.exe` checks in PRD §7.5 must run on real Windows, not WSL. Say so instead of claiming a Windows build was verified.

## Commands
| Command | Does |
|---|---|
| `uv sync` | Install dependencies into `.venv` |
| `uv run python -m imagory` | Run the app (set `IMAGORY_LIBRARY` to a scratch folder) |
| `scripts/test.sh [unit\|integration\|ui\|all]` | Run one test category, or all (default). Extra args go to pytest. `uv run pytest -q` also runs everything |
| `uv run ruff check .` / `uv run ruff format --check .` | Lint and format check. `uv run ruff format .` applies formatting |
| `uv add <pkg>` / `uv add --dev <pkg>` | Add a dependency. Never hand-edit `uv.lock` |

## Writing code
The codebase must stay small enough for one person to maintain. Every change should leave it as small and clear as it can be while keeping its behaviour.

**Keep it small**
- **Write the least code that does the job.** Before adding code, check whether existing code already does it or can with a small change. Reuse before you write, extend before you add, and prefer deleting code to adding it.
- **No speculative code.** No options, parameters, hooks, abstractions or fallbacks for needs that don't exist yet. Generalise when a second real use appears.
- **Clean up as you go.** When a change leaves something unused (function, parameter, import, test helper, doc line), remove it in the same change. Merge duplication next to your change when that's cheap and safe; otherwise mention it.
- **Review your own diff before finishing.** Remove, merge or simplify anything you can without losing behaviour.

**Keep it modular**
- **One place per rule.** Each rule, constant, query and piece of logic lives in exactly one function or module. If a change would need the same edit in several places, first move that logic into one place.
- **Respect module boundaries** (see Project structure): SQL in `db/`, pure rules in pure modules, Qt only in `ui/`. A module exposes a few clearly named functions and hides its details, so callers don't change when its internals do.
- **Prefer small pure functions** (walk filtering, diffing, date fallback) so they can be unit-tested without Qt or a database.

**Keep it readable**
- **Plain names** that say what a thing is or does, using the terms in `GLOSSARY.md`. Short functions that do one thing, flat control flow, early returns. Code a newcomer can follow beats clever or compact code.
- **Comments explain why, not what.** A docstring states the contract in one or two sentences. No dead code, commented-out code or ownerless TODOs.

**Style**
- Python 3.12, PEP 8, 4-space indent, formatted with ruff (config in `pyproject.toml`).
- `snake_case` for modules, functions and variables; `PascalCase` for classes and Qt widgets. Type hints on public functions.
- `pathlib` for filesystem paths. The `logging` module instead of `print`.
- Dependencies must have permissive or LGPL licences (the app is MIT). Never copy code from GPL projects such as digiKam.

## Testing
- Use pytest. Cover behaviour, not implementation details, and reuse the shared helpers in `tests/` instead of copying setup code.
- Unit-test walk rules, the scan diff, the date fallback and migrations. Integration tests scan a generated folder of test images into a temp library (`tmp_path` + `IMAGORY_LIBRARY`).
- Every scan integration test also asserts that the **source folder is unchanged**: same files, sizes and mtimes, and no new files.
- Generate test images and folders in code. Never commit real photos or image files.
- After a change, run the relevant tests and ruff. Report failures with their output instead of glossing over them.
- For a UI change, also run the real-app check before reporting it done: the `run-app` skill (`scripts/drive_app.py`, offscreen, fake Takeout, screenshots in both themes). Open and look at the screenshots.

## Commits and pull requests
- Conventional Commits: `type(scope): summary`. Types: `feat`, `fix`, `refactor`, `test`, `docs`, `build`, `chore`. Scopes are module or area names (`db`, `scanner`, `metadata`, `thumbs`, `takeout`, `dates`, `paths`, `sources`, `cleanup`, `ui`, `scripts`, `site`) or `prd`. Example: `feat(scanner): add incremental scan diff`.
- One task, one commit when it's small; a long task gets several commits, one per step, made as you go. For short changes made back and forth with the user, ask when the task is done, then commit once. Don't amend or squash pushed commits.
- A PR includes a short summary, test results and any PRD impact.

## Parallel agents
A branch alone does not isolate agents: one folder shares its files, checked-out branch and staging area with every agent working in it.
- **Alone:** an agent works in the main checkout (`/home/frontier/projects/imagory`) as usual.
- **Check first:** before editing, check whether another agent is already working here: another Claude session open in this project, the checkout not on the branch you expect, or uncommitted changes you didn't make (`git status`). If any of these is true, don't edit, switch branches or commit in the main checkout.
- **Busy:** work in your own git worktree instead, on your own branch from the local release branch (see Current focus): `git worktree add ../imagory-<task> -b <type>/<task> <release branch>`, then `uv sync` there and use an `IMAGORY_LIBRARY` of its own. Tell the user you did.
- **During work:** commit only your own changes. If files you didn't touch change under you, stop and tell the user.
- **Done:** commit on your branch and stop. The user merges one branch at a time into the release branch (`git merge <branch>`, then the tests) and removes the worktree (`git worktree remove`, `git branch -d`).

## Keeping docs in sync
- **Live docs:** `PRD.md`, `GLOSSARY.md`, `README.md`, `docs/` (`CHANGELOG.md`, `changelog/`, `tasks.md`, `setup.md`, `takeout-cleanup.md`, `face-recognition.md`, `architecture.md`, `ui-revamp.md`) and `frontend/design.md`. Finished plans, agent notes and work logs go to `docs/archive/` and are not kept up to date.
- **Changelog:** every user-visible change, and every schema migration, adds a bullet, written for users, to the release in progress (`docs/changelog/v<version>.md`) in the same commit. Rules, including commit hashes, are at the top of `docs/CHANGELOG.md`.
- **PRD:** if a change alters scope, architecture, the schema or a decision, update `PRD.md` (including the §16 decisions log) in the same change, or flag the mismatch.
- **README and site:** when user-facing behaviour, setup or build steps change, update `README.md` and the site docs in `frontend/src/content/docs/`. The README must state the offline and privacy promise prominently (PRD §11).
- **Glossary:** use its terms (File, Photo, Primary file, Copy, …). When a new domain term settles, add it there. It holds definitions only, no implementation details.
