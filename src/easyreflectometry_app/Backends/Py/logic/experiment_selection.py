ALL_CHANNELS = frozenset({'pp', 'pm', 'mp', 'mm'})


class ExperimentSelection:
    """What the charts show: the selected experiments and the visible spin channels.

    One instance is shared by the Analysis and Plotting backends (PyBackend creates it),
    so neither has to read the other's state. Analysis changes the experiment selection,
    Plotting changes the channels; whoever changes it emits the Qt signals.

    An experiment can also be hidden: with several selected, the charts leave it out
    without it leaving the selection. A single selected experiment is always drawn.
    Hiding is a view setting, not saved with the project.
    """

    def __init__(self, indices: list[int] | None = None, visible_channels=ALL_CHANNELS):
        self._indices: list[int] = list(indices or [])
        self._visible_channels = frozenset(visible_channels)
        self._hidden: set[int] = set()

    @property
    def indices(self) -> list[int]:
        return list(self._indices)

    @property
    def is_multi(self) -> bool:
        return len(self._indices) > 1

    @property
    def drawn_indices(self) -> list[int]:
        """The selected experiments the charts draw: all but the hidden ones when several are
        selected, the one selected otherwise."""
        if not self.is_multi:
            return list(self._indices)
        return [index for index in self._indices if index not in self._hidden]

    def is_shown(self, index: int) -> bool:
        return index not in self._hidden

    def set_shown(self, index: int, shown: bool) -> bool:
        """Show or hide experiment `index` when several are selected. Returns whether it changed."""
        if shown == self.is_shown(index):
            return False
        if shown:
            self._hidden.discard(index)
        else:
            self._hidden.add(index)
        return True

    def set_indices(self, indices, available_count: int) -> bool:
        """Select `indices`, dropping those out of range. With nothing valid left and at least
        one experiment available, the first experiment is selected. Returns whether the
        selection changed."""
        valid = [index for index in indices if 0 <= index < available_count]
        if not valid and available_count > 0:
            valid = [0]
        if valid == self._indices:
            return False
        self._indices = valid
        return True

    def remap(self, keys: dict, available_count: int) -> bool:
        """Follow removed experiments with the library's old -> new key table (the removed
        ones are not in it). `available_count` is the number of experiments left. Hidden
        experiments follow too."""
        self._hidden = {keys[index] for index in self._hidden if index in keys}
        return self.set_indices([keys[index] for index in self._indices if index in keys], available_count)

    def prune(self, available_count: int) -> bool:
        """Drop indices that no longer exist (after experiments were removed elsewhere)."""
        self._hidden = {index for index in self._hidden if index < available_count}
        return self.set_indices(self._indices, available_count)

    def reset(self, available_count: int) -> bool:
        """Select and show every experiment: the default view of a newly loaded or reset
        project, so all of its data are on the charts."""
        self._hidden = set()
        return self.select_all(available_count)

    def select_all(self, available_count: int) -> bool:
        """Select every experiment. Returns whether the selection changed."""
        return self.set_indices(list(range(available_count)), available_count)

    @property
    def visible_channels(self) -> frozenset:
        return self._visible_channels

    @visible_channels.setter
    def visible_channels(self, channels) -> None:
        self._visible_channels = frozenset(channels)
