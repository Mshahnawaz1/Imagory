<p align="center"><img src="assets/readme-banner.svg" alt="imagory" width="640"></p>

<div align="center">

[![Imagory][imagory-badge]](https://www.imagory.app)
[![Report a bug][report-bug-badge]](https://github.com/Mshahnawaz1/Imagory/issues/new/choose)
[![Full test suites](https://img.shields.io/github/actions/workflow/status/Mshahnawaz1/Imagory/tests.yml?label=Full%20test%20suites&logo=githubactions&logoColor=white)](https://github.com/Mshahnawaz1/Imagory/actions/workflows/tests.yml)
[![Latest release](https://img.shields.io/github/v/release/Mshahnawaz1/Imagory)](https://github.com/Mshahnawaz1/Imagory/releases/latest)
[![GPL-3.0-only](https://img.shields.io/badge/license-GPL--3.0--only-blue)](https://github.com/Mshahnawaz1/Imagory/blob/v1.0.0/LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PySide6](https://img.shields.io/badge/PySide6-217346?logo=qt&logoColor=white)](https://doc.qt.io/qtforpython-6/)
[![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![ONNX Runtime](https://img.shields.io/badge/ONNX_Runtime-5948A4?logo=onnx&logoColor=white)](https://onnxruntime.ai/)

</div>

[imagory-badge]: https://img.shields.io/badge/Imagory-2F622B?logo=data:image/svg%2Bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAzMiAzMiIgd2lkdGg9IjEyOCIgaGVpZ2h0PSIxMjgiIHJvbGU9ImltZyIgYXJpYS1sYWJlbD0iaW1hZ29yeSI%2BCiAgPHJlY3QgeD0iMyIgeT0iMyIgd2lkdGg9IjI2IiBoZWlnaHQ9IjI2IiBmaWxsPSIjMTAyOTFGIi8%2BCiAgPHJlY3QgeD0iMTEiIHk9IjkuNSIgd2lkdGg9IjYiIGhlaWdodD0iNSIgZmlsbD0iI0JGRTI0QiIvPgogIDxwYXRoIGQ9Ik0xMSAxN2g2djhoLTZ6IiBmaWxsPSIjRjdGNUVGIi8%2BCjwvc3ZnPgo%3D
[download-badge]: https://img.shields.io/badge/Download_Imagory-2F622B?logo=data:image/svg%2Bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiI%2BPHBhdGggZmlsbD0ibm9uZSIgc3Ryb2tlPSIjZmZmIiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiIHN0cm9rZS13aWR0aD0iMS41IiBkPSJNOCAydjhtLTMtMyAzIDMgMy0zTTMgMTF2MmgxMHYtMiIvPjwvc3ZnPg%3D%3D
[report-bug-badge]: https://img.shields.io/badge/Report_a_bug-943D42?logo=data:image/svg%2Bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiIgZmlsbD0ibm9uZSIgc3Ryb2tlPSIjZmZmIiBzdHJva2Utd2lkdGg9IjEuMyIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIj48cmVjdCB4PSI1IiB5PSI1IiB3aWR0aD0iNiIgaGVpZ2h0PSI5IiByeD0iMyIvPjxwYXRoIGQ9Ik02IDUgNSAzbTUgMiAxLTJNMi41IDUuNWwyLjUgMm02IDAgMi41LTJtLTExIDRINW02IDBoMi41bS0xMSA0LjVMNSAxMm02IDAgMi41IDJNOCA4djUuNSIvPjwvc3ZnPg%3D%3D

# Imagory

Imagory is a free, open source photo organizer for Windows 10 and 11 and Linux x86_64, licensed under GPL-3.0-only. Browse local folders and extracted Google Takeout exports in one timeline. The desktop app works offline with no account or uploads.

[Download for Windows](https://www.imagory.app/download#windows) · [Download for Linux](https://www.imagory.app/download#linux) · [GitHub Releases](https://github.com/Mshahnawaz1/Imagory/releases/latest)

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="frontend/src/assets/screenshots/main-dark.png">
    <img src="frontend/src/assets/screenshots/main-light.png" alt="The Imagory grid: photos grouped by month, with the page sidebar" width="800">
  </picture>
</p>

## Guides

- [Organize photos on your computer](https://www.imagory.app/docs/organize-photos-on-computer)
- [Imagory as an open source Google Photos alternative](https://www.imagory.app/google-photos-alternative)
- [Getting started with Imagory](https://www.imagory.app/docs/getting-started)

## Quick start

[![Download Imagory][download-badge]](https://www.imagory.app/download)

1. **Run Imagory.** Open the executable on Windows. On Linux, extract the archive and run the executable inside.
2. **Add a source.** Choose a local photo folder or an extracted Google Takeout folder. Imagory detects the type and starts showing photos and videos while it scans.
3. **Browse your library.** Double-click a thumbnail to preview it. Use the arrow keys to move between items and **Esc** to close the preview.

## Features

- **Browse and search offline.** See photos and videos from multiple folders in one timeline. Find them by date, album, place, or person.
- **[Import your Google Photos library](#import-from-google-photos).** Read dates, locations, captions, favourites, and named people from your Takeout export. Rebuild albums with **Clean up first**.
- **Clean up an export.** Keep one verified copy of each exact file in a separate folder, organized by date taken.
- **[Group faces on your computer](#offline-face-grouping).** Install the optional face recognition extension to find similar faces and give each group a name.
- **Review duplicates and edit photos.** Inspect exact copies, and crop, adjust, or mark up a photo before saving a new file.

## Limitations

Imagory is available as a desktop app for Windows and Linux only. There is no automatic phone backup, device sync, cloud storage, or server component. Search uses filenames and library metadata, such as captions and people names. It has no smart search by what a photo shows.

## Privacy and originals

- Imagory runs entirely offline, without telemetry, accounts, or update checks.
- Scanning and browsing read your originals. Editing saves a new file. **Move to trash** moves selected files after you confirm.
- Your database, thumbnails, logs, and face data stay in the library folder you choose. The face recognition extension also runs offline.
- Takeout cleanup writes to a separate folder and leaves the original export in place.

## Import from Google Photos

1. Download your photos from [Google Takeout](https://takeout.google.com) and extract the ZIP files.
2. In Imagory, choose **Add source** and select the extracted folder.
3. Choose **Clean up first** to make an organized copy and rebuild albums, or add the export as it is.

Imagory reads the metadata available in the export, including dates taken, GPS locations, captions, favourites, and named people. Dates taken are preserved even when the files show the day you unzipped them. Built-in Takeout import works without the face recognition extension.

In **People**, you can rename, merge, hide, or delete imported people, change which photos belong to them, or reset them to the names and assignments from Takeout.

[Open a Google Takeout export offline](https://www.imagory.app/docs/view-google-takeout-photos-offline)

### Cleaning up a Google Takeout export

1. Open **Clean up Takeout** and choose the extracted export and an empty output folder.
2. Review what will be copied and how much space it needs, then click **Start copying**.
3. When cleanup finishes, choose **Add to library** to browse the clean copy and its albums.

You can cancel and resume later. If you minimize the wizard, use the progress bar at the bottom of the app to reopen it.

The cleaned folder contains:

- One copy of each exact photo or video, sorted into `YYYY/MM` folders by date taken.
- Original filenames recovered from Google Photos metadata where available.
- An Imagory database and a readable `metadata.json` with dates, places, people, captions, favourites, and albums.

Imagory verifies each copy against the original and reports when verification is complete. It leaves the original export in place.

[Takeout cleanup guide](https://www.imagory.app/docs/takeout-cleanup)

## Offline face grouping

The optional face recognition extension finds similar faces and groups them for you to review and name. It works on local photos as well as photos from a Google Takeout export.

1. Download the extension (about 90 MB) from [GitHub Releases](https://github.com/Mshahnawaz1/Imagory/releases).
2. Open **Settings › Face recognition** and choose **Install extension from file…**.
3. Pick a source and click **Find faces**. The source picker shows what has already been scanned.
4. Open **View face results** or **People** to review groups and name them. Use **Pause** and **Resume** to manage the scan.

If you imported Takeout names, Imagory can suggest matches. Open a person and choose **Review suggestions** to confirm a group of similar faces at once.

Face data is stored in `imagory.db` and included in your library backup. **Settings › Face recognition › Delete all face data…** removes data created by the extension and keeps imported and manually added people.

[Face recognition guide](https://www.imagory.app/docs/face-recognition) · [Windows warnings for unsigned downloads](https://www.imagory.app/docs/windows-warnings)

## Install

### Windows download

1. Download `Imagory-<version>.exe` from the [releases page](https://github.com/Mshahnawaz1/Imagory/releases).
2. Double-click it. There is no installer.
3. If Windows shows **"Windows protected your PC"**, click **More info**, then **Run anyway**.

Windows releases are unsigned, so SmartScreen or antivirus software may flag them. You can also build Imagory from source.

### Build from source on Windows

You need [Git for Windows](https://git-scm.com/download/win). Run these in PowerShell:

```powershell
# 1. Install uv (one time), then open a new terminal
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# 2. Get the code
git clone https://github.com/Mshahnawaz1/Imagory.git
cd Imagory

# 3. Build
uv sync
uv run pyinstaller --noconfirm --clean imagory.spec
```

The result is `dist\Imagory-<version>.exe`. Move it anywhere and double-click it.

- uv downloads Python 3.12 for you if it isn't installed.
- Build on real Windows, in a Windows folder. A WSL build makes a Linux program, not an `.exe`.
- To update later: `git pull`, then repeat step 3.

For more detail and troubleshooting, see the [build guide](docs/building.md).

### Linux

Download `Imagory-<version>-linux-x86_64.tar.gz` from the
[releases page](https://github.com/Mshahnawaz1/Imagory/releases), then:

```sh
tar -xzf Imagory-1.0.0-linux-x86_64.tar.gz
./Imagory-1.0.0-linux-x86_64/Imagory-1.0.0
```

- Runs on Ubuntu 22.04 or newer (x86_64) and other distros of the same age.
- Needs a desktop with X11 or XWayland.
- If it doesn't start, install Qt's system libraries:
  `sudo apt install libxcb-cursor0 libxkbcommon-x11-0 libegl1`
- For video playback on Ubuntu, install `libpulse0`, `libva2`, and `libva-drm2` if they are missing.
- Windows is the main platform. The Linux build has had less testing, and **Show in folder**
  opens the folder without selecting the photo.
- To build it yourself, see the [build guide](docs/building.md).

## Using Imagory

### Adding and browsing photos

- **Add folders.** Choose **Add source** on first launch or from **Sources**. Give the folder a label, such as “Phone backup”. You can change the detected source type.
- **Browse the timeline.** Photos and videos appear newest first, grouped by month and day. Jump to a year on the right edge, or use **Ctrl+scroll** to change thumbnail size. You can cancel the background scan.
- **Check dates.** For local photos, Imagory checks the EXIF date first, then the filename, then the file's modified time.
- **Search and filter.** Search by filename, folder, person, caption, or nearby place. Suggestions also include albums. Use **Filter** for date, source, folder, people, videos, exact duplicates, or missing files. When you select multiple places, the grid shows photos from any of them.
- **Use the sidebar.** Open **Photos**, **Favourites**, **Albums**, **People**, **Places**, or **Videos** directly. **Recently Added** shows items first indexed in the past 30 days. Sidebar counts cover the whole library.
- **Organize selections.** Add selected photos to an album or person. Use an album's **⋯** menu to pin it to the sidebar.
- **Refresh all sources.** Press **F5** or choose **Rescan all** in **Sources** to find new, changed, and missing files and continue interrupted scans.

### Preview photos and videos

- Double-click a thumbnail or press **Enter** to open a separate preview. Use **Left** and **Right** to move through items.
- For videos, click **Play** or press **Space**. **Esc** closes playback or the preview.
- Open **Info** for the date, dimensions, location, and camera details when available. Use **More details** for file paths and additional metadata.
- A favourite you set in **Info** takes precedence over imported favourites after a rescan.

Imagory supports JPEG, PNG, GIF (first frame), HEIC/HEIF, and WebP, including animated WebP in the preview. Video playback and seeking for files such as MP4, MOV, and HEVC depend on your system's codecs and media backend. Rescan an existing source to pick up videos and WebP files.

### Browse by place

**Places** groups photos by nearby names from the bundled offline catalog. Open a place to browse or search its photos. Each place shows a cover and photo count.

When GPS coordinates are within 50 km of a listed place, **Info** shows the nearest place name, distance, and coordinates. Otherwise, it shows the coordinates alone.

The bundled catalog includes [1,000 places in India](assets/india-places.json) and [1,000 places elsewhere](assets/world-places.json).

Location data comes from [Natural Earth](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-populated-places/), [GeoNames](https://www.geonames.org/export/), UNESCO's maps of [Bhimbetka](https://whc.unesco.org/en/list/925/maps/) and [Dholavira](https://whc.unesco.org/en/list/1645/maps/), [Wikidata](https://www.wikidata.org/wiki/Q47672), and the [Giza Plateau Mapping Project survey](https://www.giza-pyramids.com/documents/pdf/GPP_K-TheGPSLocationOfTheGreatPyramid.pdf).

### Select, remove, and restore photos

- **Select photos.** Use **Select all** in the selection bar or the Photos **More** menu to select the current view. To select a day or month, hover over its heading and click the check circle. Click a thumbnail to toggle it during selection, or use **Clear selection** or **Esc** to start over.
- **Move to trash.** Choose **Move to trash…** from the grid's right-click menu or the selection bar. Imagory moves every indexed copy of the selected item into `trash` in your data folder and hides it across the library, including Albums and People.
- **Review or restore.** Open **Trash** to browse photos and supported videos, with the latest trashed items first. Select items to see how many can be restored. **Restore to source** puts them back in their original folders and rescans registered sources.
- **Resolve restore errors.** Open **View restore results** for details. If a destination is occupied, move that file aside and retry. For files without a saved source location, use **Open trash folder** to move them manually.

To remove only extra copies, open **Duplicates**, choose **Select all duplicates** from the Photos **More** menu, and move the selection to trash. Imagory keeps one visible copy, preferring the primary copy when it's visible.

### Edit a photo

Open a still photo and choose **Edit** or press **E**.

- **Crop and rotate.** Choose a crop ratio, rotate by 90°, or flip horizontally or vertically. Pan a zoomed crop with the middle mouse button.
- **Adjust and mark up.** Straighten the photo, change brightness, contrast, saturation, or grayscale, and add arrows, text, solid blocks, or pixelation. Apply each set of changes to add it to the undo history.
- **Review changes.** Use **Undo**, **Redo**, or **Reset all**. Choose **Show original** to compare. If prompted when leaving, choose **Cancel** to keep editing.
- **Save a copy.** Pick JPEG, PNG, or WebP. **Save** asks for a destination the first time, then creates numbered copies there. **Save as copy** lets you choose a different name or folder. The original and any Takeout sidecar stay in place.
- **Set output.** Resize in pixels, lock the aspect ratio, or set JPEG quality. PNG and WebP preserve transparency. JPEG fills transparent areas with white. **Copy image** keeps transparency on the clipboard.

Use **Show in folder** to find the new file. For a registered folder, choose **Rescan source**, then **Show in Photos**. For a folder outside your library, add it as a source first.

### Managing sources

The **Sources** page lists your sources with their photo and missing counts. Each has a
**Rescan** button and a **⋯** menu.

| Action | What it does |
|---|---|
| **Rescan** | Picks up new, changed, and missing photos and videos in that source |
| **Rename…** / **Change type…** | Changes the label, or switches between plain folder and Takeout |
| **Relocate…** | Points a source at its new folder (a moved folder or a new drive letter) without a full rescan |
| **Remove missing…** | Forgets the source's missing files, after you confirm |
| **Reset people…** | Puts back the Takeout people you removed from that source's photos |
| **Remove from library…** | Forgets the whole source, its thumbnails, and any albums it leaves empty, after you confirm |

These actions leave photos on disk in place. If a source is unavailable, reconnect its drive
and rescan, or choose **Relocate…** if the folder moved. Use the sidebar activity item to check
running jobs and open their results.

### Settings

**Settings** in the sidebar (Ctrl+,) has the theme, font and interface size, face recognition,
the data folder, the log folder and the licences. Restart Imagory to apply a new interface size.
Ctrl+B collapses the sidebar.

### Where Imagory keeps its data

On first launch, choose a library folder. On Windows, Imagory suggests `Documents\Imagory`. If your chosen folder already contains files, Imagory creates an `Imagory` folder inside it.

| What to back up | What it contains |
|---|---|
| `imagory.db` | Your library database, including face data |
| `takeout-cleanup/` | The default destination for cleaned Takeout exports. Exports are merged here with one copy of each exact file. You can choose another destination. |
| Your source folders and any external cleanup destinations | The actual photos and videos |

You can skip `thumbs/` (the thumbnail cache), `extensions/` (the reinstallable face recognition extension), and `logs/` when backing up your library. To see the logs, open **Settings › About › Open log folder**. Logs stay on your computer.

Imagory stores the library path in `config.json` and interface settings in `ui.json`. On Windows these files are in `%LOCALAPPDATA%\Imagory\`. On Linux they are in `~/.local/share/imagory/`.

If the library is unavailable at startup, Imagory asks you to retry or choose a folder. To move it, copy the folder to the new location and select the copy when Imagory asks. If you're coming from a development build older than 0.3, add your source folders again to build a new library index.

## Want to contribute?

Bug reports, testing on real photo collections, and code are all welcome.

- **Found a bug, or a Takeout export that Imagory reads wrongly?** Please
  [open an issue](https://github.com/Mshahnawaz1/Imagory/issues). Don't attach your own photos;
  describe the file instead.
- **Want to write code?** Read [CONTRIBUTING.md](CONTRIBUTING.md) first. It covers the rules
  every change must follow, setup, test data, and benchmarks. Open work is listed in
  [docs/tasks.md](docs/tasks.md).

### Development

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync                                                 # install dependencies into .venv
IMAGORY_LIBRARY=.dev-library uv run python -m imagory   # run with a scratch library
uv run --all-packages pytest -q                         # app and faces helper tests
uv run ruff check . && uv run ruff format --check .     # lint and format check
```

Always set `IMAGORY_LIBRARY` to a scratch folder so your real library is never touched.
The [build guide](docs/building.md) covers release builds.

## Documentation

- [PRD.md](PRD.md): scope, architecture, data model, and the decisions log
- [GLOSSARY.md](GLOSSARY.md): the terms used in the code and docs
- [docs/architecture.md](docs/architecture.md): a diagram of the components
- [docs/takeout-cleanup.md](docs/takeout-cleanup.md): the Takeout cleanup design
- [docs/face-recognition.md](docs/face-recognition.md): the face recognition design
- [Build guide](docs/building.md) for Windows and Linux
- [CONTRIBUTING.md](CONTRIBUTING.md): how to report bugs and contribute changes
- [Security policy](SECURITY.md) and [community code of conduct](CODE_OF_CONDUCT.md)


## Licence

Copyright (c) 2026 Mshahnawaz1

Starting with v1.0.0, Imagory is licensed under the [GNU General Public License version 3 only](https://github.com/Mshahnawaz1/Imagory/blob/v1.0.0/LICENSE)
(`GPL-3.0-only`). Earlier releases remain under the [MIT licence](https://github.com/Mshahnawaz1/Imagory/blob/v1.0.0/LICENSE-MIT.txt).
For development checkouts, see the [LICENSE in the checked-out revision](LICENSE).

- Bundled third-party components keep their own licences, listed in
  [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
- PySide6/Qt and the HEIC decoder (libheif and libde265, through pi-heif) are used under the
  LGPL v3.
- Release 0.2.0 bundled pillow-heif, which includes the GPLv2 x265 encoder. Later releases use
  the decode-only pi-heif instead (PRD §16).

Made with ❤️ (If read till here, give it a star.)
