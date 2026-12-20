"""Drive the real app (``imagory.app.run``) through a scenario, with checks and screenshots.

    IMAGORY_LIBRARY=<scratch> uv run python scripts/drive_app.py people <takeout> --shots <dir>

Runs offscreen (no display needed). Screenshots are widget grabs: the main window with any
open dialog drawn over it. A scenario is a generator: ``yield ms`` waits while the app runs,
``check`` records a pass or fail, and the exit code is the number of failed checks. See
``.claude/skills/run-app/SKILL.md``.
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback
from collections.abc import Callable, Iterator
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Scale 1:1, so a screenshot has the window size in pixels (the offscreen default is 1.15).
os.environ.setdefault("QT_SCALE_FACTOR", "1")

from PySide6.QtCore import QPoint, QRect, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox  # noqa: E402

from imagory import app as imagory_app  # noqa: E402
from imagory import db  # noqa: E402
from imagory.ui.people_page import GROUPS_TAB, HIDDEN_TAB, PEOPLE_TAB  # noqa: E402

SHOTS = Path(".")
FAILED: list[str] = []
YES, OK = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.Ok


def log(message: str) -> None:
    print(f"DRIVE: {message}", flush=True)


def check(ok: bool, what: str) -> None:
    log(f"{'PASS' if ok else 'FAIL'} {what}")
    if not ok:
        FAILED.append(what)


def main_window():
    return next(
        (w for w in QApplication.topLevelWidgets() if type(w).__name__ == "MainWindow"), None
    )


def shot(name: str) -> None:
    """Save ``<name>.png``: the main window, with the open dialog centred over it."""
    QApplication.processEvents()
    window = main_window()
    dialog = QApplication.activeModalWidget() or next(
        (w for w in QApplication.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible()),
        None,
    )
    image = window.grab() if window is not None else dialog.grab()
    if window is not None and dialog is not None:
        top = dialog.grab()
        # Where the dialog really is in the window, so the grab shows what a person sees.
        at = dialog.mapToGlobal(QPoint(0, 0)) - window.mapToGlobal(QPoint(0, 0))
        painter = QPainter(image)
        painter.fillRect(image.rect(), QColor(0, 0, 0, 90))
        painter.drawPixmap(at, top)
        painter.end()
    image.save(str(SHOTS / f"{name}.png"))
    log(f"screenshot {SHOTS / name}.png")


def on_modal(handler: Callable, delay: int = 300) -> None:
    """Call ``handler(dialog)`` on the next modal dialog, while its ``exec()`` blocks.
    Schedule it just before the call that opens the dialog."""

    def poll() -> None:
        dialog = QApplication.activeModalWidget()
        if dialog is None:
            QTimer.singleShot(100, poll)
            return
        try:
            handler(dialog)
        except Exception:
            check(False, "dialog handler:\n" + traceback.format_exc())
            dialog.close()

    QTimer.singleShot(delay, poll)


def answer(name: str, button=YES) -> Callable:
    """A handler that screenshots a message box and presses ``button``: a standard button, or
    the label of a destructive confirmation's action."""

    def handler(box: QMessageBox) -> None:
        log(f"dialog {box.windowTitle()!r}: {box.text().splitlines()[0]}")
        shot(name)
        if isinstance(button, str):
            next(b for b in box.buttons() if b.text() == button).click()
        else:
            box.button(button).click()

    return handler


def type_text(name: str, text: str) -> Callable:
    """A handler that types ``text`` into a QInputDialog, screenshots it and accepts."""

    def handler(dialog) -> None:
        dialog.setTextValue(text)
        shot(name)
        dialog.accept()

    return handler


def until(condition: Callable[[], bool], timeout_ms: int = 120_000) -> Iterator[int]:
    """``yield from until(...)``: wait for ``condition`` while the app runs."""
    waited = 0
    while not condition():
        if waited > timeout_ms:
            raise TimeoutError("condition not met in time")
        waited += 200
        yield 200


