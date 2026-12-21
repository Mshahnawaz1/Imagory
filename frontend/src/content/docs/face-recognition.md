---
title: Face recognition
seoTitle: "Face recognition in Imagory: offline, optional"
description: Find and name the people in your photos with Imagory's optional face recognition extension. It runs on your computer only and nothing is uploaded.
group: Using Imagory
order: 4
---

Face recognition is an **optional extension** for Imagory 1.0.0 that you download separately. It finds the faces in your photos and groups the ones that look alike, so you can give each group a name. Imagory works fully without it.

Everything happens on your computer. No photo, face or name ever leaves it, and Imagory still makes no network connections.

## Before you start

- The extension is a separate download of about 90 MB. Imagory does not download it for you.
- It works on Windows and Linux, like Imagory itself.
- Finding faces takes time: hours for a big library. You can keep using Imagory while it works, and pause at any time.
- Face recognition reads your photos in place and stores its results in the Imagory data folder.

## Install it

1. Open the [Imagory releases page](https://github.com/Mshahnawaz1/Imagory/releases) and download the face recognition file for your system (a `.zip` on Windows, a `.tar.gz` on Linux). Download it only from this page. The page also has a `SHA256SUMS` file.
2. In Imagory, choose **Settings › Face recognition**. Its **Open download page** button takes you to the same page.
3. Click **Install extension from file…** and pick the file you downloaded.
4. Imagory checks the file and shows its version, its models and its checksum. If you like, compare the checksum with the one on the releases page. Click **Yes** to install.

If the file is damaged or made for another system, Imagory says so and installs nothing.

In the same dialog, **Verify** checks that every installed file is as it was. **Uninstall** removes only the extension program. Your face data and the names you gave stay, and you can still browse them.

## Find faces

1. In **Settings › Face recognition**, pick a **Source**, then click **Find faces**. Imagory looks at one source at a time, so pick another source and run again to cover it.
2. Imagory shows how many photos of that source it will look at and about how long that may take. The bottom of the sidebar shows progress, and the button changes to **Pause**.
3. Click **Pause** to stop, then **Resume** to carry on from the last saved batch. Imagory retries any unfinished photos, including after you close and reopen the app.
4. When all of the source's photos are done, Imagory sorts the faces of the whole library into groups. This takes a short while.

Some things to know:

- **Low impact** uses half of your processor, so the computer stays responsive. It takes longer, and it applies from the next run.
- **Scanning** a source pauses finding faces, then lets it carry on when the scan has finished. A **Takeout cleanup** needs finding faces to be paused first, and Imagory tells you so.
- Imagory never finds faces by itself. After a scan adds photos, click **Find faces** again for that source.
- A photo that can't be read is counted and skipped. **Retry failed** tries those of the chosen source again.

## Name the people

Open **People** in the sidebar, then the **Unnamed groups** tab. Each round tile is a group of faces that look alike, largest groups first. The number is how many faces it holds.

- **Name a group:** type a name in the box under it and press Enter. A new name makes a new person. A name that already exists asks if you want to join the group to that person.
- **Name several groups at once:** Ctrl-click the groups, then click **Name these…**.
- **Not a person / Hide:** use the tile's menu (the three dots) for strangers in the background, statues or posters. Hidden groups wait under **Hidden groups**, where you can **Unhide** them.
- **Other faces:** very small groups wait in this list, so the page stays easy to read.

Naming a group confirms every face in it. The people you name are the same people as everywhere else in Imagory, so the grid, search and filters find them.

### Names from Google Takeout

If most of a group's photos carry the same name from your Takeout export, its tile asks **Is this Ana?** with **Yes** and **No**. Yes joins the group to Ana. No remembers your answer, so Imagory does not ask again. Nothing is named without you.

## Check a person's faces

Click a person to see their photos. A **Faces** section above the photos, closed at first, shows the faces linked to them. Faces that Imagory joined on its own have a small mark. The ones you confirmed do not.

**Tip:** confirm about 15 faces of each person you care about; a line in that section shows how many you have. Imagory compares new faces with the ones you confirmed, so with only a few it adds far fewer on its own. Naming a group confirms all its faces, and **Review suggestions** is a quick way to add more. After that, click **Re-group** so Imagory looks again.

- **Wrong face:** select it in the Faces section and click **Not Ana**. The face leaves Ana and is not put back.
- **Review suggestions** uses the faces you’ve confirmed for this person. Each matching unnamed group shows one preview and a face count. Click once for Yes to add the whole group, again for No, and a third time to skip. Similar faces that haven’t been grouped appear individually. Click **Done** to save your answers. This needs the extension installed and finding faces finished.
- **Cover picture:** select a face in the Faces section, then click **Use as cover**, or choose **Choose cover face…** in the person's **⋯** menu.

## Faces in the viewer

Open a photo and press **F**, or click the **Faces** button, to draw a box around each face. The button shows only for photos that have faces. Click a box for its menu:

- **Name this face…**
- **Not Ana** (when the face has a person)
- **Hide this face**

## Re-group and delete

- **Re-group** (in **Settings › Face recognition**, after the first run) sorts the faces already found across your library, including after you merge people from different sources. Faces you confirmed keep their names.
- **Delete all face data…** removes every face Imagory found and the small face pictures it made. Your photos stay, and so do people that came from Takeout or that you added yourself. People found only through faces are deleted too, and the confirmation lists their names first.

## Privacy and safety

- **Nothing is uploaded.** Imagory only opens the releases page in your browser when you click **Open download page**.
- **Face data stays in your library folder,** inside `imagory.db`, with a cache of small face pictures in `thumbs`. A [backup of the library folder](/docs/backup-imagory-library) includes it.
- **Your photos are never changed.**
- **The extension is not code-signed,** like Imagory. Windows or your antivirus may warn about it. See [Windows warnings](/docs/windows-warnings).

Face recognition works best on faces that look at the camera. It is weaker on small faces, children and old photos, so expect to correct some groups.
