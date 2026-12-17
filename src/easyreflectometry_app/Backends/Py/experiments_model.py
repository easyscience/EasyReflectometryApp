from typing import Callable

from PySide6.QtCore import QAbstractListModel
from PySide6.QtCore import QModelIndex
from PySide6.QtCore import Qt


class ExperimentsModel(QAbstractListModel):
    """One row per experiment, for the Data Explorer of the Experiment and Analysis pages.

    A thin Qt view: `read_rows` gives the rows, each a dict with a value per name in
    `ROLES`, and the rules about experiments stay in the logic layer. The rows are kept,
    so a cell is read from them and not from the project, and `refresh` announces only
    what differs from them: an edit redraws one row, a load adds rows at the end.
    """

    ROLES = ('row', 'name', 'modelIndex', 'modelColor', 'includedInFit', 'channelCount', 'selected', 'shown', 'color')

    def __init__(self, read_rows: Callable[[], list[dict]], parent=None):
        super().__init__(parent)
        self._read_rows = read_rows
        self._rows: list[dict] = []
        self._role_names = {Qt.UserRole + number: name.encode() for number, name in enumerate(self.ROLES)}

    def role(self, name: str) -> int:
        return Qt.UserRole + self.ROLES.index(name)

    def roleNames(self) -> dict:
        return self._role_names

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.DisplayRole):
        name = self._role_names.get(role)
        if name is None or not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        return self._rows[index.row()][name.decode()]

    def refresh(self) -> None:
        """Take the rows as they are now and announce the difference to the views."""
        rows = self._read_rows()
        kept = len(self._rows)
        if len(rows) < kept:
            # Rows were removed, and the library renumbered the ones after them.
            self.beginResetModel()
            self._rows = rows
            self.endResetModel()
            return
        changed = [number for number in range(kept) if rows[number] != self._rows[number]]
        self._rows = rows[:kept]
        for number in changed:
            self.dataChanged.emit(self.index(number), self.index(number))
        if len(rows) > kept:
            self.beginInsertRows(QModelIndex(), kept, len(rows) - 1)
            self._rows = rows
            self.endInsertRows()