def scan_done(window) -> Iterator[int]:
    """Wait for a scan to end and the grid to load, then close the scan summary box."""
    yield from until(lambda: not window.scanning and window.grid_source.complete)
    yield 300
    for w in QApplication.topLevelWidgets():
        if isinstance(w, QMessageBox) and w.isVisible():
            log(f"scan summary: {w.text().replace(chr(10), ' | ')}")
            w.close()


# --- scenarios ----------------------------------------------------------------------------


def people_scenario(window, takeout: Path) -> Iterator[int]:
    """Editing people (PRD §8.9) on a Takeout source: every edit, a rescan, both resets."""

    def people():
        return [(p.name, p.photo_count, p.hidden) for p in db.list_people(window.conn)]

    def by_name(name):
        return next(p for p in db.list_people(window.conn) if p.name == name)

    window.source_actions.add_source(takeout, "Fake Takeout")
    yield from scan_done(window)
    original = people()
    check(len(original) >= 4, f"Takeout people found: {original}")
    window.sidebar.rows["people"].click()
    shot("01-people")
    a, b, c, d = db.list_people(window.conn)[:4]

    window.show_person(a.id)
    yield from until(lambda: window.grid_source.complete)
    check(len(window.photos) == a.photo_count, f"person view shows {a.name}'s photos")

    on_modal(type_text("02-rename", "Renamed"))
    window.people.rename_interactive(a)
    check(by_name("Renamed").id == a.id, "rename keeps the person")

    on_modal(type_text("03-rename-clash", "renamed"))
    on_modal(answer("04-merge-confirm", "Merge people"), delay=1000)
    window.people.rename_interactive(b)
    yield 300
    check(b.name not in [p[0] for p in people()], "renaming onto a name merges")
    check(window.filter_bar.filter().person_ids == {a.id}, "the view follows the merged person")

    window.filter_bar.clear()
    yield from until(lambda: window.grid_source.complete)
    window.grid.toggle(0)
    window.grid.click(1, Qt.KeyboardModifier.ShiftModifier)
    on_modal(type_text("05-add-to-person", "Zed"))
    window.people.add_action.trigger()
    check(by_name("Zed").photo_count == 2, "Add to person creates Zed with 2 photos")

    window.people.toggle_hidden(c)
    window.sidebar.rows["people"].click()
    window.people_page.show_tab(HIDDEN_TAB)
    yield 300
    shot("06-hidden")

    window.show_person(a.id)
    yield from until(lambda: window.grid_source.complete)
    before = len(window.photos)
    window.grid.toggle(0)
    window.people.remove_action.trigger()
    yield from until(lambda: window.grid_source.complete)
    check(len(window.photos) == before - 1, "Remove from person drops one photo")

    on_modal(answer("07-delete-confirm", "Delete person"))
    window.people.delete_interactive(d)
    edited = people()

    window.scan.rescan()
    yield from scan_done(window)
    check(people() == edited, "edits survive Rescan all")

    window.sidebar.rows["sources"].click()
    yield 300
    shot("08-sources")
    on_modal(answer("09-reset-source-confirm"))
    window.sources_page.cards[window.sources[0].id].reset_people_action.trigger()
    check(by_name("Renamed").photo_count == before, "Reset people restores the removed photo")

    on_modal(answer("10-reset-all-confirm", "Reset all people"))
    window.people.reset_all_action.trigger()
    yield 300
    check(sorted(p for p in people() if p[0] != "Zed") == sorted(original), "Reset all")
    check(by_name("Zed").photo_count == 2, "people added by hand survive Reset all")
    shot("11-after-reset-all")


