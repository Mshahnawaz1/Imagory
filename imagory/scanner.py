"""Scan pipeline: walk a source, diff it against the database, process, apply, record.

The coordinator (:class:`Scanner`) is the only database writer during a scan. Worker
processes read files and write thumbnails, but never touch the database. Cancel and resume
need no saved state: every finished file is committed, and a rescan skips it.
"""

from __future__ import annotations

import json
import logging
import multiprocessing
import os
import sqlite3
import threading
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Mapping
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING

from imagory import db, paths
from imagory.media import GALLERY_EXTENSIONS, VIDEO_EXTENSIONS
from imagory.thumbs import FileJob, FileResult, fold_path, process_batch

if TYPE_CHECKING:
    from imagory.takeout import Sidecar

log = logging.getLogger(__name__)

SKIPPED_DIR_NAMES = frozenset({"system volume information"})
COMMIT_BATCH = 200
WORKER_BATCH = 16
VIDEO_SCAN_UPDATE_INTERVAL = 0.5
VIDEO_PROBE_WORKERS = 2


# --- walk -------------------------------------------------------------------------------


@dataclass(frozen=True)
class WalkedFile:
    relative_path: str
    size: int
    modified_time: int


@dataclass
class WalkResult:
    files: list[WalkedFile] = field(default_factory=list)
    skipped_by_ext: Counter[str] = field(default_factory=Counter)
    complete: bool = True
    # Folder (relative, "" for the root) -> JSON file names in it. Filled only when the
    # caller asks for it (Takeout sources need the sidecar names).
    json_names: dict[str, list[str]] = field(default_factory=dict)
    found_by_ext: Counter[str] = field(default_factory=Counter)


def is_skipped_dir(name: str) -> bool:
    return name.startswith((".", "$")) or name.casefold() in SKIPPED_DIR_NAMES


def extension_of(name: str) -> str:
    ext = os.path.splitext(name)[1].lower()
    return ext or "(none)"


