---
title: FAQ
seoTitle: Imagory FAQ for local photos and Google Takeout
description: Learn how to organize photos offline, use Google Takeout metadata, review exact duplicates, and decide whether Imagory fits your photo library.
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

Imagory is a photo organizer for Windows 10 and 11 (64-bit) and Linux x86_64. The Linux build targets Ubuntu 22.04 or newer and has had less testing than Windows. See the [downloads page](/download) for desktop requirements.

## What's the best way to organize photos on your computer?

Start with one library folder and sort into year and month folders by capture date. Add event folders for occasions you look up by name, and keep uncertain dates in a separate folder. Review exact duplicates and check a separate backup before deleting anything. The [step-by-step guide](/docs/organize-photos-on-computer) explains how to do this with your file manager.

## Is Imagory a private alternative to Google Photos?

Imagory keeps your library and its metadata on your computer. It runs offline with no account, uploads, or telemetry. It fits a local desktop collection. If you need automatic phone backup, synced albums, cloud storage, or search by what's pictured, see the [Google Photos alternative page](/google-photos-alternative) and the [tool comparison](/compare) before switching.

## Can I use Imagory as a Picasa alternative for my local folders?

If you want to browse the folders you already have, add them as sources in Imagory to see a timeline without rearranging the originals. Bring the actual photo files. Imagory does not import a Picasa catalog. [Google's Picasa retirement notice](https://support.google.com/picasa/answer/6383491?hl=en) explains where the old desktop app and web albums stand.

## Which photo formats does it read?

JPEG, PNG, GIF (first frame), HEIC/HEIF and WebP. Supported videos appear alongside photos. Open the preview and choose **Play**. Playback depends on the codec and system media backend.

## Can I use my Google Takeout zip files directly?

Extract the ZIP files before adding the folder. Keep the Google Takeout JSON files with the media so Imagory can match them to the photos. Matched sidecars can supply dates, places, captions, and people names. See [Takeout import](/docs/takeout-import) for the fields Imagory reads.

## Does it recognise faces?

Yes, from version 1.0.0, with an optional extension of about 90 MB. You download it from the GitHub releases page and install it from a file in **Settings › Face recognition**. It finds the faces on your computer, groups the ones that look alike and lets you name them. Nothing is uploaded: your photos, faces and names stay on your computer. Without the extension, Imagory still copies the names you tagged in Google Photos from the Takeout metadata. See [Face recognition](/docs/face-recognition).

## Can Imagory find duplicate photos offline?

Imagory detects exact duplicates by file content. Identical files show once in the grid. Open **Duplicates** to review individual copies before selecting extras to move to Trash. Crops, edits, or lower-resolution versions have different contents and are kept. To [remove duplicates from a Google Takeout copy](/docs/remove-duplicate-google-takeout-photos), run Takeout cleanup instead and keep your original export intact.

## Why does Windows warn me about the download?

Releases are not code-signed. See [Windows warnings](/docs/windows-warnings).

## Will it delete my Takeout export?

Never. Cleanup copies into a new folder and leaves the original alone. You decide whether to delete it. See [Takeout cleanup](/docs/takeout-cleanup).

## How do I report a bug or ask for a feature?

Open an issue on [GitHub](https://github.com/Mshahnawaz1/imagory/issues).
