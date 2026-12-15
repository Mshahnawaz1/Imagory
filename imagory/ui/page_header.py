"""The page header (docs/ui-revamp.md §3, §6.1): one 56 px row with the title and count, an
optional breadcrumb (with a picture and one button beside the title), a slot for search,
Filter, ⓘ and ⋯ (the page's own QMenu).

While photos are selected it becomes the action bar with Clear selection, a count and
actions set with ``set_selection_actions``. No database access.
"""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QAction, QFont, QPalette
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QStackedWidget,
    QStylePainter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from imagory.ui import theme
from imagory.ui.fonts import role_font
from imagory.ui.icons import button_icon

HEIGHT = 56


def _icon_button(parent: QWidget, name: str, tip: str, *, text: str = "") -> QToolButton:
    button = QToolButton(parent)
    button.setObjectName("header-icon")
    button.setProperty("icon_name", name)
    button.setFixedHeight(32)
    if text:
        button.setText(text)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    else:
        button.setFixedWidth(32)
    button.setToolTip(tip)
    button.setAccessibleName(tip)
    return button


class PageHeader(QWidget):
    breadcrumbClicked = Signal()
    selectionCleared = Signal()  # ✕ in the action bar

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("page-header")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(HEIGHT)
        self._stack = QStackedWidget(self)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._stack)

        normal = QWidget(self)
        self.breadcrumb = QToolButton(normal)
        self.breadcrumb.setObjectName("breadcrumb")
        self.breadcrumb.setFont(role_font(13, QFont.Weight.Medium))
        self.breadcrumb.clicked.connect(self.breadcrumbClicked)
        self._slash = QLabel("/", normal)
        self._slash.setObjectName("muted")
        self._lead = QHBoxLayout()  # a picture before the title
        self.title_button = QToolButton(normal)  # one action after the count
        self.title_button.setFixedSize(32, 32)
        self.title = _ElidedLabel(normal)
        self.title.setObjectName("page-title")
        self.title.setFont(role_font(20, QFont.Weight.DemiBold))
        self.count = QLabel(normal)
        self.count.setObjectName("muted")
        self.count.setFont(role_font(12))
        self.search_slot = QWidget(normal)
        self.search_slot.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        slot_row = QHBoxLayout(self.search_slot)
        slot_row.setContentsMargins(0, 0, 0, 0)
        slot_row.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.filter_button = _icon_button(normal, "filter", "Filter")
        self.filter_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.filter_button.setText("Filter")
        self.filter_button.setFixedWidth(84)
        self.info_button = _icon_button(normal, "info", "Info (I)")
        self.info_button.setCheckable(True)
        self.more_button = _icon_button(normal, "ellipsis", "More page actions")
        self.more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        for button in (self.filter_button, self.info_button, self.more_button):
            button.setVisible(False)  # each page shows the ones it uses
        row = QHBoxLayout(normal)
        row.setContentsMargins(24, 0, 16, 0)
        row.setSpacing(8)
        row.addWidget(self.breadcrumb)
        row.addWidget(self._slash)
        row.addLayout(self._lead)
        row.addWidget(self.title)
        row.addWidget(self.count)
        row.addWidget(self.title_button)
        row.addSpacing(8)
        row.addWidget(self.search_slot, 1)
        self._page_widgets = QHBoxLayout()
        row.addLayout(self._page_widgets)
        row.addWidget(self.filter_button)
        row.addWidget(self.info_button)
        row.addWidget(self.more_button)
        self._stack.addWidget(normal)

        selection = QWidget(self)
        self.selection_select_all_button = QToolButton(selection)
        self.selection_select_all_button.setProperty("variant", "primary")
        self.selection_select_all_button.setFixedHeight(32)
        self.selection_select_all_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.clear_button = _icon_button(selection, "x", "Clear selection (Esc)")
        self.clear_button.clicked.connect(self.selectionCleared)
        self.selected_label = QLabel(selection)
        self.selected_label.setFont(role_font(16, QFont.Weight.DemiBold))
        self.selection_scope = _ElidedLabel(selection)
        self.selection_scope.setObjectName("muted")
        self.selection_scope.setFont(role_font(12))
        self._actions_row = QHBoxLayout()
        self._actions_row.setSpacing(4)
        column = QVBoxLayout(selection)
        column.setContentsMargins(24, 2, 16, 2)
        column.setSpacing(0)
        column.addWidget(self.selection_scope)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.selection_select_all_button)
        row.addWidget(self.clear_button)
        row.addWidget(self.selected_label)
        row.addStretch(1)
        row.addLayout(self._actions_row)
        column.addLayout(row)
        self._stack.addWidget(selection)

        self.set_title("")
        self._tint()

    # --- public API ----------------------------------------------------------------------

    def set_title(self, title: str, count: str = "", breadcrumb: str | None = None) -> None:
        """The page's title, its count text, and a breadcrumb back to ``breadcrumb``."""
        self.set_title_extras()
        self.title.setText(title)
        self.set_count(count)
        self.breadcrumb.setText(f"‹ {breadcrumb}" if breadcrumb else "")
        self.breadcrumb.setAccessibleName(f"Back to {breadcrumb}" if breadcrumb else "")
        self.breadcrumb.setVisible(bool(breadcrumb))
        self._slash.setVisible(bool(breadcrumb))
        self._update_selection_scope()

    def set_title_extras(
        self, picture: QWidget | None = None, action: QAction | None = None
    ) -> None:
        """A picture before the title and an icon button for ``action`` (with an ``icon_name``
        property) after the count. ``set_title`` removes both."""
        while self._lead.count():
            self._lead.takeAt(0).widget().hide()
        if picture is not None:
            self._lead.addWidget(picture)
            picture.show()
        for old in self.title_button.actions():
            self.title_button.removeAction(old)
        if action is not None:
            self.title_button.setDefaultAction(action)
            self._tint()
        self.title_button.setVisible(action is not None)

    def set_count(self, text: str) -> None:
        self.count.setText(text)
        self._update_selection_scope()

    def _update_selection_scope(self) -> None:
        breadcrumb = self.breadcrumb.text().removeprefix("‹ ")
        name = self.title.text()
        scope = f"{breadcrumb} / {name}" if breadcrumb else name
        if self.count.text():
            scope = f"{scope}, {self.count.text()}"
        self.selection_scope.setText(scope)

    def set_search_widget(self, widget: QWidget) -> None:
        """Show ``widget`` in the search slot; the others put there before stay in it, hidden.
        (Taken out, a widget its owner then shows would open as a window of its own.)"""
        layout = self.search_slot.layout()
        if layout.indexOf(widget) < 0:
            layout.addWidget(widget)
        for i in range(layout.count()):
            other = layout.itemAt(i).widget()
            other.setVisible(other is widget)

    def add_page_widget(self, widget: QWidget) -> None:
        """A page's own buttons, before Filter, ⓘ and ⋯, hidden until the caller shows them."""
        self._page_widgets.addWidget(widget)
        widget.hide()

    def add_icon_button(self, name: str, tip: str) -> QToolButton:
        """Like :meth:`add_page_widget`, for a new icon button in the header's style."""
        button = _icon_button(self, name, tip)
        self.add_page_widget(button)
        self._tint()
        return button

    def set_menu(self, menu: QMenu | None) -> None:
        """The page's ⋯ menu; ``None`` hides ⋯."""
        self.more_button.setMenu(menu)
        self.more_button.setVisible(menu is not None)

    def set_selection(self, count: int, *, copies: bool = False) -> None:
        """Become the action bar while ``count`` photos are selected, else the header."""
        unit = (" copy" if count == 1 else " copies") if copies else ""
        self.selected_label.setText(f"{count:,}{unit} selected")
        entering = bool(count) and not self.in_selection_mode()
        focus = self.focusWidget()
        had_header_focus = (
            entering and focus is not None and self._stack.widget(0).isAncestorOf(focus)
        )
        self._stack.setCurrentIndex(1 if count else 0)
        if had_header_focus:
            self.clear_button.setFocus()

    def in_selection_mode(self) -> bool:
        return self._stack.currentIndex() == 1

    def set_select_all_action(self, action: QAction) -> None:
        self.selection_select_all_button.setDefaultAction(action)

    def set_selection_actions(self, actions: Iterable[QAction]) -> None:
        """The action bar's buttons, one per action (they follow its text and enabled state).
        An action with an ``icon_name`` property gets that icon in the header's tint, and one
        with a menu opens it on click."""
        while self._actions_row.count():
            old = self._actions_row.takeAt(0).widget()
            if old is not None:
                old.deleteLater()
        for action in actions:
            button = QToolButton(self)
            button.setDefaultAction(action)
            if action.property("icon_only") or not action.text():
                button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
                button.setAccessibleName(action.toolTip())
            else:
                button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            if action.menu() is not None:
                button.setProperty("icon-menu", not bool(action.text()))
                button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            self._actions_row.addWidget(button)
        self._tint()

    def selection_actions(self) -> list[QAction]:
        row = self._actions_row
        return [row.itemAt(i).widget().defaultAction() for i in range(row.count())]

    # --- internals -----------------------------------------------------------------------

    def _tint(self) -> None:
        tokens = theme.tokens()
        for button in self.findChildren(QToolButton, "header-icon"):
            button.setIcon(
                button_icon(
                    button.property("icon_name"), tokens.text_secondary, tokens.text_disabled
                )
            )
        for button in self.findChildren(QToolButton):
            action = button.defaultAction()
            if action is not None and action.property("icon_name"):
                action.setIcon(
                    button_icon(
                        action.property("icon_name"), tokens.text_secondary, tokens.text_disabled
                    )
                )

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
            self._tint()


class _ElidedLabel(QLabel):
    """Allow a long name to shrink without making the header wider than the window."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setAccessibleName(text)
        self._set_full_text_tooltip()

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        hint.setWidth(0)
        return hint

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._set_full_text_tooltip()

    def _set_full_text_tooltip(self) -> None:
        self.setToolTip(self.text() if self.sizeHint().width() > self.width() else "")

    def paintEvent(self, event) -> None:
        if self.sizeHint().width() <= self.width():
            super().paintEvent(event)
            return
        rect = self.contentsRect()
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, rect.width())
        QStylePainter(self).drawItemText(
            rect,
            int(self.alignment()),
            self.palette(),
            self.isEnabled(),
            text,
            QPalette.ColorRole.WindowText,
        )