def people_page_scenario(window, takeout: Path) -> Iterator[int]:
    """The People page (PRD §8.9): tiles, the Hidden tab, a person's photos and breadcrumb."""
    window.source_actions.add_source(takeout, "Fake Takeout")
    yield from scan_done(window)
    people = db.list_people(window.conn)
    db.set_person_hidden(window.conn, people[-1].id, True)
    window.people.show_all_action.trigger()
    window.grab()  # paints the tiles, which asks for their covers
    yield 1500
    page = window.people_page
    check(len(page.shown.tiles) == len(people) - 1, "a tile for every shown person")
    check(len(page.hidden.tiles) == 1, "the hidden person waits in the Hidden tab")
    check(page.hint.isVisible(), "the face recognition hint shows without the extension")
    shot("01-people-page")
    page.show_tab(HIDDEN_TAB)
    yield 500
    shot("02-hidden-tab")
    page.show_tab(PEOPLE_TAB)
    page.personRequested.emit(people[0].id)
    yield from until(lambda: window.grid_source.complete)
    yield 800
    check(window.header.breadcrumb.isVisible(), "the person's page has a breadcrumb")
    check(window.people.avatar.isVisible(), "and the person's picture in the header")
    shot("03-person")
    window.header.breadcrumb.click()
    yield 300
    check(window.pages.currentWidget() is page, "‹ People goes back to the page")


