# Imagory

Imagory is an offline photo and video browser over folders the user already has, including Google Takeout exports. It reads original files without changing them.

## Library and sources

**Library**:
Everything Imagory knows about the user's photos: the database, thumbnails, logs and Takeout cleanup outputs, kept in the Data folder. It is never inside a photo folder.
_Avoid_: Catalogue, app data

**Data folder**:
The one folder the user chooses on first run to hold the Library. App data keeps only a pointer to it (`config.json`).
_Avoid_: Library folder, app data

**Source**:
A folder the user added to the Library. Each Source has a type: plain, takeout or cleaned.
_Avoid_: Root, folder, location

**Plain source**:
A Source of ordinary photo folders, dated from EXIF, the filename or the file's modified time.

**Takeout source**:
A Source holding an extracted Google Takeout export, whose Sidecars supply dates, people and other metadata.
_Avoid_: Google source, export

**Cleaned source**:
A Source that is the Output of a Cleanup. Its metadata comes from the Output's own database. A user never picks this type.

**Scan**:
One pass over a Source that brings the Library up to date with what is on disk.
_Avoid_: Index, import, sync

## Photos, videos, and files

**File**:
One image or video file on disk inside a Source, recorded by its path relative to the Source.
_Avoid_: Copy, item, image

**Photo**:
One unique image, identified by its content hash. A Photo has one or more Files, possibly in different Sources.
_Avoid_: Picture, image, item

**Video**:
One unique clip, identified by its content hash. A Video has one or more Files, possibly in different Sources.

**Primary file**:
The File shown for a Photo or Video. Imagory uses the first available File in Source-added order, then by first-seen date.
_Avoid_: Primary copy, main file

**Duplicate**:
A Photo or Video with more than one File. Its extra Files are hidden, never deleted.

**Missing**:
A File no longer found on disk in its Source. A Photo is missing only when all of its Files are missing.
_Avoid_: Deleted, gone

**Taken date**:
The single best date of a File or Photo, together with its date source: Takeout JSON, EXIF, filename or modified time.
_Avoid_: Timestamp, created date

## Takeout

**Takeout export**:
The folder tree Google Takeout produces for Google Photos, with a Sidecar next to most images.
_Avoid_: Takeout zip (zips are out of scope)

**Sidecar**:
The JSON file Google Takeout writes next to an image or video, holding its metadata.
_Avoid_: JSON, metadata file

**Edited file**:
A File such as `IMG_1234-edited.jpg` that has no Sidecar of its own and uses the original's. It is a separate Photo.
_Avoid_: Edited copy

## Organising

**Album**:
A named set of Photos and Videos. It references each unique item so moves and renames preserve membership.

**Person**:
Someone attached to Photos: from a name in Takeout Sidecars, added by the user, or through their Faces. A Photo has the union of the people on all its Files. The user can rename, merge, hide and delete people; a renamed or merged Takeout name keeps finding its Person.
_Avoid_: tag (and Face, which is one appearance, not the Person)

**Takeout name**:
A person's name exactly as a Takeout Sidecar gives it for a Photo. Never edited, so the user's people edits can be reset to it.

## Faces (V2)

**Extension**:
The optional face recognition program the user installs from a file into the data folder. Imagory works fully without it; uninstalling it keeps face data and names.

**Face model**:
One face detector and one recognizer used together, with its own thresholds. Faces found by different Face models are never compared.

**Face**:
One person's face found in a Photo by a Face model: where it is, and a fingerprint used to compare it with other Faces. A Face may belong to a Person, confirmed by the user or joined automatically.

**Face group**:
Faces with no Person yet that look like the same someone. The user names a Face group to make or join a Person, or hides it.

**Face run**:
One pass of the Extension over the Photos it hasn't looked at yet, followed by grouping their Faces. It can be paused and resumed at any time.

## Takeout cleanup

**Cleanup**:
Making a deduplicated, metadata-preserving copy of a Takeout export in a folder the user picks. The originals are never touched.
_Avoid_: Clean, tidy, export

**Cleanup run**:
One Cleanup of one input folder, which can be resumed until it is finished.

**Output**:
The folder a Cleanup writes to, holding one File per unique Photo in `YYYY/MM` folders, plus its own database and `metadata.json`.
_Avoid_: Destination, target, export folder

**Copy**:
Writing one File from the Takeout export into the Output during a Cleanup. This is the only meaning of "copy".
_Avoid_: Using "copy" for one of a Photo's Files (say File)

**Origin**:
Where a kept File in the Output came from in the Takeout export, including every Duplicate it replaced.

**Extra file**:
A file a Cleanup keeps in the Output but that isn't a Photo: an unreadable image, a non-image file, or an unused Sidecar.
