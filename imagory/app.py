"""Application startup: library folder, logging, database, and the main window."""

from __future__ import annotations

import logging
import os
import sqlite3
import sys
from pathlib import Path

from imagory import __version__, data_folder, db, paths, preferences, thumbs
from imagory.logs import setup_logging

log = logging.getLogger(__name__)


def _log_unhandled(exc_type, exc, tb) -> None:
    log.critical("Unhandled exception", exc_info=(exc_type, exc, tb))
    sys.__excepthook__(exc_type, exc, tb)


def upgrade_thumbnail_cache(conn: sqlite3.Connection, thumbs_root: Path) -> None:
    """Clear a cache written with another layout; thumbnails regenerate on demand."""
    if db.get_setting(conn, "thumbs_layout") != thumbs.LAYOUT_VERSION:
        log.info("Clearing the thumbnail cache for layout %s", thumbs.LAYOUT_VERSION)
        thumbs.clear_thumbs(thumbs_root)
        db.set_setting(conn, "thumbs_layout", thumbs.LAYOUT_VERSION)


def ensure_data_folder() -> bool:
    """Make sure a data folder is chosen and present, asking the user when it isn't.

    First run: the choice dialog. Saved folder missing: retry, choose another, or quit; nothing
    is ever created at a missing path. Returns False when the user quits.
    """
    from imagory.ui.data_folder_dialog import FirstRunDialog, MissingFolderDialog

    heading = "Choose your Imagory folder"
    while True:
        state = data_folder.resolve_startup()
        if state.state == "ready":
            return True
        if state.state == "missing":
            missing = MissingFolderDialog(state.folder)
            missing.exec()
            missing.deleteLater()
            if missing.choice == "quit":
                return False
            if missing.choice == "retry":
                continue
            heading = "Choose the folder that holds your Imagory library"
        dialog = FirstRunDialog(heading=heading)
        accepted, folder = dialog.exec(), dialog.folder
        dialog.deleteLater()
        if not accepted or folder is None:
            return False
        data_folder.set_data_folder(folder)


def apply_interface_size(percent: int) -> None:
    """Scale the whole interface by ``percent`` (Settings › Appearance). Qt reads it once, so
    call this before the QApplication exists. A QT_SCALE_FACTOR already set wins."""
    if percent not in preferences.INTERFACE_SIZES:
        percent = preferences.DEFAULT_INTERFACE_SIZE
    if percent != 100:
        os.environ.setdefault("QT_SCALE_FACTOR", str(percent / 100))


def run(argv: list[str] | None = None) -> int:
    from imagory.qt_logging import configure_multimedia_logging

    configure_multimedia_logging()

    from PySide6.QtWidgets import QApplication, QMessageBox

    from imagory.ui.fonts import apply_font
    from imagory.ui.icons import app_icon
    from imagory.ui.main_window import MainWindow
    from imagory.ui.theme import apply_theme, load_mode, on_os_scheme_changed

    apply_interface_size(preferences.load().interface_size)
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("Imagory")
    app.setApplicationVersion(__version__)
    app.setWindowIcon(app_icon())
    apply_theme(app)  # System until the saved choice is read below
    apply_font(app, preferences.load().font)
    app.styleHints().colorSchemeChanged.connect(lambda _scheme: on_os_scheme_changed(app))

    if not ensure_data_folder():
        return 0
    library_root = paths.ensure_library_dir()
    setup_logging(paths.logs_dir(library_root))
    log.info("Imagory %s starting, library %s", __version__, library_root)
    sys.excepthook = _log_unhandled

    try:
        old = db.set_aside_old_database(paths.db_path(library_root))
        if old is not None:
            QMessageBox.information(
                None,
                "Imagory",
                "This library was made by an older version of Imagory and can't be opened. "
                f"It was kept as {old.name} and a new library was started. "
                "Add your sources again.",
            )
        conn = db.open_database(paths.db_path(library_root))
        upgrade_thumbnail_cache(conn, paths.thumbs_dir(library_root))
        apply_theme(app, load_mode(conn))
    except Exception as exc:
        log.exception("Could not open the library database")
        QMessageBox.critical(None, "Imagory", f"Could not open the library database:\n{exc}")
        return 1

    window = MainWindow(library_root, conn)
    window.show()
    try:
        return app.exec()
    finally:
        conn.close()
        log.info("Imagory exiting")