def faces_scenario(window, takeout: Path) -> Iterator[int]:
    """The face pages (docs/face-recognition.md, "People section") with the fake helper standing
    in for the installed extension: Find faces with grouping, the Unnamed groups tab, naming,
    the People page with face avatars, a person's Faces section and Review suggestions."""
    import tempfile

    from PIL import Image

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from imagory.faces import extension
    from tests.fake_faces_helper import FAKE_MODEL, command

    entry = extension.ModelEntry(
        FAKE_MODEL.id,
        "Fake",
        128,
        "fast",
        "MIT",
        (),
        {"group": 0.42, "join": 0.45, "suggest": 0.33},
    )
    manifest = extension.Manifest("imagory-faces", "0.1.0", 1, 1, "linux-x86_64", "h", (entry,), {})
    installed = extension.Installed(manifest, Path("/nonexistent"))
    extension.installed = lambda root: installed
    extension.entry_exists = lambda i: True
    extension.helper_command = lambda i: command("ok")

    # Photos the fake helper reads faces from: person-<k> is one identity. The takeout folder
    # is not used: its photos have no stable identities.
    folder = Path(tempfile.mkdtemp(prefix="imagory-faces-"))
    sizes = {1: 5, 2: 4, 3: 3, 4: 2, 5: 1}
    for k, n in sizes.items():
        for i in range(n):
            name = f"person-{k}.jpg" if i == 0 else f"person-{k}-{i}.jpg"
            Image.new("RGB", (400, 300), (k * 40, 60 + i * 30, 90)).save(folder / name)
    window.source_actions.add_source(folder, "Fake faces")
    yield from scan_done(window)
    conn = window.conn
    for i in range(sizes[1]):  # Takeout names the first identity's photos "Ana"
        path = "person-1.jpg" if i == 0 else f"person-1-{i}.jpg"
        file_id = conn.execute("SELECT id FROM files WHERE relative_path = ?", (path,)).fetchone()[
            0
        ]
        db.set_photo_takeout_metadata(conn, file_id, ["Ana"], None, False, None)
    window.refresh_sidebar()
    model = FAKE_MODEL.id

    def group_of(k: int):
        for group in db.list_face_groups(conn, model):
            paths = conn.execute(
                "SELECT f.relative_path FROM faces fa JOIN files f ON f.photo_id = fa.photo_id "
                "WHERE fa.group_id = ?",
                (group.id,),
            )
            if all(r[0].startswith(f"person-{k}") for r in paths):
                return group
        return None

    def face_ids(group) -> list[int]:
        rows = conn.execute("SELECT id FROM faces WHERE group_id = ? ORDER BY id", (group.id,))
        return [r[0] for r in rows]

    check(window.sidebar.isVisible(), "the window is up")
    window.faces.start(db.list_sources(window.conn)[0].id)
    yield from until(lambda: not window.faces.running, 600_000)
    log(f"status: {window.activity.message()}")
    check(len(db.list_face_groups(conn, model)) == 4, "four groups made (a single face has none)")

    window.sidebar.rows["people"].click()
    window.people_page.show_tab(GROUPS_TAB)
    window.grab()  # paints the tiles, which asks for their crops
    yield 1500
    page = window.face_groups.page
    check(page.isVisible(), "Unnamed groups tab shown")
    ana_tile = next(t for t in page.tiles() if t.group.id == group_of(1).id)
    check(ana_tile.suggestion is not None, "a Takeout chip on the first group")
    shot("01-unnamed-groups")

    page.nameEntered.emit([group_of(2).id], "Bo")
    ana_tile.yes.click()
    yield 1500
    check({p.name for p in db.list_people(conn)} >= {"Ana", "Bo"}, "Ana and Bo exist")
    check(len(page.tiles()) == 2, "two groups left to name")
    shot("02-groups-after-naming")

    window.people_page.show_tab(PEOPLE_TAB)
    window.grab()
    yield 1500
    check(len(window.people_page.tiles()) == 2, "People page: Ana and Bo")
    shot("03-people-avatars")

    window.sidebar.rows["settings"].click()
    yield 500
    shot("03a-settings-face-recognition")
    window.sidebar.rows["people"].click()
    yield 300

    cy = db.find_or_create_person(conn, "Cy")
    db.confirm_faces(conn, cy, face_ids(group_of(3))[:1])
    window.refresh_sidebar()
    window.show_person(cy)
    yield from until(lambda: window.grid_source.complete)
    window.grab()
    yield 1500
    strip = window.face_groups.strip
    check(strip.isVisible() and len(strip.tiles()) == 1, "the Faces section has Cy's face")
    check(not strip.expanded, "the section starts collapsed")
    yield from until(lambda: "suggestion" in strip.header_button.text())
    log(f"section header: {strip.header_button.text()}")
    shot("04a-person-faces-collapsed")
    strip.header_button.click()
    window.grab()
    yield 800
    shot("04-person-faces-open")

    strip.review_button.click()
    yield from until(
        lambda: any(
            type(w).__name__ == "ReviewSuggestionsDialog" and w.tiles()
            for w in QApplication.topLevelWidgets()
        )
    )
    yield 1200
    dialog = next(
        w for w in QApplication.topLevelWidgets() if type(w).__name__.startswith("Review")
    )
    check(len(dialog.tiles()) == 1, "Review suggestions shows one tile for the remaining group")
    window_rect = QRect(window.mapToGlobal(QPoint(0, 0)), window.size())
    done = dialog.done_button
    corners = (done.mapToGlobal(QPoint(0, 0)), done.mapToGlobal(done.rect().bottomRight()))
    check(
        all(window_rect.contains(corner) for corner in corners),
        "the Review suggestions Done button is inside the window",
    )
    dialog.tiles()[0].cycle()
    shot("05-review-suggestions")
    dialog.done_button.click()
    yield 500
    check(len(strip.tiles()) == 3, "a Yes in the review joins the whole group to Cy")
    shot("06-person-after-review")

    # The viewer with face boxes on (F): Ana's confirmed face, then one made auto here so the
    # lighter name shows, then an Unnamed group's face.
    window.sidebar.rows["photos"].click()
    yield from until(lambda: window.grid_source.complete)
    viewer = window.viewer

    def open_photo(name: str) -> Iterator[int]:
        index = next(i for i, p in enumerate(window.photos) if p.relative_path == name)
        window.open_viewer(index)
        yield from until(lambda: not viewer.canvas._image.isNull())

    yield from open_photo("person-1.jpg")
    QTest.keyClick(viewer, Qt.Key.Key_F)
    yield 300
    faces = viewer.canvas._faces
    check([f.name for f in faces] == ["Ana"], f"the viewer shows Ana's face box: {faces}")
    check(viewer.faces_button.isChecked(), "the Faces button follows F")
    menu = [a.text() for a in window.face_groups.face_menu(faces[0].face_id).actions()]
    check(menu == ["Name this face…", "Not Ana", "Hide this face"], f"the box menu: {menu}")
    shot("07-viewer-face-confirmed")
    conn.execute("UPDATE faces SET assignment = 'auto' WHERE id = ?", (faces[0].face_id,))
    window.face_groups.refresh_viewer_faces()
    viewer.canvas.zoom_by(3, viewer.canvas.face_rects()[0][1].center())
    yield 300
    shot("08-viewer-face-auto-zoomed")
    yield from open_photo("person-4.jpg")
    check(not viewer.canvas.faces_visible, "boxes start off each time the viewer opens")
    QTest.keyClick(viewer, Qt.Key.Key_F)
    yield 300
    check([f.name for f in viewer.canvas._faces] == [None], "an Unnamed face box")
    shot("09-viewer-face-unnamed")


