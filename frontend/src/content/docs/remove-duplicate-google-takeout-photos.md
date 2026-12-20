---
title: Remove duplicate Google Takeout photos
seoTitle: "Remove duplicate Google Takeout photos"
description: How to find exact duplicates in a Google Takeout export and make a smaller, tidy copy, without touching the original export.
group: Guides
order: 3
---

A Takeout export repeats photos: the same picture appears in a year folder and again in each album it belongs to. Imagory finds these exact duplicates and can make a copy of your export that keeps one of each.

## Just browsing

When you add a Takeout export (or any folder), identical files appear **once** in the grid, wherever they are in your sources. The info panel lists every place a photo was found. Nothing is deleted.

## Review individual copies in Imagory 1.0.0

Open **Duplicates** in the sidebar, then choose **Select all duplicates** from the Photos **More** menu to select extra copies in the current view. Review the selection before you confirm **Move to trash**. Imagory keeps one visible copy per photo. To undo a move, open **Trash**, select the files and choose **Restore to source**. If the original path is occupied, free that path before retrying.

## Making a smaller copy

1. Extract your Takeout zip files into one folder.
2. Choose **Clean up Takeout…**, or **Add source…** with **Clean up first**.
3. Pick an output folder. Imagory analyses the export and shows how many unique photos and how many duplicates it found, and how much disk space the copy needs. Nothing has been copied yet.
4. Click **Start copying**. Every copy is checked against the original before it counts as done.

The output holds one copy of each photo in `YYYY/MM` folders, your albums, and no JSON clutter.

## Does it save space?

The cleaned copy is smaller than the export because duplicates are copied only once. **You get the space back when you delete the original export, and that is always your decision.** Imagory never deletes it. The wizard tells you when every file is accounted for in the copy, so you know when deleting is safe.

## What counts as a duplicate

- **Exact duplicates only:** files with identical content. Photos that merely look alike (for example, a burst of similar shots) are kept.
- An edited photo (`-edited`) has different content, so it is kept as a photo of its own.

More detail: [Takeout cleanup](/docs/takeout-cleanup).
