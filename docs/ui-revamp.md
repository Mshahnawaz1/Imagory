# UI revamp plan

Status: **approved** (2026-12-03, after the mock-up review) and **built** (2026-12-04); merged into `release/v1.0.0` on 2026-12-05.

This is the source of truth for the redesign. The author's starting brief ("DESIGN_plan", not
kept in the repo) proposed the colour tokens in §4; this plan supersedes it. The decisions below
came from a question round with the author on 2026-12-03 and a review of the clickable mock-up
(https://claude.ai/artifact/MficeJSt18u4sBuTxFFdYf). Two sidebar and settings screenshots the
author shared were loose inspiration only.

Review happens in three steps: this plan, then a clickable HTML mock-up of the main screens in
both themes, then real-app screenshots of the foundation and shell (phases 1–2) before the rest
is built.

## 1. Goals

- Make Imagory look like a current desktop photo app (Windows 11 Photos, GNOME, macOS Photos):
  the photos come first, the chrome stays quiet, and navigation is clear.
- Fix the navigation problems: face recognition sits under Help, the filters take a whole row
  and the chips a second one, Duplicates and Missing are hidden in the View menu, and three
  full-width bars stack above the grid.
- Keep every existing feature, shortcut and principle: read-only originals, offline, no data
  model changes beyond what is listed in §11.

Not goals: new product features beyond those listed (the year scrubber and day groups are the
only new browsing features), a custom title bar, and editing.

## 2. Decisions

| Area | Decision |
|---|---|
| Window frame | Native OS title bar |
| Menu bar | Removed, with no ☰ menu to replace it (2026-12-03, mock-up review): each action has a home on a page or in the sidebar (§3), and every existing shortcut stays |
| Sidebar | Pages with Lucide icons and small group headings. Labelled (232 px) by default; collapses to a 56 px icon strip (Ctrl+B, and on its own under ~1000 px). The choice is remembered |
| Sidebar selection | A 3 px accent bar on the left, a subtle `selected` fill and accent text. Never a solid lime row |
| Sidebar destinations | Photos, Favourites, and Albums, then Collections (People, Places, Recently Added), Media Types (Videos), Pinned Albums, and Utilities (Trash, Duplicates, Sources, Clean up Takeout). Settings is pinned to the bottom |
| Progress | Scan, cleanup and face-run activity show in the sidebar footer, above Settings. The status bar is removed |
| Page header | One row: title and count, an expanding search field, Filter (n), ⓘ, ⋯. Active filters show as small chips under the title |
| Filters | A popover: source, folder, person, date range, and Show only: Videos, Duplicates, Missing |
| Selection | A tick circle appears on a hovered thumbnail and starts selection mode. While anything is selected, the header becomes the action bar ("3 selected"). Ctrl/Shift-click, Ctrl+A and the keys keep working |
| Grid | Justified rows at true aspect ratio, no filenames (shown in the tooltip and info panel), day groups inside months, a sticky month header and a year scrubber on the right |
| Thumbnail size | Ctrl+scroll, Ctrl+= / Ctrl+− / Ctrl+0, and the Photos ⋯ menu. No visible slider. Remembered |
| Info panel | A 300 px panel on the right, toggled with ⓘ or `I`, in both the grid and the viewer. In narrow windows it collapses before the sidebar does |
| Viewer | Full window on a neutral charcoal background (the sidebar and header hide). A slim top bar, arrows that appear on hover, and the ⓘ panel. No filmstrip |
| One person or album | A breadcrumb header ("‹ People / ◯ Ben · 222 photos") with Rename as an icon and the rest under ⋯. The person and album bars are removed |
| People | Round face pictures. Tabs: People, Unnamed groups, Hidden. Only face *results* appear here |
| Face recognition | Setup and face runs move to Settings, out of Help |
| Albums | A page of cover tiles with "+ New album" and ⋯ on each tile. Replaces the Manage albums dialog |
| Sources | A page of compact two-line source cards with Add source as the main button, plus Rescan and ⋯ on each card. Replaces the Sources dialog. Settings links to it |
| Clean up Takeout | Stays a separate wizard window, restyled, with a step indicator |
| Settings | **New** page (this changes the PRD, see §11). One scrolling page in four sections: Appearance, Face recognition, Library, About |
| Theme | System, Light or Dark; new installs start on System |
| Palette | The neutral tokens in §4, from the starting brief with one addition |
| Icons | Lucide (ISC) SVGs bundled with the app |
| Font | **Source Sans 3 by default, with a Font choice in Settings › Appearance** (author, 2026-12-03): Source Sans 3 (default), Inter, IBM Plex Sans, Noto Sans, and System (Segoe UI on Windows, not bundled). DM Sans, Figtree, Manrope and Nunito Sans were dropped (author, 2026-12-04): they ship only as variable fonts, whose weights Qt ignores. Every family ships with the app (OFL), weights 400/500/600. The system font is the fallback |
| Motion | Short 120–180 ms fades. Nothing delays input |
| Release | 1.0.0 |

## 3. Shell

```text
┌──────────────────────┬───────────────────────────────────────────────────────────┬──────────────┐
│ ◧ Imagory            │ All photos  1,892        🔍 Search…     ⚲ Filter (2)  ⓘ  ⋯ │ Info       ✕ │
│                      │ [Ben ✕] [2024 – Any ✕]  Clear                              │              │
│ Library              │───────────────────────────────────────────────────────────│ 3 Dec 2025   │
│▌▣  Photos     1,892  │ December 2025                                       ┊2025 │ 14:02        │
│  ☺  People           │ Saturday, 3 Dec                                     ┊     │ 4032 × 3024  │
│  ▤  Albums           │ ┌────┐┌──────────┐┌──────┐┌────────┐┌───┐           ┊     │ JPEG · 3 MB  │
│                      │ └────┘└──────────┘└──────┘└────────┘└───┘           ┊2024 │ Pixel 7      │
│ Manage               │ Friday, 2 Dec                                       ┊     │ ☺ Ben, Emma  │
│  🗀  Sources          │ ┌──────┐┌────┐┌──────────────┐┌─────┐               ┊     │ Fake Takeout │
│  ✧  Clean up Takeout │ └──────┘└────┘└──────────────┘└─────┘               ┊2023 │ /…/IMG_0655  │
│                      │                                                     ┊     │ [Show in     │
│──────────────────────│                                                     ┊     │  folder]     │
│ ⟳ Scanning  42%   ✕  │                                                     ┊     │              │
│ ▓▓▓▓▓▓▓░░░░░░░░░     │                                                     ┊     │              │
│ ⚙  Settings          │                                                     ┊     │              │
└──────────────────────┴───────────────────────────────────────────────────────────┴──────────────┘
```

- **Sidebar header:** the app mark and name only.
- **Collapsing does not move anything vertically:** every nav icon, the logo and the group
  positions stay where they are.
  - Icons keep one horizontal position too: an 11 px inset inside an 8 px sidebar padding puts
    them at x = 19 in both widths.
  - Labels, counts and group headings fade out but keep their space. A heading's row becomes a
    hairline of the same height.
  - The logo keeps its size. The width animates over 160 ms.
- **Groups:** Photos, Favourites, and Albums sit above Collections (People, Places, Recently Added), Media
  Types (Videos), Pinned Albums when present, and Utilities (Trash, Duplicates, Sources, Clean up
  Takeout). In the icon strip the headings become hairlines. The links scroll when space is short.
- **Grid shortcuts:** Favourites, Recently Added, Videos, and Duplicates open library-wide views
  using the corresponding grid filter. Additional filters can be applied from the header.
- **Places:** an overview with a cover and photo count for each matched place. Open a tile for
  that place's photo grid and use the Places breadcrumb to return.
- **Counts:** sidebar rows show library-wide totals where available. People counts visible named
  people, Duplicates counts the copies shown in that view, and pinned albums count their visible
  items. The page header shows the current view's count.
- **Footer:** the activity item appears only while a job runs. It shows the job, its percentage,
  a thin bar and ✕ (cancel, with the same confirmation as today). Clicking it opens the job's
  summary (scan summary, the cleanup wizard, or Settings › Face recognition). It is the same
  height in both widths. Settings sits below it, then a "Collapse sidebar" row (Ctrl+B).
- **Icon strip:** 56 px wide, with tooltips giving names and shortcuts. In the strip the activity
  item shows only its spinner and bar.
- **Window-level shortcuts with no menu:** Add source (Ctrl+O, opens Sources and its Add
  dialog), Rescan all (F5), Settings (Ctrl+,), Quit (Ctrl+Q), Show sidebar (Ctrl+B). They are
  listed only in the tooltips of the controls that run them (author, 2026-12-04; Q1 checks
  them), not in Settings › About.
- **Page ⋯ menu (Photos):** Larger / Smaller / Default thumbnails, and Select all (Ctrl+A).
  Other pages put their own rare actions here.
- **Narrow windows** (the test sizes are 1024×720, 1280×800 and 1920×1080): the info panel closes
  first, then the sidebar collapses to the strip (under 1100 px of window width, without saving
  it; author, 2026-12-04). Search shrinks to an icon under 760 px of
  content width. The whole app never scrolls sideways.

### Where today's actions go

| Today | New home |
|---|---|
| File › Add source…, toolbar Add source | Sources page header (primary), empty-library page, Ctrl+O |
| File › Clean up Takeout…, toolbar | Sidebar "Clean up Takeout" |
| File › Rescan all, toolbar | Sources page header, F5 |
| File › Sources…, toolbar, sidebar "Manage sources…" | Sidebar "Sources" page |
| File › Exit | Ctrl+Q and the window's close button |
| View › Show sidebar | Ctrl+B, the "Collapse sidebar" row at the bottom of the sidebar |
| View › Only duplicates / Only missing | Filter popover |
| View › Theme | Settings › Appearance |
| Albums menu (Add to / Remove from / Manage / list) | Selection action bar, right-click, Albums page |
| People menu | People page, breadcrumb ⋯, right-click |
| Help › Face recognition… | Settings › Face recognition |
| Help › Open log folder, About | Settings › About |
| Status-bar photo count | Page header count |
| Status-bar size slider | Ctrl+scroll, Photos ⋯ |
| Sidebar people/albums/sources lists | People, Albums and Sources pages. Filter popover for source |

## 4. Colour tokens

The dark and light themes have the same keys. They live in one immutable map per theme in
`ui/theme.py`, and nothing outside the theme module hardcodes a UI colour.

| Token | Dark | Light | Use |
|---|---|---|---|
| canvas | #121513 | #F5F6F2 | Page background, grid |
| surface | #191D1A | #FFFFFF | Sidebar, header, cards |
| surface_raised | #232824 | #FFFFFF | Popovers, menus, dialogs |
| surface_inset | #101310 | #EBEEE7 | Inputs, wells |
| hover | #2B312C | #E8ECE4 | Neutral hover |
| pressed | #303830 | #DFE5D9 | Neutral pressed |
| border_subtle | #343B35 | #D5DAD1 | Decorative dividers only |
| border_control | #707B70 | #818B7D | Input and secondary-button outlines |
| accent | #A8C66C | #526C30 | Primary fill, accent text, indicator bar |
| accent_hover | #B6D17F | #455D27 | |
| accent_pressed | #96B45C | #394D21 | |
| on_accent | #151B11 | #FFFFFF | Text on accent |
| selected | #293425 | #E3EBD8 | Selected nav row, tab |
| selected_text | #B6D17F | #435D28 | |
| focus | #A8C66C | #526C30 | Focus ring |
| text | #E3E7E1 | #20251F | |
| text_secondary | #B1B9B0 | #505A4E | Day headers, labels |
| text_muted | #929C92 | #5F6A5D | Counts, metadata, placeholders |
| text_disabled | #626B63 | #92998E | Disabled only |
| success / warning / error / info | #80B99A / #D6B36A / #D98B8B / #8BAECF | #276844 / #805700 / #A83238 / #315F91 | Always paired with a label or icon |
| photo_canvas | #181818 | #252525 | Viewer background |
| photo_overlay | #202020 | #202020 | Viewer bars and buttons |
| photo_overlay_text | #F1F1F1 | #F1F1F1 | |
| **photo_accent** (new) | #A8C66C | #A8C66C | Selection, focus and face boxes on photo_canvas |

`photo_accent` was added because a contrast check of the brief's values showed the light
theme's olive accent gets only 2.59:1 on the dark viewer background (3:1 is the minimum). Every
other pair checked passes: text, secondary and muted text on each surface ≥ 4.5:1 (lowest:
light muted on selected, 4.62, after light `text_muted` was darkened from #626D60 on
2026-12-04), on_accent on accent ≥ 5.9, control borders ≥ 3.0, and status
colours on surfaces ≥ 5.7. Phase 1 adds this check as a unit test over every pair the
stylesheet uses.

- Modal scrim: black at 45 %. No gradients, no glows, nothing tinted over photos.
- **Thumbnail selection:** a 2 px accent ring with a 1 px canvas-coloured inner ring, so it shows
  against any photo, plus a filled accent check circle in the top-left. Keyboard focus is a
  separate dashed ring, so selection and focus never look alike.

## 5. Type, spacing, shapes

The interface font is a user setting (Settings › Appearance › Font), saved in `ui.json`.
- **Default:** Source Sans 3.
- **Choices:** Source Sans 3 (default), Inter, IBM Plex Sans, Noto Sans, and System (Segoe UI on Windows, not bundled).
- **Bundling:** each family is bundled in `assets/fonts/<family>/` with its `OFL.txt`, as
  static Regular, Medium and SemiBold. Variable fonts are not used: Qt ignores their weight.
- **Loading:** a family is registered with `QFontDatabase.addApplicationFont` when it is chosen
  (and at start-up for the saved one), not all at once.
- **Fallback:** if registration fails, the app logs it and uses the system UI font.
- **Changing it:** a new font applies live, like the theme.
- **Sizes:** in logical pixels (`setPixelSize`), never QSS `pt`. The size table below is the
  same for every family. Source Sans 3 runs smaller than Inter at the same pixel size; phase 1
  checks the 12 px text is still clear and adjusts the table once if it isn't.

| Role | px | Weight | Line |
|---|---:|---:|---:|
| Page title | 20 | 600 | 28 |
| Month header (sticky) | 18 | 600 | 24 |
| Dialog / section title | 16 | 600 | 24 |
| Body | 14 | 400 | 20 |
| Nav, button, day header | 13 | 500 | 20 |
| Metadata, counts, group heading | 12 | 400 | 16 |

Page titles are 20 px, not the brief's 24, because the header is one 56 px row. Counts use
tabular figures. Text is sentence case everywhere: no uppercase headings and no letter spacing
(today's "LIBRARY" and "PEOPLE" go). Long paths are cut short with "…" and the full path shows in
a tooltip.

- **Spacing:** a 4 px grid. Content padding 24, panel padding 16, header gap 8, grid gap 4.
- **Corner radius:** controls 6, thumbnails 4, cards and tiles 8, popovers and menus 8, dialogs 12.
- **Heights:** controls 36, header icon buttons 32 (with a 32 px hit area), nav rows 36, header 56.
- **Icons:** Lucide at 18 px in the nav and 16 px in buttons, 1.75 stroke, tinted from tokens at
  render time and cached per theme, size and device pixel ratio.

## 6. Screens

### 6.1 Photos

- **Header:** "All photos", then the count ("1,204 of 1,892" while filtered), search, Filter (n),
  ⓘ and ⋯. Chips appear under the title only while a filter is on, with Clear.
- **Grid:** justified rows. Each day is a group headed "Saturday, 3 Dec" (`text_secondary`, 13/500).
  Each month opens with a "December 2025" header, which sticks to the top of the viewport while
  you scroll through that month. Photos without a date go in an "Unknown date" section at the end.
- **Year scrubber:** a 28 px strip down the right edge with a year mark at each year's position.
  Hovering shows a "Mar 2019" bubble, and clicking or dragging jumps there. It replaces the
  scroll bar visually; the real scroll bar stays for accessibility and the keys. It is hidden
  when the photos span less than two screens.
- **Thumbnails:** a 4 px radius, no caption, and a tooltip with the filename and date. Thumbnails
  that are still loading are flat `surface_inset` boxes of the right size, which fade in when
  ready.
- **Selection mode:** hover over a thumbnail, day or month to see its check circle. Click a
  date's circle to select the displayed photos in that group, or click it again to clear
  the fully selected group. Selecting multiple photos or using a check circle starts
  selection mode. A plain click toggles photos and arrow keys move focus. Use **Clear
  selection** or Esc to clear the selection, or **Select all** to select the current view.
  Outside selection mode, a plain click or arrow key focuses a photo, a right-click
  selects it, and a double-click or Enter opens it.
- **Action bar:** **Select all**, **Clear selection**, the selected count, + Album, + Person, ⓘ and ⋯. The ⋯ holds Remove from album
  (inside an album), Remove from person, Open in viewer and Show in folder. Right-click shows the
  same actions.
- **Empty library:** a centred message ("Add a folder or a Google Takeout export. Imagory only
  reads your photos.") with a primary Add source button. It keeps the current privacy line.
- **No results:** "No photos match these filters", with Clear filters.

### 6.2 Viewer

```text
┌ ← Back   IMG_0655.jpg · 3 Dec 2025          ◫ Faces   − 100% +   ⓘ   ⋯ ┐ photo_overlay
│                                                                       │
│ ‹                         [ photo ]                                 › │ photo_canvas
│                                                                       │
└───────────────────────────────────────────────────────────────────────┘
```

- The background is neutral `photo_canvas` in both themes. The top bar is `photo_overlay`; it
  fades after 2 s without mouse movement and stays while it has keyboard focus.
- The ‹ › buttons appear on hover. The keys stay as they are: ←/→, Esc/Backspace, +/−/0, I (info),
  F (fullscreen).
- The ⓘ panel is the same widget as in the grid, restyled: a label above each value, then the
  value; the path can be selected and copied; "Show in folder".
- The face boxes toggle stays (◫ Faces). Boxes are drawn in `photo_accent`.
- Images are drawn exactly as today, with no change to colour handling.

### 6.3 People

- **Header:** "People · 12 people", then search and ⋯.
- **Tabs:** People, Unnamed groups (with count), Hidden (with count).
- **Tiles:** 120 px round face crops, the name (13/500) and the count (12 muted), with ⋯ on hover
  (the same menu as today). Until face recognition has run, a tile shows the newest photo,
  cropped round.
- **Unnamed groups:** today's page, restyled into the tab.
- **One person:** the breadcrumb header "‹ People / ◯ Ben · 222 photos", ✎ Rename, ⋯ (Merge
  with…, Hide, Delete…, Choose cover face). Today's Faces strip becomes a collapsible "Faces"
  band at the top of the scrolling content, with its Review suggestions, Reject and Use as cover
  actions, so it no longer takes a fixed row. It starts collapsed, and its header shows the face
  and suggestion counts (author, 2026-12-04).
- **No face recognition set up:** People still lists Takeout names. A one-line hint ("Find
  people in your photos with face recognition in Settings") links to Settings, and can be
  dismissed for good.

### 6.4 Albums

- **Header:** "Albums · 4 albums" and **+ New album** (primary).
- **Tiles:** a 4:3 cover (the newest photo; there is no stored cover), the name and the count,
  with ⋯ (Rename…, Delete…).
- **Delete:** the confirmation says the photos are not touched.
- **One album:** the breadcrumb "‹ Albums / Trip 2024 · 128 photos" and ⋯.
- The empty state offers New album. The Manage albums dialog is removed.

### 6.5 Sources

- **Header:** "Sources · 2 sources", then Rescan all (secondary) and **+ Add source** (primary).
- **One compact card per source, two lines, with actions on the right** (mock-up review):
  - line 1: the label, then "1,994 photos · 0 missing"
  - line 2: the type and the path (cut short, with a tooltip), then the scan progress bar and
    percentage while it scans, or "Scanned 2 hours ago" when idle
  - actions: Rescan, and ⋯ (Rename…, Change type…, Relocate…, Remove missing…, Reset people…,
    Remove from library…)
- **Remove from library:** the label says "from library", the button uses the error style, and
  the confirmation says the files on disk are not touched (today's wording).
- An unreachable source shows "Folder not found" and Relocate… on line 2, in place of the scan
  time.

### 6.6 Settings

One scrolling page with sections, each a card:

1. **Appearance:** Theme (System, Light, Dark), Font (a dropdown, default Source Sans 3; the choices are in §5) and Interface size (100, 115 or 130 %; author, 2026-12-04). The size scales the whole interface through `QT_SCALE_FACTOR` and takes effect at the next start. It defaults to 115 % on Linux, where WSL and many desktops don't pass on the display scaling, and 100 % on Windows, which scales by itself.
2. **Face recognition:** everything from today's Faces dialog (install from file, verify, status,
   remove, Find faces / run progress). The privacy line stays: "Runs on this PC. Nothing is
   uploaded."
3. **Library:** the data folder path (read-only, can be copied), Open folder, and a Manage
   sources › link. There is no moving (PRD §6.4).
4. **About:** the version, the offline and privacy promise, Open log folder, and the third-party
   licences (now including the bundled fonts and Lucide).

### 6.7 Dialogs and the cleanup wizard

- **Dialogs:** a title (16/600), a description, the primary button on the right and Cancel to
  its left. Destructive confirmations name the effect ("Delete album? The photos stay in your
  library and on disk.") and use an error-style primary button. Focus returns to the opener.
  Native file dialogs stay.
- **Cleanup wizard:** a step indicator (Input · Output · Analyse · Preview · Copy · Done), the
  new tokens and button order. Its behaviour does not change.
- **First-run data-folder dialog:** restyled only.

## 7. Component states

| Component | Rest | Hover / pressed | Selected / focus | Disabled |
|---|---|---|---|---|
| Primary button | accent, on_accent | accent_hover / accent_pressed | 2 px focus ring with a 2 px canvas gap | surface_inset, text_disabled |
| Secondary button | surface, text, border_control | hover / pressed | focus ring | text_disabled, border_subtle |
| Ghost / icon button | transparent, text_secondary | hover / pressed | focus ring | text_disabled |
| Nav row | transparent, text_secondary | hover / pressed | selected, selected_text, 3 px accent bar | — |
| Tab | text_secondary | hover | text with a 2 px accent underline | — |
| Text input | surface_inset, border_control | — | 2 px focus outline; an error outline plus a message | text_disabled |
| Chip | surface_raised, border_subtle, text | hover | focus ring; ✕ has its own 24 px hit area | — |
| Thumbnail | image | ◯ appears | 2 px accent ring + inner canvas ring + ✓; focus is a dashed ring | — |
| Checkbox / radio | border_control outline | hover | accent fill with an on_accent mark; focus ring | text_disabled |
| Menu / popover | surface_raised, 8 px radius, border_subtle | hover row | ✓ for the selected option | text_disabled |
| Destructive | error text or error outline | hover with error text | an explicit confirmation | — |

Every icon-only button has an accessible name and a tooltip that includes its shortcut. Tab
order runs sidebar → header → content → info panel.

## 8. Implementation notes

- **Theme:** `ui/theme.py` keeps its role (one palette per scheme, one generated stylesheet) but
  switches to the semantic tokens in §4 and to object-name and property selectors. Painted
  widgets (grid, viewer, people tiles) read the same tokens and repaint on theme change. Changing
  the theme keeps the selection, the scroll position and the current page.
- **Fonts and icons:** a small `ui/assets.py` (or an extension of `ui/icons.py`) registers the
  fonts and returns tinted, cached Lucide icons. Only the icons in use are copied into
  `assets/icons/`, with Lucide's licence.
- **Packaging:** `imagory.spec` currently *excludes* `QtSvg`/`QtSvgWidgets`. Phase 1 removes them
  from the excludes (QtSvg is needed to draw SVG icons) and checks the size increase. Fonts and
  icons ship under the existing `assets` entry in the spec's bundled files, and
  `THIRD_PARTY_LICENSES.txt` gains the four font families (OFL 1.1) and Lucide (ISC). The fonts add a few MB to the build; record the size.
- **Justified grid:** `grid_layout.py` (pure, unit-tested) becomes a justified layout over days.
  Its input is each photo's aspect ratio, grouped by day, instead of month counts. Stored
  `width`/`height` already have EXIF orientation applied. A missing size counts as 4:3, and
  aspect ratios are clamped to 0.5–2.5 so a panorama can't take a whole row.
  - The first screen still comes from the first page of rows.
  - The overall scroll height is first estimated from per-day counts and an average aspect
    ratio, then corrected once all rows have loaded. The scroll position is held on the current
    item, as today.
  - Lookups stay a binary search (`bisect`) over row tops.
  - The aim is to stay within the PRD §10 grid targets at 100,000 photos. This is measured with
    `make_fake_library.py` before and after, on the same data.
- **Sticky header and scrubber:** both are painted by the grid (no extra widgets per item), using
  the year and month positions from the layout.
- **No new threads:** the GUI thread does no scanning or database work. Workers, the thumbnail
  pool and the data source stay as they are.
- **Code that goes away:** the `filter_bar.py` toolbar slot and its narrow-window wrapping, the
  album, person and face-strip bars as fixed rows, the menu bar construction, the status bar, the
  Sources and Manage albums dialogs (they become pages), and the Faces dialog (it becomes a
  Settings section). The plan is to move code, not to write the same thing twice.

## 9. Phases

Each phase ends with its tests, ruff, the `run-app` check in both themes, and a commit. Phases 1
and 2 stop for a screenshot review with the author.

| # | Phase | Main files |
|---|---|---|
| 0 | HTML mock-up of Photos, People, Albums, Sources, Settings and the viewer in both themes, for review | (artifact) |
| 1 | Foundation: tokens, contrast test, `ui.json` preferences (theme moves there), the bundled font families, Lucide plus tinted icon cache, QtSvg packaging, licences | `ui/theme.py`, `ui/icons.py`, `assets/`, `imagory.spec`, `THIRD_PARTY_LICENSES.txt` |
| 2 | Shell: the sidebar as page navigation with the icon strip, the page header, the activity footer, the menu and status bars removed, the Settings page (Appearance, Library, About) | `ui/sidebar.py`, `ui/main_window/window.py`, new `ui/page_header.py`, `ui/settings_page.py` |
| 3 | Filters and selection: the Filter popover, chips in the header, the action bar, the hover check | `ui/filter_bar.py`, `ui/photo_grid.py` |
| 4 | Grid: justified layout, day groups, sticky month, year scrubber, Ctrl+scroll size, the info panel in the grid | `ui/grid_layout.py`, `ui/photo_grid.py`, `ui/grid.py`, `ui/info_panel.py` |
| 5 | Pages: People tabs and round tiles, breadcrumb headers, the Faces band, the Albums page, the Sources page | `ui/people_page.py`, `ui/face_groups_page.py`, `ui/albums.py`, `ui/sources_dialog.py` → page, controllers |
| 6 | Face recognition moved into Settings | `ui/faces_dialog.py` → section, `main_window/faces.py` |
| 7 | Viewer: overlay bar, hover arrows, restyled info panel | `ui/viewer.py`, `ui/info_panel.py` |
| 8 | Dialogs, the cleanup wizard step indicator, empty and error states, the focus and keyboard pass | `ui/cleanup_wizard.py`, `ui/data_folder_dialog.py`, others |
| 9 | Docs and checks: PRD, README and site docs, changelog, screenshots, Windows checks listed for a person to run | docs |

## 10. Testing

- **Unit:** token completeness (both themes have the same keys), contrast pairs, the justified
  layout (row fill, aspect clamping, lookups by point and by index, day/month positions,
  scrubber positions), and the menu-to-new-home map (every old action still reachable).
- **UI tests:**
  - page navigation and sidebar collapse
  - theme switching keeps the selection, scroll position and page
  - the Filter popover drives the same `PhotoFilter`
  - the action bar appears and disappears with the selection
  - Settings sections work
  - the existing shortcuts still fire
- **Real-app check:** `drive_app.py` scenarios updated for the new navigation. Screenshots in both
  themes at 1024×720, 1280×800 and 1920×1080.
- **Performance:** grid open and scroll at 100k photos, compared against the current build on the
  same data.
- **Not checkable here:** Windows rendering, font hinting, the 125–200 % display scaling and the
  packaged `.exe` need a person on real Windows (PRD §7.5). They go into `docs/tasks.md`
  unticked.

## 11. Changes to the PRD and other docs

| Where | Change |
|---|---|
| PRD §6.4, CLAUDE.md "Data folder" | App data holds `config.json` and `ui.json` (interface preferences) |
| PRD §3, §6.4, §7.1, §14, CLAUDE.md "Out of scope" | A Settings page now exists (Appearance, Face recognition, Library location read-only, About). The data folder still can't be moved from the app |
| PRD §8.6 | Justified rows, day groups, sticky month, year scrubber, no captions, hover-check selection, info panel in the grid |
| PRD §8.7 Layout | Search and the Filter popover in the page header, chips under the title, duplicates and missing in the popover. Replaces the 0.3.0 toolbar layout |
| PRD §8.8, §8.9 | Albums page with cover tiles; People tabs; breadcrumb header in place of the person bar; Faces band |
| PRD §8.1 | Sources page in place of the Sources dialog |
| PRD §16 | New decisions: menu bar removed, sidebar pages, Settings page, filters in a popover, justified grid, palette, Source Sans 3 plus a Font setting, Lucide. The "Toolbar filters (2026-11-27)" entry is marked as superseded |
| README, site docs, screenshots | New navigation and screenshots |
| `docs/changelog/v1.0.0.md` | User-visible bullets for each phase |
| `docs/tasks.md` | A UI revamp section with the phases and the Windows checks |

No schema change is planned.

**Interface preferences (decided 2026-12-03):** these are the theme, font, interface size, sidebar
collapsed, thumbnail size, info panel open and the dismissed People hint. They live in a separate `ui.json`, not in
the library database, so a library opened on another PC keeps that PC's look.
- **Location:** `ui.json` sits next to `config.json` in app data (`%LOCALAPPDATA%\Imagory\` or
  `$XDG_DATA_HOME/imagory`). When `IMAGORY_LIBRARY` is set, it goes inside that folder instead,
  so tests and development runs never touch real app data.
- **Format:** JSON, written atomically like `config.json`. Read and write live in `paths.py` (the
  location) and one small preferences module (the keys and their defaults).
- **Bad file:** a missing or broken file means the defaults.
- **Theme:** it moves out of the database `settings` table. The old database value is read once
  as a fallback and is never deleted (hide, never destroy).
- **PRD §6.4 changes:** today it says app data holds only `config.json`.

## 12. Risks and open points

- **The size of 1.0.0:** face recognition and the Windows checks are still pending, and the grid
  rewrite (phase 4) is the largest and riskiest part. **Agreed fallback (2026-12-03):** if 1.0.0
  needs to ship first, phases 4–5 move to the next release. Each phase leaves the app working,
  so nothing ships half-converted.
- **Justified grid performance at 100k photos:** prototype it and measure first in phase 4,
  before the rest of that phase.
- **Without a menu bar or ☰ menu,** keyboard users lose Alt-menus. The window shortcuts, the
  Tab order through the sidebar, and the tooltips must make up for it (checked in Q1).
- **Grid batches during a scan:** about 100 ms per 200 photos at 100,000. Accepted for now
  (author, 2026-12-04); re-measure on Windows.
