---
title: Back up your Imagory library
seoTitle: "Back up your Imagory library: one local folder"
description: Imagory keeps its database, thumbnails and logs in one local folder. How to find it, what to back up and what you can leave out.
group: Guides
order: 4
---

Imagory stores everything it knows about your photos in one library folder on your computer, and nothing in the cloud. Backing it up is copying a folder.

## What is in the folder

- `imagory.db`: the database. This is the important file. It holds your photo index, albums, people and sources. If you use [face recognition](/docs/face-recognition), it holds the faces Imagory found and your answers about them too, so a backup of this file includes them.
- `thumbs`: the thumbnail cache. It is **disposable**: Imagory makes the thumbnails again when it needs them, so you can leave it out of a backup to save space.
- `logs`: Imagory's log files.
- `extensions`, if you installed face recognition: the extension program. It is not your data. You can leave it out and install the extension again from its file.
- `takeout-cleanup`, if you used [Takeout cleanup](/docs/takeout-cleanup) with the default output folder: one tidy, merged copy of all your Takeout exports.

Where is it? It is the data folder you chose the first time you started Imagory, `Documents\Imagory` on Windows and `~/Imagory` on Linux unless you picked another. See [Getting started](/docs/getting-started#where-imagory-keeps-its-data).

## How to back it up

1. **Close Imagory**, so the database is not being written.
2. Copy the library folder to your backup drive, or let your backup tool copy it.
3. Optionally skip `thumbs`.

To restore, close Imagory, put the folder back and start Imagory again.

## What the backup does not contain

Back up your source folders separately. The library backup includes the items you moved to `trash` and any Takeout cleanup copies stored inside the data folder. If a photo folder is missing after a restore, point its source at the new place. See [Sources](/docs/sources).

## Good to know

- Do not keep the library folder in OneDrive, Dropbox or Google Drive while Imagory runs. Syncing a live database can damage it. Copy it when Imagory is closed instead.
- Save a separate copy of any edited images or cleanup output you keep outside the library folder.
