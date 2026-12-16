"""The search box, the Filter popover and the chips of the active filters (PRD 8.7).

The window puts ``search_box`` in the page header's search slot and ``attach``es the header's
Filter button, which opens the popover and shows how many filters are on. The bar itself is
the row of chips under the header, visible only while a filter is on. It takes the available
sources, folders and people through setters or callables, and emits ``filterChanged``.
Picking an album opens its grid through a navigation signal.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import replace

from PySide6.QtCore import (
    QDate,
    QEvent,
    QModelIndex,
    QObject,
    QSignalBlocker,
    QSortFilterProxyModel,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QApplication,
    QCompleter,
    QDateEdit,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QWidget,
    QWidgetAction,
)

from imagory.db import PhotoFilter
from imagory.ui.popups import ChoiceBox, style_completion_popup

SOURCE_LABEL = "All sources"
ALL_FOLDERS = "All folders"
ANY_PERSON = "Any person"
ADD_PERSON = "Add another person"
ANY_PLACE = "Any place"
ADD_PLACE = "Add another place"
SUGGESTIONS_SHOWN = 8
NO_DATE = QDate(1900, 1, 1)  # the minimum date stands for "not set" and shows "Any"
# The calendar of an unset date opens on this day. A fixed day for now; it was 1900-01-01.
CALENDAR_START = QDate(2026, 11, 1)

_MATCH_ROLE = Qt.ItemDataRole.UserRole
_CHOICE_ROLE = Qt.ItemDataRole.UserRole + 1

SourceOptions = Iterable[tuple[int, str]]  # (source id, label)
PersonOptions = Iterable[tuple[int, str, int, bool]]  # (person id, name, photo count, hidden)
Chip = tuple[str | int, str, Callable[[], None]]  # stable key, label, removal action


class _SuggestionMatches(QSortFilterProxyModel):
    """Match each search word against the same suggestion, regardless of word order."""

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self._words: tuple[str, ...] = ()

    def set_query(self, text: str) -> None:
        words = tuple(text.casefold().split())
        if words != self._words:
            self.beginFilterChange()
            self._words = words
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        source = self.sourceModel()
        name = (source.index(row, 0, parent).data(_MATCH_ROLE) or "").casefold()
        return bool(self._words) and all(word in name for word in self._words)


class FilterBar(QWidget):
    """The search box, the popover with the other filters, and the chips that show and remove
    the active ones."""

    filterChanged = Signal(PhotoFilter)
    albumRequested = Signal(int)

    DEBOUNCE_MS = 250

    def __init__(
        self,
        parent: QWidget | None = None,
        sources: Callable[[], SourceOptions] | None = None,
        folders: Callable[[int], list[str]] | None = None,
        people: Callable[[], PersonOptions] | None = None,
    ) -> None:
        """``sources()`` returns ``(id, label)`` pairs; ``folders(source_id)`` returns
        relative folder paths (``db.folder_paths``); ``people()`` returns
        ``(id, name, count, hidden)`` rows. All are optional and can be set later."""
        super().__init__(parent)
        self._sources_provider = sources
        self._folders_provider = folders
        self._people_provider = people
        self._sources: list[tuple[int, str]] = []
        self._people: list[tuple[int, str, int, bool]] = []
        self._albums: list[tuple[int, str]] = []
        self._places: list[str] = []
        self._chosen: list[int] = []  # the people filtered on, in the order picked
        self._chosen_places: list[str] = []
        self._suggestions_stale = True
        self._last = PhotoFilter()
        self._favorites_only = False
        self._added_since: str | None = None
        self._pending_folder: str | None = None

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(self.DEBOUNCE_MS)
        self._debounce.timeout.connect(self._emit_if_changed)

        self._text = QLineEdit()
        self._text.setPlaceholderText("Search")
        self._text.setAccessibleName("Search photos")
        self._text.setToolTip(
            "Search file names, folders, people, places and captions, or open an album"
        )
        self._text.setMinimumWidth(80)
        self._text.setClearButtonEnabled(True)
        self.completer = self._build_completer()
        self._suggestion_refresh = QTimer(self)
        self._suggestion_refresh.setSingleShot(True)
        self._suggestion_refresh.timeout.connect(self._refresh_visible_suggestions)
        self._text.textChanged.connect(lambda _text: self._debounce.start())
        self._text.textEdited.connect(self._suggest)
        self._text.installEventFilter(self)

        self._date_from = self._make_date_edit("From date", "Any date")
        self._date_to = self._make_date_edit("To date", "Any")

        self._source_menu = QMenu(self)
        self._source_button = QToolButton()
        self._source_button.setText(SOURCE_LABEL)
        self._source_button.setObjectName("filter-source")
        self._source_button.setProperty("dropdown", True)
        self._source_button.setToolTip("Only photos found in the checked sources")
        self._source_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._source_button.setMenu(self._source_menu)

        self._folder = ChoiceBox()
        self._folder.setAccessibleName("Folder")
        self._folder.setToolTip("Only photos in this folder and its subfolders")
        self._folder.setMinimumContentsLength(8)
        self._folder.setSizeAdjustPolicy(
            ChoiceBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._folder.currentIndexChanged.connect(self._on_changed)

        self._person = ChoiceBox()
        self._person.setAccessibleName("Person")
        self._person.setToolTip("Only photos with this person; pick more to narrow it down")
        self._person.setMinimumContentsLength(8)
        self._person.setSizeAdjustPolicy(
            ChoiceBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._person.addItem(ANY_PERSON, None)
        self._person.setVisible(False)  # shown once there are people
        self._person.activated.connect(self._person_picked)

        self._place = ChoiceBox()
        self._place.setAccessibleName("Place")
        self._place.setToolTip("Show photos from any of the selected places")
        self._place.setMinimumContentsLength(8)
        self._place.setSizeAdjustPolicy(
            ChoiceBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._place.addItem(ANY_PLACE, None)
        self._place.setVisible(False)
        self._place.activated.connect(self._place_picked)

        self._show_only_menu = QMenu(self)
        self.videos_action = self._show_only_menu.addAction("Videos")
        self.duplicates_action = self._show_only_menu.addAction("Duplicates")
        self.missing_action = self._show_only_menu.addAction("Missing")
        self.duplicates_action.setStatusTip("Show the individual files for photos with duplicates")
        self.missing_action.setStatusTip("Show only photos whose files are all missing")
        for action in self._show_only_menu.actions():
            action.setCheckable(True)
            action.toggled.connect(self._on_changed)

        self._show_only_button = QToolButton()
        self._show_only_button.setObjectName("filter-show-only")
        self._show_only_button.setProperty("variant", "secondary")
        self._show_only_button.setProperty("dropdown", True)
        self._show_only_button.setAccessibleName("Show only")
        self._show_only_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._show_only_button.setMenu(self._show_only_menu)

        self._clear = QPushButton("Clear filters")
        self._clear.setFlat(True)
        self._clear.clicked.connect(self.clear)

        self._button: QToolButton | None = None
        self._shown = True
        self._popover = QMenu(self)  # a menu gives the popover its theme and its dismissal
        action = QWidgetAction(self._popover)
        action.setDefaultWidget(self._build_form())
        self._popover.addAction(action)
        self._popover.aboutToShow.connect(lambda: QTimer.singleShot(0, self._focus_filter_form))

        self._chip_row = QHBoxLayout(self)
        self._chip_row.setContentsMargins(24, 8, 16, 8)
        self._chip_row.setSpacing(6)
        self.setObjectName("filter-bar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._chips: list[tuple[Chip, QPushButton]] = []
        self._more = QToolButton(self)
        self._more.setProperty("dropdown", True)
        self._more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._more.setMenu(QMenu(self._more))
        self._more.menu().aboutToShow.connect(self._fill_more_menu)
        self._chip_row.addWidget(self._more)
        self._chip_row.addStretch(1)
        self._chip_row.addWidget(self._clear)

        self.refresh_options()
        self._update_widgets()

    # --- public API ----------------------------------------------------------------------

    def filter(self) -> PhotoFilter:
        """The filter the controls currently show (the text is not debounced here)."""
        folder = self._folder_data()
        source_ids = self._checked_source_ids()
        scope = self._scope_source()  # the only source counts without being checked
        return PhotoFilter(
            text=self._text.text().strip(),
            date_from=self._date_value(self._date_from),
            date_to=self._date_value(self._date_to),
            source_ids=frozenset(source_ids),
            folder=(scope, folder) if folder and scope is not None else None,
            has_duplicates=self.duplicates_action.isChecked(),
            missing=self.missing_action.isChecked(),
            person_ids=frozenset(self._chosen),
            place_names=frozenset(self._chosen_places),
            videos_only=self.videos_action.isChecked(),
            favorites_only=self._favorites_only,
            added_since=self._added_since,
        )

    def set_filter(self, f: PhotoFilter) -> None:
        """Show ``f`` in the controls and emit ``filterChanged`` if it differs from the last
        filter emitted. A folder pins the source picker to the folder's source (same results)."""
        self._debounce.stop()
        self._favorites_only = f.favorites_only
        self._added_since = f.added_since
        kept_places = [name for name in self._chosen_places if name in f.place_names]
        self._chosen_places = kept_places + sorted(f.place_names.difference(kept_places))
        self._fill_places()
        source_ids = set(f.source_ids)
        if f.folder is not None:
            source_ids = {f.folder[0]}
        if self._text.text() != f.text:
            self.completer.popup().hide()
        with QSignalBlocker(self._text):
            self._text.setText(f.text)
        for edit, value in ((self._date_from, f.date_from), (self._date_to, f.date_to)):
            with QSignalBlocker(edit):
                edit.setDate(QDate.fromString(value, Qt.DateFormat.ISODate) if value else NO_DATE)
        for action in self._source_menu.actions():
            with QSignalBlocker(action):
                action.setChecked(action.data() in source_ids)
        listed = {person[0] for person in self._people}
        kept = [i for i in self._chosen if i in f.person_ids]
        self._chosen = kept + sorted((f.person_ids & listed) - set(kept))
        self._fill_people()
        with QSignalBlocker(self.duplicates_action):
            self.duplicates_action.setChecked(f.has_duplicates)
        with QSignalBlocker(self.missing_action):
            self.missing_action.setChecked(f.missing)
        with QSignalBlocker(self.videos_action):
            self.videos_action.setChecked(f.videos_only)
        self._pending_folder = f.folder[1] if f.folder else None
        self._reload_folders()
        self._emit_if_changed()

    @property
    def search_box(self) -> QLineEdit:
        """The search field, for the page header's search slot."""
        return self._text

    def attach(self, button: QToolButton) -> None:
        """Make ``button`` (the header's Filter button) open the popover and show the number
        of active filters."""
        self._button = button
        button.setMenu(self._popover)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button.setFixedWidth(104)
        self._update_widgets()

    def set_shown(self, shown: bool) -> None:
        """Show the search box, the Filter button and, while a filter is on, the chips."""
        self._shown = shown
        self._text.setVisible(shown)
        if self._button is not None:
            self._button.setVisible(shown)
        self._layout_chips()

    def _focus_filter_form(self) -> None:
        if self._popover.isVisible():
            if self._button is not None:
                last_x = self._button.mapToGlobal(self._button.rect().topRight()).x() + 1
                left = self._button.screen().availableGeometry().left()
                self._popover.move(max(left, last_x - self._popover.width()), self._popover.y())
            self._source_button.setFocus(Qt.FocusReason.PopupFocusReason)

    def clear(self) -> None:
        self.set_filter(PhotoFilter())

    def show_clear_button(self, visible: bool) -> None:
        if self._clear.isHidden() == visible:
            self._clear.setVisible(visible)
            self._layout_chips()

    def set_sources(self, sources: SourceOptions) -> None:
        """Replace the source choices, keeping the checked ones that still exist."""
        keep = {i for i in self._checked_source_ids()}
        self._sources = list(sources)
        self._invalidate_suggestions()
        self._source_menu.clear()
        for source_id, label in self._sources:
            action = self._source_menu.addAction(label)
            action.setCheckable(True)
            action.setData(source_id)
            action.setChecked(source_id in keep)
            action.toggled.connect(self._on_sources_changed)
        self._reload_folders()
        self._emit_if_changed()

    def set_people(self, people: PersonOptions) -> None:
        """Replace the person choices. Chosen people stay if they are still listed; the
        others are dropped from the filter. The control is hidden when there are none.
        Hidden people can be picked in the popover but are never suggested by the search."""
        self._people = list(people)
        listed = {person[0] for person in self._people}
        self._chosen = [i for i in self._chosen if i in listed]
        self._fill_people()
        self._person.setVisible(bool(self._people))
        self._person_label.setVisible(bool(self._people))
        self._update_widgets()
        self._emit_if_changed()

    def person_name(self, person_id: int) -> str | None:
        """The listed name of a person."""
        return next((name for i, name, *_ in self._people if i == person_id), None)

    def set_albums(self, albums: Iterable[tuple[int, str]]) -> None:
        choices = list(albums)
        if choices != self._albums:
            self._albums = choices
            self._invalidate_suggestions()

    def set_places(self, places: Iterable[str]) -> None:
        names = list(places)
        if names != self._places:
            self._places = names
            self._fill_places()

    def suggestions(self) -> list[tuple[str, str, tuple[str, object]]]:
        """The search suggestions as (text to match, text to show, choice)."""
        found = [
            (name, f"{name}  · person", ("person", i))
            for i, name, _count, hidden in self._people
            if not hidden and i not in self._chosen
        ]
        found.extend(
            (name, f"{name}  · place", ("place", name))
            for name in self._places
            if name not in self._chosen_places
        )
        found.extend((name, f"{name}  · album", ("album", i)) for i, name in self._albums)
        if self._folders_provider is None:
            return found
        for source_id, label in self._sources:
            where = f" in {label}" if len(self._sources) > 1 else ""
            found += [
                (path, f"{path}  · folder{where}", ("folder", (source_id, path)))
                for path in self._folders_provider(source_id)
            ]
        return found

    def choose(self, kind: str, value) -> None:
        """Open a selected collection or replace the typed search with its filter."""
        if kind == "album":
            self.albumRequested.emit(value)
            return
        f = replace(self.filter(), text="")
        if kind == "person":
            f = replace(f, person_ids=f.person_ids | {value})
        elif kind == "place":
            f = replace(f, place_names=f.place_names | {value})
        elif kind == "folder":
            f = replace(f, folder=value)
        else:
            raise ValueError(f"Unknown search suggestion kind: {kind}")
        self.set_filter(f)

    def set_providers(
        self,
        sources: Callable[[], SourceOptions] | None = None,
        folders: Callable[[int], list[str]] | None = None,
        people: Callable[[], PersonOptions] | None = None,
    ) -> None:
        if sources is not None:
            self._sources_provider = sources
        if folders is not None:
            self._folders_provider = folders
        if people is not None:
            self._people_provider = people
        self.refresh_options()

    def refresh_options(self) -> None:
        """Re-query the providers, e.g. after a scan or when sources change."""
        self._invalidate_suggestions()
        if self._sources_provider is not None:
            self.set_sources(self._sources_provider())
        else:
            self._reload_folders()
        if self._people_provider is not None:
            self.set_people(self._people_provider())

    # --- internals -----------------------------------------------------------------------

    def _build_completer(self) -> QCompleter:
        """The search box's suggestion list. It is only attached with ``setWidget``, so
        picking a suggestion runs :meth:`choose` without inserting the popup label."""
        completer = QCompleter(self)
        self._suggestion_model = QStandardItemModel(completer)
        self._suggestion_matches = _SuggestionMatches(completer)
        self._suggestion_matches.setSourceModel(self._suggestion_model)
        completer.setModel(self._suggestion_matches)
        completer.setWidget(self._text)
        completer.setMaxVisibleItems(SUGGESTIONS_SHOWN)
        style_completion_popup(completer.popup())
        completer.activated[QModelIndex].connect(
            lambda index: self.choose(*index.data(_CHOICE_ROLE))
        )
        return completer

    def _invalidate_suggestions(self) -> None:
        self._suggestions_stale = True
        self._suggestion_refresh.start(0)

    def _refresh_visible_suggestions(self) -> None:
        if self._text.isVisible() and (self._text.hasFocus() or self.completer.popup().isVisible()):
            self._suggest(self._text.text())

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._text:
            if (
                event.type() == QEvent.Type.FocusIn
                and event.reason() != Qt.FocusReason.PopupFocusReason
            ):
                self._suggestion_refresh.start(0)
            if (
                event.type() == QEvent.Type.KeyPress
                and event.key() == Qt.Key.Key_Down
                and not self.completer.popup().isVisible()
            ):
                self._suggest(self._text.text())
                return self.completer.popup().isVisible()
        return super().eventFilter(watched, event)

    def _suggest(self, text: str) -> None:
        """Show the suggestions matching what has been typed."""
        if not text.strip():
            self._suggestion_matches.set_query("")
            self.completer.popup().hide()
            return
        self._suggestion_matches.set_query(text)
        if self._suggestions_stale:
            model = self._suggestion_model
            model.clear()
            for match, shown, choice in self.suggestions():
                item = QStandardItem(shown)
                item.setData(match, _MATCH_ROLE)
                item.setData(choice, _CHOICE_ROLE)
                model.appendRow(item)
            self._suggestions_stale = False
        if self.completer.completionCount():
            self.completer.popup().setMinimumWidth(320)
            self.completer.complete()
        else:
            self.completer.popup().hide()

    def _fill_people(self) -> None:
        """List the people who can still be added; the first entry only labels the box."""
        with QSignalBlocker(self._person):
            self._person.clear()
            self._person.addItem(ADD_PERSON if self._chosen else ANY_PERSON, None)
            for person_id, name, count, _hidden in self._people:
                if person_id not in self._chosen:
                    self._person.addItem(f"{name}  ({count:,})", person_id)
        self._invalidate_suggestions()

    def _person_picked(self, index: int) -> None:
        person_id = self._person.itemData(index)
        if person_id is None:
            return
        self._chosen.append(person_id)
        self._fill_people()
        self._on_changed()

    def _remove_person(self, person_id: int) -> None:
        self._chosen.remove(person_id)
        self._fill_people()
        self._on_changed()

    def _fill_places(self) -> None:
        with QSignalBlocker(self._place):
            self._place.clear()
            self._place.addItem(ADD_PLACE if self._chosen_places else ANY_PLACE, None)
            for name in self._places:
                if name not in self._chosen_places:
                    self._place.addItem(name, name)
        self._place.setVisible(bool(self._places))
        self._place_label.setVisible(bool(self._places))
        self._invalidate_suggestions()

    def _place_picked(self, index: int) -> None:
        name = self._place.itemData(index)
        if name is not None:
            self._chosen_places.append(name)
            self._fill_places()
            self._on_changed()

    def _remove_place(self, name: str) -> None:
        self._chosen_places.remove(name)
        self._fill_places()
        self._on_changed()

    def _build_form(self) -> QWidget:
        """The popover's content: one labelled row per filter."""
        form = QWidget()
        form.setMinimumWidth(300)
        grid = QGridLayout(form)
        grid.setContentsMargins(12, 10, 12, 10)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self._person_label = QLabel("Person")
        self._person_label.setVisible(False)
        self._place_label = QLabel("Place")
        self._place_label.setVisible(False)
        rows = (
            (QLabel("Source"), self._source_button),
            (QLabel("Folder"), self._folder),
            (self._person_label, self._person),
            (self._place_label, self._place),
        )
        for row, (label, widget) in enumerate(rows):
            grid.addWidget(label, row, 0)
            grid.addWidget(widget, row, 1, 1, 3)
        date_row = len(rows)
        grid.addWidget(QLabel("Date"), date_row, 0)
        grid.addWidget(self._date_from, date_row, 1)
        grid.addWidget(QLabel("to"), date_row, 2)
        grid.addWidget(self._date_to, date_row, 3)
        grid.addWidget(QLabel("Show only"), date_row + 1, 0)
        grid.addWidget(self._show_only_button, date_row + 1, 1, 1, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        return form

    def _make_date_edit(self, tooltip: str, unset: str) -> QDateEdit:
        edit = QDateEdit()
        edit.setCalendarPopup(True)
        edit.setAccessibleName(tooltip)
        edit.setDisplayFormat("yyyy-MM-dd")
        edit.setMinimumDate(NO_DATE)
        edit.setSpecialValueText(unset)
        edit.setDate(NO_DATE)
        edit.setToolTip(f"{tooltip} (inclusive). Choose the earliest date to clear it.")
        edit.dateChanged.connect(self._on_changed)
        edit.calendarWidget().installEventFilter(_CalendarStart(edit))
        return edit

    @staticmethod
    def _date_value(edit: QDateEdit) -> str | None:
        return None if edit.date() == NO_DATE else edit.date().toString(Qt.DateFormat.ISODate)

    def _checked_source_ids(self) -> list[int]:
        return sorted(a.data() for a in self._source_menu.actions() if a.isChecked())

    def _folder_data(self) -> str:
        return self._folder.currentData() or ""

    def _scope_source(self) -> int | None:
        """The one source the folder list belongs to, if there is exactly one."""
        checked = self._checked_source_ids()
        if len(checked) == 1:
            return checked[0]
        if not checked and len(self._sources) == 1:
            return self._sources[0][0]
        return None

    def _reload_folders(self) -> None:
        wanted = self._pending_folder if self._pending_folder is not None else self._folder_data()
        self._pending_folder = None
        source_id = self._scope_source()
        with QSignalBlocker(self._folder):
            self._folder.clear()
            self._folder.addItem(ALL_FOLDERS, "")
            if source_id is not None and self._folders_provider is not None:
                for path in self._folders_provider(source_id):
                    depth = path.count("/")
                    self._folder.addItem("    " * depth + path.rsplit("/", 1)[-1], path)
            index = self._folder.findData(wanted) if wanted else 0
            self._folder.setCurrentIndex(max(index, 0))
        self._folder.setEnabled(source_id is not None and self._folders_provider is not None)

    def _update_source_text(self) -> None:
        names = [a.text() for a in self._source_menu.actions() if a.isChecked()]
        if not names:
            self._source_button.setText(SOURCE_LABEL)
        elif len(names) == 1:
            self._source_button.setText(names[0])
        else:
            self._source_button.setText(f"{len(names)} sources")

    def _update_widgets(self) -> None:
        self._update_source_text()
        choices = [action.text() for action in self._show_only_menu.actions() if action.isChecked()]
        self._show_only_button.setText(", ".join(choices) or "All items")
        self._rebuild_chips()

    def _rebuild_chips(self) -> None:
        """Keep unchanged chip widgets, including any chip with keyboard focus."""
        chips = self._active_chips()
        focus = QApplication.focusWidget()
        focused_index = next(
            (i for i, (_, button) in enumerate(self._chips) if button is focus), -1
        )
        self._clear.setEnabled(bool(chips) or bool(self._text.text()))
        previous = {spec[0]: button for spec, button in self._chips}
        self._chips = []
        for i, spec in enumerate(chips):
            key, text, remove = spec
            button = previous.pop(key, None)
            if button is None:
                button = QPushButton(self)
                button.setObjectName("chip")
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.clicked.connect(lambda _checked=False, remove=remove: remove())
            compact = button.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 190)
            button.setText(f"{compact}  ✕")
            button.setToolTip(f"Remove filter: {text}")
            button.setAccessibleName(f"Remove filter: {text}")
            if self._chip_row.indexOf(button) != i:
                self._chip_row.removeWidget(button)
                self._chip_row.insertWidget(i, button)
            self._chips.append((spec, button))
        for button in previous.values():
            self._chip_row.removeWidget(button)
            button.hide()
            button.setParent(None)
            button.deleteLater()
        if self._button is not None:
            self._button.setText(f"Filter ({len(chips)})" if chips else "Filter")
            self._button.setAccessibleName(self._button.text())  # with the count
        self._layout_chips(focus, focused_index)

    def _layout_chips(self, focus=None, focused_index: int = -1) -> None:
        """Use one row. Place the chips that don't fit in a keyboard-accessible menu."""
        if focus is None:
            focus = QApplication.focusWidget()
            focused_index = next(
                (i for i, (_, button) in enumerate(self._chips) if button is focus), -1
            )
        margins = self._chip_row.contentsMargins()
        spacing = self._chip_row.spacing()
        widths = [button.sizeHint().width() + spacing for _, button in self._chips]
        available = self.width() - margins.left() - margins.right()
        if not self._clear.isHidden():
            available -= self._clear.sizeHint().width()
        visible = len(widths)
        if sum(widths) > available:
            self._more.setText(f"{visible} more filters")
            available -= self._more.sizeHint().width() + spacing
            visible = 0
            for width in widths:
                if width > available:
                    break
                visible += 1
                available -= width
        for i, (_, button) in enumerate(self._chips):
            button.setVisible(i < visible)
        hidden = len(widths) - visible
        self._more.setText(f"{hidden} more {'filter' if hidden == 1 else 'filters'}")
        self._more.setToolTip("Show and remove more active filters")
        self._more.setVisible(bool(hidden))
        self.setVisible(self._shown and bool(widths))

        if focus is None or (focused_index == -1 and not self.isAncestorOf(focus)):
            return
        if self.isVisible() and focus.isVisible() and focus.isEnabled():
            return
        if self.isVisible():
            if hidden and (focus is self._more or focused_index >= visible):
                self._more.setFocus()
            elif visible:
                index = min(max(0, focused_index), visible - 1)
                self._chips[index][1].setFocus()
        elif self._button is not None and self._button.isVisible():
            self._button.setFocus()

    def _fill_more_menu(self) -> None:
        menu = self._more.menu()
        menu.clear()
        for (_, label, remove), button in self._chips:
            if button.isHidden():
                menu.addAction(f"Remove {label}", lambda _checked=False, remove=remove: remove())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout_chips()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange) and hasattr(
            self, "_chips"
        ):
            self._rebuild_chips()

    def _active_chips(self) -> list[Chip]:
        chips: list[Chip] = []
        text = self._text.text().strip()
        if text:
            chips.append(("text", f"“{text}”", self._clear_text))
        start, end = self._date_value(self._date_from), self._date_value(self._date_to)
        if start or end:
            chips.append(("date", f"{start or 'Any'} – {end or 'Any'}", self._clear_dates))
        checked = [a.text() for a in self._source_menu.actions() if a.isChecked()]
        if checked:
            chips.append(("sources", ", ".join(checked), self._uncheck_sources))
        if self._folder_data():
            chips.append(("folder", self._folder_data(), lambda: self._folder.setCurrentIndex(0)))
        for person_id in self._chosen:
            chips.append(
                (
                    person_id,
                    self.person_name(person_id) or "Person",
                    lambda i=person_id: self._remove_person(i),
                )
            )
        for name in self._chosen_places:
            chips.append((f"place:{name}", f"{name} · place", lambda n=name: self._remove_place(n)))
        if self.duplicates_action.isChecked():
            chips.append(
                (
                    "duplicates",
                    self.duplicates_action.text(),
                    lambda: self.duplicates_action.setChecked(False),
                )
            )
        if self.missing_action.isChecked():
            chips.append(("missing", "Missing", lambda: self.missing_action.setChecked(False)))
        if self.videos_action.isChecked():
            chips.append(("videos", "Videos", lambda: self.videos_action.setChecked(False)))
        if self._favorites_only:
            chips.append(
                (
                    "favorites",
                    "Favourites",
                    lambda: self.set_filter(replace(self.filter(), favorites_only=False)),
                )
            )
        if self._added_since:
            chips.append(
                (
                    "added",
                    "Added in the last 30 days",
                    lambda: self.set_filter(replace(self.filter(), added_since=None)),
                )
            )
        return chips

    def _clear_text(self) -> None:
        self._text.clear()
        self._on_changed()

    def _clear_dates(self) -> None:
        with QSignalBlocker(self._date_from), QSignalBlocker(self._date_to):
            self._date_from.setDate(NO_DATE)
            self._date_to.setDate(NO_DATE)
        self._on_changed()

    def _uncheck_sources(self) -> None:
        for action in self._source_menu.actions():
            with QSignalBlocker(action):
                action.setChecked(False)
        self._on_sources_changed()

    def _on_sources_changed(self, _checked: bool = False) -> None:
        self._reload_folders()
        self._on_changed()

    def _on_changed(self, *_args) -> None:
        self._debounce.stop()  # a pending text change is included in this emit
        self._emit_if_changed()

    def _emit_if_changed(self) -> None:
        self._update_widgets()
        current = self.filter()
        if current != self._last:
            self._last = current
            self.filterChanged.emit(current)


class _CalendarStart(QObject):
    """Opens the calendar of an unset date edit on ``CALENDAR_START`` instead of 1900.

    Only the shown month and the highlighted day change; the edit keeps showing "Any" until
    the user picks a day (the calendar's signals are blocked while it is positioned).
    """

    def __init__(self, edit: QDateEdit) -> None:
        super().__init__(edit)
        self._edit = edit

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Show and self._edit.date() == NO_DATE:
            with QSignalBlocker(watched):
                watched.setSelectedDate(CALENDAR_START)
                watched.setCurrentPage(CALENDAR_START.year(), CALENDAR_START.month())
        return False
