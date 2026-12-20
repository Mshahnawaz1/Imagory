"""Imagory's look: one palette per colour scheme and one Qt stylesheet.

Everything visual that is not a custom-painted widget is tuned here. The grid paints with the
palette (Base is the paper colour, Highlight the selection outline), so ``apply_theme`` sets both.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from imagory import db, paths, preferences
from imagory.ui.icons import asset_path
from imagory.ui.popups import PopupStyle

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Tokens:
    """One theme's colours (plan §4). Dark and light have the same keys."""

    canvas: str  # page background, grid
    surface: str  # sidebar, header, cards
    surface_raised: str  # popovers, menus, dialogs
    surface_inset: str  # inputs, wells
    hover: str
    pressed: str
    border_subtle: str  # decorative dividers only
    border_control: str  # input and secondary-button outlines
    accent: str
    accent_hover: str
    accent_pressed: str
    on_accent: str
    selected: str  # selected nav row, tab
    selected_text: str
    focus: str
    text: str
    text_secondary: str
    text_muted: str
    text_disabled: str
    success: str
    warning: str
    error: str
    info: str
    photo_canvas: str  # viewer background
    photo_overlay: str  # viewer bars and buttons
    photo_overlay_text: str
    photo_accent: str  # selection, focus and face boxes on photo_canvas


DARK = Tokens(
    canvas="#121513",
    surface="#191D1A",
    surface_raised="#232824",
    surface_inset="#101310",
    hover="#2B312C",
    pressed="#303830",
    border_subtle="#343B35",
    border_control="#707B70",
    accent="#A8C66C",
    accent_hover="#B6D17F",
    accent_pressed="#96B45C",
    on_accent="#151B11",
    selected="#293425",
    selected_text="#B6D17F",
    focus="#A8C66C",
    text="#E3E7E1",
    text_secondary="#B1B9B0",
    text_muted="#929C92",
    text_disabled="#626B63",
    success="#80B99A",
    warning="#D6B36A",
    error="#D98B8B",
    info="#8BAECF",
    photo_canvas="#181818",
    photo_overlay="#202020",
    photo_overlay_text="#F1F1F1",
    photo_accent="#A8C66C",
)

LIGHT = Tokens(
    canvas="#F5F6F2",
    surface="#FFFFFF",
    surface_raised="#FFFFFF",
    surface_inset="#EBEEE7",
    hover="#E8ECE4",
    pressed="#DFE5D9",
    border_subtle="#D5DAD1",
    border_control="#818B7D",
    accent="#526C30",
    accent_hover="#455D27",
    accent_pressed="#394D21",
    on_accent="#FFFFFF",
    selected="#E3EBD8",
    selected_text="#435D28",
    focus="#526C30",
    text="#20251F",
    text_secondary="#505A4E",
    text_muted="#5F6A5D",
    text_disabled="#92998E",
    success="#276844",
    warning="#805700",
    error="#A83238",
    info="#315F91",
    photo_canvas="#252525",
    photo_overlay="#202020",
    photo_overlay_text="#F1F1F1",
    photo_accent="#A8C66C",
)

_active = DARK


def tokens() -> Tokens:
    """The tokens of the theme applied last, for custom-painted widgets."""
    return _active


SYSTEM, LIGHT_MODE, DARK_MODE = "system", "light", "dark"
THEME_MODES = (SYSTEM, LIGHT_MODE, DARK_MODE)
THEME_SETTING = "theme"
_MODE_PROPERTY = "imagory_theme_mode"


def normalize_mode(value: str | None) -> str:
    """A stored value as a known theme mode; anything unknown means System."""
    return value if value in THEME_MODES else SYSTEM


def resolve_dark(mode: str, os_dark: bool) -> bool:
    """Whether to use the dark palette for a theme mode and the OS scheme."""
    mode = normalize_mode(mode)
    return os_dark if mode == SYSTEM else mode == DARK_MODE


