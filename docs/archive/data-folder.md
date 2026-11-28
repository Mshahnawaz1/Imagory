# Plan: user-chosen data folder (0.3.0)

Status: implemented on WSL (2026-11-21); Windows checks and website docs pending. Decisions made in a design review on 2026-11-21.

## Goal
On first run the user picks one folder that holds all Imagory data. It is one place to back up, and later features (on-device face recognition) store their data there too. Appdata keeps only a small pointer to it.

## Decisions
- **Contents:** `imagory.db`, `thumbs/`, `logs/` move into the chosen folder. `thumbs/` stays at the top level; docs say it is safe to exclude from backups because it regenerates.
- **Pointer:** `config.json` in the old platform location (`%LOCALAPPDATA%\Imagory\`, or `$XDG_DATA_HOME/imagory`) holds the chosen path. Read first at every startup, so the user is asked only once.
- **Override:** `IMAGORY_LIBRARY` still wins. When set, no prompt and `config.json` is neither read nor written (tests and dev runs stay safe).
- **First-run dialog:** modal, before the main window. Explains what goes in the folder, pre-fills a default (`Documents\Imagory` on Windows, `~/Imagory` on Linux), Browse and Continue. Cancel quits. A non-empty folder that is not an Imagory library gets an `Imagory` subfolder created inside it. Cloud or network folders warn but are allowed (PRD §6.4).
- **Validation:** refuse a folder that is not writable, is a system or root folder, is inside an existing source, or contains one.
- **Missing folder at launch:** dialog with Retry, Choose another folder, Quit. Never auto-create at a missing path. A chosen folder that already holds `imagory.db` is adopted as an existing library.
- **Changing later:** first run only (plus the recovery path above). No settings screen, no data move. Docs explain: copy the folder, then Choose another folder.
- **Takeout cleanup:** default output is `<chosen>/takeout-cleanup/<name>/`, with an option to pick another folder. Structure is unchanged (own `.imagory/` database, registered as a `plain` source).
- **Rule changes (exactly these two):**
  1. Cleanup output may sit inside the data folder, but only under `takeout-cleanup/`.
  2. Add source is refused inside the data folder, except for cleanup outputs under `takeout-cleanup/` that the app adds itself.
  The walk rule is unchanged: the data folder is skipped when it sits inside a photo source.
- **No migration** of existing appdata libraries (no users yet).

## Work
1. `paths.py`: `config.json` read/write, resolution order (env override, config, none), `data_folder_candidate` validation helpers, default suggestion. Unit tests.
2. `app.py`: startup flow (resolve, first-run dialog, missing-folder dialog), then existing setup.
3. UI: first-run dialog and missing-folder dialog (`ui/`). UI tests.
4. `sources.py` and `cleanup/checks.py`: the two exemptions. Unit and integration tests, including that source folders stay unchanged.
5. Cleanup dialog: default output under `takeout-cleanup/`, keep the folder picker.
6. Docs: PRD §6.4, §7 (V0 note), §8.10, decisions log §16; README; `GLOSSARY.md` (Data folder); `docs/architecture.md`, `docs/takeout-cleanup.md`; site docs in `frontend/src/content/docs/`; `docs/changelog/v0.3.0.md`; add a 0.3.0 site changelog entry at release.
7. Windows checks (real Windows, not WSL): first-run flow, unplugged-drive case, OneDrive warning, `.exe` start with no `config.json`.

## Risks
- Missing or unplugged drive must never lead to a silent empty library.
- Cleanup now writes by default into the data folder; large output stays possible elsewhere via the picker.
- Reversing the PRD "output not in library" rule must stay limited to `takeout-cleanup/`.

## Out of scope
Migration, moving data from the app, a settings screen, portable mode, face recognition itself.
