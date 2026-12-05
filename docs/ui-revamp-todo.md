# UI revamp: agent todo

How the work in `docs/ui-revamp.md` is split up. The plan holds the decisions; this file holds
who does what, in which order and on which model. It stays live until wave 5 is merged, then
moves to `docs/archive/`.

Tick a box only when the item is implemented, tested and committed on its branch. Only the lead
edits this file and ticks the **Merged** column.

## Sessions

Each wave runs in a **fresh lead session**, so one session's context isn't filled with another
wave's work. At the end of a wave the lead:
1. updates this file (boxes, log, open questions)
2. commits
3. tells the author to start a new session (`/clear`) and say "continue the UI revamp"

A new lead session reads only `docs/ui-revamp.md`, this file and the files of the wave it
starts. The log at the bottom is the hand-off.

## Branches

- **`feat/ui-revamp`** is the integration branch, made from `release/v0.4.0`. It merges into
  `release/v0.4.0` after wave 5.
- **Agreed fallback (2026-12-03):** if 0.4.0 must ship first, merge after wave 2 or 3 and move
  the grid and page work (waves 3b, 4) to the next release.
- **Worktrees:** each agent works in its own git worktree, on a branch from `feat/ui-revamp`
  named in the table. The lead reviews every branch, runs the full tests, ruff and the `run-app`
  check, and merges it with `git merge --no-ff`. Nothing is pushed.

## Roles and models

| Role | Model | Use it for |
| --- | --- | --- |
| **Lead** | Opus 5.5, the main session | The HTML mock-up, contracts, this file, spawning, reviewing, merging, `window.py` wiring after wave 2, docs/PRD, screenshot review with the author |
| **Opus agents** | Opus 5.5 | Central or risky code: the window shell, the justified grid and its performance, the preferences file and moving the theme setting |
| **Sonnet agents** | Sonnet 5.5 | A well-defined widget or page with a clear contract: theme stylesheet, Settings, filter popover, pages, viewer, dialogs |
| **Haiku agents** | Haiku 5.5 | Small mechanical jobs with an exact spec: fetching assets and licences, test-scenario updates, screenshot runs |

## Rules for every agent

1. **Setup:** you start in your own worktree. First `git branch -m <branch from the table>`. If
   `feat/ui-revamp` is not an ancestor of `HEAD`, `git merge --ff-only feat/ui-revamp`. Then
   `uv sync`. Use a scratch `IMAGORY_LIBRARY` of your own.
