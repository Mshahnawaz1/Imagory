---
title: Windows warnings
seoTitle: "Windows SmartScreen warning for Imagory.exe: why"
description: Why Windows SmartScreen or your antivirus may complain about Imagory.exe, and how to continue safely.
group: Getting started
order: 2
---

The Windows executable and optional face extension are unsigned. SmartScreen can show a reputation warning when you open a download. Check its origin before deciding whether to run it. [Microsoft's guide to app and browser protection](https://support.microsoft.com/en-us/windows/app-browser-control-in-the-windows-security-app-8f68fb65-ebb4-3cfb-4bd7-ef0f376f3dc3).

## How to check the download

- Download only from the [Imagory releases page on GitHub](https://github.com/Mshahnawaz1/imagory/releases), not from third-party sites.
- For 1.0.0, download `SHA256SUMS` from the same release. Run `Get-FileHash .\Imagory-1.0.0.exe -Algorithm SHA256` in PowerShell and compare the result with the entry for that filename. If they differ, discard the download.
- Imagory is open source. The code is public, and the app makes no network connections.
- If you would rather not trust the download at all, you can build Imagory yourself from the source code. The steps are in the repository on GitHub.

If you are still unsure, [the FAQ](/docs/faq) explains what the app does and does not do.
