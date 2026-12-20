<p align="center"><img src="assets/readme-banner.svg" alt="imagory" width="640"></p>

<p align="center">
  <a href="https://imagory.mshahnawaz.me">Website</a> ·
  <a href="https://imagory.mshahnawaz.me/download">Download</a> ·
  <a href="https://imagory.mshahnawaz.me/changelog">Changelog</a> ·
  <a href="https://github.com/Mshahnawaz1/Imagory/issues/new/choose">Report a bug</a>
</p>

# Imagory

[![Desktop app and face recognition tests](https://github.com/Mshahnawaz1/Imagory/actions/workflows/tests.yml/badge.svg)](https://github.com/Mshahnawaz1/Imagory/actions/workflows/tests.yml)
[![Latest release](https://img.shields.io/github/v/release/Mshahnawaz1/Imagory)](https://github.com/Mshahnawaz1/Imagory/releases/latest)
[![GPLv3 license](https://img.shields.io/badge/license-GPLv3-blue)](LICENSE)

**A fast, private photo library for the photos on your own computer, and the easiest way to
leave Google Photos with your memories intact.**

Imagory is a free, open source desktop app for Windows (and Linux). Point it at your photo
folders and your Google Takeout export, and get one fast, browsable library: newest first,
with dates, places, albums, and people, all without an internet connection.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="frontend/src/assets/screenshots/main-dark.png">
    <img src="frontend/src/assets/screenshots/main-light.png" alt="The Imagory grid: photos grouped by month, with the page sidebar" width="800">
  </picture>
</p>

> **Your photos stay yours.** Imagory is fully offline.
>
> - **No network connections:** no telemetry, no accounts, no update checks.
> - **Read-only by default:** scans and browsing read your originals. **Move to trash** moves
>   selected items only after you confirm. The editor saves to a new file.
> - **Local data only:** the database, thumbnails, and logs stay on your computer, in the one
>   folder you choose the first time you start Imagory.
> - **Face recognition is optional and local:** the extension runs on your computer, and no
>   photo, face or name is ever uploaded.
> - **Clean up Takeout:** writes copies into a folder inside your Imagory folder (or one you pick), removing duplicates and creating cleaner alternative of google photos takeout. Original folders deletion is left to users preferences.

Website and user guide: [imagory.mshahnawaz.me](https://imagory.mshahnawaz.me)

## What is Imagory for?

### 1. Browsing and organising your local photos

Years of phone backups, camera dumps, and old drives end up scattered across folders.
Add each folder to Imagory as a **source** and see everything in one grid, sorted by the date
each photo was actually taken.

- **Real dates:** from the photo's EXIF data, then the file name (such as
  `IMG_20190131_235959`), then the file's modified time.
- **Locations** from the photo's GPS data, shown in the photo's info panel, along with the
  camera, lens and exposure settings when the photo has them.
- **Duplicates shown once by default:** use the **Duplicates** filter to review individual copies.
- **Video playback:** open a video thumbnail and click **Play** to watch it in a separate window.
  Open **Videos** in the sidebar to find clips, or use **Filter › Show only › Videos** to combine
  it with other filters.
- **Search and filter:** by file name, folder, person, caption, or nearby place name shown in
  **Info**. Search suggests people, places with photos, albums, and folders as you type.
  Filter by date, source, folder, or several people at once.
  Choose a place suggestion to filter the current grid. Add several places to see photos from any of them.
- **Moved a folder or plugged the drive into a new letter?** Point the source at its new place
  without a full rescan. Photos that go missing are hidden, not forgotten.

### 2. Moving away from Google Photos

Google Takeout gives you your photos, but the details live in a separate JSON file next to
each one. Most photo apps ignore those files, so your dates, albums, and people are lost.
Imagory reads them, so a Takeout export opens the way it looked in Google Photos:

- **Dates taken**, even when the file's own date is just the time you unzipped the export.
- **Locations** (the GPS position saved in Google Photos), shown in the photo's info panel.
- **Albums**, rebuilt on the Albums page from the album folders in the export.
- **People's faces from Google Photos:** the face groups you named in Google Photos come
  across as people you can browse and filter by. Imagory uses Google's people data as it is
  in the export. (Finding faces yourself is an optional extension, see below.) You can rename, merge, hide and
  delete people, add or remove their photos, and reset them to what Takeout said. A People
  page shows everyone as a tile.
- **Captions and favourites.**

### 3. Cleaning up a Google Takeout export

A raw Takeout export is messy: a JSON file next to every photo, the same photo copied into
several album folders, truncated file names, and meaningless file dates. **Clean up Takeout**
turns it into a tidy folder you'd be happy to keep:

- **One copy of each photo or video**, sorted into `YYYY/MM` folders by the date taken.
- **The original file names** from Google Photos, not the truncated ones.
- **No JSON clutter.** All the metadata (dates, places, people, captions, favourites, albums)
  is kept in Imagory's database inside the output folder, plus a plain-text `metadata.json`
  you can read without Imagory.
- **Every copy is verified** against the original before it counts as done, and Imagory tells
  you when the original export is safe to delete. (Deleting it is up to you; Imagory never
  does it.)

### 4. Finding the people in your photos (optional)

Imagory 1.0.0 can find the faces in your photos and group the ones that look alike, so you
can name them. It is an **optional extension**: Imagory works fully without it.

- **A separate download of about 90 MB.** Get it from the
  [releases page](https://github.com/Mshahnawaz1/Imagory/releases), then choose
  **Settings › Face recognition** and **Install extension from file…**. Imagory never downloads
  it for you.
- **It runs on your computer only.** No photo, face or name is uploaded, and the extension
  makes no network connections either. Your photos are only read.
- **Your data stays in your library folder.** Face data lives in `imagory.db`, so a backup of
  that folder includes it. **Delete all face data…** on the same page removes it.
- **You decide the names.** The **Source** picker shows what has been scanned. Click **Find
  faces**, then use **View face results** in the sidebar to open People and name any new groups.
  From People you can also **Pause**, **Resume**, or **Review groups** as the work progresses.
  Imagory can suggest names from your Takeout export. Open a person you’ve named to
  **Review suggestions** and confirm a whole group of similar faces at once. You can pause
  detection and resume where it stopped.
- **Antivirus may complain.** Like Imagory itself, the extension is not code-signed, so
  Windows SmartScreen or an antivirus tool may flag it. See the
  [Windows warnings](https://imagory.mshahnawaz.me/docs/windows-warnings) page.

Step-by-step guide: [Face recognition](https://imagory.mshahnawaz.me/docs/face-recognition)
on the website.

### It's fast

Imagory is built for big libraries. Measured on a library of 100,000 photos:

| | Time |
|---|---|
| First full scan (Windows 11) | about 10 minutes, and you can browse while it runs |
| Rescan when nothing changed | about 5 seconds |
| First screen of thumbnails after opening the app | under 1 second |

Scrolling stays smooth through all 100,000 photos. Scans run in the background, can be
cancelled at any time, and carry on where they stopped.

## Get started in three steps

1. **Install** Imagory (below). There is no installer: it's a single file you double-click.
2. Click **Add source** and pick a photo folder or an **extracted** Google Takeout folder.
   Imagory detects which kind it is. Photos and videos appear while the scan runs.
3. Browse. Double-click a thumbnail to open it in a separate window. Use **Left** and **Right**
   to move between items and **Esc** to close the preview.

Use **Select all** in the selection bar or the Photos **More** menu to select the current
view. The header keeps the active library, album, or person scope in view as you select.
To select a day or month, hover over its heading and click the check circle. Once you
have multiple photos selected, click any thumbnail to toggle it. Use **Clear selection** or
Esc to start over.

To remove items from the library, select them and choose **Move to trash…** from the grid's
right-click menu or the selection bar's **More** menu. This moves every indexed copy out of its
source and into `trash` in your Imagory data folder. For example, `IMG_1234.jpg` becomes
`.trash-IMG_1234.jpg`. The files disappear from the library, including Albums and People views.
Choose **Trash** in the sidebar to see thumbnails for photos and supported videos. Recently
trashed files appear first, followed by files without a recorded trash date. Video tiles show
the same play badge as in **Photos**. Use **Select all** (Ctrl+A) or **Clear selection** (Esc)
to manage the selection. Select files to see how many can be restored, then click
**Restore to source** to return them to their original folders. Imagory rescans registered
sources after restoring files. If some files could not be restored, choose **View restore
results** in Trash to see each error. If a destination is occupied, move that file aside to
free up the original path, then retry the restore. For files without a saved source location,
use **Open trash folder** to move them manually. Those files stay in Trash if selected alongside
files with saved locations.

To remove extra copies, open **Duplicates** under Utilities and choose **Select all duplicates**
from the Photos **More** menu.
Imagory keeps one visible copy of each photo, preferring the primary copy when it is visible.
**Move to trash** then moves the selected files and keeps the photo in your library.

Leaving Google Photos? Download your export from
[takeout.google.com](https://takeout.google.com), **extract the zip files** (Imagory doesn't
read zips yet), then add the folder. Imagory offers to clean it up first (the default), which
makes a tidy copy with your Google Photos albums and adds that to your library, or to add it
as is. See [Cleaning up a Google Takeout export](#cleaning-up-a-google-takeout-export).

Imagory displays JPEG, PNG, GIF (first frame), HEIC/HEIF, and WebP. Animated WebP plays in
the preview. Video files such as MP4, MOV, and HEVC appear beside photos with a play badge.
Video playback and seeking depend on the file's codec and the media backend. To pick up
videos and WebP in a folder you've already added, **Rescan** the source.

### Edit a photo

Open a still photo and choose **Edit** or press **E**. Use the editing tools to pick a crop ratio, rotate
90° left or right, or flip horizontally or vertically. Use **Undo**, **Redo**, or **Reset all**
in the top toolbar to revisit your edits, and **Show original** to compare with the source photo.
While cropping a zoomed photo, use the middle mouse button to pan.

Use **Adjust** to straighten the photo or change brightness, contrast, saturation, or grayscale.
Use **Markup** to select an area and add an arrow, text, a solid block, or pixelation. Apply each
set of changes to add it to the undo history. If you try to leave with unfinished changes,
choose **Cancel** in the confirmation to keep editing.

Choose JPEG, PNG, or WebP, then open the **Save** menu. **Save** asks for a destination the first
time and puts subsequent edits in numbered copies in the same folder. **Save as copy** lets you
choose a different name or folder. **Copy image** puts the edited pixels on the clipboard with
transparency preserved. PNG and WebP exports preserve transparent areas. JPEG fills them with
white. Imagory keeps your original and any Takeout sidecar intact. Use **Output** to resize the
copy in pixels, lock its aspect ratio, or set JPEG quality. After saving, choose **Show in folder**
beside the filename to find the new copy. For a copy in a registered folder, choose
**Rescan source**, then **Show in Photos**. For a copy outside your library, add its folder
as a source to see it in Photos.

## Install

There are two ways to get Imagory on Windows. Pick one.

| | Option A: download the `.exe` | Option B: build it yourself |
|---|---|---|
| Time | 1 minute | About 10 minutes |
| Needs | Nothing | Git and uv |
| SmartScreen warning | Yes, on first run | No |

### Option A: download the `.exe` (Windows)

1. Download `Imagory-<version>.exe` from the [releases page](https://github.com/Mshahnawaz1/Imagory/releases).
2. Double-click it. There is no installer.
3. If Windows shows **"Windows protected your PC"**, click **More info**, then **Run anyway**.

The warning appears because releases are not code-signed. Some antivirus tools also flag
unsigned single-file programs built with PyInstaller. If you'd rather not trust the download,
use Option B.

### Option B: build it yourself (Windows)

SmartScreen only checks files downloaded from the internet. An `.exe` you build on your own
PC is not marked as downloaded, so the warning does not appear. An antivirus tool may still
ask about any unsigned program.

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

More detail and troubleshooting: [docs/building.md](docs/building.md).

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
- To build it yourself, see [docs/building.md](docs/building.md).

## Using Imagory

### Adding and browsing photos

1. **Add a folder:** click **Add source** (on the first start, or on the **Sources** page) and give the source a label, such as "Phone
   backup". Imagory detects whether it is a Takeout export; you can change the type.
2. **Browse:** photos and videos appear in the grid, newest first, grouped by month and day, while the
   scan runs in the background. You can cancel at any time. The years down the right edge jump
   through your library, and Ctrl+scroll changes the thumbnail size.
3. **Find photos:** use the search box and the **Filter** button above the grid (source,
   folder, people, dates, show only videos, duplicates, or missing files). **Photos**, **Favourites**
   and **Albums** are at the top of the sidebar. Collections contains **People**, **Places**, and **Recently Added**,
   which shows items first indexed in the last 30 days, newest additions first. Media Types contains **Videos**.
   Utilities contains **Trash**, **Duplicates**, **Sources**, and **Clean up Takeout**.
   Sidebar badges show library-wide totals, including the exact copies in **Duplicates**.
   **Places** groups photos by nearby name from the bundled offline location list. Its sidebar
   badge counts places with matching photos in the library. Each place has a cover and photo
   count. Open a place to browse or search its photos.
   Select photos to add them to an album or a person. Use an album's **⋯** menu to pin it to the sidebar.
4. **View:** double-click a thumbnail or press Enter to open the preview in a separate
   window. **Left** and **Right** move between items. In a video preview, choose **Play** or press
   **Space** to open playback in a separate window. **Esc** closes playback or the preview.
   **Info** shows date, dimensions and location, and lets you add or remove a favourite.
   Your choice is saved in the library and takes precedence over imported favourites on rescans.
   Use **More details** for paths and metadata. For a GPS match within 50 km of the nearest listed
   place, the location shows **Near** the place name, the distance and the original coordinates.
   Other GPS locations show the coordinates alone. The offline catalog contains 2,000 places,
   with [1,000 in India](assets/india-places.json) and [1,000 elsewhere](assets/world-places.json).
   It includes cities, towns, landmarks and national parks.
   Coordinates come from [Natural Earth](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-populated-places/),
   [GeoNames](https://www.geonames.org/export/), and UNESCO's maps of
   [Bhimbetka](https://whc.unesco.org/en/list/925/maps/) and [Dholavira](https://whc.unesco.org/en/list/1645/maps/).
   Additional landmark coordinates come from [Wikidata](https://www.wikidata.org/wiki/Q47672)
   and the [Giza Plateau Mapping Project survey](https://www.giza-pyramids.com/documents/pdf/GPP_K-TheGPSLocationOfTheGreatPyramid.pdf).
5. **Rescan all** (the Sources page, or F5): finds new, changed, and missing files in every source, and carries on
   where a cancelled scan stopped.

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

### Cleaning up a Google Takeout export

Open **Clean up Takeout** in the sidebar, pick the extracted export and an empty
output folder, and follow the wizard. It shows what it will copy and the space needed, and
copies nothing until you click **Start copying**. You can cancel at any time and carry on
later. The preview shows the original and destination folders before you start copying. When
it finishes, **Add to library** adds the clean copy as a source, with its albums.
If you minimize the wizard, a bar at the bottom of Imagory shows its progress and lets you
restore the wizard.

Your original export is never changed, moved, or deleted.

Step-by-step guide: [Takeout cleanup](https://imagory.mshahnawaz.me/docs/takeout-cleanup) on
the website.

### Settings

**Settings** in the sidebar (Ctrl+,) has the theme, font and interface size, face recognition,
the data folder, the log folder and the licences. Restart Imagory to apply a new interface size.
Ctrl+B collapses the sidebar.

### Where Imagory keeps its data

The first time you start Imagory it asks you to choose one folder (it suggests
`Documents\Imagory`). Everything Imagory stores lives there, so one folder is all you need to
back up:

- `imagory.db`: the database
- `thumbs\`: a thumbnail cache you can delete or leave out of a backup at any time
- `logs\`: open it with **Settings › About › Open log folder**. Logs are never sent anywhere.
- `extensions\`: the face recognition extension, if you installed it. Only the program, so it
  can be left out of a backup and installed again from its file
- `takeout-cleanup\`: where Takeout cleanup puts its clean copies by default. Every export
  is merged into this one folder, with each photo kept once (you can pick another folder, for
  example on a bigger drive)

If you choose a folder that already has other files in it, Imagory makes an `Imagory` folder inside it.
Imagory remembers your choice in a small `config.json` in `%LOCALAPPDATA%\Imagory\`
(`~/.local/share/imagory/` on Linux), next to `ui.json`, which holds your interface settings. Nothing else is kept there. If the folder can't
be found at start (for example an unplugged drive), Imagory asks you to retry or choose it again;
it never starts an empty library on its own. To move the folder, copy it, then choose the copy
when Imagory can't find the old one.

Libraries created by development builds older than 0.3 are not carried over. Imagory starts empty
and you add your folders again. Your photos are not affected.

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
Release builds are described in [docs/building.md](docs/building.md).

## Documentation

- [PRD.md](PRD.md): scope, architecture, data model, and the decisions log
- [GLOSSARY.md](GLOSSARY.md): the terms used in the code and docs
- [docs/architecture.md](docs/architecture.md): a diagram of the components
- [docs/takeout-cleanup.md](docs/takeout-cleanup.md): the Takeout cleanup design
- [docs/face-recognition.md](docs/face-recognition.md): the face recognition design
- [docs/building.md](docs/building.md): building on Windows and Linux
- [CONTRIBUTING.md](CONTRIBUTING.md): how to report bugs and contribute changes
- [Security policy](SECURITY.md) and [community code of conduct](CODE_OF_CONDUCT.md)


## Licence

Copyright (c) 2026 Mshahnawaz1

Starting with v1.0.0, Imagory is licensed under the [GNU General Public License version 3 only](LICENSE)
(`GPL-3.0-only`). Earlier releases remain under the [MIT licence](LICENSE-MIT.txt).

- Bundled third-party components keep their own licences, listed in
  [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
- PySide6/Qt and the HEIC decoder (libheif and libde265, through pi-heif) are used under the
  LGPL v3.
- Release 0.2.0 bundled pillow-heif, which includes the GPLv2 x265 encoder. Later releases use
  the decode-only pi-heif instead (PRD §16).

Made with ❤️ (If read till here, give it a star.)