2. **Stay in your files** (the task's "Owns" line).
   - From wave 3 on, **only the lead edits `ui/main_window/window.py`**. Put your wiring in your
     own widget or controller, and list the hooks you need from the window in your report.
   - Never edit `PRD.md`, `README.md`, `CLAUDE.md`, `docs/tasks.md`, `docs/ui-revamp.md` or this
     file.
3. **Colours:** every colour comes from the theme tokens (`docs/ui-revamp.md` §4). No hex values
   outside `ui/theme.py`. Use the icon helper, not raw SVG paths.
4. **Keep behaviour:** every existing action stays reachable (plan §3, "Where today's actions
   go"), shortcuts keep working, and the existing tests pass. Do not change a test's assertions
   just to make it pass: report the conflict instead.
5. **Principles:** read-only photos, no network in app code, nothing written next to the
   executable. Follow CLAUDE.md "Writing code" and "Testing".
6. **Machine:** 8 CPUs and about 2 GB of free RAM, shared. While working, run only the tests you
   touch; run `scripts/test.sh all` once at the end.
7. **Finish:**
   - Run `uv run ruff check .` and `uv run ruff format --check .`, then the full tests.
   - For a UI task, also run the `run-app` check in both themes and look at the screenshots.
   - Commit (Conventional Commits, scope `ui` or `scripts`, ending with the `Co-Authored-By`
     line) and stop.
   - Final report: what you did, test results, screenshot paths, files changed, decisions,
     window hooks you need, open questions.

## Waves at a glance

| Wave | Task | Model | Branch | Needs | Merged |
| --- | --- | --- | --- | --- | --- |
| 0 | L0 plan, this file, `docs/tasks.md` entry | Lead | `feat/ui-revamp` | — | [x] |
| 0 | L1 clickable HTML mock-up, both themes; author review | Lead | (artifact) | L0 | [x] |
| 1 | A1 assets: eight font families, Lucide subset, licences | Sonnet | `feat/ui-assets` | L1 | [x] |
| 1 | T1 tokens, stylesheet, contrast test | Sonnet | `feat/ui-tokens` | L1 | [x] |
| 1 | P1 `ui.json` preferences, theme moved out of the database | **Opus** | `feat/ui-prefs` | L1 | [x] |
| 1 | G1 justified layout (pure) and its 100k benchmark | **Opus** | `feat/ui-grid-layout` | L1 | [x] |
| 1 | L2 merge wave 1: fonts and icons registered, QtSvg in the spec | Lead | `feat/ui-revamp` | A1, T1, P1 | [x] |
| 2 | S1 shell: sidebar and strip, page header, activity footer, no menu or status bar | **Opus** | `feat/ui-shell` | L2 | [x] |
| 2 | S2 Settings page: Appearance, Library, About | Sonnet | `feat/ui-settings` | L2 | [x] |
| 2 | L3 merge, wire Settings, `run-app` screenshots, **author review** | Lead | `feat/ui-revamp` | S1, S2 | [x] |
| 3a | F1 Filter popover, header chips, selection action bar | Sonnet | `feat/ui-filters` | L3 | [x] |
| 3a | V1 viewer: overlay bar, hover arrows, info panel restyle | Sonnet | `feat/ui-viewer` | L3 | [x] |
| 3a | K1 Faces dialog becomes the Settings › Face recognition section | Sonnet | `feat/ui-faces-settings` | L3 | [x] |
| 3b | G2 grid: justified layout in the grid, day groups, sticky month, scrubber, hover check, Ctrl+scroll, info panel in the grid | **Opus** | `feat/ui-grid` | L3, G1 | [x] |
| 3 | L4 merge wave 3, window wiring | Lead | `feat/ui-revamp` | F1, V1, K1, G2 | [x] |
| 4 | N1 People: tabs, round tiles, breadcrumb, Faces section | Sonnet | `feat/ui-people` | L4 | [x] |
| 4 | N2 Albums page | Sonnet | `feat/ui-albums` | L4 | [x] |
| 4 | N3 Sources page | Sonnet | `feat/ui-sources` | L4 | [x] |
| 4 | D1 dialogs, cleanup wizard step indicator, empty and error states | Sonnet | `feat/ui-dialogs` | L4 | [x] |
| 4 | L5 merge wave 4, window wiring | Lead | `feat/ui-revamp` | N1, N2, N3, D1 | [x] |
| 5 | R1 `drive_app.py` scenarios for the new navigation; screenshots at three sizes, both themes | Haiku | `feat/ui-drive` | L5 | [x] |
| 5 | Q1 keyboard and focus pass, accessible names, shortcut tests | Sonnet | `feat/ui-a11y` | L5 | [x] |
| 5 | L6 docs: PRD (§11 of the plan), README, site docs, changelog, `docs/tasks.md` Windows checks; 100k performance check; merge into `release/v0.4.0` | Lead | `feat/ui-revamp` | R1, Q1 | [ ] |

Parallel groups (each in its own worktree): wave 1 runs A1, T1, P1 and G1 at once. Wave 3 runs
F1, V1, K1 and G2 at once. Wave 4 runs N1, N2, N3 and D1 at once. G1 only touches the pure
`grid_layout.py` module and the benchmark, so it starts in wave 1 to get the riskiest piece
measured early.

## Wave 0 (lead)

### L0 plan and docs
- [x] `docs/ui-revamp.md` (draft, decisions from 2026-12-03)
- [x] This file
- [x] A "UI revamp" entry in `docs/tasks.md` pointing here

### L1 HTML mock-up
- [x] A private Design canvas, https://claude.ai/artifact/MficeJSt18u4sBuTxFFdYf. It has Photos (grid,
  filters, selection), a person (breadcrumb), People, Albums, Sources, Settings, and the viewer
  with info, built with the real tokens. It has a theme switch and a narrow-window toggle (icon
  strip). The photos are flat two-colour placeholders
- [x] Author review (2026-12-03). The changes are recorded in the plan

## Wave 1

### A1 assets (Sonnet, `feat/ui-assets`)
Owns `assets/fonts/`, `assets/icons/` and `THIRD_PARTY_LICENSES.txt`.
- [x] The eight families in plan §5: Source Sans 3, Inter, IBM Plex Sans, DM Sans, Figtree,
  Manrope, Nunito Sans and Noto Sans.
  - Get each from its official upstream release (for example adobe-fonts/source-sans,
    rsms/inter, IBM/plex), not a mirror.
  - Put each in `assets/fonts/<family>/` with its `OFL.txt`. Use static Regular, Medium and
    SemiBold where upstream ships them, otherwise its one variable TTF.
  - Check with a few lines of PySide6 that each registers and that its 400/500/600 weights look
    different. Report any that don't.
  - Record each family's version, URL, SHA-256 and size in `assets/fonts/README.md`, with the
    total size.
- [x] Lucide SVGs, only these: `image`, `users`, `book-image`, `folder`, `sparkles`, `settings`,
  `search`, `filter`, `info`, `ellipsis`, `x`, `check`, `circle`, `circle-check`,
  `chevron-left`, `chevron-right`, `arrow-left`, `plus`, `minus`, `pencil`, `refresh-cw`,
  `trash-2`, `eye-off`, `scan-face`, `panel-left-close`, `panel-left-open`, `folder-open`,
  `triangle-alert`, `loader`, `maximize`, `user-plus`, `square-dashed`. Put them in
  `assets/icons/` with Lucide's `LICENSE`, and record the version in `assets/icons/README.md`
- [x] Add the eight families (OFL 1.1) and Lucide (ISC) to `THIRD_PARTY_LICENSES.txt`

### T1 tokens and stylesheet (Sonnet, `feat/ui-tokens`)
Owns `ui/theme.py` and `tests/unit/test_theme_tokens.py`.
- [x] Replace `Colours` with a frozen `Tokens` dataclass holding the keys in plan §4, in two
  instances (`DARK`, `LIGHT`). Use `photo_*` tokens for the viewer instead of the
  `VIEWER_*` constants (update their callers)
- [x] `make_palette` maps the QPalette roles from the tokens, disabled roles included
- [x] Rewrite `stylesheet()` for the new component states (plan §7), using object-name and
  dynamic-property selectors (`QPushButton[variant="primary"]` and so on). Keep the selectors
  existing widgets use until their own task replaces them. Sizes in `px`
- [x] Unit tests: both themes have the same keys, and every pair in plan §4's list meets its
  contrast ratio (including `photo_accent` on `photo_canvas`)

### P1 preferences file (Opus, `feat/ui-prefs`)
Owns `paths.py` (a new `ui_prefs_path()`), a new `imagory/preferences.py`, theme load/save in
`ui/theme.py` (coordinate: T1 owns the rest of that file; keep the change to `load_mode` and
`save_mode`), and tests.
- [x] `ui_prefs_path()`: next to `config.json`, or inside the `IMAGORY_LIBRARY` folder when that
  is set
- [x] `preferences.py`: `load() -> Prefs` and `save(Prefs)`, written atomically. The keys are
  `theme`, `font` (default `Source Sans 3`), `sidebar_collapsed`, `thumb_size`, `info_open` and `people_hint_dismissed`, each
  with a default. A missing or broken file gives the defaults and logs a warning
- [x] The theme comes from `ui.json`. If the file has no theme, it falls back once to the
  database `theme` setting, which is never deleted
- [x] Tests: defaults, round trip, broken file, the `IMAGORY_LIBRARY` location, the database
  fallback

### G1 justified layout (Opus, `feat/ui-grid-layout`)
Owns `ui/grid_layout.py` (new classes next to the current ones; `GridLayout` stays until G2
switches over), `tests/unit/test_grid_layout*.py` and `scripts/bench_grid_layout.py`.
- [x] A pure `JustifiedLayout`:
  - input: sections, one per day inside each month, and each photo's aspect ratio (`None` →
    4:3, clamped to 0.5–2.5)
  - parameters: target row height, gap, month and day header heights, viewport width
  - output: the same lookups as `GridLayout` today (visible range, item rect, item at point,
    anchor and restore), plus month and year y positions for the sticky header and the
    scrubber
