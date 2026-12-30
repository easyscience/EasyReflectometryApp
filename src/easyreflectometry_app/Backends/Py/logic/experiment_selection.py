from typing import Callable

from .index_selection import IndexSelection

ALL_CHANNELS = frozenset({'pp', 'pm', 'mp', 'mm'})

# Muted/pastel palette for experiments drawn together, one colour per place on the charts.
EXPERIMENT_COLORS = [
    '#7BA6C4',  # Soft Blue
    '#E8B889',  # Soft Orange
    '#8DBF8D',  # Soft Green
    '#D48787',  # Soft Red
    '#B296B8',  # Soft Purple
    '#A68F7F',  # Soft Brown
    '#D4A8BC',  # Soft Pink
    '#A5A5A5',  # Soft Gray
    '#B8B87D',  # Soft Olive
    '#7BB8B8',  # Soft Cyan
]
# The most experiments the charts draw together: more curves cannot be told apart, and the
# cost of a redraw must not grow with the number of experiments loaded.
MAX_DRAWN = len(EXPERIMENT_COLORS)


class ExperimentSelection(IndexSelection):
    """What the charts show: the selected experiments and the visible spin channels.

    One instance is shared by the Analysis and Plotting backends (PyBackend creates it),
    so neither has to read the other's state. Analysis changes the experiment selection,
    Plotting changes the channels; whoever changes it emits the Qt signals.

    Experiments are selected and hidden as described in IndexSelection; `remap` takes the
    library's old -> new key table of the experiments left after a removal.

    Any number of experiments can be selected, but only `MAX_DRAWN` of them have a place on
    the charts (`places`). Every chart, legend and range draws `drawn_indices` and has no
    limit of its own.

    `current` gives the index of the project's current experiment.
    """

    def __init__(
        self,
        indices: list[int] | None = None,
        visible_channels=ALL_CHANNELS,
        current: Callable[[], int] = lambda: 0,
    ):
        super().__init__(indices)
        self._visible_channels = frozenset(visible_channels)
        self._current = current

    @property
    def places(self) -> list[int]:
        """The selected experiments that have a place on the charts, in order.

        The first `MAX_DRAWN` selected ones; the current experiment takes the last place
        when it is selected further down. An experiment's place sets its colour, so hiding
        one leaves its place empty and the other colours as they were.
        """
        places = self._indices[:MAX_DRAWN]
        current = self._current()
        if current in self._indices and current not in places:
            places[-1] = current
        return places

    @property
    def drawn_indices(self) -> list[int]:
        """The experiments the charts draw: those with a place, less the hidden ones when
        several are selected."""
        places = self.places
        if not self.is_multi:
            return places
        return [index for index in places if index not in self._hidden]

    def color(self, index: int) -> str:
        """The colour of experiment `index` on the charts; '' when it has no place on them."""
        places = self.places
        return EXPERIMENT_COLORS[places.index(index)] if index in places else ''

    def select_default(self, available_count: int) -> bool:
        """Select every experiment while they all have a place on the charts, the current
        one alone otherwise. Returns whether the selection changed."""
        if available_count <= MAX_DRAWN:
            return self.select_all(available_count)
        return self.set_indices([self._current()], available_count)

    def reset(self, available_count: int) -> bool:
        """The default view of a newly loaded or reset project: `select_default`, nothing hidden."""
        self._hidden = set()
        return self.select_default(available_count)

    @property
    def visible_channels(self) -> frozenset:
        return self._visible_channels

    @visible_channels.setter
    def visible_channels(self, channels) -> None:
        self._visible_channels = frozenset(channels)
