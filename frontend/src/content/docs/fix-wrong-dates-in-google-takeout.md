---
title: Fix wrong dates in Google Takeout photos
seoTitle: "Fix wrong dates in Google Takeout photos"
description: Why photos from a Google Takeout export show the wrong date, and how Imagory picks the right one without changing your files.
group: Guides
order: 2
---

A file manager may show the day you extracted a ZIP. Imagory can display the capture date from a matched Google Photos sidecar. For example, if `IMG_1234.jpg.json` records a 2019 capture for `IMG_1234.jpg`, the library can show it under 2019 even if you extracted it today.

## How Imagory chooses a date

For a Takeout source, Imagory uses the first date it finds, in this order:

1. the **Takeout JSON** (`photoTakenTime`);
2. the photo's own **EXIF** date, with its time zone when known;
3. a date in the **file name**, such as `IMG_20190131_235959`;
4. the file's **modified time**.

The final fallback can be the extraction date. Takeout videos with no capture date go under **Unknown date**.

## Steps

1. Extract all Takeout zip files into one folder, so each photo sits with its JSON.
2. Choose **Add source…** and pick that folder. Imagory shows the photos by their real date.
3. To get folders that match, use **Clean up first**, or open **Clean up Takeout** in the sidebar. It copies each photo into a `YYYY/MM` folder by the date it was taken. See [Takeout cleanup](/docs/takeout-cleanup).

## Good to know

- Scanning does not rewrite embedded EXIF dates. It keeps the date in its own database, and the cleanup output keeps dates and other details in a `metadata.json` next to the copies.
- Edited photos (`-edited`) are shown as photos of their own, with the date of the original.
- If a photo is in the wrong place, check whether its JSON file was extracted into the same folder. See [Troubleshooting](/docs/troubleshooting).

More detail: [Takeout import](/docs/takeout-import).