def is_dark(app: QApplication, mode: str = SYSTEM) -> bool:
    os_dark = app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    return resolve_dark(mode, os_dark)


def load_mode(conn: sqlite3.Connection) -> str:
    """The saved theme mode, from ``ui.json``. Before that file exists, the mode older versions
    saved in the database is copied into it once; the database value is kept (never deleted)."""
    if not paths.ui_prefs_path().exists():
        mode = normalize_mode(db.get_setting(conn, THEME_SETTING))
        try:
            save_mode(mode)
        except OSError:
            log.warning("Could not save the theme to %s", paths.ui_prefs_path(), exc_info=True)
        return mode
    return normalize_mode(preferences.load().theme)


def save_mode(mode: str) -> None:
    preferences.save(replace(preferences.load(), theme=normalize_mode(mode)))


def current_mode(app: QApplication) -> str:
    return normalize_mode(app.property(_MODE_PROPERTY))


def on_os_scheme_changed(app: QApplication) -> None:
    """Re-theme after the OS scheme flips, but only when following the OS."""
    if current_mode(app) == SYSTEM:
        apply_theme(app)


def make_palette(t: Tokens) -> QPalette:
    p = QPalette()
    roles = {
        QPalette.ColorRole.Window: t.canvas,
        QPalette.ColorRole.WindowText: t.text,
        QPalette.ColorRole.Base: t.canvas,
        QPalette.ColorRole.AlternateBase: t.surface,
        QPalette.ColorRole.Text: t.text,
        QPalette.ColorRole.PlaceholderText: t.text_muted,
        QPalette.ColorRole.Button: t.surface,
        QPalette.ColorRole.ButtonText: t.text,
        QPalette.ColorRole.ToolTipBase: t.surface_raised,
        QPalette.ColorRole.ToolTipText: t.text,
        QPalette.ColorRole.Highlight: t.selected,
        QPalette.ColorRole.HighlightedText: t.selected_text,
        QPalette.ColorRole.Link: t.accent,
    }
    for role, colour in roles.items():
        p.setColor(role, QColor(colour))
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor(t.text_disabled))
    return p


def _translucent(hex_colour: str, alpha: float = 0.35) -> str:
    """``#RRGGBB`` as a translucent ``rgba()``, so text in either theme colour reads on it."""
    r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r}, {g}, {b}, {alpha})"