def info_scenario(window, takeout: Path) -> Iterator[int]:
    """The viewer's info panel with people from Takeout, by hand and from faces."""
    window.source_actions.add_source(takeout, "Fake Takeout")
    yield from scan_done(window)
    ana = db.list_people(window.conn)[0]
    window.show_person(ana.id)
    yield from until(lambda: window.grid_source.complete)
    photo_id = window.photos[0].photo_id
    cy = db.find_or_create_person(window.conn, "Cy (by hand)")
    face = db.find_or_create_person(window.conn, "Di (faces)")
    for person, origin in ((cy, "manual"), (face, "face"), (ana.id, "face")):
        window.conn.execute(
            "INSERT OR IGNORE INTO photo_people (photo_id, person_id, origin) VALUES (?, ?, ?)",
            (photo_id, person, origin),
        )
    window.open_viewer(0)
    window.viewer.set_info_visible(True)
    yield 500
    panel = window.viewer.info_panel
    html = panel.details.text()
    check("From Takeout \u00b7 From faces" in html, "the person with two origins lists both")
    check('href="origins:Added by hand"' in html, "a hand-added person says so")
    shot("01-info-people")


def albums_scenario(window, takeout: Path) -> Iterator[int]:
    """The Albums page (PRD §8.8): the empty state, tiles, one album, rename and delete."""
    window.source_actions.add_source(takeout, "Fake Takeout")
    yield from scan_done(window)
    window.sidebar.rows["albums"].click()
    yield 500
    if not db.list_albums(window.conn):
        shot("01-albums-empty")
    on_modal(type_text("02-new-album", "Trip 2024"))
    window.albums.new_button.click()
    yield 300
    ids = [p.photo_id for p in window.photos]
    trip = next(a for a in db.list_albums(window.conn) if a.name == "Trip 2024")
    db.add_photos_to_album(window.conn, trip.id, ids[:40])
    for i, name in enumerate(
        ("Family", "Garden", "A very long album name that is cut short", "Pets")
    ):
        db.add_photos_to_album(
            window.conn, db.create_album(window.conn, name), ids[100 * i + 50 :][:9]
        )
    db.create_album(window.conn, "Empty")
    window.refresh_sidebar()
    window.grab()  # paints the tiles, which asks for their covers
    yield 1500
    page = window.albums.page
    check(len(page.tiles()) == len(db.list_albums(window.conn)), "a tile for every album")
    tile = next(t for t in page.tiles() if t.album.id == trip.id)
    pixmap = tile.thumbnails.thumbnail(0, tile.cover) if tile.cover else None
    check(pixmap is not None and not pixmap.isNull(), "the cover has loaded")
    window.activateWindow()
    tile.setFocus()
    yield 300
    check(tile.more_button.isVisible(), "⋯ shows on the focused tile")
    shot("03-albums")
    menu = tile.menu()
    check(
        [a.text() for a in menu.actions()] == ["Rename…", "Pin to sidebar", "Delete…"],
        "the tile's menu",
    )
    page.albumRequested.emit(tile.album)
    yield from until(lambda: window.grid_source.complete)
    yield 800
    check(window.header.breadcrumb.text() == "‹ Albums", "the album breadcrumb")
    check(len(window.photos) == tile.album.photo_count, "the album's photos")
    shot("04-album")

    def delete_it(box):
        shot("05-delete-confirm")
        next(b for b in box.buttons() if b.text() == "Delete album").click()

    on_modal(delete_it)
    window.albums.delete_action.trigger()
    yield 500
    check(window.pages.currentWidget() is page, "back on the Albums page")
    check(trip.id not in [a.id for a in db.list_albums(window.conn)], "the album is gone")
    check(len(db.grid_photos(window.conn)) == len(ids), "the photos stay")
    window.resize(1024, 720)
    yield 800
    shot("06-albums-narrow")


