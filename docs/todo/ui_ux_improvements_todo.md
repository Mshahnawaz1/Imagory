# Imagory UI and UX improvement plan

Improve the path from adding a folder to finding, editing, and organizing a photo. Keep the existing Qt Widgets interface, theme tokens, virtualized grid, and local-only file handling. This plan extends the [UI revamp](../ui-revamp.md) and [PRD](../../PRD.md) as the viewer, editor, video player, and Trash have gained features.

## Review findings

The review used generated photo fixtures in the desktop app and inspected Photos, People, Albums, Sources, Trash, Settings, and the editor in Qt. It also covered the code paths for onboarding, playback, and Takeout cleanup. At a 940-pixel window width, the sidebar collapsed and the filtered empty state stayed visible. That state showed three clearing controls with different scopes: search text, one chip, and all filters. Findings about discoverability and task completion are hypotheses for usability testing. The Windows screen-reader and display-scaling checks below still need to be run.

| Workflow | What works today | Where to simplify |
| --- | --- | --- |
| **First launch and import** | The empty library offers Add source. Sources and Takeout cleanup already have separate entry points. | Explain the difference at folder selection using the outcome the user gets. Adding a source indexes the chosen folder. Cleanup prepares an organized copy. A missing or unreadable source needs its own recovery action. [Empty state](../../imagory/ui/empty_state.py), [Source picker](../../imagory/ui/sources_page.py) |
| **Find and select photos** | The grid has a date scrubber, search suggestions, removable filter chips, and a contextual selection bar. No-results states offer Clear filters. | Search and filters become hard to inspect when the header changes into the selection bar. Show the active scope while selecting, especially in album, person, and duplicate views. Give each chip a clear removal target and keep a focused chip reachable by keyboard. [Header](../../imagory/ui/page_header.py), [Filters](../../imagory/ui/filter_bar.py), [Grid](../../imagory/ui/photo_grid.py) |
| **View and edit a photo** | Photos get a full-size viewer and a dedicated editor. The tools panel separates crop, adjustments, markup, and output. The editor protects unsaved changes when leaving. | The faded toolbar hides Edit until the viewer wakes. Keep the primary action discoverable on mouse and keyboard entry. In the editor, make Apply or Cancel easy to find when another tool is temporarily unavailable. Show the edited and output dimensions where they inform the current choice. [Viewer](../../imagory/ui/viewer.py), [Editor](../../imagory/ui/image_editor.py) |
| **Save and find a copy** | Save keeps versions in the last export folder. Save as copy chooses a destination. Copy image sends pixels to the clipboard. | Give successful file exports an actionable result with the saved filename and **Show in folder**. Differentiate “copy saved” from “image copied to clipboard.” Explain that an exported file outside registered sources is still on disk and needs to be added before it appears in Photos. [Editor export](../../imagory/ui/image_editor.py) |
| **Play a video** | Playback has its own window so photo browsing can continue. The player distinguishes a seekable stream from one that cannot seek. | Use consistent Play/Pause and Mute/Unmute states. Keep elapsed time and the seek explanation readable at small sizes. Test the keyboard path from the grid to playback and back. [Video player](../../imagory/ui/video_player.py) |
| **Organize with albums and people** | Albums and people share the photo grid. The People page separates named people, face groups, and hidden people. | Use the same breadcrumb and return-to-grid focus behavior across album and person views. Separate album membership actions from file actions. In People, explain empty states according to whether the extension is absent, a search has no matches, or there are no face groups to review. [Albums controller](../../imagory/ui/main_window/albums.py), [People](../../imagory/ui/people_page.py), [Face groups](../../imagory/ui/face_groups_page.py) |
| **Manage sources and background work** | Sources has per-folder status and scanning. The sidebar activity item provides progress, cancellation, and result actions. | Keep the folder row focused on the source state and its next action. Use the same words for rescan, cancel, retry, and results across Sources, the activity item, and Settings. The activity item currently prioritizes the newest task. When more than one is active, make the others reachable through the same item. [Sources](../../imagory/ui/sources_page.py), [Activity](../../imagory/ui/activity.py) |
| **Restore from Trash** | The grid sorts recently trashed files first. Restore availability and mixed-selection guidance already use saved source records. | Put the number of restorable selected files near the action. Keep the distinction between restoring to a source and opening the physical Trash folder. Provide an obvious next step when the source is unavailable or a destination already exists. [Trash](../../imagory/ui/trash_page.py) |
| **Clean up Takeout** | The wizard already has input, output, analysis, preview, copy, and result stages. | Keep the input and destination visible when the user commits to copying. Promote the next useful action at completion and place reports and source replacement behind plainly named secondary actions. Verify that the same copy and verification guarantees are visible after resume or partial failure. [Cleanup wizard](../../imagory/ui/cleanup_wizard.py), [Cleanup PRD](../takeout-cleanup.md) |
| **Settings and details** | Settings groups preferences into cards. Viewers already reuse the same details panel and folder action. | Use copy and folder icons for path utilities. Make the restart requirement for interface scaling visible before the value changes. In details, prioritize date, dimensions, and location, with longer metadata and duplicate paths available on demand. [Settings](../../imagory/ui/settings_page.py), [Details panel](../../imagory/ui/info_panel.py) |

## Implementation

