"""Scanning from the main window: starting, progress, cancelling, and the summary.

A face run never runs beside a scan: a scan pauses it, waits for it to stop, and hands it
back afterwards to resume."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imagory import db
from imagory.media import VIDEO_EXTENSIONS
from imagory.scanner import Progress, ScanSummary
from imagory.ui.dialogs import ResultSection, open_result_dialog
from imagory.ui.scan_thread import ScanThread, SourceScanResult

if TYPE_CHECKING:
    from imagory.ui.main_window.window import MainWindow


def _extension_counts(label: str, counts: dict[str, int]) -> str:
    total = sum(counts.values())
    detail = ", ".join(f"{ext} {n:,}" for ext, n in sorted(counts.items()))
    return f"{label}: {total:,} ({detail})" if detail else f"{label}: {total:,}"


def _summary_fields(summary: ScanSummary) -> tuple[str, tuple[tuple[str, str], ...], str]:
    c = summary.counts
    photos, videos = {}, {}
    for ext, count in c.found_by_ext.items():
        (videos if ext in VIDEO_EXTENSIONS else photos)[ext] = count
    found_detail = f"{_extension_counts('Photos', photos)} · {_extension_counts('Videos', videos)}"
    counts = tuple(
        (label, f"{count:,}")
        for label, count in (
            ("Added", c.added),
            ("Updated", c.updated),
            ("Moved", c.moved),
            ("Unchanged", c.unchanged),
            ("Missing", c.missing),
            ("Errors (unreadable files)", c.errors),
        )
    )
    skipped = _extension_counts("Skipped (not supported)", c.skipped_by_ext or {})
    return f"Found: {c.found:,} · {found_detail}", counts, skipped


def summary_text(summary: ScanSummary) -> str:
    found, counts, skipped = _summary_fields(summary)
    return "\n".join((found, *(f"{label}: {count}" for label, count in counts), skipped))


def result_sections(results: list[SourceScanResult]) -> list[ResultSection]:
    """Keep each source's counts and recovery instructions together."""
    sections = []
    for result in results:
        if result.summary is None:
            body = f"Not scanned: {result.error}"
            if result.error and result.error.startswith("Folder not found"):
                body += (
                    "\nIf the drive letter changed or the folder moved, "
                    "use Relocate… on the Sources page."
                )
            sections.append(ResultSection(result.source.label, body))
        else:
            found, counts, skipped = _summary_fields(result.summary)
            status = "\nScan cancelled." if result.summary.status == "cancelled" else ""
            sections.append(
                ResultSection(result.source.label, f"{found}\n{skipped}{status}", counts)
            )
    return sections


def results_text(results: list[SourceScanResult]) -> str:
    parts = []
    for result in results:
        if result.summary is None:
            body = result_sections([result])[0].details
        else:
            body = summary_text(result.summary)
            if result.summary.status == "cancelled":
                body += "\n(cancelled)"
        parts.append(body if len(results) == 1 else f"{result.source.label}\n{body}")
    return "\n\n".join(parts)