- [x] An estimated layout from per-day counts and an average aspect ratio, for the first screen
  before all rows have loaded
- [x] Benchmark at 100,000 photos and about 3,000 days: build, reflow on width change, and
  lookups. Write the numbers in the report. Target: reflow under 50 ms
- [x] Unit tests for row fill, the last-row rule (not stretched), aspect clamping, and lookup
  correctness

### L2 merge wave 1 (lead)
- [x] Merge A1, T1, P1 and G1
- [x] Font helper (`ui/fonts.py`, `apply_font`): register the saved family at start-up and a newly chosen one when it is picked, with a logged fallback to the system font, applied live
- [x] Drop the four variable-only families (DM Sans, Figtree, Manrope, Nunito Sans; author,
  2026-12-04): Qt ignores the weight on them. Font choices are now Source Sans 3, Inter, IBM Plex
  Sans, Noto Sans and System
- [x] A tinted, cached icon helper in `ui/icons.py` (`icon(name, colour, size)`)
- [x] Remove `QtSvg` from the spec's excludes (`QtSvgWidgets` stays excluded: nothing uses it)
- [x] `run-app` in both themes
- [x] Light `text_muted` `#626D60` → `#5F6A5D` (author, 2026-12-04): it was 4.42:1 on
  `selected`, now 4.62

