---
title: Takeout import
seoTitle: "Use a Google Takeout export: dates, places, people"
description: Use a Google Takeout export in Imagory and see which dates, places and people it reads.
group: Using Imagory
order: 2
---

Imagory reads Google Takeout JSON metadata from sidecar files in an extracted export. A matched sidecar can supply the capture date, caption, location and people names shown in the library.

## Get your export

1. Request your Google Photos export at takeout.google.com.
2. Download the zip files when Google says they are ready.
3. **Extract all the zip files** into one folder. Imagory cannot read zip files yet, so they must be extracted first.
4. In Imagory, choose **Add source…** and pick that folder. See [Sources](/docs/sources).
5. Keep **Clean up first** selected to get a tidy copy with your albums, or choose **Add as is** to browse the export directly (albums are not brought in that way).

## What Imagory reads

Next to each photo, Google stores a small JSON file. Imagory reads these from it:

- the **date** the photo was taken;
- the **place** (location), when there is one;
- the **caption** you wrote;
- whether it is a **favourite**;
- the **people** you tagged in Google Photos;
- when the photo was added to Google Photos.

Imagory only copies names that are already in the export. It does no face recognition on its own: that is an optional extension, see [Face recognition](/docs/face-recognition). You can search and filter by person (pick several to see the photos with all of them), and there is a People page.

## Editing people

Your changes are kept in Imagory's database only. The export itself is never changed.

- **Rename, merge, hide or delete** a person: use the **⋯** on their tile on the **People** page, or **Rename** and **⋯** above their photos. Renaming to a name that already exists offers to merge the two.
- **Add to person…** (select photos, then use the bar above the grid or right-click) tags the selected photos. **Remove from person** untags them from the person shown.
- Your edits survive rescans. A renamed or merged name keeps finding the same person, and a deleted person or a removed photo doesn't come back.
- Hidden people are listed on the **Hidden** tab of People.
- To go back to what Takeout said, use **Reset people…** in a source's **⋯** menu on the **Sources** page, or **Reset all people to Takeout** in the People page's **⋯** menu for everything. People and photos you added by hand stay.

## What is skipped

- The **Trash** folder is skipped.
- The Archive folder is imported like any other.
- Edited photos (`-edited`) are shown as photos of their own, with the date of the original.

## How dates are chosen

For a Takeout source, Imagory uses the first date it can find, in this order: the Takeout JSON, the photo's own EXIF date, a date in the file name (such as `IMG_20190131_235959`), and finally the file's modified time. For a plain folder, the Takeout step is left out.

Photos with no date at all go into an "Unknown date" section at the end of the grid.

## Tidying up

A Takeout export is messy, with a JSON file next to every photo and the same photo in several album folders. To get a tidy copy, see [Takeout cleanup](/docs/takeout-cleanup).
