# Video playback in the gallery preview

Videos from Google Takeout should appear beside photos in the existing gallery and play offline in the same preview window. Existing libraries should pick them up on a normal rescan. Imagory reads media from its original location and stores generated thumbnails only in its library cache.

This is a medium-sized change across indexing, preview, and Windows packaging. The gallery, file identities, and viewer window can be reused. Decoder behavior in the packaged Windows app is the main uncertainty. This expands the video scope currently documented in the [PRD](../../PRD.md).

## Proposed behavior

- Show a representative frame and play badge for each video. Use a video placeholder when a frame is unavailable. Keep the grid still during browsing.
- Open videos with double-click or Enter, as for photos. Start paused and provide play/pause, a seek bar for seekable streams, and mute or volume for clips with audio. Keep Previous, Next, and Esc working across mixed photo and video results. Stop playback and release the file when moving to another item or closing the viewer.
- Show static WebP through the image viewer and animate multi-frame WebP in the preview. Keep its first frame as the grid thumbnail.
- Give separately exported Live Photo and Motion Photo clips their own tiles for the first release. Paired playback from the photo tile is a follow-up option.
- If playback fails, keep navigation available, show a readable error, and let the user reveal the original file.

## Implementation checklist

1. **Verify the decoder and Windows build first.**
   - [ ] Inventory skipped extensions from a representative Takeout scan. Use MP4, MOV, and standalone `.hevc` as the initial video cases. Verify H.264 and HEVC in MP4/MOV as separate cases, and add formats from the inventory once verified. Test static and animated WebP separately.
   - [x] Use Qt Multimedia's FFmpeg backend for playback and frame extraction. A scan worker creates a `QCoreApplication` only when it encounters a video. It captures a frame with `QVideoSink` and bounds the wait for a preview.
   - [ ] Add the required PySide6 multimedia dependency, adjust `imagory.spec`, and verify plugins, runtime libraries, and license notices in the offline Windows build. Record actual format coverage and whether raw HEVC supports duration and seeking. The generated Takeout fixture contains synthetic MP4 and MOV files suitable for indexing tests. Use genuine, short samples for decoding and playback.

2. **Index media and reuse existing library behavior.**
   - [x] Separate gallery and cleanup extension sets. Include supported media in folder scans, including direct Takeout and cleaned sources. Preserve cleanup copy, sidecar, and duplicate behavior so a normal rescan can add newly supported media to the gallery.
   - [x] Stream the existing content hash algorithm, probe readable media, and generate a bounded, correctly oriented frame thumbnail in the existing cache. Use a placeholder when a frame is unavailable and regenerate thumbnails on demand. Report corrupt files and continue the scan.
   - [x] Use `VIDEO` in the existing format field. Reuse `files` and `photos` records, exact duplicate handling, sorting, and album membership. Exclude video rows from face detection and its eligibility counts.
   - [x] Reuse Takeout sidecar matching and cleaned-source metadata. Direct Takeout videos use sidecar dates, recognized filename dates, then **Unknown date**. Ordinary folder videos use the filename date or modified time.

3. **Add playback to the existing viewer.**
   - [x] Route still images, animated WebP, and video to their respective rendering paths inside the same viewer. Show playback controls as appropriate and resolve only local source paths.
   - [x] Stop and clear playback on navigation, close, or source removal. Ignore stale load results after rapid navigation between media. Handle missing files, invalid media, and unsupported codecs without blocking the viewer.

4. **Verify and document the feature.**
   - [x] Test indexing and rescanning, mixed galleries and albums, Takeout sidecar dates, cleaned sources, thumbnail regeneration, corrupt files, and face-scan exclusion. Verify originals remain untouched and cleanup still preserves videos and metadata.
   - [ ] Test the packaged app on real Windows with decoding, audio, seeking, rotated phone clips, rapid navigation, and closing while playback is active. Include a long clip to check scan memory use and responsiveness.
   - [x] Update `README.md` and `PRD.md`, including the decisions log, with rescan instructions and playback limits.

## Verification so far

The Linux development build played and sought through generated H.264 and HEVC samples in MP4 and MOV containers. A raw `.hevc` sample played without seeking. The thumbnail kept the rotation of a portrait MOV. The Linux PyInstaller build started and includes the FFmpeg backend and WebP plugin.

The full test suite passed on Linux with 1,301 passing tests and one skip. Ruff lint and format checks passed.

The scanner recognizes every extension on Google's published list of Google Photos video backup formats, plus raw HEVC and other common local formats. Playback still depends on the stream's codec. [Google Photos file types](https://support.google.com/photos/answer/6193313)

Real Windows package playback, audio output on a desktop, and the extension inventory from a representative Takeout are pending.
