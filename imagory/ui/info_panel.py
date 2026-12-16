"""Info panel (PRD §8.6), used in the viewer and the grid, and "Show in folder".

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

from PySide6.QtCore import QEvent, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QPainter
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
from imagory.places import nearest_place
from imagory.ui import theme
from imagory.ui.grid import format_date
from imagory.ui.icons import button_icon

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


def _wsl_windows_path(path: Path) -> str | None:
    if not is_wsl():
        return None
    try:
        out = subprocess.run(
            ["wslpath", "-w", str(path)], capture_output=True, text=True, timeout=5
        )
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError) as exc:
        log.info("wslpath failed: %s", exc)
        return None


def _launch_file_manager(argv: list[str] | str) -> bool:
    try:
        subprocess.Popen(argv)  # Explorer can exit non-zero even on success.
        return True
    except OSError as exc:
        log.info("Could not run %s: %s", argv, exc)
        return False


def open_folder(folder: Path) -> bool:
    """Open a folder in the system file manager, using Windows Explorer under WSL."""
    if not folder.is_dir():
        return False
    wsl_path = _wsl_windows_path(folder)
    if wsl_path and _launch_file_manager(["explorer.exe", wsl_path]):
        return True
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


def show_in_explorer(path: Path) -> bool:
    """Open the folder containing ``path`` with the file selected where possible.

    Windows: Explorer with the file selected. macOS: Finder. WSL: Windows Explorer via
    ``wslpath``. Other Linux: the default handler opens the containing folder.
    Returns False when nothing could be launched. Never writes to ``path``.
    """
    argv = reveal_argv(path, wsl_path=_wsl_windows_path(path))
    if argv and _launch_file_manager(argv):
        return True
    folder = path.parent
    if not folder.is_dir():
        return False
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


def describe(
    info: PhotoInfo | None,
    text_colour: str | None = None,
    label_colour: str | None = None,
    *,
    expanded: bool = True,
) -> str:
    """The panel text as HTML: a small muted label above each value. A plain function so it
    can be tested without a window."""
    if info is None:
        return "No details available."
    label_style = f' style="color: {label_colour}; font-size: 12px;"' if label_colour else ""

    def label(name: str) -> str:
        return f"<span{label_style}>{escape(name)}</span>"

    def row(name: str, value: str) -> str:
        return f"<p>{label(name)}<br>{escape(value)}</p>"

    if info.taken_at_local:
        origin = DATE_SOURCE_LABELS.get(info.date_source or "", info.date_source or "unknown")
        date = f"{format_date(info.taken_at_local)} (from {origin})"
    else:
        date = "Unknown date"
    dims = f"{info.width} × {info.height}" if info.width and info.height else "Unknown"
    if info.format:
        dims += f" ({info.format})"
    parts = [
        row("Date", date),
        row("Dimensions", dims),
    ]
    coordinates = format_coordinates(info.latitude, info.longitude)
    nearby = nearest_place(info.latitude, info.longitude)
    if nearby is None:
        parts.append(row("Location", coordinates))
    else:
        name, distance = nearby
        parts.append(
            f"<p>{label('Location')}<br>{escape(f'Near {name} ({distance:.0f} km)')}"
            f"<br>{escape(coordinates)}</p>"
        )
    if info.people:
        parts.append(f"<p>{label('People')}<br>{format_people(info.people, text_colour)}</p>")
    primary = info.primary
    if primary:
        parts.append(row("File", full_path(primary).name))
        parts.append(row("Source", primary.source_label))
        if primary.status == "missing":
            parts.append(row("Status", "This file is missing from its source"))
    if not expanded:
        return "".join(parts)
    if info.description:
        parts.append(row("Caption", info.description))
    if info.favorite:
        parts.append(row("Favourite", "Yes"))
    if info.uploaded_at_utc:
        parts.append(row("Added to Google Photos", format_utc(info.uploaded_at_utc)))
    if primary:
        parts.append(row("Path", str(full_path(primary))))
        parts.append(row("Size", format_size(primary.size)))
    parts.extend(row(name, value) for name, value in format_camera_rows(info.camera))
    if info.others:
        lines = "".join(
            f"<br>{escape(o.source_label)}: {escape(o.relative_path)}"
            + (" (missing)" if o.status == "missing" else "")
            for o in info.others
        )
        parts.append(f"<p>{label('Also found in')}{lines}</p>")
    return "".join(parts)


PANEL_WIDTH = 300


class InfoPanel(QWidget):
    """Read-only details of one photo: a muted label above each value, the path selectable,
    and Show in folder.

    By default it uses the normal theme colours (the grid). ``on_photo`` makes it use the
    viewer's dark ``photo_*`` colours instead.
    """

    reveal_requested = Signal(object)  # PhotoLocation
    favorite_requested = Signal(int, bool)

    def __init__(self, parent: QWidget | None = None, on_photo: bool = False) -> None:
        super().__init__(parent)
        self.setFixedWidth(PANEL_WIDTH)
        self._on_photo = on_photo
        self._info: PhotoInfo | None = None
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
        self.more_button = QPushButton("More details", self)
        self.more_button.setProperty("variant", "secondary")
        self.more_button.setCheckable(True)
        self.more_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.more_button.toggled.connect(self._toggle_details)
        self.favorite_button = QPushButton(self)
        self.favorite_button.setProperty("variant", "secondary")
        self.favorite_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.favorite_button.setEnabled(False)
        self.favorite_button.clicked.connect(self._toggle_favorite)
        self.reveal_button = QPushButton("Show in folder", self)
        self.reveal_button.setProperty("variant", "secondary")
        self.reveal_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # a click keeps the focus
        self.reveal_button.clicked.connect(self._reveal)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(self.details)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.setStyleSheet(
            "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        layout.addWidget(scroll, 1)
        layout.addWidget(self.favorite_button)
        layout.addWidget(self.more_button)
        layout.addWidget(self.reveal_button)
        self._restyle()
        self.set_info(None)

    def set_info(self, info: PhotoInfo | None) -> None:
        self._info = info
        self._primary = info.primary if info else None
        self.favorite_button.setVisible(info is not None)
        self.favorite_button.setText(
            "Remove from favourites" if info and info.favorite else "Add to favourites"
        )
        self.reveal_button.setEnabled(self._primary is not None)
        self.more_button.setVisible(
            info is not None
            and bool(
                info.primary
                or info.description
                or info.favorite
                or info.uploaded_at_utc
                or info.others
                or format_camera_rows(info.camera)
            )
        )
        self._render_details()

    def _toggle_favorite(self) -> None:
        if self._info is not None:
            self.favorite_requested.emit(self._info.photo_id, not self._info.favorite)

    def _toggle_details(self, expanded: bool) -> None:
        self.more_button.setText("Fewer details" if expanded else "More details")
        self._render_details()

    def _render_details(self) -> None:
        text, label = self._colours()
        self.details.setText(
            describe(self._info, text, label, expanded=self.more_button.isChecked())
        )

    def _colours(self) -> tuple[str, str]:
        """The value colour and the muted label colour, as ``#RRGGBB``."""
        t = theme.tokens()
        if not self._on_photo:
            return t.text, t.text_muted
        # The viewer has no muted photo token: the overlay text, dimmed over the overlay.
        text, ground = QColor(t.photo_overlay_text), QColor(t.photo_overlay)
        r, g, b, _ = (
            0.7 * x + 0.3 * y for x, y in zip(text.getRgbF(), ground.getRgbF(), strict=True)
        )
        mix = QColor.fromRgbF(r, g, b)
        return t.photo_overlay_text, mix.name()

    def _restyle(self) -> None:
        """Colour the value text (the label's own colour is in its HTML)."""
        text, muted = self._colours()
        disabled = muted if self._on_photo else theme.tokens().text_disabled
        self.reveal_button.setIcon(button_icon("folder-open", text, disabled))
        self.favorite_button.setIcon(button_icon("heart", text, disabled))
        self.details.setStyleSheet(f"color: {text}; font-size: 14px;")
        if self._on_photo:  # the normal button colours are for the normal surface
            t = theme.tokens()
            styles = (
                f"QPushButton {{ background: transparent; color: {t.photo_overlay_text};"
                f" border: 1px solid {text}; border-radius: 6px; padding: 6px 12px; }}"
                f"QPushButton:hover {{ background: {t.photo_canvas}; }}"
                f"QPushButton:focus {{ border: 2px solid {t.photo_accent}; padding: 5px 11px; }}"
                f"QPushButton:disabled {{ color: {muted}; border-color: {muted}; }}"
            )
            self.reveal_button.setStyleSheet(styles)
            self.more_button.setStyleSheet(styles)
            self.favorite_button.setStyleSheet(styles)

    def paintEvent(self, event) -> None:
        t = theme.tokens()
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(t.photo_overlay if self._on_photo else t.surface))
        if not self._on_photo:
            painter.fillRect(0, 0, 1, self.height(), QColor(t.border_subtle))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
            self._restyle()
            self.set_info(self._info)

    def _show_origins(self, link: str) -> None:
        if link.startswith(ORIGIN_LINK):
            QToolTip.showText(QCursor.pos(), link.removeprefix(ORIGIN_LINK), self.details)
        else:
            QToolTip.hideText()

    def _reveal(self) -> None:
        if self._primary is not None:
            self.reveal_requested.emit(self._primary)
