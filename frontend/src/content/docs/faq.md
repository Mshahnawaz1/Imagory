---
title: FAQ
seoTitle: "Imagory FAQ: offline use, photo safety and Takeout"
description: "Short answers about Imagory: is it offline, does it change your photos, where it keeps its data and which systems it runs on."
group: Help
order: 2
---

## Does Imagory connect to the internet?

No. The app makes no network connections: no telemetry, no accounts and no update checks.

## Does it change my photos?

Scans and browsing read your photos. **Clean up Takeout** writes copies to an output folder you pick. If you confirm **Move to trash**, Imagory moves every indexed copy of the selected items into `trash` in your Imagory data folder. Open **Trash › Restore to source** to return files with a saved location. If you edit a still photo, the editor saves a new copy.

## Where does Imagory keep its data?

In the data folder you choose the first time you start it, `Documents\Imagory` on Windows and `~/Imagory` on Linux by default. See [Getting started](/docs/getting-started#where-imagory-keeps-its-data).

## Is it free?

Yes. Since v1.0.0, Imagory is free and open source under [GPL-3.0-only](https://github.com/Mshahnawaz1/Imagory/blob/v1.0.0/LICENSE). Earlier releases retain their MIT licence.

## Which systems does it run on?

Windows 10 and 11 (64-bit) is the main target. A Linux x86_64 build for Ubuntu 22.04 or newer is also released, but has had less testing.

## Which photo formats does it read?

JPEG, PNG, GIF (first frame), HEIC/HEIF and WebP. Supported videos appear alongside photos. Open the preview and choose **Play**. Playback depends on the codec and system media backend.

## Can I use my Google Takeout zip files directly?

Not yet. Extract them first, then add the folder. See [Takeout import](/docs/takeout-import).

## Does it recognise faces?

Yes, from version 1.0.0, with an optional extension of about 90 MB. You download it from the GitHub releases page and install it from a file in **Settings › Face recognition**. It finds the faces on your computer, groups the ones that look alike and lets you name them. Nothing is uploaded: your photos, faces and names stay on your computer. Without the extension, Imagory still copies the names you tagged in Google Photos from the Takeout metadata. See [Face recognition](/docs/face-recognition).

## What happens to duplicates?

Identical files show once in the grid. Open **Duplicates** to review the individual copies. You can explicitly select extras and move them to Trash.

## Why does Windows warn me about the download?

Releases are not code-signed. See [Windows warnings](/docs/windows-warnings).

## Will it delete my Takeout export?

Never. Cleanup copies into a new folder and leaves the original alone. You decide whether to delete it. See [Takeout cleanup](/docs/takeout-cleanup).

## How do I report a bug or ask for a feature?

Open an issue on [GitHub](https://github.com/Mshahnawaz1/imagory/issues).
