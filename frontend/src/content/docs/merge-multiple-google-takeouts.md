---
title: Merge several Google Takeout exports
seoTitle: "Merge several Google Takeout exports into one"
description: Combine Google Takeout exports from more than one Google account, or from several downloads, into one tidy library without duplicates.
group: Guides
order: 5
---

If you have more than one Google account, or you exported your photos more than once, you end up with several Takeout folders that repeat many of the same photos. Imagory can combine them into one library and keep a single copy of each photo.

## Option 1: one tidy merged folder

1. Extract each Takeout export into its own folder.
2. Choose **Clean up Takeout…** and pick the first export (the input). Keep the suggested output folder (`takeout-cleanup` in your Imagory folder), or browse to an empty folder of your own. Imagory shows what it would copy, then copies it.
3. Run **Clean up Takeout…** again with the second export as the input, and keep **the same output folder** (the suggested one already is). Imagory merges the new photos into it, and duplicates are matched against what is already there, so a photo that is in both exports is stored once.
4. Repeat for further exports.
5. On the last page, choose **Add to library**. Your photos appear in one grid, in `YYYY/MM` folders, with their dates, places, people and albums.

If an album name is already taken, the new one gets "(Takeout)" added, and existing albums are never changed.

## Option 2: several sources in one library

You can also add each export (or any photo folder) as its own **source** with **Add source** on the Sources page. All sources live in one library, and identical files appear once in the grid, wherever they are. Choose this when you only want to browse, not make a merged copy. See [Sources](/docs/sources).

## Good to know

- Your original exports are **never changed, moved or deleted**. Imagory only reads them. Delete them yourself when the wizard says every file is accounted for in the copy.
- Duplicates are **exact** duplicates. Photos that only look alike are kept.
- Everything stays on your computer, in one library folder you can back up. See [Back up your Imagory library](/docs/backup-imagory-library).

More detail: [Takeout cleanup](/docs/takeout-cleanup) and [Remove duplicate Takeout photos](/docs/remove-duplicate-google-takeout-photos).
