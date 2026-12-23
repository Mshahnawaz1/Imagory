# Changelog

The main changes in each version, newest first. The full notes, with each change's
commits, are in `docs/changelog/v<version>.md`.

How to keep it up to date:
- Each user-visible change, and each schema migration, gets a bullet in the version file
  of the release in progress, in the same commit as the change. It ends with the date and
  commit hash in brackets, for example (2026-11-26, `abc1234`). The hash can't be known
  in its own commit, so the next commit that touches the file fills in missing hashes;
  all are checked at release with `git log`.
- Version file sections: Added, Changed, Fixed, Library and upgrade notes, Website.
- Write for users: what changed and why it matters, not which module.
- Here, keep one short bullet per main change, without hashes.
- At release, date the version, and copy the version file without hashes to the site
  entry `frontend/src/content/changelog/<version>.md`.

## 1.0.1 (2026-12-23)

- Refreshed the Imagory website, with a single download page and updated guides and screenshots.
- Rebuilt the Windows and Linux app packages from the current release source.

[Details](changelog/v1.0.1.md)

## 1.0.0 (2026-12-21)

- A redesigned window: sidebar pages, a Settings page, a justified photo grid with day groups, new colours, icons and fonts.
- Optional on-device face recognition: find faces, name face groups, Takeout name suggestions, round face avatars.

- WebP and video browsing, copy-based image editing, duplicate review and Trash restore.
- Imagory 1.0.0 is licensed under GPL-3.0-only. Earlier releases remain MIT.

[Details](changelog/v1.0.0.md)

## 0.3.0 (2026-11-28)

[Details](changelog/v0.3.0.md)

- Choose where Imagory keeps its data on first run.
- Location from EXIF GPS for photos in plain folders.
- Camera, lens and exposure in the info panel.
- Edit people (rename, merge, hide, delete, add and remove photos) and reset them to Takeout.
- A People page with a tile for each person, and a person bar above their photos.
- Filters in the toolbar row; duplicates and missing photos from the View menu.
- Time zones worked out from the GPS time; burst photos in shooting order.
- Clean up Takeout: one shared output folder, re-runs on a cleaned export are skipped,
  and Add to library shows its progress.
- Schema version 7, no upgrade: an older library is kept aside and a new one started.

## 0.2.1 (2026-11-13)

[Details](changelog/v0.2.1.md)

- Clean up first, from Add source: a Takeout folder can be cleaned up before it is added.
- Removing a source removes the albums it empties.
- HEIC decoded with pi-heif (LGPL) instead of pillow-heif, which bundled a GPL encoder.

## 0.2.0 (2026-11-12)

[Details](changelog/v0.2.0.md)

First public release.

- Several sources: photo folders and extracted Google Takeout exports.
- Takeout dates, places, captions, favourites and people read from the JSON files.
- Dates from Takeout, EXIF or the filename.
- Exact duplicates shown once.
- Fast grid with month headers, viewer with zoom and info panel.
- Search and filters, including by person; albums.
- Clean up Takeout: a tidy, verified copy of an export.
- Windows `.exe` and a Linux x86_64 build.
