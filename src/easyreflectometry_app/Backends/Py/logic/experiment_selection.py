from .index_selection import IndexSelection

ALL_CHANNELS = frozenset({'pp', 'pm', 'mp', 'mm'})


class ExperimentSelection(IndexSelection):
    """What the charts show: the selected experiments and the visible spin channels.

    One instance is shared by the Analysis and Plotting backends (PyBackend creates it),
    so neither has to read the other's state. Analysis changes the experiment selection,
    Plotting changes the channels; whoever changes it emits the Qt signals.

    Experiments are selected and hidden as described in IndexSelection; `remap` takes the
    library's old -> new key table of the experiments left after a removal.
    """

    def __init__(self, indices: list[int] | None = None, visible_channels=ALL_CHANNELS):
        super().__init__(indices)
        self._visible_channels = frozenset(visible_channels)

    @property
    def visible_channels(self) -> frozenset:
        return self._visible_channels

    @visible_channels.setter
    def visible_channels(self, channels) -> None:
        self._visible_channels = frozenset(channels)
