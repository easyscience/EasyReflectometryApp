from easyreflectometry_app.Backends.Py.logic.experiment_selection import ALL_CHANNELS
from easyreflectometry_app.Backends.Py.logic.experiment_selection import MAX_DRAWN
from easyreflectometry_app.Backends.Py.logic.experiment_selection import ExperimentSelection


def test_defaults():
    selection = ExperimentSelection()

    assert selection.indices == []
    assert selection.is_multi is False
    assert selection.visible_channels == ALL_CHANNELS


def test_set_indices_drops_out_of_range_and_reports_change():
    selection = ExperimentSelection([0])

    assert selection.set_indices([1, 5, -1, 2], available_count=3) is True
    assert selection.indices == [1, 2]
    assert selection.is_multi is True
    assert selection.set_indices([1, 2], available_count=3) is False


def test_set_indices_falls_back_to_the_first_experiment():
    selection = ExperimentSelection([1])

    assert selection.set_indices([7], available_count=2) is True
    assert selection.indices == [0]


def test_set_indices_without_experiments_is_empty():
    selection = ExperimentSelection([0])

    assert selection.set_indices([0], available_count=0) is True
    assert selection.indices == []


def test_remap_follows_the_library_key_table():
    selection = ExperimentSelection([0, 2, 3])

    # Experiment 2 removed: 3 experiments are left, 3 is now 2.
    assert selection.remap({0: 0, 1: 1, 3: 2}, available_count=3) is True
    assert selection.indices == [0, 2]


def test_remap_after_several_removals_keeps_a_later_selection():
    # Experiments 0 and 1 removed at once: the selected 4 is now 2, not dropped on the way.
    selection = ExperimentSelection([4])

    assert selection.remap({2: 0, 3: 1, 4: 2}, available_count=3) is True
    assert selection.indices == [2]


def test_remap_of_the_only_selected_selects_the_first():
    selection = ExperimentSelection([1])

    assert selection.remap({0: 0}, available_count=1) is True
    assert selection.indices == [0]


def test_prune_drops_experiments_that_are_gone():
    selection = ExperimentSelection([0, 3])

    assert selection.prune(available_count=2) is True
    assert selection.indices == [0]
    assert selection.prune(available_count=2) is False


def test_reset_selects_every_experiment():
    # A loaded project shows all its data by default
    selection = ExperimentSelection([1])

    assert selection.reset(available_count=3) is True
    assert selection.indices == [0, 1, 2]
    assert selection.reset(available_count=3) is False
    assert selection.reset(available_count=0) is True
    assert selection.indices == []


def test_indices_are_a_copy():
    selection = ExperimentSelection([0])

    selection.indices.append(5)

    assert selection.indices == [0]


def test_visible_channels_are_stored_frozen():
    selection = ExperimentSelection()

    selection.visible_channels = {'mm'}

    assert selection.visible_channels == frozenset({'mm'})


def test_hidden_experiments_are_not_drawn_while_several_are_selected():
    selection = ExperimentSelection([0, 1, 2])

    assert selection.set_shown(1, False) is True
    assert selection.set_shown(1, False) is False
    assert selection.indices == [0, 1, 2]  # still selected
    assert selection.drawn_indices == [0, 2]
    assert (selection.is_shown(0), selection.is_shown(1)) == (True, False)

    assert selection.set_shown(1, True) is True
    assert selection.drawn_indices == [0, 1, 2]


def test_a_single_selected_experiment_is_drawn_even_when_hidden():
    selection = ExperimentSelection([0, 1])
    selection.set_shown(1, False)

    selection.set_indices([1], available_count=3)

    assert selection.drawn_indices == [1]
    assert selection.is_shown(1) is False  # remembered for the next multi-selection
    selection.set_indices([0, 1], available_count=3)
    assert selection.drawn_indices == [0]


def test_hidden_experiments_follow_removals_and_are_cleared_on_reset():
    selection = ExperimentSelection([0, 2, 3])
    selection.set_shown(1, False)
    selection.set_shown(3, False)

    # Experiment 1 removed: 3 becomes 2.
    selection.remap({0: 0, 2: 1, 3: 2}, available_count=3)
    assert [selection.is_shown(index) for index in range(3)] == [True, True, False]

    selection.prune(available_count=2)
    assert [selection.is_shown(index) for index in range(3)] == [True, True, True]

    selection.set_shown(0, False)
    selection.reset(available_count=2)
    assert selection.is_shown(0) is True


def test_only_max_drawn_selected_experiments_have_a_place_on_the_charts():
    selection = ExperimentSelection()
    selection.select_all(available_count=MAX_DRAWN + 5)

    assert len(selection.indices) == MAX_DRAWN + 5  # all selected, as asked
    assert selection.drawn_indices == list(range(MAX_DRAWN))
    # One colour per place, none beyond
    assert len({selection.color(index) for index in selection.drawn_indices}) == MAX_DRAWN
    assert selection.color(MAX_DRAWN) == ''


def test_the_current_experiment_always_has_a_place():
    current = MAX_DRAWN + 2
    selection = ExperimentSelection(current=lambda: current)
    selection.select_all(available_count=MAX_DRAWN + 5)

    assert selection.drawn_indices == [*range(MAX_DRAWN - 1), current]


def test_hiding_an_experiment_leaves_the_other_colours_as_they_were():
    selection = ExperimentSelection([3, 5, 7])
    colors = [selection.color(index) for index in (3, 7)]

    selection.set_shown(5, False)

    assert selection.drawn_indices == [3, 7]
    assert [selection.color(index) for index in (3, 7)] == colors


def test_default_selection_is_everything_while_it_fits_and_the_current_experiment_otherwise():
    selection = ExperimentSelection(current=lambda: 4)

    selection.reset(available_count=MAX_DRAWN)
    assert selection.indices == list(range(MAX_DRAWN))

    selection.reset(available_count=MAX_DRAWN + 1)
    assert selection.indices == [4]
