"""The empty library and no-results messages (offscreen Qt)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402

from imagory.ui import empty_state  # noqa: E402

pytestmark = pytest.mark.usefixtures("qapp")


def test_empty_library_offers_add_source_with_the_privacy_line(qtbot):
    added = []
    page = empty_state.empty_library(lambda: added.append(True))
    qtbot.addWidget(page)
    page.show()
    assert page.text.text() == empty_state.LIBRARY_TEXT
    assert page.footnote.isVisible() and "nothing leaves this computer" in page.footnote.text()
    assert page.button.text() == "Add source" and page.button.property("variant") == "primary"
    page.button.click()
    assert added == [True]


def test_no_results_covers_its_host_and_follows_its_size(qtbot):
    cleared = []
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(300, 200)
    state = empty_state.no_results(lambda: cleared.append(True))
    state.cover(host)
    host.show()
    assert state.isHidden() and state.title.text() == empty_state.NO_RESULTS
    state.show()
    host.resize(500, 400)
    qtbot.waitUntil(lambda: state.size() == host.size())
    assert not state.footnote.isVisible() and not state.text.isVisible()
    assert not state.picture.pixmap().isNull()
    state.button.click()
    assert cleared == [True]
