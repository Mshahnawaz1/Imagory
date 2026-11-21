---
title: Fix wrong dates in Google Takeout photos
seoTitle: "Fix wrong dates in Google Takeout photos"
description: Why photos from a Google Takeout export show the wrong date, and how Imagory picks the right one without changing your files.
group: Guides
order: 2
---

After unzipping a Takeout export, many photos seem to be from the day you unzipped it. The files' modified times are the unzip time, not the day the photo was taken. The real date is in the small JSON file Google puts next to each photo, and most photo apps ignore those files.

## How Imagory chooses a date

For a Takeout source, Imagory uses the first date it finds, in this order:

1. the **Takeout JSON** (`photoTakenTime`);
2. the photo's own **EXIF** date, with its time zone when known;
3. a date in the **file name**, such as `IMG_20190131_235959`;
4. the file's **modified time**.

Photos with no real date go into an **Unknown date** section at the end of the grid. Imagory does not give them the unzip time.

## Steps

1. Extract all Takeout zip files into one folder, so each photo sits with its JSON.
2. Choose **Add source…** and pick that folder. Imagory shows the photos by their real date.
3. To get folders that match, use **Clean up first**, or run **Clean up Takeout…** from the toolbar. It copies each photo into a `YYYY/MM` folder by the date it was taken. See [Takeout cleanup](/docs/takeout-cleanup).

## Good to know

- Imagory **never edits your photos**. It does not write the date into a file. It keeps the date in its own database, and the cleanup output keeps dates and other details in a `metadata.json` next to the copies.
- Edited photos (`-edited`) are shown as photos of their own, with the date of the original.
- If a photo is in the wrong place, check whether its JSON file was extracted into the same folder. See [Troubleshooting](/docs/troubleshooting).

More detail: [Takeout import](/docs/takeout-import).
