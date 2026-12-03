"""The main window and the controllers that run its sources, scans, Takeout cleanup and
face runs."""

from imagory.ui.main_window.cleanup import CleanedAdd, CleanupController
from imagory.ui.main_window.face_groups import FaceGroupsController
from imagory.ui.main_window.faces import FacesController
from imagory.ui.main_window.scan import ScanController, results_text, summary_text
from imagory.ui.main_window.source_actions import SourceActions
from imagory.ui.main_window.window import (
    PAGE_EMPTY,
    PAGE_GRID,
    PAGE_GROUPS,
    PAGE_PEOPLE,
    PAGE_VIEWER,
    SIDEBAR_SETTING,
    THUMBNAIL_LEVELS,
    EmptyPage,
    MainWindow,
)

__all__ = [
    "PAGE_EMPTY",
    "PAGE_GRID",
    "PAGE_GROUPS",
    "PAGE_PEOPLE",
    "PAGE_VIEWER",
    "SIDEBAR_SETTING",
    "THUMBNAIL_LEVELS",
    "CleanedAdd",
    "CleanupController",
    "EmptyPage",
    "FaceGroupsController",
    "FacesController",
    "MainWindow",
    "ScanController",
    "SourceActions",
    "results_text",
    "summary_text",
]
