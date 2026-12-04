---
name: run-app
description: Run and drive the real Imagory app (the full MainWindow through imagory.app.run) on fake Takeout data, with checks and screenshots to look at. Use after a UI change, before reporting it done, or when asked to run, test or screenshot the app.
---

# Run the real app

Two levels of testing. Both run without a real screen.

| | Fast tests | Real-app check (this skill) |
|---|---|---|
| What | pytest-qt tests in `tests/ui/` | The real `imagory.app.run`, driven by `scripts/drive_app.py` |
| Data | Tiny generated folders | A fake Takeout from `make_fake_library.py` |
| Output | Pass or fail | PASS/FAIL lines, exit code, screenshots |
| When | After every change | UI changes, before reporting them as done |

These choices are settled. Don't re-decide them:

- **Offscreen, not Xvfb.** `QT_QPA_PLATFORM=offscreen` (the script sets it). Screenshots are `widget.grab()` of the main window with the open dialog drawn over it. Xvfb's `xcb` plugin needs `libxcb-cursor0`, which isn't installed in this WSL; don't install system packages for it.
- **The real entry point.** The script swaps `imagory.app.ensure_data_folder` for one that schedules the scenario and then calls the original, so start-up (data folder, old-database check, logging, theme) is the real one.
- **Main guard.** Scan workers re-import `__main__`. Without `if __name__ == "__main__":` and `multiprocessing.freeze_support()`, each worker starts another app (duplicate sources, `BrokenProcessPool`).
- **Real dialogs, answered by timer.** `on_modal(handler)` is scheduled just before the call that opens a dialog. It polls `QApplication.activeModalWidget()` and fills it in or clicks a button while `exec()` blocks. Nothing is monkeypatched.
- **Scratch library only.** The script refuses to run without `IMAGORY_LIBRARY`. Use `test_data/test_imagory_dir`; screenshots go in the session scratchpad.
- **Worktree when busy.** If another agent is working in the main checkout, run it from your own worktree (CLAUDE.md, Parallel agents).

## Recipe

Use the shared test data in `test_data/` (gitignored, made once). Don't regenerate it.

| Path | Holds |
|---|---|
| `test_data/test_google_takeout/Takeout` | Fake Takeout, about 2000 images, cleanup cases; ground truth in `../manifest.json` |
| `test_data/test_plain` | About 500 images in plain camera folders with full EXIF (date, sub-seconds, offset, orientation, camera, lens, GPS), PNG screenshots, a GIF, HEICs, copies, broken files, skipped `.hidden`/`$RECYCLE.BIN`; ground truth in `test_data/test_plain_manifest.json` |
| `test_data/test_imagory_dir` | The `IMAGORY_LIBRARY` for live runs. Empty it first for a fresh library |

Rebuild only if it's missing or broken: `uv run python test_data/make_test_data.py`.

```bash
S=<scratchpad>/app-check
for theme in light dark; do
  rm -rf test_data/test_imagory_dir/*
  IMAGORY_LIBRARY=$PWD/test_data/test_imagory_dir uv run python scripts/drive_app.py people \
      test_data/test_google_takeout/Takeout --shots $S/shots-$theme --theme $theme
done
```

- The exit code is the number of failed checks. Every `DRIVE: FAIL` line says what failed.
- Scenarios: `pages` (every main page from the sidebar, for the screenshots), `people`, `people-page`, `albums`, `info`, `faces`. `--size WxH` sets the window size (default 1300x850); screenshots are exact pixels at that size. For the three review sizes, run `pages` at 1024x720, 1280x800 and 1920x1080 in both themes.
- **Open the screenshots with Read and look at them**, in both themes. Report what you saw, not only the exit code.
- For loading, grid or performance work, make a bigger one-off export in the scratchpad (`make_fake_library.py --takeout --count 3000`).
- To see the old-database notice, put a SQLite file with `PRAGMA user_version = 5` at `$S/lib/imagory.db` first.

## Adding a scenario

Write a generator `def <name>_scenario(window, takeout)` in `scripts/drive_app.py` and add it to `SCENARIOS`. Add one only when a change needs it (no speculative code). The helpers:

- `yield 300` lets the app run 300 ms; `yield from until(cond)` waits for a condition; `yield from scan_done(window)` waits for a scan and closes its summary box.
- `on_modal(answer("name"))` presses Yes and screenshots the box; `on_modal(type_text("name", "text"))` fills an input dialog. Schedule it right before the call that opens the dialog.
- `check(ok, "what")` and `shot("name")`.
- Call the window's controller methods and actions (`window.people.rename_interactive(p)`, `window.people.add_action.trigger()`, `window.source_actions.add_source(path)`), and `window.grid.click(index, modifiers)` to select.

## Limits

- No native file dialog: add folders with `window.source_actions.add_source(path)`.
- No real mouse, and `QMenu.exec()` popups block: read a menu's actions, or call the slot they trigger.
- Offscreen grabs have no window frame or real font hinting, and this isn't Windows. The theme check by eye and the Windows checks (PRD §7.5) still need a person on the real platform.
