"""The ⋯ action of the selection action bar (docs/ui-revamp.md §6.1)."""

from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QWidget


def more_action(parent: QWidget) -> QAction:
    """A ⋯ action that opens its own menu; fill ``action.menu()`` with the extra actions.

    Pass it to ``PageHeader.set_selection_actions`` with the others."""
    action = QAction(parent)
    action.setProperty("icon_name", "ellipsis")
    action.setToolTip("More selection actions")
    action.setMenu(QMenu(parent))
    return action
