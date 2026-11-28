"""Viewer info panel (PRD §8.6) and "Show in Explorer".

Everything here only reads: revealing a file asks the file manager to open the folder
that contains it and never touches the file itself.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QPalette
from PySide6.QtWidgets import (
    QLabel,
    QPushButton,
    QScrollArea,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from imagory.db import PhotoInfo, PhotoLocation, PhotoPerson
from imagory.metadata import CameraInfo
from imagory.ui.grid import format_date

log = logging.getLogger(__name__)

DATE_SOURCE_LABELS = {
    "takeout_json": "Takeout JSON",
    "exif": "EXIF capture date",
    "filename": "file name",
    "mtime": "file modified time",
}


def format_size(size: int) -> str:
    if size < 1024:
        return f"{size:,} bytes"
    value = size / 1024
    for unit in ("KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size:,} bytes"


def format_coordinates(latitude: float | None, longitude: float | None) -> str:
    if latitude is None or longitude is None:
        return "Not known"
    ns = "N" if latitude >= 0 else "S"
    ew = "E" if longitude >= 0 else "W"
    return f"{abs(latitude):.5f}° {ns}, {abs(longitude):.5f}° {ew}"


def format_utc(value: str | None) -> str:
    """A UTC timestamp ("2019-01-31T23:59:59Z") for display; "" when there is none."""
    if not value:
        return ""
    return value.replace("T", " ").removesuffix("Z") + " UTC"


def format_camera_rows(camera: CameraInfo) -> list[tuple[str, str]]:
    """The "Camera", "Lens" and "Exposure" rows that have data, in display order."""
    make, model = camera.camera_make, camera.camera_model
    # "Canon" + "Canon EOS 80D" and "NIKON CORPORATION" + "NIKON D90" name the make once.
    if make and model and model.lower().startswith(make.split()[0].lower()):
        make = None
    exposure: list[str] = []
    if camera.f_number:
        exposure.append(f"f/{round(camera.f_number, 1):g}")
    if camera.exposure_time:
        t = camera.exposure_time
        exposure.append(f"1/{round(1 / t)} s" if t < 0.4 else f"{round(t, 1):g} s")
    if camera.iso:
        exposure.append(f"ISO {camera.iso}")
    focal = f"{round(camera.focal_length, 1):g} mm" if camera.focal_length else ""
    if camera.focal_length_35mm:
        equivalent = f"35 mm: {camera.focal_length_35mm} mm"
        focal = f"{focal} ({equivalent})" if focal else equivalent
    if focal:
        exposure.append(focal)
    rows = [
        ("Camera", " ".join(part for part in (make, model) if part)),
        ("Lens", camera.lens_model or ""),
        ("Exposure", " \u00b7 ".join(exposure)),
    ]
    return [(name, value) for name, value in rows if value]


ORIGIN_LABELS = {"takeout": "From Takeout", "manual": "Added by hand", "face": "From faces"}
ORIGIN_LINK = "origins:"


def format_origins(person: PhotoPerson) -> str:
    return " \u00b7 ".join(ORIGIN_LABELS[o] for o in person.origins)


def format_people(
    people: tuple[PhotoPerson, ...] | list[PhotoPerson], colour: str | None = None
) -> str:
    """Names as HTML. Each is an anchor whose target carries its origins, because a QLabel
    can only show a tooltip per anchor (see InfoPanel._show_origins). ``colour`` keeps the
    names in the text colour: a stylesheet-polished QLabel ignores a palette Link colour,
    and Qt does not understand ``inherit``."""
    colour_style = f"color: {colour}; " if colour else ""
    return ", ".join(
        f'<a href="{escape(ORIGIN_LINK + format_origins(p), quote=True)}" '
        f'style="{colour_style}text-decoration: none;">{escape(p.name)}</a>'
        for p in people
        if p.name
    )


def full_path(location: PhotoLocation) -> Path:
    return Path(location.source_root).joinpath(*location.relative_path.split("/"))


def is_wsl() -> bool:
    return sys.platform.startswith("linux") and bool(os.environ.get("WSL_DISTRO_NAME"))


def reveal_argv(
    path: Path, platform: str | None = None, wsl_path: str | None = None
) -> list[str] | str | None:
    """The command that shows ``path`` selected in the platform's file manager, or None
    when there is no way to select a file (the caller then just opens the folder).

    ``wsl_path`` is the Windows form of the path when running under WSL.

    On Windows this is a command line, not a list: ``subprocess`` would quote the whole
    ``/select,<path>`` argument when the path has a space, and Explorer then ignores the
    switch and opens a default folder. Only the path may be quoted (Windows paths cannot
    contain ``"``).
    """
    platform = platform or sys.platform  # read at call time so tests can patch it
    if platform == "win32":
        return f'explorer /select,"{os.path.normpath(path)}"'
    if platform == "darwin":
        return ["open", "-R", str(path)]
    if wsl_path:
        return ["explorer.exe", f"/select,{wsl_path}"]
    return None


def show_in_explorer(path: Path) -> bool:
    """Open the folder containing ``path`` with the file selected where possible.

    Windows: Explorer with the file selected. macOS: Finder. WSL: Windows Explorer via
    ``wslpath``. Other Linux: the default handler opens the containing folder.
    Returns False when nothing could be launched. Never writes to ``path``.
    """
    wsl_path = None
    if is_wsl():
        try:
            out = subprocess.run(
                ["wslpath", "-w", str(path)], capture_output=True, text=True, timeout=5
            )
            wsl_path = out.stdout.strip() or None
        except (OSError, subprocess.SubprocessError) as exc:
            log.info("wslpath failed: %s", exc)
    argv = reveal_argv(path, wsl_path=wsl_path)
    if argv:
        try:
            subprocess.Popen(argv)  # Explorer exits non-zero even on success; don't wait
            return True
        except OSError as exc:
            log.info("Could not run %s: %s", argv[0], exc)
    folder = path.parent
    if not folder.is_dir():
        return False
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


def describe(info: PhotoInfo | None, text_colour: str | None = None) -> str:
    """The panel text as HTML; a plain function so it can be tested without a window."""
    if info is None:
        return "No details available."

    def row(name: str, value: str) -> str:
        return f"<p><b>{escape(name)}</b><br>{escape(value)}</p>"

    if info.taken_at_local:
        origin = DATE_SOURCE_LABELS.get(info.date_source or "", info.date_source or "unknown")
        date = f"{format_date(info.taken_at_local)} (from {origin})"
    else:
        date = "Unknown date"
    parts = [row("Date", date), row("Location", format_coordinates(info.latitude, info.longitude))]
    if info.people:
        parts.append(f"<p><b>People</b><br>{format_people(info.people, text_colour)}</p>")
    if info.description:
        parts.append(row("Caption", info.description))
    if info.favorite:
        parts.append(row("Favourite", "Yes"))
    if info.uploaded_at_utc:
        parts.append(row("Added to Google Photos", format_utc(info.uploaded_at_utc)))
    primary = info.primary
    if primary:
        parts.append(row("Source", primary.source_label))
        parts.append(row("Path", str(full_path(primary))))
        parts.append(row("Size", format_size(primary.size)))
        if primary.status == "missing":
            parts.append(row("Status", "This file is missing from its source"))
    dims = f"{info.width} × {info.height}" if info.width and info.height else "Unknown"
    if info.format:
        dims += f" ({info.format})"
    parts.append(row("Dimensions", dims))
    parts.extend(row(name, value) for name, value in format_camera_rows(info.camera))
    if info.others:
        lines = "".join(
            f"<br>{escape(o.source_label)}: {escape(o.relative_path)}"
            + (" (missing)" if o.status == "missing" else "")
            for o in info.others
        )
        parts.append(f"<p><b>Also found in</b>{lines}</p>")
    return "".join(parts)


class InfoPanel(QWidget):
    """Read-only details of the photo showing in the viewer."""

    reveal_requested = Signal(object)  # PhotoLocation

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(320)
        self._primary: PhotoLocation | None = None
        self.details = QLabel(self)
        self.details.setTextFormat(Qt.TextFormat.RichText)
        self.details.setWordWrap(True)
        self.details.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.details.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByMouse
        )
        self.details.linkHovered.connect(self._show_origins)
        self.reveal_button = QPushButton("Show in Explorer", self)
        self.reveal_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.reveal_button.clicked.connect(self._reveal)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(self.details)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addWidget(scroll, 1)
        layout.addWidget(self.reveal_button)
        self.set_info(None)

    def set_info(self, info: PhotoInfo | None) -> None:
        self._primary = info.primary if info else None
        self.reveal_button.setEnabled(self._primary is not None)
        colour = self.palette().color(QPalette.ColorRole.WindowText).name()
        self.details.setText(describe(info, colour))

    def _show_origins(self, link: str) -> None:
        if link.startswith(ORIGIN_LINK):
            QToolTip.showText(QCursor.pos(), link.removeprefix(ORIGIN_LINK), self.details)
        else:
            QToolTip.hideText()

    def _reveal(self) -> None:
        if self._primary is not None:
            self.reveal_requested.emit(self._primary)
