"""The Sample page's model selection: which models its charts draw (Ctrl+Click rows, Show boxes).

Against the real backend, because the selection has to follow the library's own model removal
and reordering.
"""

import pytest

from easyreflectometry_app.Backends.Py import py_backend as backend_module


@pytest.fixture(scope='module')
def _backend(qcore_application):
    return backend_module.PyBackend()


@pytest.fixture
def sample(_backend, qcore_application):
    """The Sample backend of a reset project with three models, all selected."""
    _backend._project.reset()
    sample = _backend._sample
    sample.addNewModel()
    sample.addNewModel()
    sample.selectAllModels()
    sample.setCurrentModelIndex(0)
    qcore_application.processEvents()
    assert len(sample.models) == 3
    return sample


def _names(sample):
    return [model['label'] for model in sample.models]


def test_a_reset_project_draws_every_model(_backend, sample):
    sample.selectModel(1)
    _backend._project.reset()
    count = len(sample.models)
    assert sample.selectedModelIndices == list(range(count))
    assert sample.drawnModelIndices == list(range(count))


def test_a_click_selects_one_model_and_makes_it_current(sample):
    sample.selectModel(2)
    assert sample.selectedModelIndices == [2]
    assert sample.drawnModelIndices == [2]
    assert sample.currentModelIndex == 2


@pytest.mark.parametrize('index', [-1, 3])
def test_a_click_outside_the_models_changes_nothing(sample, index):
    sample.toggleModelSelected(2)
    emitted = []
    sample.modelsSelectionChanged.connect(lambda: emitted.append('selection'))
    sample.modelsIndexChanged.connect(lambda: emitted.append('index'))

    sample.selectModel(index)

    assert sample.selectedModelIndices == [0, 1]
    assert sample.currentModelIndex == 0
    assert emitted == []


def test_ctrl_click_adds_a_model_without_switching_the_current_one(sample):
    sample.selectModel(0)
    switched = []
    sample.modelsIndexChanged.connect(lambda: switched.append(True))

    sample.toggleModelSelected(2)

    assert sample.selectedModelIndices == [0, 2]
    assert sample.currentModelIndex == 0
    assert switched == []  # no model switch, so no layer/plot refresh cascade


def test_ctrl_click_takes_a_model_out_and_keeps_the_last_one(sample):
    sample.selectModel(0)
    sample.toggleModelSelected(1)
    sample.toggleModelSelected(1)
    assert sample.selectedModelIndices == [0]
    sample.toggleModelSelected(0)  # the last selected model stays selected
    assert sample.selectedModelIndices == [0]


def test_taking_out_the_current_model_makes_another_selected_one_current(sample):
    sample.selectModel(1)
    sample.toggleModelSelected(2)
    sample.toggleModelSelected(1)
    assert sample.selectedModelIndices == [2]
    assert sample.currentModelIndex == 2


def test_a_hidden_model_stays_selected_but_is_not_drawn(sample):
    sample.setModelShown(1, False)
    assert sample.selectedModelIndices == [0, 1, 2]
    assert sample.modelsShown == [True, False, True]
    assert sample.drawnModelIndices == [0, 2]


def test_a_single_selected_model_is_drawn_even_when_hidden(sample):
    sample.setModelShown(1, False)
    sample.selectModel(1)
    assert sample.drawnModelIndices == [1]


def test_select_all_selects_every_model(sample):
    sample.selectModel(1)
    sample.selectAllModels()
    assert sorted(sample.selectedModelIndices) == [0, 1, 2]


def test_a_model_made_current_elsewhere_joins_the_selection(sample):
    # e.g. picking an experiment on the Analysis page makes its model current
    sample.selectModel(0)
    sample.setCurrentModelIndex(2)
    assert sample.selectedModelIndices == [0, 2]


def test_a_new_model_joins_the_selection(sample):
    sample.selectModel(0)
    sample.addNewModel()
    assert sample.selectedModelIndices == [0, 3]
    assert sample.currentModelIndex == 3


def test_removing_a_model_moves_the_later_ones_up_in_the_selection(sample):
    sample.selectModel(0)
    sample.toggleModelSelected(2)
    sample.setModelShown(2, False)
    names = _names(sample)

    sample.removeModel(1, -1)

    assert _names(sample) == [names[0], names[2]]
    assert sample.selectedModelIndices == [0, 1]
    assert sample.modelsShown == [True, False]  # the hidden model is still hidden


def test_removing_a_selected_model_drops_it_from_the_selection(sample):
    sample.selectModel(0)
    sample.toggleModelSelected(1)
    sample.removeModel(1, -1)
    assert sample.selectedModelIndices == [0]


def test_moving_a_model_keeps_the_selection_on_the_same_models(sample):
    sample.selectModel(1)
    sample.toggleModelSelected(2)
    selected_names = {_names(sample)[index] for index in sample.selectedModelIndices}

    sample.moveSelectedModelUp()  # the current model, 1, goes to 0

    assert sample.currentModelIndex == 0
    assert {_names(sample)[index] for index in sample.selectedModelIndices} == selected_names


def test_selecting_models_does_not_dirty_the_project(_backend, sample, qcore_application, tmp_path):
    project = _backend._project
    project.setLocation(str(tmp_path / 'anything'))
    project.setName('ModelSelectionProject')
    project.create()
    project.save()
    qcore_application.processEvents()
    assert project.hasUnsavedChanges is False

    sample.toggleModelSelected(1)
    sample.setModelShown(1, False)
    sample.selectAllModels()
    qcore_application.processEvents()

    assert project.hasUnsavedChanges is False


def test_a_hidden_model_is_shown_again_when_it_becomes_current(sample):
    assert sample.selectedModelIndices == [0, 1, 2]  # the current model is 0
    sample.setModelShown(1, False)
    sample.toggleModelSelected(0)  # taking out the current model makes model 1 current
    assert sample.selectedModelIndices == [1, 2]
    assert sample.currentModelIndex == 1
    assert sample.modelsShown[1] is True
    assert sample.drawnModelIndices == [1, 2]


def test_the_current_model_can_still_be_hidden_with_its_show_box(sample):
    sample.setModelShown(0, False)
    assert sample.currentModelIndex == 0
    assert sample.drawnModelIndices == [1, 2]