## Wave 2

### S1 shell (Opus, `feat/ui-shell`)
Owns `ui/sidebar.py`, `ui/main_window/window.py`, a new `ui/page_header.py`, a new
`ui/activity.py`, and the UI tests for them.
- [x] The sidebar becomes page navigation (plan §3): groups with headings, the selected-row
  style, a Photos count, collapse to a 56 px strip (Ctrl+B and narrow windows), remembered in
  preferences
- [x] Remove the menu bar and status bar. Window shortcuts (plan §3) stay as window actions. Collapsing moves nothing vertically (plan §3)
- [x] A `PageHeader` widget: title, count, optional breadcrumb, a slot for search, a Filter
  button, ⓘ and ⋯. A selection mode for the action bar (F1 fills in the actions)
- [x] The activity footer: the job, its percentage, a bar and cancel, driven by the existing
  scan, cleanup and face signals
- [x] Each action from today's menus is reachable from its new home (plan §3 table). Add a UI
  test that walks that table

### S2 Settings page (Sonnet, `feat/ui-settings`)
Owns a new `ui/settings_page.py` and its tests.
- [x] One scrolling page with Appearance (theme radios and a Font dropdown, both saved through preferences and applied live), Library
  (data folder, read-only, Copy, Open folder, Manage sources ›), and About (version, privacy
  promise, Open log folder, third-party licences). Leave an empty Face recognition card for K1
- [x] Signals for the window to wire. No database access

### L3 merge wave 2 (lead)
- [x] Merge, wire Settings, take `run-app` screenshots in both themes at 1280×800
- [x] **Author review** of the screenshots (2026-12-04): no changes to the shell or Settings;
  the strip at 1100 px stays; shortcuts only in tooltips, not in Settings › About

## Wave 3

### F1 filters and action bar (Sonnet, `feat/ui-filters`)
Owns `ui/filter_bar.py` (rewritten as a popover plus chips) and its tests.
- [x] The Filter popover: source, folder, person, date range, Only duplicates, Only missing.
  Same `filterChanged(PhotoFilter)` contract; the debounce stays
- [x] Chips under the header title with ✕ and Clear, and the count on the Filter button
- [x] The selection action bar's actions (+ Album, + Person, ⓘ, ⋯) as `QAction`s from the
  window's existing actions
- [x] Remove the toolbar slot and the narrow-window wrapping code

### V1 viewer (Sonnet, `feat/ui-viewer`)
Owns `ui/viewer.py` and `ui/info_panel.py`.
- [x] An overlay top bar (Back, name and date, Faces toggle, zoom, ⓘ, ⋯) that fades after 2 s
  without input. Hover ‹ › buttons. `photo_*` tokens
- [x] Info panel: a label above each value, a path that can be selected, Show in folder. The
  same widget works in the grid (G2 hosts it)
- [x] Keys and image drawing unchanged

### K1 face recognition in Settings (Sonnet, `feat/ui-faces-settings`)
Owns `ui/faces_dialog.py` (becomes a section widget) and `ui/main_window/faces.py`.
- [x] Today's dialog becomes the Face recognition card on the Settings page: install, verify,
  status, remove, Find faces and progress. No change to behaviour
