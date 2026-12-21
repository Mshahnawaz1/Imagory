"""Shared dialog parts: the button order and the destructive confirmation (offscreen Qt)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox, QPushButton  # noqa: E402

from imagory.ui import dialogs, theme  # noqa: E402

YES, CANCEL = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.Cancel


@pytest.fixture
def themed(qapp):
    before = qapp.styleSheet()
    qapp.setStyleSheet(theme.stylesheet(theme.LIGHT))
    yield qapp
    qapp.setStyleSheet(before)


def left_to_right(widget) -> list[str]:
    widget.show()
    QApplication.processEvents()
    buttons = widget.findChildren(QPushButton)
    buttons.sort(key=lambda b: b.mapTo(widget, b.rect().topLeft()).x())
    return [b.text().replace("&", "") for b in buttons]


def test_every_dialog_puts_cancel_left_of_the_primary_button(themed, qtbot):
    standard = QDialogButtonBox.StandardButton
    box = QDialogButtonBox(standard.Ok | standard.Cancel)
    message = QMessageBox()
    message.setStandardButtons(YES | CANCEL)
    for widget in (box, message):
        qtbot.addWidget(widget)
    assert left_to_right(box) == ["Cancel", "OK"]
    assert left_to_right(message) == ["Cancel", "Yes"]


def run_confirm(press) -> tuple[bool, dict]:
    seen: dict = {}

    def answer():
        box = QApplication.activeModalWidget()
        seen["order"] = left_to_right(box)
        seen["texts"] = (box.text(), box.informativeText(), box.textFormat())
        seen["variants"] = {b.text(): b.property("variant") for b in box.buttons()}
        seen["default"] = box.defaultButton().text().replace("&", "")
        seen["colours"] = {b.text(): b.palette().color(b.foregroundRole()) for b in box.buttons()}
        press(box)

    QTimer.singleShot(0, answer)
    result = dialogs.confirm_destructive(None, "Delete <b>x</b>?", "Photos stay.", "Delete")
    return result, seen


def test_destructive_confirmation(themed):
    def delete(box):
        next(b for b in box.buttons() if b.text() == "Delete").click()

    confirmed, seen = run_confirm(delete)
    assert confirmed
    assert seen["order"] == ["Cancel", "Delete"]
    assert seen["texts"] == ("Delete <b>x</b>?", "Photos stay.", Qt.TextFormat.PlainText)
    assert seen["variants"]["Delete"] == "destructive"
    # as painted: error text on the action, and Cancel not dressed as the primary button
    assert seen["colours"] == {
        "Delete": QColor(theme.LIGHT.error),
        "Cancel": QColor(theme.LIGHT.text),
    }
    assert seen["default"] == "Cancel"


@pytest.mark.parametrize("key", [Qt.Key.Key_Escape, Qt.Key.Key_Return])
def test_destructive_confirmation_keeps_everything_on_esc_and_enter(themed, key):
    confirmed, _ = run_confirm(lambda box: QTest.keyClick(box.focusWidget() or box, key))
    assert not confirmed
