# Changelog

Short running log of changes. Release notes for the website live in `frontend/src/content/changelog/`.

## Unreleased (0.3.0)

- Data folder (plan: `docs/plans/data-folder.md`): the app asks for one folder on first run and keeps its database, thumbnails, logs and Takeout cleanup outputs there. Only `config.json` stays in app data. No migration of old app-data libraries.
  - `paths.py`: `config.json` pointer in app data; `IMAGORY_LIBRARY` still wins and skips it.
  - New `data_folder.py`: startup state (first run, ready, missing), folder validation, `Imagory` subfolder rule, `set_data_folder`.
  - Add source and cleanup folder checks allow outputs under `<data folder>/takeout-cleanup/` only; `suggest_output` gives the default output.
  - Tests: `tests/unit/test_data_folder.py`.
  - First-run dialog and missing-folder dialog (`ui/data_folder_dialog.py`), wired in `app.py`.
  - Cleanup wizard pre-fills `takeout-cleanup/<name>`; Browse still picks any folder.
  - Docs updated (PRD §6.4/§7/§8.10/§16, README, GLOSSARY, `docs/`). Website not updated yet (after the version is complete).
  - Not yet verified on real Windows (`docs/tasks.md`).

## 0.2.1

- Offer Takeout cleanup from Add source.
- Site downloads point at the latest GitHub release.