After the control pass, prioritize the browse-to-save workflow. It ties together the most common entry point, the new editor, and a result the user needs to find outside the app. Address library scope and selection next, then apply the same feedback and recovery patterns to longer tasks. Run the relevant Windows checks after each phase so layout and focus issues can be caught before the next one.

### 1. Clarify common controls

- [x] Use stateful icons for video Play/Pause and Mute/Unmute. Update the tooltip and accessible name with the action. Keep seeking and time visible.
- [x] Pair icons with labels for Rescan, Rescan all, Restore to source, Open trash folder, Show in folder, and path utilities in Settings. Reuse the existing icon renderer and cover the disabled state.
- [x] Standardize the remaining repeated actions. Use icon-only controls for familiar, reversible actions with tooltips and accessible names. Keep text for file moves, restores, source removal and replacement, and cleanup confirmation.
- [x] Review the page-level and selection-level More menus together. Keep context-specific commands in the selection menu, and reserve visible actions for the most frequent task in each state. Move uncommon or destructive commands only when the label remains easy to find.
- [x] Verify focus rings, selected state, disabled contrast, and tooltips with mouse, keyboard, and both themes.

### 2. Fix the browse, edit, and save path

- [x] Keep Edit easy to find when a still photo first opens. Verify that fading controls return on keyboard focus and that viewer focus returns to the same tile after close. Test animated photos and videos as separate cases.
- [x] Surface the current tool's Apply and Cancel actions while a crop, adjustment, or markup is pending. Keep the existing discard confirmation when leaving with unfinished work.
- [x] Show the current photo dimensions and the planned output dimensions in their respective contexts. Put the saved filename and **Show in folder** in the export result. Distinguish the no-space, name-collision, missing-source, cancellation, and clipboard outcomes.
- [x] Check the viewer and editor at 100%, 115%, and 130% interface scale and on a narrow window. If the fixed tool panel crowds the canvas, make it collapsible or dock below it without losing the current tool state. Keep export and close controls reachable.

### 3. Make library scope and selection clear

- [x] Keep a compact breadcrumb or scope summary through Photos, Albums, People, and their selection states. Make it clear whether a count refers to library photos, visible filtered photos, duplicate copies, or selected items.
- [x] Compare filter-chip wrapping with a compact “more filters” affordance at narrow widths. Preserve keyboard removal and Clear filters while keeping the grid visible.
- [x] Define the focus destination when opening and closing a filter, viewer, album, or person. Tabbing through the header and pressing Esc should leave the user at a predictable control.
- [x] Give first launch, scanning, no matching results, no files in a source, missing folders, and a failed query distinct messages and actions.

### 4. Make long tasks and file recovery easier to follow

- [x] Show the phase, source, progress, and next action consistently in Sources and the activity item. Offer a route to any concurrent job and preserve result details long enough to inspect them.
- [x] Present Trash selection totals next to Restore, including items whose original location is unknown. Keep occupied destinations untouched and make the retry path visible.
- [x] Review the Takeout wizard with a fresh export, cancelled analysis, incomplete copy, and finished cleanup. Keep the original/destination wording and verification status consistent across steps and summary.
- [x] Review the People journey with the extension missing, installed, running, paused, and ready to review. Make review, retry, and naming actions explicit in the state where they apply.

### 5. Validate on the target platform

- [ ] Use the packaged Windows build with mouse and keyboard, dark and light themes, Windows display scaling, and a screen reader. Check photo and video controls, header menus, filter chips, editor tabs, the Save menu, and destructive dialogs.
- [ ] Run representative tasks with users who have a local folder or a Takeout export. Observe whether they can import, locate a photo, crop it and find the exported copy, play a clip, add a photo to an album, and restore a trashed file without prompting. Record missteps, repeated actions, and any task they cannot finish.
- [x] Add focused regressions for icon state, keyboard focus, menu access, filter clearing, export results, and mixed Trash selection. Use generated local fixtures and verify that source files are untouched during browsing and export.
- [x] Compare first-screen load and scrolling with the existing [performance targets](../../PRD.md#10-performance-targets). Check with a large library and with scanning in progress. Keep icons cached, and defer new UI work outside the grid's paint and thumbnail paths.
- [x] Update the README and in-app shortcuts for any changed workflow before release.

#### Validation in this checkout

- The full suite passed with 1,353 tests and one skip. Focused reruns passed for the final library, activity, playback, and restore changes.
- Offscreen Qt exercised the viewer and editor at 100%, 115%, and 130% in both themes. The editor docked its tools below the canvas at 650 × 520 logical pixels and kept the pending crop and export controls reachable.
- The filter row uses a single line with an overflow menu at narrow widths. The no-results state provides Clear filters while it is visible. File exports use the filename and Show in folder in the editor result. Scan results stay in the sidebar activity item until opened or replaced by the next result for that job.
- On WSL2 with 100,000 generated photos, first-screen thumbnails after window creation took 0.59 s before and 0.47 s after. Median wheel repaint was 9.1 ms before and 8.7 ms after. While indexing 3,000 additional photos, median wheel repaint was 10.0 ms and the 95th percentile was 25.3 ms. These are offscreen timings on one synthetic library.
- The packaged Windows build with display scaling and a screen reader, and usability sessions with people using their own folders or Takeout exports, remain pending.