def pages_scenario(window, takeout: Path) -> Iterator[int]:
    """Every main page in turn, from the sidebar: the empty library, Photos, the viewer, People,
    Albums, Sources and Settings. The screenshots for the design review."""
    yield 500
    check(window.pages.currentWidget() is window.empty, "an empty library shows the start page")
    shot("01-empty-library")
    window.source_actions.add_source(takeout, "Fake Takeout")
    yield from scan_done(window)
    window.sidebar.rows["photos"].click()
    yield from until(lambda: window.grid_source.complete)
    yield 500
    shot("02-photos")
    window.open_viewer(0)
    yield from until(lambda: not window.viewer.canvas._image.isNull())
    yield 300
    shot("03-viewer")
    window.sidebar.rows["photos"].click()  # leaves the viewer
    yield 300
    window.sidebar.rows["people"].click()
    window.grab()  # paints the tiles, which asks for their covers
    yield 1500
    shot("04-people")
    window.sidebar.rows["albums"].click()
    for i, name in enumerate(("Family", "Garden", "Pets")):
        album = db.create_album(window.conn, name)
        ids = [p.photo_id for p in window.photos]
        db.add_photos_to_album(window.conn, album, ids[60 * i : 60 * i + 20])
    window.refresh_sidebar()
    window.grab()
    yield 1500
    shot("05-albums")
    window.sidebar.rows["sources"].click()
    yield 500
    shot("06-sources")
    window.sidebar.rows["settings"].click()
    yield 500
    check(window.pages.currentWidget() is window.settings_page, "Settings is a page")
    shot("07-settings")


SCENARIOS = {
    "albums": albums_scenario,
    "info": info_scenario,
    "pages": pages_scenario,
    "people": people_scenario,
    "people-page": people_page_scenario,
    "faces": faces_scenario,
}


# --- runner -------------------------------------------------------------------------------


def run(scenario: str, takeout: Path, theme: str, size: tuple[int, int]) -> int:
    def drive() -> Iterator[int]:
        yield from until(lambda: main_window() is not None)
        window = main_window()
        window.resize(*size)
        window.set_theme(theme)
        window.settings_page.set_theme_mode(theme)  # the Settings radio shows the same mode
        yield from SCENARIOS[scenario](window, takeout)
        window.close()

    steps = drive()

    def tick() -> None:
        try:
            QTimer.singleShot(next(steps), tick)
        except StopIteration:
            pass
        except Exception:
            check(False, "scenario crashed:\n" + traceback.format_exc())
            QApplication.quit()

    start_app = imagory_app.ensure_data_folder

    def start_driver_then_app() -> bool:
        QTimer.singleShot(0, tick)  # the QApplication exists by now
        return start_app()

    imagory_app.ensure_data_folder = start_driver_then_app
    imagory_app.run([sys.argv[0]])
    log(f"{len(FAILED)} failed check(s)" if FAILED else "all checks passed")
    return len(FAILED)


def parse_size(text: str) -> tuple[int, int]:
    """``1024x720`` to ``(1024, 720)``."""
    try:
        width, height = (int(n) for n in text.lower().split("x"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected WxH, such as 1280x800: {text!r}") from None
    return width, height


if __name__ == "__main__":  # scan workers re-import this module: never start a second app
    import multiprocessing

    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("scenario", choices=SCENARIOS)
    parser.add_argument("takeout", type=Path, help="a Takeout folder (make_fake_library.py)")
    parser.add_argument("--shots", type=Path, required=True, help="folder for screenshots")
    parser.add_argument("--theme", choices=("light", "dark"), default="light")
    parser.add_argument("--size", type=parse_size, default=(1300, 850), help="window WxH")
    args = parser.parse_args()
    if not os.environ.get("IMAGORY_LIBRARY"):
        sys.exit("Set IMAGORY_LIBRARY to a scratch folder: this never touches the real library.")
    args.shots.mkdir(parents=True, exist_ok=True)
    SHOTS = args.shots
    sys.exit(run(args.scenario, args.takeout.resolve(), args.theme, args.size))
