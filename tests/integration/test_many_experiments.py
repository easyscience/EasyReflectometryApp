"""Many experiments: loading, drawing and ticking must not cost more with every experiment loaded.

The bookkeeping the design asks for (MANY_EXPERIMENTS_DESIGN.md, stage 2), through the
real backend: one announcement per batch of files, a limit on what the charts draw, and
one model calculation per drawn dataset however many views show it.
"""

import numpy as np
import pytest
from easyscience import global_object
from PySide6.QtCharts import QLineSeries

from easyreflectometry_app.Backends.Py.logic import summary as summary_module
from easyreflectometry_app.Backends.Py.logic.experiment_selection import MAX_DRAWN
from easyreflectometry_app.Backends.Py.py_backend import PyBackend
from tests.unit.test_logic_summary import FakeGridSpecModule
from tests.unit.test_logic_summary import FakePyplot

FILES = MAX_DRAWN + 2


@pytest.fixture(autouse=True)
def clear_global_map():
    global_object.registry.clear()
    yield
    global_object.registry.clear()


@pytest.fixture
def urls(tmp_path) -> list[str]:
    q = np.linspace(0.01, 0.3, 30)
    r = np.exp(-40 * q) + 1e-6
    paths = [tmp_path / f'run, {index}.txt' for index in range(FILES)]  # a comma must survive
    for path in paths:
        np.savetxt(path, np.column_stack([q, r, 0.05 * r, 0.02 * q]), header='Qz R sR sQz')
    return [path.as_uri() for path in paths]


@pytest.fixture
def backend(qcore_application) -> PyBackend:
    backend = PyBackend()
    backend._sample.addNewModel()
    backend._sample.setCurrentModelIndex(1)
    return backend


def _count_calls(owner, name) -> list:
    """Count the calls of `owner.name` from now on; the list grows by one per call."""
    calls = []
    original = getattr(owner, name)

    def counted(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    setattr(owner, name, counted)
    return calls


def test_a_batch_of_files_goes_to_the_current_model_and_is_announced_once(backend, urls):
    project = backend._project_lib
    refreshes = _count_calls(backend._plotting_1d, 'refreshAnalysisPage')
    q_range_passes = _count_calls(backend._experiment._project_logic, 'sync_q_max_with_loaded_experiments')

    backend._experiment.load(urls)

    assert len(project.experiments) == FILES
    assert all(experiment.model is project.models[1] for experiment in project.experiments.values())
    assert len(q_range_passes) == 1
    assert len(refreshes) == 1
    # More than the charts draw: the last one loaded is shown alone
    assert backend.analysis.selectedExperimentIndices == [FILES - 1]
    assert project.current_experiment_index == FILES - 1


def test_a_fit_tick_calculates_no_model_and_marks_the_project_changed(backend, urls):
    backend._experiment.load(urls)
    backend._project._logic._project_lib._created = True
    backend._project._clear_dirty()
    calculations = _count_calls(backend._project_lib, 'model_data_for_model_at_index')

    backend.analysis.setExperimentIncludedInFit(0, False)

    assert calculations == []
    assert backend._project.hasUnsavedChanges


def test_the_views_of_a_drawn_dataset_share_one_model_calculation(backend, urls):
    backend._experiment.load(urls)
    backend.analysisSetSelectedExperimentIndices(list(range(FILES)))
    plotting = backend._plotting_1d
    drawn = backend.analysis.drawnExperimentIndices
    assert len(drawn) == MAX_DRAWN
    plotting.refreshAnalysisPage()  # drop what the selection change calculated
    calculations = _count_calls(backend._project_lib, 'model_data_for_model_at_index')

    for index in drawn:
        plotting.getAnalysisDataPoints(index)
        plotting.getResidualDataPoints(index)
    plotting.analysisMinX, plotting.residualMinY  # noqa: B018 - the ranges read the same curves
    plotting.togglePlotRQ4()  # the plot mode is applied to the kept curves
    plotting.getAnalysisDataPoints(drawn[0])

    # One per drawn dataset, none for the experiments loaded but not drawn
    assert len(calculations) == MAX_DRAWN

    plotting.refreshAnalysisPage()  # a preview, a parameter edit, a re-pairing: calculated again
    plotting.getAnalysisDataPoints(drawn[0])
    assert len(calculations) == MAX_DRAWN + 1


def test_a_series_is_filled_in_one_call_with_the_values_the_points_slot_gives(backend, urls):
    backend._experiment.load(urls[:2])
    plotting = backend._plotting_1d
    measured, upper, lower, calculated, residual = (QLineSeries() for _ in range(5))

    plotting.fillAnalysisSeries(measured, upper, lower, calculated, 1, '', 2.0)
    plotting.fillResidualSeries(residual, 1, '')

    points = plotting.getAnalysisDataPoints(1)
    for series, key in ((measured, 'measured'), (upper, 'errorUpper'), (lower, 'errorLower'), (calculated, 'calculated')):
        np.testing.assert_allclose([point.x() for point in series.points()], [point['x'] for point in points])
        np.testing.assert_allclose([point.y() for point in series.points()], [point[key] - 2.0 for point in points])
    np.testing.assert_allclose(
        [point.y() for point in residual.points()], [point['y'] for point in plotting.getResidualDataPoints(1)]
    )


def test_actions_on_several_rows_survive_save_and_reopen(backend, urls, tmp_path):
    backend._experiment.load(urls)
    analysis, project = backend.analysis, backend._project_lib
    names = analysis.experimentsAvailable

    analysis.setModelOnExperiments([2, 5], 0)  # nonadjacent rows, as a filter and Ctrl+Click give
    analysis.setExperimentsIncludedInFit([3, 7], False)
    analysis.removeExperiments([0, 4])

    left = [name for row, name in enumerate(names) if row not in (0, 4)]
    assert analysis.experimentsAvailable == left
    # Rows 2, 5 and 3, 7 are now 1, 3 and 2, 5
    expected_models = [0 if row in (1, 3) else 1 for row in range(len(left))]
    expected_fit = [row not in (2, 5) for row in range(len(left))]
    assert analysis.experimentsModelIndices == expected_models
    assert analysis.experimentsIncludedInFit == expected_fit

    project.set_path_project_parent(tmp_path)
    project.save_as_json(overwrite=True)
    global_object.registry.clear()
    reopened = PyBackend()
    reopened._project_lib.load_from_json(project.path_json)
    reopened.analysis.experimentsChanged.emit()

    assert reopened.analysis.experimentsAvailable == left
    assert reopened.analysis.experimentsModelIndices == expected_models
    assert reopened.analysis.experimentsIncludedInFit == expected_fit


def test_the_publication_plot_draws_as_many_experiments_as_the_charts(backend, urls, monkeypatch):
    backend._experiment.load(urls)
    logic = summary_module.Summary(backend._project_lib)
    plotted = []
    monkeypatch.setattr(logic, '_plot_dataset', lambda ax, model, name, *rest: plotted.append(name))
    # Real matplotlib next to a QCoreApplication crashes the test process; the
    # summary tests' fakes record the calls instead.
    monkeypatch.setattr(logic, '_plt', lambda: FakePyplot())
    monkeypatch.setattr(logic, '_gridspec', lambda: FakeGridSpecModule)

    figure = logic.make_plot(10.0, 8.0)

    assert plotted == backend.analysis.experimentsAvailable[:MAX_DRAWN]
    assert figure.axes[0].labels['title'] == f'First {MAX_DRAWN} of {FILES} experiments'