def stylesheet(t: Tokens) -> str:
    """The Qt stylesheet for the component states in plan §7.

    A focus ring is a 2 px ``focus`` border; the control's padding shrinks by 1 px so it does
    not change size. Sizes are logical pixels. No font family is set here.
    """
    chevron = asset_path("choice-chevron.svg").as_posix()
    return f"""
QMainWindow {{ background: {t.canvas}; }}
QDialog {{ background: {t.surface_raised}; }}
QMenu, QListView#choice-popup, QListView#completion-popup, QCalendarWidget {{
    background: {t.surface_raised}; color: {t.text}; border: 1px solid {t.border_control};
    selection-background-color: {t.selected}; selection-color: {t.selected_text};
    border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 5px 24px; min-height: 20px; border-radius: 4px; color: {t.text}; }}
QMenu::item:selected {{
    background: {t.selected}; color: {t.selected_text}; }}
QMenu::item:disabled {{
    color: {t.text_disabled}; background: transparent; }}
QMenu#destructive-menu::item:default:enabled {{ color: {t.error}; font-weight: 400; }}
QMenu::indicator {{ width: 14px; height: 14px; }}
QMenu::separator {{ height: 1px; background: {t.border_subtle}; margin: 4px 6px; }}
QDialogButtonBox {{ button-layout: 3; }} /* every dialog: Cancel left of the primary button */

QToolButton {{ border: 1px solid transparent; border-radius: 6px; padding: 5px 10px;
    color: {t.text_secondary}; background: transparent; }}
QToolButton:hover {{ background: {t.hover}; }}
QToolButton:pressed {{ background: {t.pressed}; }}
QToolButton:checked {{ background: {t.selected}; color: {t.selected_text}; }}
QToolButton:focus {{ border: 2px solid {t.focus}; padding: 4px 9px; }}
QToolButton:disabled {{ color: {t.text_disabled}; background: transparent; }}
QToolButton#filter-source, QToolButton[variant="secondary"] {{
    background: {t.surface}; border: 1px solid {t.border_control};
    color: {t.text}; padding: 4px 10px; }}
QToolButton#filter-source:focus, QToolButton[variant="secondary"]:focus {{
    border: 2px solid {t.focus}; padding: 3px 9px; }}
QToolButton#header-icon::menu-indicator, QToolButton[icon-menu="true"]::menu-indicator {{
    image: none; }}
QToolButton[dropdown="true"], QToolButton#filter-source[dropdown="true"] {{
    padding-right: 23px; }}
QToolButton[dropdown="true"]:focus, QToolButton#filter-source[dropdown="true"]:focus {{
    padding-right: 22px; }}
QToolButton[dropdown="true"]::menu-indicator {{
    subcontrol-origin: padding; subcontrol-position: center right; right: 7px; }}
QPushButton::menu-indicator {{ subcontrol-origin: padding; subcontrol-position: center right; }}
QToolButton#tile-menu {{ background: {t.photo_overlay}; border-radius: 14px; padding: 0; }}
QToolButton#tile-menu:hover {{ background: {t.photo_canvas}; }}
QToolButton#tile-menu:focus {{ border: 2px solid {t.photo_accent}; padding: 0; }}

QPushButton {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.border_control};
    border-radius: 6px; padding: 0 12px; min-height: 34px; }}
QPushButton:hover {{ background: {t.hover}; }}
QPushButton:pressed {{ background: {t.pressed}; }}
QPushButton:focus {{ border: 2px solid {t.focus}; padding: 0 11px; }}
QPushButton:checked {{ background: {t.selected}; color: {t.selected_text};
    border-color: {t.accent}; }}
QPushButton:disabled {{ background: {t.surface}; color: {t.text_disabled};
    border-color: {t.border_subtle}; }}
QPushButton:default, QPushButton#primary, QPushButton[variant="primary"],
QToolButton[variant="primary"] {{
    background: {t.accent}; color: {t.on_accent}; border: 1px solid {t.accent}; }}
QPushButton:default:hover, QPushButton#primary:hover, QPushButton[variant="primary"]:hover,
QToolButton[variant="primary"]:hover {{
    background: {t.accent_hover}; border-color: {t.accent_hover}; }}
QPushButton:default:pressed, QPushButton#primary:pressed,
QPushButton[variant="primary"]:pressed, QToolButton[variant="primary"]:pressed {{
    background: {t.accent_pressed}; border-color: {t.accent_pressed}; }}
QPushButton:default:focus, QPushButton#primary:focus, QPushButton[variant="primary"]:focus,
QToolButton[variant="primary"]:focus {{
    border: 2px solid {t.on_accent}; }}
QPushButton:default:disabled, QPushButton#primary:disabled,
QPushButton[variant="primary"]:disabled, QToolButton[variant="primary"]:disabled {{
    background: {t.surface_inset}; color: {t.text_disabled}; border-color: {t.surface_inset}; }}
QPushButton[variant="secondary"] {{ background: {t.surface}; color: {t.text};
    border: 1px solid {t.border_control}; }}
QPushButton[variant="secondary"]:hover {{ background: {t.hover}; }}
QPushButton[variant="secondary"]:pressed {{ background: {t.pressed}; }}
QPushButton[variant="secondary"]:focus {{ border: 2px solid {t.focus}; }}
QPushButton[variant="secondary"]:disabled {{ color: {t.text_disabled};
    border-color: {t.border_subtle}; }}
QPushButton[variant="ghost"] {{ background: transparent; color: {t.text_secondary};
    border: 1px solid transparent; }}
QPushButton[variant="ghost"]:hover {{ background: {t.hover}; }}
QPushButton[variant="ghost"]:pressed {{ background: {t.pressed}; }}
QPushButton[variant="ghost"]:focus {{ border: 2px solid {t.focus}; }}
QPushButton[variant="ghost"]:disabled {{ background: transparent; color: {t.text_disabled}; }}
QPushButton[variant="destructive"] {{ background: {t.surface}; color: {t.error};
    border: 1px solid {t.error}; }}
QPushButton[variant="destructive"]:hover {{ background: {t.hover}; color: {t.error}; }}
QPushButton[variant="destructive"]:pressed {{ background: {t.pressed}; }}
QPushButton[variant="destructive"]:focus {{ border: 2px solid {t.focus}; }}
QPushButton[variant="destructive"]:disabled {{ color: {t.text_disabled};
    border-color: {t.border_subtle}; }}
QPushButton#chip {{ background: {t.surface_raised}; border: 1px solid {t.border_subtle};
    border-radius: 12px; padding: 0 10px; min-height: 22px; color: {t.text}; }}
QPushButton#chip:hover {{ background: {t.hover}; }}
QPushButton#chip:focus {{ border: 2px solid {t.focus}; padding: 0 9px; }}

QAbstractButton[nav="true"] {{ background: transparent; color: {t.text_secondary};
    border: 0; border-left: 3px solid transparent; border-radius: 6px; padding: 0 12px;
    min-height: 36px; text-align: left; }}
QAbstractButton[nav="true"]:hover {{ background: {t.hover}; }}
QAbstractButton[nav="true"]:pressed {{ background: {t.pressed}; }}
QAbstractButton[nav="true"]:checked {{ background: {t.selected}; color: {t.selected_text};
    border-left: 3px solid {t.accent}; }}
QAbstractButton[nav="true"]:focus {{ border: 2px solid {t.focus}; }}

QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {t.text_secondary}; padding: 8px 14px;
    border: 0; border-bottom: 2px solid transparent; }}
QTabBar::tab:hover {{ background: {t.hover}; }}
QTabBar::tab:selected {{ color: {t.text}; border-bottom: 2px solid {t.accent}; }}
QTabBar::tab:selected:focus {{ border: 2px solid {t.focus}; border-radius: 6px;
    padding: 6px 12px; }}
QTabWidget::pane {{ border: 0; border-top: 1px solid {t.border_subtle}; }}

QLineEdit, QComboBox, QDateEdit, QSpinBox, QPlainTextEdit, QTextEdit {{
    background: {t.surface_inset}; color: {t.text}; border: 1px solid {t.border_control};
    border-radius: 6px; padding: 4px 8px; selection-background-color: {t.selected};
    selection-color: {t.selected_text}; }}
QLineEdit, QComboBox, QDateEdit, QSpinBox {{ min-height: 26px; }}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QSpinBox:focus, QPlainTextEdit:focus,
QTextEdit:focus {{ border: 2px solid {t.focus}; padding: 3px 7px; }}
QLineEdit[invalid="true"], QComboBox[invalid="true"], QDateEdit[invalid="true"] {{
    border: 2px solid {t.error}; padding: 3px 7px; }}
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled, QSpinBox:disabled {{
    color: {t.text_disabled}; border-color: {t.border_subtle}; }}
QComboBox, QDateEdit[calendarPopup="true"] {{ padding-right: 25px; }}
QComboBox:focus, QDateEdit[calendarPopup="true"]:focus {{ padding-right: 24px; }}
QComboBox:hover, QDateEdit[calendarPopup="true"]:hover {{ background: {t.hover}; }}
QComboBox::drop-down, QDateEdit[calendarPopup="true"]::drop-down {{
    subcontrol-origin: padding; subcontrol-position: center right; border: 0; width: 23px; }}
QComboBox::down-arrow, QDateEdit[calendarPopup="true"]::down-arrow {{
    image: url("{chevron}"); width: 14px; height: 14px; }}
QListView#choice-popup, QListView#completion-popup {{ outline: 0; }}
QLabel#error, QLabel[tone="error"] {{ color: {t.error}; }}
QLabel[tone="warning"] {{ color: {t.warning}; }}
QLabel[step] {{ border-radius: 6px; padding: 3px 8px; }}
QLabel[step="done"] {{ color: {t.text_secondary}; }}
QLabel[step="current"] {{ background: {t.selected}; color: {t.selected_text};
    font-weight: 600; }}
QLabel[step="todo"] {{ color: {t.text_muted}; }}

QCheckBox, QRadioButton {{ spacing: 8px; outline: 0; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: {t.text_disabled}; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px;
    border: 1px solid {t.border_control}; background: {t.surface_inset}; }}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ background: {t.hover}; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: {t.accent};
    border-color: {t.accent}; }}
QCheckBox::indicator:focus, QRadioButton::indicator:focus {{ border: 2px solid {t.focus}; }}
QCheckBox::indicator:checked:focus, QRadioButton::indicator:checked:focus {{
    border: 2px solid {t.text}; }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
    border-color: {t.border_subtle}; background: {t.surface}; }}

QProgressBar {{ border: 1px solid {t.border_subtle}; border-radius: 4px;
    background: {t.surface_inset}; text-align: center; height: 14px; color: {t.text}; }}
QProgressBar::chunk {{ background: {t.accent}; border-radius: 3px; }}
QProgressBar#labelled {{ height: 24px; color: {t.text}; }}
QProgressBar#labelled::chunk {{ background: {_translucent(t.accent)}; }}
QToolTip {{ background: {t.surface_raised}; color: {t.text}; border: 1px solid {t.border_subtle};
    border-radius: 6px; padding: 4px 8px; }}

QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {t.border_subtle}; border-radius: 4px;
    min-height: 36px; margin: 2px; }}
QScrollBar::handle:vertical:hover {{ background: {t.border_control}; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: {t.border_subtle}; border-radius: 4px;
    min-width: 36px; margin: 2px; }}
QScrollBar::handle:horizontal:hover {{ background: {t.border_control}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QListWidget, QTableWidget, QTreeWidget {{ background: {t.surface};
    border: 1px solid {t.border_subtle}; border-radius: 6px; outline: 0; }}
QListWidget:focus, QTableWidget:focus, QTreeWidget:focus {{ border: 2px solid {t.focus}; }}
QListWidget::item {{ padding: 4px 6px; border-radius: 6px; }}
QListWidget::item:hover {{ background: {t.hover}; }}
QListWidget::item:selected {{ background: {t.selected}; color: {t.selected_text}; }}
QHeaderView::section {{ background: {t.surface_inset}; color: {t.text_secondary}; border: 0;
    border-bottom: 1px solid {t.border_subtle}; padding: 4px 8px; }}
QSlider::groove:horizontal {{ height: 4px; background: {t.border_subtle}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {t.accent}; width: 14px; margin: -5px 0;
    border-radius: 7px; }}
QSlider::handle:horizontal:focus {{ border: 2px solid {t.focus}; }}

QFrame#sidebar {{ background: {t.surface}; border: 0; border-right: 1px solid {t.border_subtle}; }}
QScrollArea#sidebar-scroll, QWidget#sidebar-links {{ background: {t.surface}; }}
QScrollArea#sidebar-scroll QScrollBar:vertical {{ width: 6px; }}
QFrame#sidebar QPushButton[nav="true"] {{ padding: 0 8px; }}
QFrame#sidebar QPushButton[nav="true"]:focus {{ padding: 0 8px 0 9px; }}
QLabel#sidebar-heading, QLabel#muted {{ color: {t.text_muted}; }}
QFrame#hairline {{ background: {t.border_subtle}; border: 0; }}
QFrame[card="true"] {{ background: {t.surface}; border: 1px solid {t.border_subtle};
    border-radius: 8px; }}
QLabel#card-heading, QLabel#dialog-title,
QMessageBox[confirm="true"] QLabel#qt_msgbox_label {{ font-size: 16px; font-weight: 600; }}
QMessageBox[confirm="true"] QLabel#qt_msgbox_informativelabel {{ min-width: 320px; }}
QLabel#card-subheading {{ font-weight: 600; }}
QFrame[result="true"] {{ background: {t.surface}; border: 1px solid {t.border_subtle};
    border-radius: 8px; }}
QScrollArea#result-scroll, QScrollArea#result-scroll > QWidget,
QWidget#result-scroll-body {{ background: transparent; }}
QLabel#result-heading {{ font-size: 17px; font-weight: 600; }}
QLabel#result-heading[tone="success"] {{ color: {t.success}; }}
QFrame#activity {{ border: 2px solid transparent; border-radius: 6px; }}
QFrame#activity:focus {{ border-color: {t.focus}; }}
QFrame#activity:hover {{ background: {t.hover}; }}
QProgressBar#activity-bar {{ border: 0; border-radius: 2px; background: {t.surface_inset}; }}
QProgressBar#activity-bar::chunk {{ background: {t.accent}; border-radius: 2px; }}
QWidget#page-header {{ background: {t.surface}; border-bottom: 1px solid {t.border_subtle}; }}
QWidget#editor-toolbar {{ background: {t.surface}; border-bottom: 1px solid {t.border_subtle}; }}
QScrollArea#editor-tools {{ border-left: 1px solid {t.border_subtle}; }}
QWidget#editor-tool-panel {{ background: {t.surface_raised}; }}
QPushButton[editor-ratio="true"] {{ padding-left: 4px; padding-right: 4px; }}
QPushButton[editor-icon="true"] {{ padding-left: 6px; padding-right: 6px; }}
QPushButton[editor-icon="true"]:checked {{ background: {t.selected}; border-color: {t.accent}; }}
QTabWidget#editor-tabs QTabBar::tab {{ padding-left: 2px; padding-right: 2px; }}
QToolButton#header-icon, QToolButton#activity-cancel {{ padding: 0; }}
QToolButton#tile-menu {{ background: {t.photo_overlay}; padding: 0; }}
QToolButton#tile-menu:hover {{ background: {t.photo_overlay}; border-color: {t.photo_accent}; }}
QToolButton#tile-menu:focus {{ border: 2px solid {t.photo_accent}; padding: 0; }}
QToolButton#breadcrumb {{ padding: 4px 6px; }}
QLabel#folder-chosen {{ color: {t.accent}; font-weight: 600; }}
QWidget#filter-bar {{ background: {t.surface};
    border-bottom: 1px solid {t.border_subtle}; }}
QLabel#page-title {{ font-size: 20px; font-weight: 600; }}
"""


def apply_theme(app: QApplication, mode: str | None = None) -> None:
    """Use the Fusion style (it follows the palette and stylesheet on every platform) and
    the colours for the chosen mode (System follows the OS). Without ``mode`` the mode
    applied last is kept."""
    mode = current_mode(app) if mode is None else normalize_mode(mode)
    # Install Fusion once at startup. Replacing it deletes the style used by live widgets.
    if app.property(_MODE_PROPERTY) is None:
        app.setStyle(PopupStyle())
    app.setProperty(_MODE_PROPERTY, mode)
    global _active
    _active = DARK if is_dark(app, mode) else LIGHT
    app.setPalette(make_palette(_active))
    app.setStyleSheet(stylesheet(_active))