def _same_path(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def walk_source(
    root: Path | str,
    exclude: Path | str | None = None,
    cancelled: Callable[[], bool] = lambda: False,
    *,
    skip_dir: Callable[[str], bool] | None = None,
    collect_json: bool = False,
    extensions: Collection[str] = GALLERY_EXTENSIONS,
) -> WalkResult:
    """List supported media under ``root`` without opening any of the files.

    Symlinks and junctions are never followed, hidden and system folders are skipped,
    and ``exclude`` (the library folder) is skipped if it lies inside the source.
    Files named with Imagory's trash prefix are skipped as well.
    ``skip_dir(relative_dir)`` skips further folders (Takeout's Trash). ``collect_json``
    records the JSON file names of each folder in ``json_names``.
    """
    result = WalkResult()
    exclude_str = str(exclude) if exclude is not None else None
    stack: list[tuple[str, str]] = [(str(root), "")]
    while stack:
        if cancelled():
            result.complete = False
            return result
        dir_path, rel_dir = stack.pop()
        try:
            with os.scandir(dir_path) as entries:
                # Sorted, so every filesystem walks in the same order: when copies of a photo
                # disagree (a person's case, a caption), the first one seen wins (PRD §6.3).
                children = sorted(entries, key=lambda e: (e.name.casefold(), e.name))
        except OSError as exc:
            if not rel_dir:
                raise  # A failed root read must not mark every indexed file missing.
            log.warning("Cannot read folder %s: %s", dir_path, exc)
            continue
        subdirs: list[tuple[str, str]] = []
        for entry in children:
            rel = f"{rel_dir}/{entry.name}" if rel_dir else entry.name
            try:
                if entry.is_symlink() or entry.is_junction():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if is_skipped_dir(entry.name):
                        continue
                    if exclude_str is not None and _same_path(entry.path, exclude_str):
                        continue
                    if skip_dir is not None and skip_dir(rel):
                        continue
                    subdirs.append((entry.path, rel))
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
                if entry.name.casefold().startswith(paths.TRASH_PREFIX):
                    continue
                ext = extension_of(entry.name)
                if collect_json and ext == ".json":
                    result.json_names.setdefault(rel_dir, []).append(entry.name)
                if ext not in extensions:
                    result.skipped_by_ext[ext] += 1
                    continue
                st = entry.stat(follow_symlinks=False)
            except OSError as exc:
                log.warning("Cannot stat %s: %s", entry.path, exc)
                continue
            result.files.append(WalkedFile(rel, st.st_size, st.st_mtime_ns))
            result.found_by_ext[ext] += 1
        # Reverse so folders are visited in on-disk order when popped from the stack.
        stack.extend(reversed(subdirs))
    return result


# --- diff -------------------------------------------------------------------------------


@dataclass
class Diff:
    new: list[WalkedFile] = field(default_factory=list)
    changed: list[tuple[int, WalkedFile]] = field(default_factory=list)
    unchanged: int = 0
    reappeared: list[int] = field(default_factory=list)  # unchanged files back from missing
    case_renamed: list[tuple[int, str]] = field(default_factory=list)
    disappeared: list[int] = field(default_factory=list)  # ok files no longer on disk


def diff_files(walked: list[WalkedFile], existing: list[db.FileState]) -> Diff:
    """Compare a walk with the stored file rows. Paths match case-insensitively (NOCASE)."""
    by_path = {fold_path(f.relative_path): f for f in existing}
    seen: set[int] = set()
    new_paths: set[str] = set()
    result = Diff()
    for item in walked:
        folded = fold_path(item.relative_path)
        row = by_path.get(folded)
        if row is None:
            # Paths differing only in case cannot coexist on Windows; keep the first one.
            if folded in new_paths:
                log.warning("Skipping %s: another file differs only in case", item.relative_path)
                continue
            new_paths.add(folded)
            result.new.append(item)
            continue
        seen.add(row.id)
        if row.size != item.size or row.modified_time != item.modified_time:
            result.changed.append((row.id, item))
            continue
        result.unchanged += 1
        if row.status != "ok":
            result.reappeared.append(row.id)
        if row.relative_path != item.relative_path:
            result.case_renamed.append((row.id, item.relative_path))
    result.disappeared = [f.id for f in existing if f.id not in seen and f.status == "ok"]
    return result


# --- cleaned sources --------------------------------------------------------------------

# Settings key: the done cleanup runs whose metadata a cleaned source's file rows reflect.
_METADATA_RUNS_KEY = "cleaned_metadata_runs:{id}:{added_at}"


@dataclass(frozen=True)
class OutputMetadata:
    """A cleaned source's output database, as read at the start of a scan or recompute."""

    by_path: Mapping[str, db.OutputFileMeta]  # folded relative path -> metadata
    run_keys: frozenset[str]  # "<run id>@<finished_at>" of every done run
    available: bool  # False: the folder has no output database

    def confirmed(self, relative_path: str, content_hash: str | None) -> db.OutputFileMeta | None:
        """The stored metadata of a file, only if the output database has it at this path
        (ignoring ASCII case, like ``COLLATE NOCASE``) with the same contents. None means
        the file was added or changed after the cleanup: the plain-folder rules apply."""
        meta = self.by_path.get(fold_path(relative_path))
        if meta is None or content_hash is None or meta.content_hash != content_hash:
            return None
        return meta


NO_OUTPUT = OutputMetadata({}, frozenset(), False)


def load_output_metadata(root: Path) -> OutputMetadata:
    """What the cleanup output database inside ``root`` knows about its files and runs.
    Read on the coordinator (or the thread that recomputes); opened read only.

    A folder without ``.imagory/imagory.db`` gives :data:`NO_OUTPUT` (every file then
    follows the plain-folder rules) and logs a warning. A database that exists but can't be
    read raises :class:`db.OutputDatabaseError`, so nothing guessed is stored.
    """
    db_file = paths.cleanup_db_path(root)
    if not db_file.is_file():
        log.warning("Cleaned source %s has no %s; using the plain-folder rules", root, db_file)
        return NO_OUTPUT
    snapshot = db.read_output_database(db_file)
    return OutputMetadata(
        {fold_path(m.relative_path): m for m in snapshot.files},
        frozenset(f"{r.id}@{r.finished_at}" for r in snapshot.runs if r.status == "done"),
        True,
    )


def cleaned_date(file_id: int, meta: db.OutputFileMeta) -> db.RecomputedDate:
    """A confirmed file's stored date and location; the date may be None (undated)."""
    return db.RecomputedDate(
        file_id,
        meta.taken_at_local,  # None for an undated file: no mtime fallback (PRD §8.4)
        meta.taken_at_utc,
        meta.date_source,
        None,
        meta.latitude,
        meta.longitude,
    )


def metadata_runs_key(source: db.Source) -> str:
    # added_at too, so a source id reused after a removal never inherits the marker.
    return _METADATA_RUNS_KEY.format(id=source.id, added_at=source.added_at)


def recorded_metadata_runs(conn: sqlite3.Connection, source: db.Source) -> frozenset[str]:
    """The run keys whose metadata the source's file rows already reflect."""
    return frozenset(json.loads(db.get_setting(conn, metadata_runs_key(source)) or "[]"))


# --- coordinator ------------------------------------------------------------------------


@dataclass(frozen=True)
class Progress:
    phase: str  # 'walking' | 'processing' | 'done'
    found: int = 0
    processed: int = 0
    to_process: int = 0


@dataclass
class ScanSummary:
    status: str  # 'completed' | 'cancelled' | 'failed'
    counts: db.ScanCounts
    run_id: int


ProgressCallback = Callable[[Progress], None]
AddedCallback = Callable[[list[db.GridPhoto]], None]


def default_workers() -> int:
    return max(1, (os.cpu_count() or 2) - 1)


class Scanner:
    """Runs one scan of one source. Construct and call :meth:`run` on the scan thread."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        source: db.Source,
        thumbs_root: Path,  # the library's thumbnail cache, shared by all sources
        library_root: Path | None = None,
        *,
        workers: int | None = None,
        commit_batch: int = COMMIT_BATCH,
        worker_batch: int = WORKER_BATCH,
        progress: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
        on_added: AddedCallback | None = None,
        extensions: Collection[str] = GALLERY_EXTENSIONS,
    ) -> None:
        self.conn = conn
        self.source = source
        self.thumbs_root = thumbs_root
        self.library_root = library_root
        self.workers = workers or default_workers()
        self.commit_batch = commit_batch
        self.worker_batch = worker_batch
        self._progress = progress or (lambda p: None)
        self._cancel = cancel_event or threading.Event()
        self._on_added = on_added
        self._extensions = extensions
        # Takeout: image path -> sidecar path (both relative to the source), and the
        # sidecars read for files being processed (location is applied when storing).
        self._sidecar_of: dict[str, str] = {}
        self._sidecar_data: dict[str, Sidecar] = {}
        # Cleaned source: what its output database knows (read once per scan).
        self._output = NO_OUTPUT

    def cancel(self) -> None:
        """Stop queueing new work; in-flight results are still committed."""
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def run(self) -> ScanSummary:
        started = db.utc_now()
        run_id = db.start_scan_run(self.conn, self.source.id, started)
        counts = db.ScanCounts()
        status = "failed"
        try:
            status = self._run(counts, started)
        except Exception:
            log.exception("Scan of %s failed", self.source.root_path)
            raise
        finally:
            db.finish_scan_run(self.conn, run_id, self.source.id, status, counts)
            log.info(
                "Scan %s of %s: found=%d added=%d updated=%d moved=%d unchanged=%d "
                "missing=%d errors=%d skipped=%s",
                status,
                self.source.root_path,
                counts.found,
                counts.added,
                counts.updated,
                counts.moved,
                counts.unchanged,
                counts.missing,
                counts.errors,
                counts.skipped_by_ext,
            )
            self._progress(Progress("done", counts.found))
        return ScanSummary(status, counts, run_id)

    def _run(self, counts: db.ScanCounts, started: str) -> str:
        root = Path(self.source.root_path)
        if not root.is_dir():
            raise FileNotFoundError(f"Source folder not found: {root}")
        self._progress(Progress("walking"))
        from imagory import takeout  # takeout imports this module, so import it late

        is_takeout = self.source.type == "takeout"
        walk = walk_source(
            root,
            self.library_root,
            lambda: self.cancelled,
            skip_dir=takeout.is_trash_dir if is_takeout else None,
            collect_json=is_takeout,
            extensions=self._extensions,
        )
        counts.found = len(walk.files)
        counts.found_by_ext = dict(walk.found_by_ext)
        counts.skipped_by_ext = dict(sorted(walk.skipped_by_ext.items()))
        if not walk.complete:
            return "cancelled"

        if is_takeout:
            self._match_sidecars(root, walk)
        diff = diff_files(walk.files, db.load_file_states(self.conn, self.source.id))
        counts.unchanged = diff.unchanged
        counts.missing = len(diff.disappeared)
        # The walk is complete, so missing files are known before any processing; recording
        # them now keeps the result correct even if processing is cancelled.
        with db.transaction(self.conn):
            db.mark_missing(self.conn, diff.disappeared)
            db.mark_ok(self.conn, diff.reappeared)
            db.update_relative_paths(self.conn, diff.case_renamed)
            db.touch_seen(self.conn, self.source.id, started)

        jobs: list[tuple[int | None, WalkedFile]] = [(None, f) for f in diff.new]
        jobs.extend(diff.changed)
        cleaned = self.source.type == "cleaned"
        if cleaned:
            self._output = load_output_metadata(root)
            seen_runs = recorded_metadata_runs(self.conn, self.source)
            if self._output.run_keys - seen_runs:
                # A later cleanup run may know more about files that didn't change on disk.
                self._refresh_unchanged(walk.files, diff)
        if jobs:
            self._process(jobs, counts, found=counts.found, disappeared=set(diff.disappeared))
        if self.cancelled:
            return "cancelled"
        if cleaned and self._output.available and self._output.run_keys != seen_runs:
            # Only now: an interrupted scan refreshes again next time.
            db.set_setting(
                self.conn, metadata_runs_key(self.source), json.dumps(sorted(self._output.run_keys))
            )
        return "completed"

    def _refresh_unchanged(self, walked: list[WalkedFile], diff: Diff) -> None:
        """Reapply the output database's metadata (date, location, people, caption,
        favourite, upload time) to the unchanged files it confirms, in batched transactions.
        New and changed files get it when they are processed."""
        on_disk = {fold_path(f.relative_path) for f in walked}
        on_disk -= {fold_path(f.relative_path) for f in diff.new}
        on_disk -= {fold_path(f.relative_path) for _, f in diff.changed}
        targets = [
            (row, meta)
            for row in db.date_inputs(self.conn, self.source.id)
            if fold_path(row.relative_path) in on_disk
            and (meta := self._output.confirmed(row.relative_path, row.content_hash)) is not None
        ]
        for start in range(0, len(targets), self.commit_batch):
            if self.cancelled:
                return
            batch = targets[start : start + self.commit_batch]
            with db.transaction(self.conn):
                db.apply_recomputed_dates(
                    self.conn, self.source.id, [cleaned_date(row.id, m) for row, m in batch]
                )
                for row, m in batch:
                    db.set_photo_takeout_metadata(
                        self.conn, row.id, m.people, m.description, m.favorite, m.uploaded_at_utc
                    )
        log.info("Cleaned source %d: metadata refreshed for %d files", self.source.id, len(targets))

    def _match_sidecars(self, root: Path, walk: WalkResult) -> None:
        """Match each media file in a Takeout source to its sidecar, folder by folder, and log the
        matching report (PRD §8.3). Only names are used here; titles are read on demand."""
        from imagory import takeout

        by_dir: dict[str, list[str]] = {}
        for f in walk.files:
            rel_dir, _, name = f.relative_path.rpartition("/")
            by_dir.setdefault(rel_dir, []).append(name)
        report = takeout.MatchReport()
        self._sidecar_of = {}
        for rel_dir in sorted(set(by_dir) | set(walk.json_names)):
            if self.cancelled:
                return
            folder = root.joinpath(*rel_dir.split("/")) if rel_dir else root
            names = by_dir.get(rel_dir, []) + walk.json_names.get(rel_dir, [])
            result = takeout.match_folder(folder, names, extensions=self._extensions)
            report.add(rel_dir, result)
            prefix = f"{rel_dir}/" if rel_dir else ""
            for image, sidecar in result.matches.items():
                if sidecar is not None:
                    self._sidecar_of[prefix + image] = prefix + sidecar
        takeout.log_match_report(report, log)

    def _make_job(self, f: WalkedFile) -> FileJob:
        """The worker job for a file; for Takeout, reads its sidecar for the taken time."""
        from imagory import takeout

        timestamp = None
        sidecar_path = self._sidecar_of.get(f.relative_path)
        if sidecar_path is not None:
            path = Path(self.source.root_path).joinpath(*sidecar_path.split("/"))
            sidecar = takeout.read_sidecar(path)
            if sidecar is not None:
                self._sidecar_data[f.relative_path] = sidecar
                timestamp = sidecar.taken_timestamp
        return FileJob(f.relative_path, f.size, f.modified_time, timestamp)

    def _process(
        self,
        jobs: list[tuple[int | None, WalkedFile]],
        counts: db.ScanCounts,
        found: int,
        disappeared: set[int],
    ) -> None:
        file_ids = {item.relative_path: fid for fid, item in jobs}
        total = len(jobs)
        processed = 0
        pending: list[FileResult] = []
        self._progress(Progress("processing", found, 0, total))

        def flush() -> None:
            if not pending:
                return
            now = db.utc_now()
            good = [r for r in pending if not r.error]
            # Another file of a photo the grid already shows must not be reported to it again.
            visible = db.visible_photo_ids(self.conn, (r.content_hash for r in good))
            outcomes: list[tuple[str, int]] = []
            with db.transaction(self.conn):
                for res in good:
                    outcomes.append(self._apply(res, file_ids[res.relative_path], now))
            for res in pending:
                if res.error:
                    counts.errors += 1
                    log.warning("Unreadable file %s: %s", res.relative_path, res.error)
            for outcome, fid in outcomes:
                if outcome == "added":
                    counts.added += 1
                elif outcome == "moved":
                    counts.moved += 1
                    if fid in disappeared:
                        counts.missing -= 1  # counted as missing by this scan's diff
                else:
                    counts.updated += 1
            pending.clear()
            shown = [fid for outcome, fid in outcomes if outcome != "updated"]
            if self._on_added is not None and shown:
                # Committed, so the grid can show these while the scan carries on.
                rows = db.grid_photos_for_files(self.conn, shown)
                rows = [p for p in rows if p.photo_id not in visible]
                if rows:
                    self._on_added(rows)

        photos, videos = [], []
        for _, file in jobs:
            (videos if extension_of(file.relative_path) in VIDEO_EXTENSIONS else photos).append(
                file
            )
        video_workers = min(self.workers, VIDEO_PROBE_WORKERS)
        batches = (
            (True, ([self._make_job(file)] for file in videos), video_workers),
            (False, self._batches(photos), self.workers * 2),
        )
        publish_during_video_scan = self._on_added is not None and bool(videos)
        next_update = 0.0
        context = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(
            max_workers=self.workers if photos else video_workers, mp_context=context
        ) as pool:
            in_flight: dict[Future[list[FileResult]], bool] = {}
            root = str(self.source.root_path)
            thumbs_root = str(self.thumbs_root)
            # A cleaned source's dates come from its output database, applied when storing;
            # workers compute the plain-folder date as the fallback (PRD §8.10).
            source_type = "plain" if self.source.type == "cleaned" else self.source.type
            try:
                while True:
                    for is_video, queue, limit in batches:
                        active = sum(kind == is_video for kind in in_flight.values())
                        while not self.cancelled and active < limit:
                            batch = next(queue, None)
                            if batch is None:
                                break
                            future = pool.submit(
                                process_batch, root, thumbs_root, batch, source_type
                            )
                            in_flight[future] = is_video
                            active += 1
                    if not in_flight:
                        break
                    done, _ = wait(in_flight, return_when=FIRST_COMPLETED)
                    for fut in done:
                        del in_flight[fut]
                        results = fut.result()
                        pending.extend(results)
                        processed += len(results)
                    now = monotonic()
                    if len(pending) >= self.commit_batch or (
                        publish_during_video_scan and now >= next_update
                    ):
                        flush()
                        next_update = now + VIDEO_SCAN_UPDATE_INTERVAL
                    self._progress(Progress("processing", found, processed, total))
            finally:
                # Whatever finished is kept, even if the scan stops on an unexpected error.
                flush()

    def _apply(self, res: FileResult, file_id: int | None, now: str) -> tuple[str, int]:
        """Store one processed file: ('added' | 'updated' | 'moved', file id).

        A new file whose hash matches a missing file of this source is a move: the old
        row is re-pointed, keeping its id and first-seen date (PRD §8.2).
        """
        meta = self._output.confirmed(res.relative_path, res.content_hash)
        taken_at_local, taken_at_utc, date_source = (
            (meta.taken_at_local, meta.taken_at_utc, meta.date_source)
            if meta is not None
            else (res.taken_at_local, res.taken_at_utc, res.date_source)
        )
        record = db.FileRecord(
            res.relative_path,
            res.size,
            res.modified_time,
            res.width,
            res.height,
            res.format,
            taken_at_local,  # None for an undated cleaned file (no mtime fallback)
            date_source,
            content_hash=res.content_hash,
            taken_at_utc=taken_at_utc,
            exif_taken_at=res.exif_taken_at,
            exif_offset=res.exif_offset,
            sidecar_relative_path=self._sidecar_of.get(res.relative_path),
        )
        sidecar = self._sidecar_data.pop(res.relative_path, None)
        if file_id is not None:
            db.update_file(self.conn, file_id, record, now)
            outcome, stored = "updated", file_id
        else:
            moved = db.find_moved_file(self.conn, self.source.id, res.content_hash)
            if moved is not None:
                db.update_file(self.conn, moved, record, now)
                outcome, stored = "moved", moved
            else:
                outcome, stored = "added", db.insert_file(self.conn, self.source.id, record, now)
        db.fill_photo_camera(self.conn, stored, res.camera)  # EXIF, for every source type
        if sidecar is not None:
            db.set_photo_location(self.conn, stored, sidecar.latitude, sidecar.longitude)
            db.set_photo_takeout_metadata(
                self.conn,
                stored,
                sidecar.people,
                sidecar.description,
                sidecar.favorite,
                sidecar.uploaded_utc,
            )
        if meta is not None:
            db.set_photo_location(self.conn, stored, meta.latitude, meta.longitude)
            db.set_photo_takeout_metadata(
                self.conn,
                stored,
                meta.people,
                meta.description,
                meta.favorite,
                meta.uploaded_at_utc,
            )
        elif self.source.type != "takeout":
            # A Takeout source uses only its sidecars' geoData (PRD §16), so a location
            # removed in Google Photos does not come back from the file's EXIF.
            db.fill_photo_location(self.conn, stored, res.latitude, res.longitude)
        return outcome, stored

    def _batches(self, files: list[WalkedFile]) -> Iterator[list[FileJob]]:
        batch: list[FileJob] = []
        for file in files:
            if len(batch) >= self.worker_batch:
                yield batch
                batch = []
            batch.append(self._make_job(file))
        if batch:
            yield batch
