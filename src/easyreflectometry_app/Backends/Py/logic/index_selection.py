class IndexSelection:
    """Rows of a table selected for the charts (Ctrl+Click), some of them possibly hidden.

    With several rows selected, a row can be hidden: the charts leave it out without it
    leaving the selection. A single selected row is always drawn. Hiding is a view
    setting, not saved with the project. Used for the experiments (Experiment and
    Analysis pages) and for the models (Sample page).
    """

    def __init__(self, indices: list[int] | None = None):
        self._indices: list[int] = list(indices or [])
        self._hidden: set[int] = set()

    @property
    def indices(self) -> list[int]:
        return list(self._indices)

    @property
    def is_multi(self) -> bool:
        return len(self._indices) > 1

    @property
    def drawn_indices(self) -> list[int]:
        """The selected rows the charts draw: all but the hidden ones when several are
        selected, the one selected otherwise."""
        if not self.is_multi:
            return list(self._indices)
        return [index for index in self._indices if index not in self._hidden]

    def is_shown(self, index: int) -> bool:
        return index not in self._hidden

    def set_shown(self, index: int, shown: bool) -> bool:
        """Show or hide row `index` when several are selected. Returns whether it changed."""
        if shown == self.is_shown(index):
            return False
        if shown:
            self._hidden.discard(index)
        else:
            self._hidden.add(index)
        return True

    def set_indices(self, indices, available_count: int) -> bool:
        """Select `indices`, dropping those out of range and repeated ones. With nothing valid
        left and at least one row available, the first row is selected. Returns whether the
        selection changed."""
        valid = []
        for index in indices:
            if 0 <= index < available_count and index not in valid:
                valid.append(index)
        if not valid and available_count > 0:
            valid = [0]
        if valid == self._indices:
            return False
        self._indices = valid
        return True

    def remap(self, keys: dict, available_count: int) -> bool:
        """Follow removed or reordered rows with an old -> new index table (removed rows are
        not in it). `available_count` is the number of rows now. Hidden rows follow too."""
        self._hidden = {keys[index] for index in self._hidden if index in keys}
        return self.set_indices([keys[index] for index in self._indices if index in keys], available_count)

    def prune(self, available_count: int) -> bool:
        """Drop indices that no longer exist (after rows were removed elsewhere)."""
        self._hidden = {index for index in self._hidden if index < available_count}
        return self.set_indices(self._indices, available_count)

    def reset(self, available_count: int) -> bool:
        """Select and show every row: the default view of a newly loaded or reset project."""
        self._hidden = set()
        return self.select_all(available_count)

    def select_all(self, available_count: int) -> bool:
        """Select every row. Returns whether the selection changed."""
        return self.set_indices(list(range(available_count)), available_count)
