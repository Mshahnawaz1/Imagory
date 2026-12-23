---
title: Sources
seoTitle: "Add photo folders and Google Takeout as sources"
description: Add photo folders and Google Takeout exports, and rename, rescan, relocate or remove them.
group: Using Imagory
order: 1
---

A **source** is a folder you add to Imagory and give a name, such as "Phone backup" or "Account A Takeout". You can have as many sources as you like. They all appear together in one library.

## Add a source

Open **Sources** in the sidebar and click **Add source**, or press **Ctrl+O** (an empty library has the same button). Pick the folder and give it a name. Imagory scans its subfolders for supported photos and videos, including JPEG, PNG, GIF, HEIC/HEIF, WebP, MP4 and MOV. Video playback depends on the codec available on your system.

You can add ordinary photo folders and **extracted** Google Takeout exports. Zip files from Google must be extracted first (see [Takeout import](/docs/takeout-import)).

For a Takeout export, Imagory offers two choices:

- **Clean up first (recommended):** Imagory makes a tidy copy in a folder you choose and adds that copy to your library, with your Google Photos albums. The copy needs about as much free space as the export. See [Takeout cleanup](/docs/takeout-cleanup).
- **Add as is:** Imagory scans the export itself. This is quicker and needs no extra space, but albums are not brought in.

## Source types

Imagory shows what it thinks the folder is, and you can change it.

- **Plain folder:** any folder of photos. Dates come from the photo itself (EXIF) or the file name, and the location from the photo's GPS data. The viewer's info panel also shows the camera, lens and exposure settings saved in the photo, when there are any. Photos scanned before this was added show them after you remove the folder and add it again.
- **Takeout:** a Google Takeout export. Dates, places, captions and people also come from the JSON files Google puts next to your photos.
- **Cleaned:** a folder made by [Clean up Takeout](/docs/takeout-cleanup). Imagory detects it by itself, and its type cannot be changed.

## Manage sources

The **Sources** page shows each source with its photo and missing counts, a **Rescan** button and a **⋯** menu.

- **Rescan:** looks for new, changed and missing photos. Unchanged photos are skipped. Use **Rescan all** at the top of the page to scan every source, or press **F5** (**Command+R** on macOS).
- **Rename…:** changes the name Imagory shows.
- **Change type…:** switches between plain folder and Takeout. Imagory works out the dates again.
- **Relocate…:** use this when a drive letter changes or you moved the folder. Point the source at its new place and Imagory carries on without scanning from scratch.
- **Remove missing…:** makes Imagory forget the files it can no longer find in that source, after you confirm.
- **Reset people…:** puts back the Takeout people you removed from that source's photos.
- **Remove from library…:** makes Imagory forget the whole source and its thumbnails, after you confirm. Albums whose photos all came from that source are deleted too; the confirmation names them.

Removing only affects Imagory's own database. **Your photos are never touched.**

## Missing files

If a file disappears from a source, Imagory hides it but does not forget it. **Filter › Show only: Missing** shows them. It comes back if the file returns. This matters because an unplugged drive looks the same as deleted photos. If a whole source's folder is unavailable, Imagory tells you and still scans your other sources.

If you move a file to another folder inside the same source, Imagory recognises it, and the photo keeps its place and its albums.

## Duplicates

Identical files show **once** in the grid by default. Use **Filter › Duplicates** to see each available copy. **Select all duplicates** selects the extra copies in view and keeps one per photo. Choose **Move to trash** to move the selected files to the trash folder and keep the photo in your library.
