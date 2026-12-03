---
title: View Google Takeout photos offline
seoTitle: "View Google Takeout photos offline on your computer"
description: How to browse a Google Photos Takeout export on your own computer, offline, with its dates, places, albums and people, using Imagory.
group: Guides
order: 1
---

A Google Takeout export is a pile of zip files full of photos and small JSON files. Opened in a file manager, it has no useful order: the file dates are the day you unzipped it, and the albums, places and people are hidden in the JSON. Imagory reads the JSON and shows the export the way it looked in Google Photos, without an internet connection.

## Steps

1. Request your Google Photos export at takeout.google.com and download every zip file.
2. **Extract all the zip files into one folder.** Google often puts a photo and its JSON in different zip files, so extract them together. Imagory cannot read zip files yet.
3. Install and start Imagory. See [Getting started](/docs/getting-started).
4. Choose **Add source…** and pick the extracted folder. Imagory recognises it as a Takeout export.
5. Keep **Clean up first** selected to make a tidy, deduplicated copy and bring your albums along, or choose **Add as is** to browse the export directly.
6. Wait for the scan. Photos appear in the grid as they are processed, newest first, grouped under month headers.

## What you see

- Photos in the order they were **taken**, using the date from the Takeout JSON.
- The **place** and **caption** of each photo in the viewer's info panel.
- The **people** you tagged in Google Photos, in a People section of the sidebar and on a People page with a tile for each person, with search and filters. Imagory copies these names from the export. Finding faces yourself is an optional extension: see [Face recognition](/docs/face-recognition).
- Your **albums**, when you use **Clean up first**.
- Smooth scrolling and zoom, with thumbnails that Imagory makes itself.

## It stays on your computer

Imagory makes no network connections: no account, no telemetry, no update checks. It only reads your export and never changes it. Everything it stores goes into its own library folder. See [Back up your Imagory library](/docs/backup-imagory-library).

More detail: [Takeout import](/docs/takeout-import) and [Takeout cleanup](/docs/takeout-cleanup).
