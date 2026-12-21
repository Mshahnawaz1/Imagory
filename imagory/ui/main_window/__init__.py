"""The main window and the controllers that run its sources, scans, Takeout cleanup, face runs
and albums."""

from imagory.ui.main_window.albums import AlbumsController
from imagory.ui.main_window.cleanup import CleanedAdd, CleanupController
from imagory.ui.main_window.face_groups import FaceGroupsController
from imagory.ui.main_window.faces import FacesController
from imagory.ui.main_window.scan import ScanController, results_text, summary_text
from imagory.ui.main_window.source_actions import SourceActions
from imagory.ui.main_window.window import (
    PAGE_ALBUMS,
    PAGE_EMPTY,
    PAGE_GRID,
    PAGE_PEOPLE,
    PAGE_PLACES,
    PAGE_SETTINGS,
    PAGE_SOURCES,
    PAGE_TRASH,
    MainWindow,
)

__all__ = [
    "PAGE_ALBUMS",
    "PAGE_EMPTY",
    "PAGE_GRID",
    "PAGE_PEOPLE",
    "PAGE_PLACES",
    "PAGE_SETTINGS",
    "PAGE_SOURCES",
    "PAGE_TRASH",
    "AlbumsController",
    "CleanedAdd",
    "CleanupController",
    "FaceGroupsController",
    "FacesController",
    "MainWindow",
    "ScanController",
    "SourceActions",
    "results_text",
    "summary_text",
]