- [x] Remove the Help menu entry (already gone with S1) and the dialog class

### G2 grid (Opus, `feat/ui-grid`)
Owns `ui/photo_grid.py`, `ui/grid.py`, `db/grid.py` (only if a per-day aspect query is needed)
and their tests.
- [x] Switch to `JustifiedLayout`, remove `GridLayout` and captions
- [x] Day headers, a sticky month header and the year scrubber, all painted
- [x] Hover ◯, selection mode, the new selected and focus rings, fade-in on load
- [x] Ctrl+scroll, Ctrl+= / − / 0 for the thumbnail size, saved through preferences
- [x] Host the info panel (V1's widget) on the right, toggled with ⓘ and `I`
- [x] Measure 100k open and scroll against the current build (`make_fake_library.py`), and
  report the numbers

## Wave 4

### N1 People (Sonnet, `feat/ui-people`)
Owns `ui/people_page.py`, `ui/face_groups_page.py` and `ui/person_faces.py`.
- [x] Tabs (People, Unnamed groups, Hidden), round 120 px tiles, ⋯ on hover, the hint linking to
  Settings
- [x] A person's photos: breadcrumb and Rename in the header. The Faces strip becomes a
  collapsible section at the top of the scrolling content, collapsed at first, with the face and
  suggestion counts in its header

### N2 Albums (Sonnet, `feat/ui-albums`)
Owns `ui/albums.py` and a new `ui/albums_page.py`.
- [x] Cover tiles, + New album, a ⋯ on each tile, the album breadcrumb. Remove the Manage
  albums dialog

### N3 Sources (Sonnet, `feat/ui-sources`)
Owns `ui/sources_dialog.py` (becomes `ui/sources_page.py`) and
`ui/main_window/source_actions.py`.
- [x] Source cards (plan §6.5), Add source, Rescan all, a ⋯ on each card with every action
  today's dialog has, a warning line for an unreachable source

### D1 dialogs and states (Sonnet, `feat/ui-dialogs`)
Owns `ui/cleanup_wizard.py`, `ui/data_folder_dialog.py` and the empty-state widget in
`window.py` (hand that change to the lead as a patch).
- [x] A step indicator in the wizard, the button order, the destructive style
- [x] The empty library, no results and error states (plan §6.1)

## Wave 5

### R1 drive_app (Haiku, `feat/ui-drive`)
Owns `scripts/drive_app.py`.
- [x] Update the scenarios to the new navigation (sidebar pages, Settings, Sources page)
- [x] A `--size WxH` option; screenshots at 1024×720, 1280×800 and 1920×1080 in both themes

### Q1 keyboard and focus (Sonnet, `feat/ui-a11y`)
Owns the tests in `tests/ui/test_keyboard*.py`, and small fixes in any UI file (list them).
- [x] Tab order, visible focus, accessible names on icon buttons, tooltips with shortcuts
  (the only place window shortcuts are listed, plan §3: Add source and Rescan all on the Sources
  page buttons, Settings and Collapse on their sidebar rows)
- [x] A test that every old shortcut still fires its action

### L6 finish (lead)
- [x] PRD changes from plan §11, the §16 decisions, CLAUDE.md, README, site docs and
  screenshots, the `docs/changelog/v0.4.0.md` bullets
- [x] `docs/tasks.md`: Windows checks (rendering, scaling at 125–200 %, packaged fonts and
  icons) for the author
- [ ] Merge into `release/v0.4.0`. Move this file to `docs/archive/` (on hold: the author
  asked to stay on `feat/ui-revamp`, 2026-12-04)

## Notes for the author's review (from wave 5)

- Days with few photos leave wide empty space on wide windows (a design question).
- The Face recognition text runs very wide at 1920 px, and "Manage sources ›" looks faint.
- Q1 gave focused primary buttons a dashed ring (QSS can't draw the plan's ring with a gap).
  It looks perforated, for example on the empty library's Add source.
- Settings › About still says 0.3.0 until the version bump in the release checklist.
- Not checked offscreen: Tab through the Filter popover on a real display.
- Grid layout benchmark re-run at 100,000 photos: reflow 7–38 ms (640 px is the slowest).
  The full-app 100k figures are G2's, below; no later wave changed the grid's layout or
  painting.

## Notes for later tasks (from wave 4)

- **R1:** `drive_app.py` now has `albums` and `people-page` scenarios; `PAGE_GROUPS` is gone
  (pages: empty, grid, viewer, people, settings, sources, albums).
- **L6:** changelog bullets for the People, Albums and Sources pages, the wizard step
  indicator, dialog button order, empty and no-results screens, Retry focus in the
  missing-folder dialog. README, `sources.md`, `troubleshooting.md` still say "Sources…";
  "People > Unnamed groups" and "Faces strip" need rewording. CLAUDE.md says six
  controllers (now seven). `frontend/tools/screenshots/capture.py` was edited but not run.
- Grid query failures still only log, so the grid looks empty (no error state).

## Notes for later tasks (from wave 3)

- **Selection bar ⋯** (`selection_actions.more_action`): refilled in `_update_header` with
  Remove from album / Remove from person. Plan §6.1 also lists Open in viewer and Show in
  folder; add them there when window actions exist. ⓘ in the bar comes with G2.
- **InfoPanel:** `InfoPanel(parent, on_photo=False)`; the viewer passes `on_photo=True`
  (`photo_*` tokens). `PANEL_WIDTH = 300`. Connect `reveal_requested` to
  `show_in_explorer(full_path(loc))`.
- **Viewer:** F still toggles face boxes (plan §6.2 says F = fullscreen; keys kept). The ⋯
  holds only Show in folder. The sidebar stays visible around the viewer.
- **Face recognition card:** `FacesController.attach(settings_page)` builds `FacesSection` in
  `faces_body`; `show_section()` goes to Settings and scrolls to the card. N1 changes
  `face_groups_page.py:317` ("Help > Face recognition" → "Settings › Face recognition").
- **Filter popover:** a `QMenu` with a `QWidgetAction`; offscreen runs can't click into its
  nested popups. Try it by hand on a real display.

- **Grid (G2):** `GridPage` (`ui/grid_page.py`) holds `.grid`, `.info` and `info_action` (`I`),
  saves `info_open` and `thumb_size`; the panel hides under 940 px of page width. Sizes are
  112/160/240 px row heights; thumbnails decode by height; cache 1000 items. Month counts are
  summed from `db.day_counts`. Ctrl+= / − / 0 only work while the grid has focus. The
  placeholder for a broken thumbnail still uses a fixed `QColor` (from the prototype).
- **PRD/changelog (L6):** day counts, decode by height, the 1000-item cache, the scrubber kept
  beside the scroll bar (mock-up), and the new 100k numbers below.

## Notes for later tasks (from wave 2)

- **Interim homes to delete:** F1 removes `header.set_search_widget(filter_bar.toolbar_slot)`,
  `_fit_filters`, `_update_search_slot` and the header event filter, and moves Only duplicates /
  Only missing out of the Photos ⋯; it fills `header.set_selection_actions(...)` (built in
  `_update_header`) and shows `header.filter_button`. G2 shows `header.info_button` and uses
  `step_thumbnails`/`DEFAULT_THUMBNAILS` for Ctrl+= / − / 0. N1 removes the person bar under the
  header and the People page's own heading, and moves `groups_action` into the tabs. N2 replaces
  the `"albums"` branch of `_on_page_requested` (today it pops up `albums_menu`). N3 replaces the
  `"sources"` branch and the scan's `summary=self.window.show_sources`. K1 fills
  `settings_page.faces_body` and removes the "Open face recognition…" button and `show_faces`.
- **Activity item** (`ui/activity.py`): controllers drive it by job key with
  `start`/`update`/`end`; face runs use ✕ as Pause. `window.show_message(text)` replaced the
  status bar's messages.
- **Narrow windows:** the strip appears under 1100 px of window width, without saving it.
- **Wording:** `face_groups_page.py` and `faces_dialog.py` still say "Help > Face recognition";
  N1 and K1 change it to "Settings › Face recognition".

## Notes for later tasks (from wave 1)

- **S1:** the sidebar collapse is still the database `SIDEBAR_SETTING`; move it to
  `Prefs.sidebar_collapsed`. `save_mode(mode)` no longer takes `conn`. Nav rows can use
  `QAbstractButton[nav="true"]`. Headings are still upper case in `sidebar.py` (plan §5: sentence
  case). Fonts are pixel-sized now: use `setPixelSize`, never `pointSizeF()` (it is -1).
- **S2:** Font choices and `apply_font` are in `ui/fonts.py` (`FONT_CHOICES`, `SYSTEM_FONT`);
  save through `preferences.save(replace(preferences.load(), font=...))`.
- **G2:** use `JustifiedLayout.estimated(days, first_aspects, ...)` (first page's real aspects,
  not an average; within ~1 % of the exact height), then the exact layout with
  `anchor`/`anchor_y`. Needs per-day counts (a day-level `month_counts`/`filtered_month_counts`).
  Pass header heights and gap from plan §5. Reflow at most once per event-loop turn while
  resizing. `Prefs.thumb_size` is pixels (default 160 = `photo_grid.ICON_SIZE`); keep them in
  step. Benchmark: `scripts/bench_grid_layout.py`.
- **N1:** `person_faces.py` has two hex colours (`_NO`, `_YES`) to move to tokens. `PersonBar.set_person`
  removes old buttons with `deleteLater()`, so while a modal is open they show twice or more
  (seen in the run-app merge screenshot); the breadcrumb header replaces it.
- **Checkbox and menu ticks:** QSS can't draw them; only an accent fill for now. Use the `check`
  icon when a task restyles those controls.

## Open questions

- **Suggestion counts (N1):** to show the count on a collapsed Faces section, the face helper
  now runs in the background when a person with faces is opened (cached until the next edit or
  face run; skipped while busy). Is starting it without a button press acceptable?
- **G2 at 100k (WSL offscreen, before → after; scan batches accepted for now, author
  2026-12-04):** open 0.43 → 0.55 s, first thumbnails 0.47 →
  0.58 s, wheel scroll 18 → 16 ms median, drag 42 → 29 ms, resize frame 20 → 44 ms median
  (68 p95, repaint included; reflow alone 17–25 ms), a scan batch of 200 at 95k rows 27 →
  101 ms, peak memory 322 → 350 MB.
- Large thumbnails (240 px) in a narrow window reflow in ~65–95 ms at 100k photos (target 50).
  Lead's view: accept, batch resizes in G2, re-measure on Windows; a lazy per-month layout only
  if that proves too slow.

## Log

| Date | Step | Commit |
| --- | --- | --- |
| 2026-12-03 | Design question rounds with the author; `docs/ui-revamp.md` drafted | — |
| 2026-12-03 | Preferences in `ui.json` (not the library); phases 4–5 may move past 0.4.0 | — |
| 2026-12-03 | This file; `docs/tasks.md` entry | — |
| 2026-12-03 | L1 mock-up published (waiting for the author's review) | — |
| 2026-12-03 | Review round 1: compact Sources cards, ☰ menu removed, collapsing moves nothing vertically, font tweak added | — |
| 2026-12-03 | Font: Source Sans 3 by default, with a Font setting offering the eight families. Mock-up approved; wave 0 done | 3acb84a |
| 2026-12-03 | Wave 1 started: A1 (Sonnet), T1 (Sonnet), P1 (Opus), G1 (Opus) spawned in their own worktrees | 8d7f2b1 |
| 2026-12-04 | P1 merged; tests no longer write the real `config.json` (fixture sets XDG_DATA_HOME/LOCALAPPDATA) | 5a1cab9 |
| 2026-12-04 | T1 and A1 merged (Lucide 1.87.0; three icons renamed upstream, kept under the plan's names) | 8263948 |
| 2026-12-04 | L2: font and icon helpers, QtSvg in the spec, fonts in px; 1198 passed; run-app both themes OK | 5786c20 |
| 2026-12-04 | G1 merged: reflow 6–34 ms at 100k (medium size), estimate within 1 % | f4eea31 |
| 2026-12-04 | Four variable-only fonts dropped from the Font menu and the bundle (author); fonts now 4.5 MB | d0ee003 |
| 2026-12-04 | Light `text_muted` darkened to #5F6A5D (author); contrast test has no xfail left. 1210 passed; run-app both themes OK. Wave 1 done | — |
| 2026-12-04 | Next: wave 2 (S1 Opus, S2 Sonnet in parallel), started in a fresh lead session | — |
| 2026-12-04 | Wave 2 started: S1 (Opus) and S2 (Sonnet) spawned in their own worktrees. Interim homes until later waves: filter controls in the Photos header, Albums row pops up the albums menu, Sources row opens the dialog, Settings › Face recognition opens the Faces dialog | — |
| 2026-12-04 | S1 and S2 merged; Settings wired (About dialog gone, cancel question made public); card QSS added. 1225 tests, all pass (4 skipped); run-app (shell scenario) passes in both themes at 1280×800 and 1024×720. Waiting for the author's screenshot review | — |
| 2026-12-04 | Author review: no shell or Settings changes; strip under 1100 px confirmed; shortcut list removed from Settings › About (tooltips only). Wave 2 done | — |
| 2026-12-04 | Next: wave 3 (F1, V1, K1 Sonnet; G2 Opus), started in a fresh lead session | — |
| 2026-12-04 | Wave 3 started: F1, V1, K1 (Sonnet) and G2 (Opus) spawned in their own worktrees. Contracts: the `InfoPanel` public API (`InfoPanel(parent)`, `set_info`, `reveal_requested`) stays so G2 can host it while V1 restyles it; window.py changes come back as patches for the lead | — |
| 2026-12-04 | K1, V1, F1 merged and wired; README and site docs say Settings › instead of Help >. All tests pass; run-app (info, people) passes in both themes | 6548239 |
| 2026-12-04 | G2 merged and wired (justified grid, sticky month, scrubber, grid info panel). 1228 passed, 1 skipped; run-app (people, info) passes in both themes. Wave 3 done; waiting for the author's screenshot review | — |
| 2026-12-04 | Author's first look at wave 3: search box moved right next to Filter; a font change now applies at once (the app style sheet is set again); the Font dropdown shows every family; new Interface size setting (100/115/130 %, 115 % default on Linux) | — |
| 2026-12-04 | Author's wave 3 review: nothing else to fix; a plain click only focuses (done by the lead: right-click selects, returning from the viewer keeps the selection); the Faces section starts collapsed; 100 ms scan batches accepted. Full tests: only two of the known flaky tests failed, both pass alone; run-app (people) passes in both themes | — |
| 2026-12-04 | Wave 4 started: N1, N2, N3, D1 (Sonnet) spawned in their own worktrees | — |
| 2026-12-04 | Wave 4 agents stopped by the usage limit, then resumed | — |
| 2026-12-04 | N3, N2, D1, N1 merged and wired. Full tests: only the known flaky viewer test fails (passes alone); run-app albums, info, people, people-page and faces pass in both themes. Wave 4 done; waiting for the author's screenshot review | — |
| 2026-12-04 | Next: wave 5 (R1 Haiku, Q1 Sonnet), then L6, in a fresh lead session | — |
| 2026-12-04 | Destructive confirmations (remove source, remove missing, merge and delete person, reset all people, delete album) all use `confirm_destructive`; "Clean up first" note fixed. 1256 passed, only the known flaky viewer test failed (passes alone); run-app people and albums pass in both themes | — |
| 2026-12-04 | Merged agent worktrees and branches removed (waves 1–4 and the older face ones); `spike/faces-eval` and the remote branches kept | — |
| 2026-12-04 | Wave 5 started: R1 (Haiku) and Q1 (Sonnet). The author asked not to merge into `release/v0.4.0` yet: L6 stops on `feat/ui-revamp` | — |
| 2026-12-04 | R1 merged: `pages` scenario at three sizes in both themes, `--size`; its full run had only the known flaky viewer test failing; `pages` re-run after the merge passes in both themes | — |
| 2026-12-04 | Q1 merged: keyboard order and focus (`ui/tab_order.py`), every old shortcut tested, the flaky tests fixed (a leaked `QT_SCALE_FACTOR`, WSL clock steps in `waitUntil`), a stray chip window fixed. 1279 passed, 1 skipped; all six run-app scenarios pass in both themes | — |
| 2026-12-04 | L6 docs: PRD, CLAUDE.md, README, site docs and screenshots, changelog, tasks. Not merged into `release/v0.4.0`. Next: the author's review | — |
