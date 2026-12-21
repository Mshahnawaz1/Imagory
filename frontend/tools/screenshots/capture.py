"""Capture marketing screenshots of Imagory over a sample library.

Usage: uv run python frontend/tools/screenshots/capture.py WORK_DIR
WORK_DIR must hold ``data/`` made by the demo library tools. A scratch library is created in
WORK_DIR/library (IMAGORY_LIBRARY), so the real library is never touched. The app only
reads WORK_DIR/data.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

WORK = Path(sys.argv[1]).resolve()
REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "frontend" / "src" / "assets" / "screenshots"
DATA = WORK / "data"
SIZE = (1600, 1000)
FAKE_ROOTS = {
    str(WORK / "cleaned"): r"C:\Users\Sam\Pictures\Cleaned Takeout",
    str(DATA / "Photos"): r"C:\Users\Sam\Pictures\Photos",
    str(DATA / "Takeout"): r"C:\Users\Sam\Downloads\Takeout",
}

os.environ["QT_QPA_PLATFORM"] = os.environ.get("QT_QPA_PLATFORM", "offscreen")
os.environ["IMAGORY_LIBRARY"] = str(WORK / "library")
sys.path.insert(0, str(REPO))

from PySide6.QtCore import QCoreApplication  # noqa: E402
from PySide6.QtGui import QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox  # noqa: E402

from imagory import db, paths, preferences  # noqa: E402
from imagory.app import upgrade_thumbnail_cache  # noqa: E402
from imagory.ui.fonts import apply_font  # noqa: E402
from imagory.ui.icons import app_icon  # noqa: E402
from imagory.ui.main_window import MainWindow  # noqa: E402
from imagory.ui.theme import apply_theme  # noqa: E402


def pump(seconds: float = 0.2) -> None:
    end = time.time() + seconds
    while time.time() < end:
        QCoreApplication.processEvents()
        time.sleep(0.01)


def wait_for(cond, timeout=180.0, what="condition") -> None:
    end = time.time() + timeout
    while not cond():
        if time.time() > end:
            raise TimeoutError(what)
        pump(0.1)


def save(widget, name: str, scale: int = 1) -> None:
    from PIL import Image

    pump(0.5)
    tmp = WORK / name
    if scale == 1:
        pixmap = widget.grab()
    else:
        pixmap = QPixmap(widget.size() * scale)
        pixmap.setDevicePixelRatio(scale)
        widget.render(pixmap)
    if not pixmap.save(str(tmp)):
        raise OSError(f"Could not save screenshot: {tmp}")
    img = Image.open(tmp).convert("RGB")
    OUT.mkdir(parents=True, exist_ok=True)
    img.save(OUT / name, optimize=True)
    size = (OUT / name).stat().st_size
    if size > 1_500_000:
        img.quantize(256, method=Image.Quantize.MEDIANCUT).save(OUT / name, optimize=True)
    print(f"{name}: {img.size}, {(OUT / name).stat().st_size / 1024:.0f} KB")


def hide_paths(widget) -> None:
    """Replace the scratch path in any label with a neutral Windows-style one."""
    for label in widget.findChildren(QLabel):
        text = label.text()
        for real, fake in FAKE_ROOTS.items():
            if real in text:
                text = text.replace(real, fake).replace(real.replace("/", "\\"), fake)
        label.setText(text.replace("/", "\\") if "C:\\Users" in text else text)


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("Imagory")
    app.setWindowIcon(app_icon())
    # Never let a modal popup block the run.
    for name in ("information", "warning", "question", "critical"):
        setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))

    library = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(library))
    upgrade_thumbnail_cache(conn, paths.thumbs_dir(library))
    apply_theme(app, "light")
    apply_font(app, preferences.load().font)
    window = MainWindow(library, conn)
    window.resize(*SIZE)
    window.show()
    pump(0.8)
    save(window, "welcome-light.png")

    # Sources
    window.source_actions.add_source(DATA / "Photos", "Photos", "plain", "plain")
    wait_for(lambda: window.scan.thread is None, what="scan 1")
    window.source_actions.add_source(DATA / "Takeout", "Google Takeout", "takeout", "takeout")
    wait_for(lambda: window.scan.thread is None, what="scan 2")
    pump(1.0)

    # Albums
    rows = conn.execute("SELECT id FROM photos ORDER BY id").fetchall()
    ids = [r[0] for r in rows]
    trips = db.create_album(conn, "Alps trip")
    db.add_photos_to_album(conn, trips, ids[-30:-8])
    fav = db.create_album(conn, "Favourites")
    db.add_photos_to_album(conn, fav, ids[10:200:9])
    sun = db.create_album(conn, "Golden hours")
    db.add_photos_to_album(conn, sun, ids[40:120:4])
    window.refresh_sidebar()

    def settle() -> None:
        window.reload_grid()
        wait_for(lambda: len(window.photos) > 0, what="grid")
        pump(1.5)
        window.thumbnails.wait()
        pump(1.5)

    settle()
    # scroll a little so month headers show mid-grid
    window.grid.verticalScrollBar().setValue(0)
    pump(0.5)
    save(window, "main-light.png")

    window.set_theme("dark")
    pump(1.0)
    save(window, "main-dark.png")

    # Prefer a Takeout photo whose sidecar includes both a person and a location.
    named = []
    for i, p in enumerate(window.photos):
        info = db.photo_info(conn, p.photo_id)
        if info and info.people:
            named.append((info.latitude is not None and info.longitude is not None, i))
    idx = min(named, key=lambda item: (not item[0], item[1]))[1] if named else 0
    window.viewer.resize(*SIZE)
    window.open_viewer(idx)
    window.viewer.set_info_visible(True)
    pump(2.0)
    hide_paths(window.viewer.info_panel)
    window.viewer.wake_overlay()  # the top bar has faded by now
    save(window.viewer, "viewer-dark.png")
    window.set_theme("light")
    window.viewer.wake_overlay()
    save(window.viewer, "viewer-light.png")
    window.set_theme("dark")
    window.viewer.wake_overlay()
    window.viewer.edit_button.click()
    wait_for(lambda: window.viewer._editor is not None, what="photo editor")
    pump(1.0)
    save(window.viewer, "editor-dark.png")
    window.viewer.close()

    # Sources and the wizard, light
    window.set_theme("light")
    pump(0.8)
    window._on_page_requested("duplicates")
    wait_for(lambda: window.grid_source.complete and len(window.photos) > 0, what="duplicates")
    window.select_all_photos()
    save(window, "duplicates-light.png")
    window.show_people_page()
    save(window, "people-light.png")

    # Cleanup wizard on a real analysis of the synthetic Takeout
    window.cleanup.open_wizard()
    wiz = window.cleanup.wizard
    out = WORK / "cleaned"
    wiz.set_input(DATA / "Takeout")
    wiz.set_output(out)
    wiz._start_analyse()
    from imagory.ui.cleanup_wizard import PAGE_DONE, PAGE_PREVIEW

    wait_for(lambda: wiz.page == PAGE_PREVIEW, 120, "analysis")
    wiz.resize(800, 500)
    pump(0.5)
    hide_paths(wiz)
    save(wiz, "cleanup-light.png", scale=2)
    wiz.preview_start.click()
    wait_for(lambda: wiz.page == PAGE_DONE and window.cleanup.thread is None, what="cleanup result")
    if not wiz._done or not wiz._done.safe_to_delete:
        raise RuntimeError("Demo Takeout cleanup did not verify")
    hide_paths(wiz)
    save(wiz, "cleanup-result-light.png", scale=2)
    window.set_theme("dark")
    save(wiz, "cleanup-result-dark.png", scale=2)
    wiz.close()
    if window.cleanup.add_cleaned_output(out, None, None, "Cleaned Takeout") is None:
        raise RuntimeError("Could not add the verified demo output")
    wait_for(lambda: window.scan.thread is None, what="scan cleaned source")

    window.show_sources()
    pump(0.5)
    for card in window.sources_page.cards.values():
        real = card.path.full_text
        card.path.set_full_text(FAKE_ROOTS.get(real, real))
    save(window, "sources-dark.png")
    window.set_theme("light")
    save(window, "sources-light.png")

    window.closing = True
    window.close()
    conn.close()


if __name__ == "__main__":
    main()