class ScanController:
    """Runs one scan thread at a time over the chosen sources."""

    def __init__(self, window: MainWindow) -> None:
        self.window = window
        self.thread: ScanThread | None = None
        self._source_label = ""
        self._source_id: int | None = None  # the source being scanned
        self._quiet = False  # someone else reports the result (the cleanup wizard)
        self.waiting = False  # for the face run to pause before starting

    def stop(self) -> None:
        """Cancel a running scan and wait for it (the window is closing)."""
        if self.thread is not None:
            self.window.activity.update("scan", detail="Stopping scan…")
            self.thread.cancel()
            self.thread.wait()  # in-flight results are committed before it exits

    def rescan(self) -> None:
        self.rescan_sources(self.window.sources)

    def rescan_sources(self, to_scan: list[db.Source]) -> None:
        if to_scan and not self.window.busy:
            self.start(to_scan)

    def start(self, to_scan: list[db.Source], *, quiet: bool = False) -> None:
        """Scan ``to_scan`` on a thread. ``quiet`` skips the summary box when the scan
        succeeds or is cancelled; problems are still shown."""
        assert to_scan and self.thread is None
        if self.window.faces.running:
            self.waiting = True
            self.window.faces.pause_for_scan(lambda: self._start_now(to_scan, quiet))
            self.window.activity.start(
                "scan",
                "Waiting to scan",
                "Waiting for face finding to pause…",
                summary=self.window.show_sources,
            )
            self.window.update_actions()
            self.window.scan_state_changed.emit()
            return
        self._start_now(to_scan, quiet)

    def _start_now(self, to_scan: list[db.Source], quiet: bool) -> None:
        self.waiting = False
        self._quiet = quiet
        thread = ScanThread(
            self.window.db_file,
            to_scan,
            self.window.thumbs_root,
            self.window.library_root,
            self.window,
        )
        thread.source_started.connect(self._on_source_started)
        thread.progressed.connect(self._on_progress)
        thread.added.connect(self.window._on_scan_added)
        thread.succeeded.connect(self._on_succeeded)
        thread.finished.connect(self._on_thread_finished)
        self.thread = thread
        self._source_label = to_scan[0].label
        self.window.update_actions()
        self.window.scan_state_changed.emit()
        self.window.activity.start(
            "scan",
            "Scanning",
            f"Finding files in {self._source_label}…",
            cancel=self.cancel,
            cancel_tip="Cancel scan",
            summary=self.window.show_sources,
            context=self._source_label,
        )
        self.window.update_empty_text()
        thread.start()

    def cancel(self) -> None:
        if self.thread is not None:
            self.thread.cancel()
            self.window.activity.set_cancel_enabled("scan", False)
            self._show_progress("Cancelling scan…", "Stopping after the current files finish.")

    def _on_source_started(self, source: db.Source, position: int, total: int) -> None:
        self._source_label = (
            f"{source.label} ({position} of {total})" if total > 1 else source.label
        )
        self._source_id = source.id
        phase = (
            "Cancelling scan…" if self.thread and self.thread.cancel_requested else "Finding files…"
        )
        self._show_progress(phase)

    def _show_progress(self, phase: str, detail: str = "", done: int = 0, total: int = 0) -> None:
        self.window.sources_page.show_progress(self._source_id, done, total, phase=phase)
        self.window.activity.update(
            "scan",
            done,
            total,
            name=phase.rstrip("…"),
            detail=f"{self._source_label}\n{detail or phase}",
            context=self._source_label,
        )

    def _on_progress(self, progress: Progress) -> None:
        if self.thread is None or self.thread.cancel_requested:
            return
        if progress.phase == "walking":
            self._show_progress("Finding files…")
        elif progress.phase == "processing":
            self._show_progress(
                "Processing files…",
                f"Processing {progress.processed:,} of {progress.to_process:,} "
                f"new or changed files ({progress.found:,} found)",
                progress.processed,
                max(1, progress.to_process),
            )

    def _on_succeeded(self, results: list[SourceScanResult]) -> None:
        if self.window.closing:
            return
        for result in results:
            source_id = result.source.id
            sources_page = self.window.sources_page
            if result.summary is None:
                sources_page.set_scan_outcome(
                    source_id, "Scan failed", f"{result.error}\nCheck folder access, then rescan."
                )
            elif result.summary.status == "cancelled":
                sources_page.set_scan_outcome(source_id, "Scan cancelled", "Rescan to continue.")
            elif result.summary.counts.found == 0:
                sources_page.set_scan_outcome(
                    source_id,
                    "No supported files",
                    "Add photos or videos to this folder and rescan.",
                )
            else:
                sources_page.set_scan_outcome(source_id)
        self.window.sources_updated()  # last scan times
        self.window.reload_grid()
        failed = any(r.summary is None or r.summary.counts.errors for r in results)
        if self._quiet and not failed:
            return
        cancelled = self.thread is not None and self.thread.cancel_requested
        cancelled = cancelled or any(r.summary and r.summary.status == "cancelled" for r in results)
        title = "Scan cancelled" if cancelled else "Scan finished"
        sources = f"{len(results):,} {'source' if len(results) == 1 else 'sources'}"
        notes = [f"Results for {sources}." if results else "Nothing was scanned."]
        if cancelled:
            notes.append("Rescan to pick up where it stopped.")
        if failed:
            title = f"{title} with problems"
            notes.append("See Settings › Open log folder for details.")
        sections = result_sections(results)
        self.window.activity.show_result(
            "View scan results",
            title,
            lambda: open_result_dialog(
                self.window,
                title,
                " ".join(notes),
                sections,
                tone="warning" if failed or cancelled else "success",
            ),
            job="scan",
        )

    def _on_thread_finished(self) -> None:
        scanned = list(self.thread.sources) if self.thread is not None else []
        if self.thread is not None:
            self.thread.deleteLater()
        self.thread = None
        self._source_id = None
        self.window.activity.end("scan")
        self.window.sources_page.show_progress(None)
        self.window.update_actions()
        self.window.scan_state_changed.emit()
        self.window.update_empty_text()
        self.window.show_photo_count()
        self.window.refresh_sidebar()
        self.window.cleanup.after_scan(scanned)
        self.window.faces.after_scan()
