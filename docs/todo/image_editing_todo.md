# Lightweight photo editing for the first release

Add an **Edit** mode to the existing photo viewer for still images. The first release includes rectangular crop, 90° rotation, horizontal and vertical flip, undo and redo, reset, a before/after preview, and **Save a copy** as JPEG, PNG, or WebP. All editing runs offline using the Pillow and PySide6 modules Imagory already ships.

## 1. Open and close the editor

- [x] Add an **Edit** action to the photo viewer for readable still images, including HEIC sources Imagory can already decode. Hide the action for videos and animated images, and keep standard browsing available for those files.
- [x] Open the editor on demand for the current photo. Reuse the viewer canvas and its fit, zoom, and pan behavior. Place crop and orientation controls in a right-hand panel, history and export in the top toolbar, and zoom below the canvas. Suspend face overlays while editing.
- [x] Give each photo a fresh edit session. Prompt before discarding unsaved edits on exit, navigation, or window close. Let the user return to the editor from that prompt.

## 2. Crop, rotate, and flip

- [x] Add a movable crop rectangle with draggable handles and a shaded area outside the crop. Support Free, Original (the displayed original's aspect ratio), 1:1, 4:3, 3:4, 3:2, 2:3, 4:5, 16:9, and 9:16. Keep the rectangle within the image and disable Apply for an empty crop.
- [x] Map the crop from the viewer to image coordinates at any zoom, pan, or display scale. Apply EXIF orientation before user edits so the preview and exported crop agree on rotated and mirrored phone photos.
- [x] Add **Rotate left** and **Rotate right** in 90° steps, plus **Flip horizontal** and **Flip vertical**. Use pixel transposes so these operations require no interpolation. Apply transforms and crops in the order the user makes them.

## 3. Undo, redo, and compare

- [x] Keep a per-photo undo stack of edit operations and their parameters. Reuse Qt's undo support. Commit a crop once on Apply and each rotate or flip once per action. Discard the redo branch when the user makes a new edit after undoing.
- [x] Add **Undo** and **Redo** buttons and standard shortcuts. Disable each action when its history is empty and keep the shortcuts scoped to the editor.
- [x] Add **Reset all** as one undoable action. Let users toggle between the oriented original and the current edit without changing the undo history.

## 4. Save an edited copy

- [x] Open a **Save a copy** dialog with an `-edited` filename suggestion and a user-chosen destination. Prevent overwriting source media or sidecars, and handle name collisions without silently replacing an existing file.
- [x] Export JPEG, PNG, and WebP using the existing Pillow encoders. Preserve transparency for PNG and WebP and show the JPEG background in the export preview. Keep supported capture metadata and color profiles where valid, normalize EXIF orientation, and update or drop stale dimensions and embedded thumbnails.
- [x] Render from the full-resolution original in a background worker using the same edit settings as the preview. Encode once and publish only a complete copy. Clean up partial output and keep edits available if saving fails or the user cancels.
- [x] Keep exports user-directed. Leave the original, its Takeout sidecars, and its library record intact. Copies can enter the library through the normal source and scan workflow.

## 5. Verify and document the release

- [x] Use a screen-sized edit preview and keep export work off the UI thread. Bound preview jobs and ignore stale results when the session ends or the user switches photos. Keep history free of full-resolution image snapshots.
- [x] Test crop handles at different zoom levels and display scales, each aspect-ratio preset, EXIF-rotated and mirrored photos, mixed transform order, undo/redo, reset, and before/after. Cover unavailable Edit actions, discarding edits, and starting a fresh session after navigation.
- [x] Test preview-to-export agreement, output dimensions, transparency, and metadata in all three formats. Cover collisions, cancellation, and failed writes. Verify the originals and Takeout sidecars remain byte-for-byte unchanged and retain their file modification times.
- [x] Compare startup, grid scrolling, and unchanged rescan performance against the previous build. Check edit-preview responsiveness and peak memory with a large photo.
- [ ] Compare packaged Windows executable size before and after and smoke-test crop, undo, and all three export formats offline on Windows.
- [x] Update the [PRD](../../PRD.md) and its decisions log to include editing and copy export while preserving originals. Update the [README](../../README.md) with the editor workflow and its supported formats.

## Verification

The seven editor tests passed on Linux at 175% display scale. They cover all three export formats, HEIC input, rotated and mirrored EXIF orientation, export failures and cancellation, the crop rectangle, and editing through the viewer. The full suite passed with 1,338 tests and one skip. A focused rerun after viewer refinements passed 92 tests.

In an offscreen comparison with 2,000 generated JPEGs, the unchanged rescan took 0.09 s before and 0.08 s after. Three interleaved runs put the median time to the first screen of thumbnails at 0.39 s before and 0.30 s after. Median scroll frame times across those runs were 17.4 ms before and 17.6 ms after. On another run, a 24 MP JPEG opened its bounded edit preview in 0.13 s. Rotating, cropping, and exporting it to lossless WebP took 4.90 s, with a peak process RSS of 348 MiB.

The Linux PyInstaller comparison showed about 21 KiB of growth. The Windows package and real Windows smoke tests are pending.
