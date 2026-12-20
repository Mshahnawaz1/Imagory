---
title: Troubleshooting
seoTitle: "Imagory troubleshooting: logs, library and fixes"
description: Fixes for common problems, and where to find Imagory's logs and library.
group: Help
order: 1
---

## Where are my logs and data?

Imagory keeps everything in the data folder you chose on first run (`Documents\Imagory` on Windows and `~/Imagory` on Linux by default). It holds `imagory.db` (the database), `thumbs` (a thumbnail cache you can delete at any time) and `logs`. To open the logs, choose **Settings › About › Open log folder**. Logs stay on your computer and are never sent anywhere.

## Imagory does not start on Linux

Install Qt's system libraries. On Ubuntu or Debian:

```sh
sudo apt install libxcb-cursor0 libxkbcommon-x11-0 libegl1
```

You also need a desktop with X11 or XWayland.

## Windows says it protected my PC

See [Windows warnings](/docs/windows-warnings).

## Some photos are missing from the grid

- Photos whose files cannot be found are hidden, not deleted. **Filter › Show only: Missing** lists them. Check that the drive is plugged in, then **Rescan all**.
- If you moved a folder, open **Sources**, then the source's **⋯** menu and **Relocate…**. See [Sources](/docs/sources).
- For videos and WebP in an existing library, **Rescan** the source after upgrading. Video playback depends on the system codecs.

## A HEIC photo does not show

Imagory supports HEIC and HEIF. A file that is damaged or in an unusual variant may not open. It is counted as an error, and the scan carries on.

## The scan reports errors

One bad image never stops a scan. Imagory logs the problem, counts it as an error and moves on to the next file. The details are in the logs.

## Old test library is gone

A library made by a test build older than 0.2.0 is not carried over. Imagory starts empty and you add your folders again. Your photos are not affected.

## Photos from a Takeout have no people

Imported people names come from matching Takeout sidecars. The optional face extension can also group faces in ordinary photo folders. If you added an extracted Takeout export as a plain folder, open **Sources**, then its **⋯** menu and **Change type…**, to make it a Google Takeout export. If names are still missing, remove the source and add it again. This changes nothing in your photo folder.

## Face recognition will not install or start

- **Antivirus blocks it.** The extension is not code-signed, so an antivirus may remove or block it. Check the release file and checksum before reinstalling from **Settings › Face recognition**. See [Windows warnings](/docs/windows-warnings).
- **"The extension's program file is missing."** Something deleted the program. Install it again from the file. Your face data and names are not affected.
- **Install says the file is damaged or made for another system.** Download the file for your system again from the [releases page](https://github.com/Mshahnawaz1/Imagory/releases) and compare its checksum with `SHA256SUMS`. **Verify** checks an installed extension.
- **Find faces is greyed out.** Finding faces waits while a scan or a Takeout cleanup is running, and starts again after it. The dialog says which one it is waiting for.
- **Some photos "could not be read".** They are skipped and counted. Click **Retry failed** to try them again.

Imagory pauses finding faces while it scans and carries on afterwards, so the two never fight over the library. The logs, including the extension's, are in the folder that **Settings › About › Open log folder** opens.

## Report a bug

Open an issue on [GitHub](https://github.com/Mshahnawaz1/imagory/issues/new). Say which version and system you use, what you did and what happened. You can attach files from the log folder. Please do not attach photos you want to keep private.
