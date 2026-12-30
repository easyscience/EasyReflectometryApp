from types import SimpleNamespace
from unittest.mock import MagicMock

from PySide6.QtCore import QObject
from PySide6.QtCore import Signal

from easyreflectometry_app.Backends.Py import analysis as analysis_module
from easyreflectometry_app.Backends.Py.logic.experiment_selection import MAX_DRAWN
from easyreflectometry_app.Backends.Py.logic.experiment_selection import ExperimentSelection
from easyreflectometry_app.Backends.Py.logic.fitting import Fitting
from easyreflectometry_app.Backends.Py.logic.parameters import Parameters as ParametersLogic
from tests.unit.factories import make_parameter
from tests.unit.factories import make_project


class StubParametersLogic:
    def __init__(self, _project_lib):
        pass

    def set_group_by(self, _value):
        return False

    @property
    def parameters(self):
        return []


class StubCalculatorsLogic:
    def __init__(self, _project_lib):
        pass


class StubExperimentLogic:
    def __init__(self, project_lib):
        self._project_lib = project_lib

    def available(self):
        return ['Exp 1']

    def model_indices(self):
        return [0]

    def channel_counts(self):
        return [0]

    def current_index(self):
        return 0


class StubMinimizersLogic:
    def __init__(self, _project_lib):
        self.tolerance = None
        self.max_iterations = None

    def selected_minimizer_enum(self):
        return None

    def is_bayesian_selected(self):
        return False

    def requires_finite_bounds(self):
        return False


def _prepared(core_fitter='fake-fitter'):
    """A prepared-run stand-in, as `Project.prepare_fit` returns it."""
    return SimpleNamespace(
        core_fitter=core_fitter,
        x=['x'],
        y=['y'],
        weights=['w'],
        call_kwargs=lambda **kwargs: dict(kwargs),
        finalize=lambda results: [{'classical_chi2': 1.0}] * len(results),
    )


class StubWorker(QObject):
    finished = Signal(list)
    failed = Signal(str)
    progressDetail = Signal(dict)
    previewRequested = Signal(dict)

    instances = []

    def __init__(self, fitter, method_name, args=(), kwargs=None, parent=None, preview_interval_s=0.0):
        super().__init__(parent)
        self.fitter = fitter
        self.method_name = method_name
        self.args = args
        self.kwargs = kwargs or {}
        self.parent = parent
        self.preview_interval_s = preview_interval_s
        self.best_progress = None
        self.stop_calls = 0
        self.start_calls = 0
        self.delete_calls = 0
        self.termination_enabled = None
        StubWorker.instances.append(self)

    def setTerminationEnabled(self, value):
        self.termination_enabled = value

    def start(self):
        self.start_calls += 1

    def stop(self):
        self.stop_calls += 1

    def deleteLater(self):
        self.delete_calls += 1


def _make_analysis(monkeypatch):
    project = make_project()
    monkeypatch.setattr(analysis_module, 'ParametersLogic', StubParametersLogic)
    monkeypatch.setattr(analysis_module, 'CalculatorsLogic', StubCalculatorsLogic)
    monkeypatch.setattr(analysis_module, 'ExperimentLogic', StubExperimentLogic)
    monkeypatch.setattr(analysis_module, 'MinimizersLogic', StubMinimizersLogic)
    monkeypatch.setattr(analysis_module, 'FitterWorker', StubWorker)
    analysis = analysis_module.Analysis(project)
    analysis._clearCacheAndEmitParametersChanged = MagicMock()
    return analysis


def test_start_threaded_fit_propagates_progress_to_properties(monkeypatch, qcore_application):
    StubWorker.instances = []
    analysis = _make_analysis(monkeypatch)
    analysis._fitting_logic.prepare_threaded_fit = MagicMock(return_value=_prepared())

    analysis._start_threaded_fit()

    emitted = []
    analysis.fittingChanged.connect(lambda: emitted.append('fitting'))
    analysis.fitProgressChanged.connect(lambda: emitted.append('progress'))
    analysis.externalFittingChanged.connect(lambda: emitted.append('external'))
    worker = StubWorker.instances[-1]
    worker.progressDetail.emit(
        {
            'iteration': 9,
            'chi2': 3.5,
            'reduced_chi2': 1.4,
            'parameter_values': {'thickness': 12.0},
            'finished': False,
        }
    )

    assert worker.method_name == 'fit'
    assert worker.fitter == 'fake-fitter'
    assert worker.kwargs == {'weights': ['w']}
    assert worker.start_calls == 1
    assert worker.preview_interval_s == analysis.fitPreviewInterval == 1.0
    assert analysis.fittingRunning is True
    assert analysis.fitProgress['phase'] == 'fitting'
    assert analysis.fitProgress['count'] == 9
    assert analysis.fitProgress['reducedChi2'] == 1.4
    # A progress tick re-reads the progress only: not the results, not the plots
    assert emitted == ['progress']


def test_lifecycle_transitions_notify_the_progress_too(monkeypatch, qcore_application):
    StubWorker.instances = []
    analysis = _make_analysis(monkeypatch)
    analysis._fitting_logic.prepare_threaded_fit = MagicMock(return_value=_prepared())
    phases = []
    analysis.fitProgressChanged.connect(lambda: phases.append(analysis.fitProgress['phase']))

    analysis._start_threaded_fit()
    analysis._onStopFit()
    StubWorker.instances[-1].failed.emit('Fitting cancelled by user')

    assert phases[0] == 'starting'
    assert 'cancelling' in phases
    assert phases[-1] == ''


def test_on_stop_fit_requests_worker_stop_and_keeps_ui_locked_until_thread_exits(monkeypatch, qcore_application):
    """Cancel only requests a cooperative stop; ``running`` stays True until the
    worker thread actually exits, so a second fit cannot start while the
    stopping engine is still finishing its current evaluation or step."""
    StubWorker.instances = []
    analysis = _make_analysis(monkeypatch)
    analysis._fitting_logic.prepare_threaded_fit = MagicMock(return_value=_prepared())

    analysis._start_threaded_fit()
    worker = StubWorker.instances[-1]
    refreshes = []
    analysis.externalFittingChanged.connect(lambda: refreshes.append('refresh'))

    analysis._onStopFit()

    # The parameters are refreshed when the worker exits, not while it may still write them
    assert refreshes == []
    assert worker.stop_calls == 1
    assert analysis._fitter_thread is worker
    # UI stays locked: the thread has not exited yet.
    assert analysis.fittingRunning is True
    assert analysis._fitting_logic.fit_cancelled is True

    # Worker thread exits and reports the cancellation.
    worker.failed.emit('Fitting cancelled by user')

    assert analysis._fitter_thread is None
    assert analysis.fittingRunning is False
    assert analysis.fitErrorMessage == 'Fitting cancelled by user'


def test_stale_worker_signals_are_ignored_after_new_fit_starts(monkeypatch, qcore_application):
    """Late signals from a superseded worker must not clobber the current run."""
    StubWorker.instances = []
    analysis = _make_analysis(monkeypatch)
    analysis._fitting_logic.prepare_threaded_fit = MagicMock(return_value=_prepared())

    analysis._start_threaded_fit()
    stale_worker = StubWorker.instances[-1]

    # Simulate a newer worker having taken over.
    analysis._start_threaded_fit()
    current_worker = StubWorker.instances[-1]
    assert analysis._fitter_thread is current_worker

    # The old worker finally exits — its failure signal must be ignored.
    stale_worker.failed.emit('Fitting cancelled by user')

    assert analysis._fitter_thread is current_worker
    assert analysis.fittingRunning is True
    assert analysis.fitErrorMessage in ('', None)


def test_fitting_start_stop_emits_stop_signal_when_fit_is_running(monkeypatch, qcore_application):
    analysis = _make_analysis(monkeypatch)
    analysis._fitting_logic.prepare_for_threaded_fit()
    received = {'count': 0}
    analysis.stopFit.connect(lambda: received.__setitem__('count', received['count'] + 1))

    analysis.fittingStartStop()

    assert received['count'] == 1


def _param(name, min_value, max_value, fit=True, obj=None):
    return {'name': name, 'min': min_value, 'max': max_value, 'fit': fit, 'object': obj or object()}


def _make_analysis_for_prefit(monkeypatch, parameters, minimizer='LMFit_leastsq'):
    analysis = _make_analysis(monkeypatch)
    # The checks read every parameter, not the table's filtered rows
    analysis._parameters_logic.all_parameters = lambda: parameters
    analysis._minimizers_logic.minimizers_available = lambda: [minimizer]
    analysis._minimizers_logic.minimizer_current_index = lambda: 0
    # The engine decides, not the combo label (see logic/minimizers.py)
    analysis._minimizers_logic.requires_finite_bounds = lambda: minimizer == 'LMFit_differential_evolution'
    analysis._minimizers_logic.selected_minimizer_enum = lambda: SimpleNamespace(name=minimizer)
    return analysis


def test_prefit_errors_empty_for_valid_parameters(monkeypatch, qcore_application):
    analysis = _make_analysis_for_prefit(monkeypatch, [_param('a', 0.0, 1.0), _param('b', 5.0, 5.0, fit=False)])

    assert analysis._prefit_errors() == []


def test_prefit_errors_reports_every_parameter_with_invalid_bounds(monkeypatch, qcore_application):
    analysis = _make_analysis_for_prefit(monkeypatch, [_param('a', 1.0, 1.0), _param('b', 2.0, 0.0)])

    errors = analysis._prefit_errors()

    assert len(errors) == 2
    assert "'a'" in errors[0]
    assert "'b'" in errors[1]


def test_prefit_errors_rejects_infinite_bounds_for_differential_evolution(monkeypatch, qcore_application):
    parameters = [_param('a', float('-inf'), 1.0), _param('b', 0.0, float('inf')), _param('c', 0.0, 1.0)]
    analysis = _make_analysis_for_prefit(monkeypatch, parameters, minimizer='LMFit_differential_evolution')

    errors = analysis._prefit_errors()

    assert len(errors) == 1
    assert '\na,\nb\n' in errors[0]


def test_prefit_errors_allows_infinite_bounds_for_other_minimizers(monkeypatch, qcore_application):
    analysis = _make_analysis_for_prefit(monkeypatch, [_param('a', float('-inf'), float('inf'))])

    assert analysis._prefit_errors() == []


def test_finite_bounds_checks_ignore_the_table_filters(monkeypatch, qcore_application):
    shared = object()
    parameters = [
        _param('a', 0.0, float('inf')),
        # One object listed once per model (a shared layer): one parameter
        _param('M1 b', float('-inf'), 1.0, obj=shared),
        _param('M2 b', float('-inf'), 1.0, obj=shared),
        _param('fixed', float('-inf'), float('inf'), fit=False),
    ]
    analysis = _make_analysis_for_prefit(monkeypatch, parameters, minimizer='LMFit_differential_evolution')
    # The real table filters, over the parameters above
    table = ParametersLogic(analysis._project_lib)
    table.all_parameters = lambda: parameters
    analysis._parameters_logic = table

    for name_filter, variability, rows in (('', 'all', 4), ('', 'fixed', 1), ('zzz', 'free', 0)):
        table.set_name_filter_criteria(name_filter)
        table.set_variability_filter_criteria(variability)
        analysis._cached_enabled_parameters = None
        assert len(analysis.enabledParameters) == rows

        assert analysis.unboundedFreeParametersCount == 2
        errors = analysis._prefit_errors()
        assert len(errors) == 1
        assert '\na,\nM1 b\n' in errors[0]


def test_fitting_start_stop_emits_prefit_check_failed_and_does_not_start(monkeypatch, qcore_application):
    StubWorker.instances = []
    analysis = _make_analysis_for_prefit(monkeypatch, [_param('a', 1.0, 0.0)])
    analysis._start_threaded_fit = MagicMock()
    received = []
    analysis.prefitCheckFailed.connect(lambda title, message: received.append((title, message)))

    analysis.fittingStartStop()

    assert len(received) == 1
    assert received[0][0] == 'Invalid Parameter Bounds'
    assert "'a'" in received[0][1]
    analysis._start_threaded_fit.assert_not_called()


def test_cancelled_worker_failure_does_not_emit_fit_failed(monkeypatch, qcore_application):
    StubWorker.instances = []
    analysis = _make_analysis(monkeypatch)
    analysis._fitting_logic = Fitting(make_project())
    analysis._clearCacheAndEmitParametersChanged = MagicMock()
    analysis._fitting_logic.prepare_for_threaded_fit()
    analysis._fitting_logic.stop_fit()
    analysis._fitter_thread = StubWorker('fake-fitter', 'fit')
    received = []
    analysis.fitFailed.connect(received.append)

    analysis._on_fit_failed('Fit cancelled by progress callback')

    assert analysis._fitter_thread is None
    assert analysis.fitErrorMessage == 'Fitting cancelled by user'
    assert received == []
    analysis._clearCacheAndEmitParametersChanged.assert_called_once_with()


def test_a_user_cancel_hands_the_workers_best_point_to_the_logic(monkeypatch, qcore_application):
    StubWorker.instances = []
    analysis = _make_analysis(monkeypatch)
    analysis._fitting_logic.prepare_threaded_fit = MagicMock(return_value=_prepared())
    analysis._start_threaded_fit()
    worker = StubWorker.instances[-1]
    worker.best_progress = {'chi2': 1.0, 'reduced_chi2': 0.1, 'parameter_values': {'a': 2.0}, 'iterations': 7}
    on_fit_failed = MagicMock()
    on_fit_cancelled = MagicMock()
    analysis._fitting_logic.on_fit_failed = on_fit_failed
    analysis._fitting_logic.on_fit_cancelled = on_fit_cancelled

    analysis._onStopFit()
    worker.failed.emit('Fitting cancelled by user')

    on_fit_cancelled.assert_called_once_with('Fitting cancelled by user', worker.best_progress)
    on_fit_failed.assert_not_called()


def test_an_error_is_not_a_cancel_and_keeps_no_best_point(monkeypatch, qcore_application):
    StubWorker.instances = []
    analysis = _make_analysis(monkeypatch)
    analysis._fitting_logic.prepare_threaded_fit = MagicMock(return_value=_prepared())
    analysis._start_threaded_fit()
    worker = StubWorker.instances[-1]
    worker.best_progress = {'chi2': 1.0, 'reduced_chi2': 0.1, 'parameter_values': {'a': 2.0}, 'iterations': 7}
    on_fit_failed = MagicMock()
    on_fit_cancelled = MagicMock()
    analysis._fitting_logic.on_fit_failed = on_fit_failed
    analysis._fitting_logic.on_fit_cancelled = on_fit_cancelled

    worker.failed.emit('boom')

    on_fit_failed.assert_called_once_with('boom')
    on_fit_cancelled.assert_not_called()


def test_a_preview_writes_the_best_values_then_asks_for_a_redraw(monkeypatch, qcore_application):
    analysis = _make_analysis(monkeypatch)
    events = []
    analysis._fitting_logic.apply_parameter_values = lambda values: events.append(('apply', values))
    analysis.fitPreviewReady.connect(lambda: events.append('redraw'))

    # Called as the worker's blocking connection would, from the GUI thread.
    analysis._on_fit_preview({'a': 2.0})

    assert events == [('apply', {'a': 2.0}), 'redraw']


def test_the_preview_interval_takes_whole_seconds_and_resets_to_one_second(monkeypatch, qcore_application):
    analysis = _make_analysis(monkeypatch)
    notified = []
    analysis.fitPreviewIntervalChanged.connect(lambda: notified.append(analysis.fitPreviewInterval))

    analysis.setFitPreviewInterval(2.0)
    for rejected in (2.5, 0.001, -1.0, float('nan'), float('inf')):
        analysis.setFitPreviewInterval(rejected)
    analysis.setFitPreviewInterval(0.0)
    analysis.resetFitPreviewInterval()

    # A rejected value re-notifies too, so the field shows the stored one again.
    assert notified == [2, 2, 2, 2, 2, 2, 0, 1]
    assert isinstance(analysis.fitPreviewInterval, int)


def test_keeping_or_reverting_a_cancelled_fit_refreshes_like_a_finished_fit(monkeypatch, qcore_application):
    analysis = _make_analysis(monkeypatch)
    calls = []
    analysis._fitting_logic.keep_cancelled_fit = lambda: calls.append('keep')
    analysis._fitting_logic.revert_cancelled_fit = lambda: calls.append('revert')
    analysis.fittingChanged.connect(lambda: calls.append('fitting'))
    analysis.externalFittingChanged.connect(lambda: calls.append('plots'))

    analysis.keepCancelledFit()
    analysis.revertCancelledFit()

    assert calls == ['keep', 'fitting', 'plots', 'revert', 'fitting', 'plots']
    assert analysis._clearCacheAndEmitParametersChanged.call_count == 2


def test_a_completed_run_is_recorded_and_a_failed_one_is_not(monkeypatch, qcore_application):
    """The project's run record is what the results dialog and the HTML summary read: a
    failed or cancelled run must not replace the description of the last completed one."""
    from tests.unit.factories import FakeFitResult

    analysis = _make_analysis(monkeypatch)
    project = make_project()
    recorded = []
    project.record_fit = lambda prepared, results: recorded.append((prepared, results))
    analysis._fitting_logic = Fitting(project)
    analysis._clearCacheAndEmitParametersChanged = MagicMock()
    prepared = _prepared()
    analysis._fitting_logic._prepared = prepared

    results = [FakeFitResult(chi2=20.0, n_pars=4, x=list(range(14)))]
    analysis._on_fit_finished(results)
    analysis._fitting_logic._prepared = _prepared()
    analysis._on_fit_failed('boom')

    assert recorded == [(prepared, results)]


# ---------------------------------------------------------------------------
# Bayesian sampling dispatch tests
# ---------------------------------------------------------------------------


class StubBayesianMinimizersLogic(StubMinimizersLogic):
    """Minimizers stub that reports Bayesian mode is active."""

    def is_bayesian_selected(self):
        return True


def _make_analysis_bayesian(monkeypatch):
    """Create an Analysis instance configured for Bayesian sampling."""
    project = make_project()
    monkeypatch.setattr(analysis_module, 'ParametersLogic', StubParametersLogic)
    monkeypatch.setattr(analysis_module, 'CalculatorsLogic', StubCalculatorsLogic)
    monkeypatch.setattr(analysis_module, 'ExperimentLogic', StubExperimentLogic)
    monkeypatch.setattr(analysis_module, 'MinimizersLogic', StubBayesianMinimizersLogic)
    monkeypatch.setattr(analysis_module, 'FitterWorker', StubWorker)
    analysis = analysis_module.Analysis(project)
    analysis._clearCacheAndEmitParametersChanged = MagicMock()
    return analysis


def test_start_threaded_sample_forwards_bayesian_kwargs(monkeypatch, qcore_application):
    """_start_threaded_sample passes samples, burn, thin, population, initializer to worker."""
    StubWorker.instances = []
    analysis = _make_analysis_bayesian(monkeypatch)
    analysis._fitting_logic.prepare_threaded_sample = MagicMock(
        return_value='multi-fitter'
    )
    # Set non-default Bayesian hyper-params
    analysis._bayesian_logic.samples = 5000
    analysis._bayesian_logic.burn = 1000
    analysis._bayesian_logic.thin = 5
    analysis._bayesian_logic.population = 8
    analysis._bayesian_logic.initializer = 'lhs'

    analysis._start_threaded_sample()

    worker = StubWorker.instances[-1]
    assert worker.method_name == 'mcmc_sample'
    assert worker.args == ()  # no DataGroup: the fitter samples its own experiments
    assert worker.kwargs == {
        'samples': 5000,
        'burn': 1000,
        'thin': 5,
        'population': 8,
        'initializer': 'lhs',
    }
    assert worker.start_calls == 1
    assert analysis.fittingRunning is True


def test_start_threaded_sample_uses_defaults_when_not_set(monkeypatch, qcore_application):
    """_start_threaded_sample uses Bayesian DEFAULTS when no custom values are set."""
    StubWorker.instances = []
    analysis = _make_analysis_bayesian(monkeypatch)
    analysis._fitting_logic.prepare_threaded_sample = MagicMock(
        return_value='multi-fitter'
    )

    analysis._start_threaded_sample()

    worker = StubWorker.instances[-1]
    assert worker.kwargs == {
        'samples': 10000,
        'burn': 2000,
        'thin': 1,
        'population': 10,
        'initializer': 'eps',
    }


def test_start_threaded_sample_propagates_sampling_progress(monkeypatch, qcore_application):
    """Progress payloads with sampling=True make a determinate sampling progress."""
    StubWorker.instances = []
    analysis = _make_analysis_bayesian(monkeypatch)
    analysis._fitting_logic.prepare_threaded_sample = MagicMock(
        return_value='multi-fitter'
    )

    analysis._start_threaded_sample()
    worker = StubWorker.instances[-1]
    worker.progressDetail.emit({
        'iteration': 25,
        'total_steps': 100,
        'chi2': 4.2,
        'reduced_chi2': 1.8,
        'sampling': True,
    })

    progress = analysis.fitProgress
    assert (progress['kind'], progress['count'], progress['total'], progress['fraction']) == ('sample', 25, 100, 0.25)


def test_fitting_start_stop_dispatches_to_sample_when_bayesian(monkeypatch, qcore_application):
    """fittingStartStop calls _start_threaded_sample when Bayesian minimizer is selected."""
    StubWorker.instances = []
    analysis = _make_analysis_bayesian(monkeypatch)
    analysis._fitting_logic.prepare_threaded_sample = MagicMock(
        return_value='multi-fitter'
    )

    # Mock the pre-fit check to avoid complex real checks
    analysis._prefit_errors = MagicMock(return_value=[])

    # fittingStartStop should detect Bayesian mode and dispatch to sample
    analysis.fittingStartStop()

    worker = StubWorker.instances[-1]
    assert worker.method_name == 'mcmc_sample'
    assert 'samples' in worker.kwargs
    assert 'burn' in worker.kwargs
    assert 'thin' in worker.kwargs
    assert 'population' in worker.kwargs
    assert 'initializer' in worker.kwargs


def test_start_threaded_sample_error_emits_fit_failed(monkeypatch, qcore_application):
    """When prepare_threaded_sample returns None, fitFailed signal is emitted."""
    StubWorker.instances = []
    analysis = _make_analysis_bayesian(monkeypatch)
    analysis._fitting_logic.prepare_threaded_sample = MagicMock(return_value=None)
    # Make prepare_threaded_sample return None and set error message (as real code does)
    def _prepare_and_fail(*args, **kwargs):
        analysis._fitting_logic._fit_error_message = 'No experiments to sample'
        return None

    analysis._fitting_logic.prepare_threaded_sample = MagicMock(side_effect=_prepare_and_fail)

    received = []
    analysis.fitFailed.connect(received.append)

    analysis._start_threaded_sample()

    assert len(received) == 1
    assert 'No experiments to sample' in received[0]


def test_bayesian_initializer_property_round_trip(monkeypatch, qcore_application):
    """bayesianInitializer property and setter work through the QML-facing layer."""
    analysis = _make_analysis_bayesian(monkeypatch)
    assert analysis.bayesianInitializer == 'eps'
    assert analysis.bayesianInitializerOptions == ['eps', 'cov', 'lhs', 'random']

    analysis.setBayesianInitializer('lhs')
    assert analysis.bayesianInitializer == 'lhs'

    analysis.setBayesianInitializer('cov')
    assert analysis.bayesianInitializer == 'cov'

def test_model_index_for_experiment_paired_with_a_removed_model(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, 1)
    project._models.add_model()
    project._experiments[0].model = project._models[-1]
    assert analysis.modelIndexForExperiment == len(project._models) - 1

    project._experiments[0].model = object()

    assert analysis.modelIndexForExperiment == -1
    assert analysis.experimentsModelIndices == [-1]


def _make_analysis_with_experiments(monkeypatch, count):
    """An Analysis with the real experiment logic over `count` named experiments."""
    project = make_project(experiments={i: SimpleNamespace(name=f'E{i}', model=None, include_in_fit=True) for i in range(count)})
    monkeypatch.setattr(analysis_module, 'ParametersLogic', StubParametersLogic)
    monkeypatch.setattr(analysis_module, 'CalculatorsLogic', StubCalculatorsLogic)
    monkeypatch.setattr(analysis_module, 'MinimizersLogic', StubMinimizersLogic)
    monkeypatch.setattr(analysis_module, 'FitterWorker', StubWorker)
    analysis = analysis_module.Analysis(project, selection=ExperimentSelection())
    analysis._clearCacheAndEmitParametersChanged = MagicMock()
    return analysis, project


def test_selection_starts_with_every_experiment(monkeypatch, qcore_application):
    analysis, _project = _make_analysis_with_experiments(monkeypatch, 3)

    assert analysis.selectedExperimentIndices == [0, 1, 2]


def test_set_selected_experiments_makes_the_first_one_current(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, 3)
    emitted = []
    analysis.experimentsChanged.connect(lambda: emitted.append('experiments'))

    analysis.setSelectedExperimentIndices([2, 1, 9])

    assert analysis.selectedExperimentIndices == [2, 1]
    assert project._current_experiment_index == 2
    assert emitted == ['experiments']

    analysis.setSelectedExperimentIndices([2, 1])  # unchanged
    assert emitted == ['experiments']


def test_hiding_an_experiment_keeps_it_selected_and_included(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, 3)
    analysis.setSelectedExperimentIndices([0, 1, 2])
    emitted = []
    analysis.experimentsChanged.connect(lambda: emitted.append('experiments'))
    analysis.externalExperimentChanged.connect(lambda: emitted.append('external'))

    analysis.setExperimentShown(1, False)

    assert [analysis.selection.is_shown(index) for index in range(3)] == [True, False, True]
    assert analysis.selection.drawn_indices == [0, 2]
    assert analysis.selectedExperimentIndices == [0, 1, 2]
    assert analysis.experimentsIncludedInFit == [True, True, True]
    # A view setting: the charts are told, the project is not changed.
    assert emitted == ['experiments']

    analysis.setExperimentShown(1, False)  # unchanged
    analysis.setExperimentShown(7, False)  # no such experiment
    assert emitted == ['experiments']


def test_volume_fraction_model_follows_the_current_experiment_unless_it_is_hidden(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, 3)
    for _ in range(3):
        project._models.add_model()
    for index in range(3):
        project._experiments[index].model = project._models[index]
    project.current_model_index = 0
    analysis.setSelectedExperimentIndices([1, 0, 2])

    assert analysis.volumeFractionModelIndex == 1  # the current experiment's model

    analysis.setExperimentShown(1, False)
    assert analysis.volumeFractionModelIndex == 0  # the first shown selected experiment's

    analysis.setExperimentShown(0, False)
    analysis.setExperimentShown(2, False)
    assert analysis.volumeFractionModelIndex == -1  # none is shown


def test_volume_fraction_model_falls_back_to_the_current_model(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, 1)
    for _ in range(2):
        project._models.add_model()
    project.current_model_index = 1

    assert analysis.volumeFractionModelIndex == 1  # the experiment has no model


def test_removing_an_experiment_shifts_the_selection(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, 4)
    analysis.setSelectedExperimentIndices([1, 3])

    analysis.removeExperiment(0)

    assert analysis.selectedExperimentIndices == [0, 2]
    assert project._current_experiment_index == 0


def test_removing_the_selected_experiment_drops_it(monkeypatch, qcore_application):
    analysis, _project = _make_analysis_with_experiments(monkeypatch, 3)
    analysis.setSelectedExperimentIndices([0, 2])

    analysis.removeExperiment(2)

    assert analysis.selectedExperimentIndices == [0]


def test_prune_drops_experiments_removed_elsewhere(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, 3)
    analysis.setSelectedExperimentIndices([1, 2])
    del project._experiments[2]  # e.g. removed with its model

    assert analysis.prune_selected_experiments() is True
    assert analysis.selectedExperimentIndices == [1]
    assert project._current_experiment_index == 1


def test_reset_selects_every_experiment_and_keeps_the_current_one(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, 3)
    analysis.setSelectedExperimentIndices([2])
    project._current_experiment_index = 1

    assert analysis.reset_selected_experiments() is True
    assert analysis.selectedExperimentIndices == [0, 1, 2]
    assert project._current_experiment_index == 1


def test_an_imported_experiment_is_shown_alone_when_the_charts_cannot_draw_them_all(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, MAX_DRAWN + 2)
    analysis._selection._current = lambda: project.current_experiment_index

    analysis.showImportedExperiment(MAX_DRAWN + 1)

    assert analysis.selectedExperimentIndices == [MAX_DRAWN + 1]
    assert analysis.drawnExperimentIndices == [MAX_DRAWN + 1]
    assert [bool(color) for color in analysis.experimentColors] == [False] * (MAX_DRAWN + 1) + [True]


def test_a_fit_tick_changes_the_fit_scope_and_leaves_the_charts_alone(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, 3)
    emitted = []
    for name in ('experimentsChanged', 'externalExperimentChanged', 'fitScopeChanged', 'parametersChanged'):
        getattr(analysis, name).connect(lambda name=name: emitted.append(name))

    analysis.setExperimentIncludedInFit(1, False)

    assert analysis.experimentsIncludedInFit == [True, False, True]
    # No experimentsChanged: that one redraws every chart. parametersChanged marks the project changed.
    assert emitted == ['fitScopeChanged', 'parametersChanged']

    analysis.setExperimentIncludedInFit(1, False)  # unchanged
    assert emitted == ['fitScopeChanged', 'parametersChanged']


def test_an_imported_experiment_is_current_and_shown_with_the_rest(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, 3)
    analysis.setSelectedExperimentIndices([0])
    emitted = []
    analysis.experimentsChanged.connect(lambda: emitted.append('experiments'))
    analysis.externalExperimentChanged.connect(lambda: emitted.append('external'))

    analysis.showImportedExperiment(2)

    assert analysis.selectedExperimentIndices == [0, 1, 2]
    assert project._current_experiment_index == 2
    assert emitted == ['experiments', 'external']


def _table_rows(analysis, role: str) -> list:
    """What the Data Explorer lists for `role`, through its (filtered) table model."""
    table = analysis.experimentsTableModel
    number = analysis._experiments_model.role(role)
    return [table.data(table.index(row, 0), number) for row in range(table.rowCount())]


def test_the_data_explorer_rows_follow_the_experiments_and_announce_only_what_changed(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, 3)
    model = analysis._experiments_model
    changed, resets = [], []
    model.dataChanged.connect(lambda first, last: changed.append(first.row()))
    model.modelReset.connect(lambda: resets.append('reset'))

    assert _table_rows(analysis, 'name') == ['E0', 'E1', 'E2']
    assert _table_rows(analysis, 'selected') == [True, True, True]

    analysis.setExperimentIncludedInFit(1, False)  # one cell: one row announced, no reset
    assert _table_rows(analysis, 'includedInFit') == [True, False, True]
    assert (changed, resets) == ([1], [])

    analysis.setSelectedExperimentIndices([2])
    assert _table_rows(analysis, 'selected') == [False, False, True]
    assert [bool(color) for color in _table_rows(analysis, 'color')] == [False, False, True]


def test_the_data_explorer_filter_keeps_the_experiments_own_indices(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, 12)

    analysis.experimentsTableModel.setFilterFixedString('e1')  # E1, E10, E11; the case is ignored

    assert _table_rows(analysis, 'name') == ['E1', 'E10', 'E11']
    # What the slots take: the experiment's index, not its place in the filtered table
    assert _table_rows(analysis, 'row') == [1, 10, 11]


def test_actions_on_several_experiments_announce_once(monkeypatch, qcore_application):
    analysis, project = _make_analysis_with_experiments(monkeypatch, 5)
    emitted = []
    for name in ('experimentsChanged', 'fitScopeChanged', 'parametersChanged'):
        getattr(analysis, name).connect(lambda name=name: emitted.append(name))

    analysis.setExperimentsIncludedInFit([4, 1, 9], False)  # nonadjacent rows; 9 does not exist
    assert analysis.experimentsIncludedInFit == [True, False, True, True, False]
    assert emitted == ['fitScopeChanged', 'parametersChanged']

    emitted.clear()
    analysis.setSelectedExperimentIndices([3])
    emitted.clear()
    analysis.removeExperiments([0, 2, 4])
    assert analysis.experimentsAvailable == ['E1', 'E3']
    assert analysis.selectedExperimentIndices == [1]  # E3, which was selected, is row 1 now
    assert emitted.count('experimentsChanged') == 1
def _table_row(name, category, fit=False):
    return {
        'name': name,
        'display_name': name,
        'unique_name': name,
        'alias': name,
        'category': category,
        'fit': fit,
        'experiment': category == 'experiment',
        'object': make_parameter(display_name=name, unique_name=name, free=fit),
    }


def _make_analysis_with_table(monkeypatch):
    """An `Analysis` with the real table logic over four rows, and the log of its two signals."""
    monkeypatch.setattr(analysis_module, 'CalculatorsLogic', StubCalculatorsLogic)
    monkeypatch.setattr(analysis_module, 'ExperimentLogic', StubExperimentLogic)
    monkeypatch.setattr(analysis_module, 'MinimizersLogic', StubMinimizersLogic)
    analysis = analysis_module.Analysis(make_project())
    rows = [
        _table_row('scale', 'experiment', fit=True),
        _table_row('sld', 'material'),
        _table_row('thickness', 'layer', fit=True),
        _table_row('roughness', 'layer'),
    ]
    analysis._parameters_logic.all_parameters = lambda: rows
    emitted = []
    analysis.parametersChanged.connect(lambda: emitted.append('parameters'))
    analysis.parametersIndexChanged.connect(lambda: emitted.append('index'))
    return analysis, emitted


def _current_name(analysis):
    return analysis.enabledParameters[analysis.currentParameterIndex]['name']


def test_select_all_refreshes_once_and_a_repeat_not_at_all(monkeypatch, qcore_application):
    analysis, emitted = _make_analysis_with_table(monkeypatch)
    analysis.toggleParameterSection('type:layer')
    objects = [row['object'] for row in analysis.enabledParameters]
    emitted.clear()

    for value in (False, True):
        # The stub rows keep the 'fit' they were made with; real ones are rebuilt
        for row in analysis.enabledParameters:
            row['fit'] = row['object'].free
        analysis.setAllParametersFit(value)
        assert [parameter.free for parameter in objects] == [value] * 4
        assert emitted == ['parameters']
        emitted.clear()

    for row in analysis.enabledParameters:
        row['fit'] = row['object'].free
    analysis.setAllParametersFit(True)
    assert emitted == []


def test_toggle_section_and_group_by_emit_signals(monkeypatch, qcore_application):
    analysis, emitted = _make_analysis_with_table(monkeypatch)
    assert analysis.parameterGroupBy == 'type'
    assert [row['name'] for row in analysis.enabledParameters] == ['thickness', 'roughness', 'sld', 'scale']

    # The section of the current row: it moves to the first visible one
    analysis.toggleParameterSection('type:layer')
    assert emitted == ['parameters', 'index']  # QML gets the list before an index into it
    assert _current_name(analysis) == 'sld'
    assert [row['rowType'] for row in analysis.parameterTableRows] == [
        'section',
        'section',
        'parameter',
        'section',
        'parameter',
    ]
    emitted.clear()
    analysis.toggleParameterSection('type:layer')
    assert emitted == ['parameters']
    assert len(analysis.parameterTableRows) == 7

    # The same parameter, at its new position: the list goes out before the index
    for group_by in ('none', 'type'):
        analysis.setCurrentParameterIndex([row['name'] for row in analysis.enabledParameters].index('scale'))
        emitted.clear()
        analysis.setParameterGroupBy(group_by)
        assert emitted == ['parameters', 'index']
        assert _current_name(analysis) == 'scale'
        assert analysis.parameterGroupBy == group_by

    emitted.clear()
    analysis.setParameterGroupBy('type')
    assert emitted == []


def test_group_by_leaves_a_collapsed_section(monkeypatch, qcore_application):
    analysis, emitted = _make_analysis_with_table(monkeypatch)
    analysis.toggleParameterSection('type:experiment')
    analysis.setParameterGroupBy('none')
    analysis.setCurrentParameterIndex(0)
    assert _current_name(analysis) == 'scale'
    emitted.clear()

    analysis.setParameterGroupBy('type')

    assert _current_name(analysis) == 'thickness'
    assert emitted == ['parameters']  # still index 0


def test_filter_changes_report_the_reset_index_after_the_list(monkeypatch, qcore_application):
    analysis, emitted = _make_analysis_with_table(monkeypatch)
    changes = (
        lambda: analysis.setVariabilityFilterCriteria('all'),
        lambda: analysis.setNameFilterCriteria('s'),
        lambda: analysis.showFreeParameters(),
    )
    for change in changes:
        analysis.setCurrentParameterIndex(2)
        emitted.clear()
        change()
        assert analysis.currentParameterIndex == 0
        assert emitted == ['parameters', 'index']


def test_show_free_parameters_expands_sections(monkeypatch, qcore_application):
    analysis, _ = _make_analysis_with_table(monkeypatch)
    analysis.toggleParameterSection('type:layer')
    analysis.toggleParameterSection('type:experiment')

    analysis.showFreeParameters()

    assert [row.get('title', row.get('parameterIndex')) for row in analysis.parameterTableRows] == [
        'Layers',
        0,
        'Experiment',
        1,
    ]


def test_set_current_parameter_index_skips_hidden_rows(monkeypatch, qcore_application):
    analysis, emitted = _make_analysis_with_table(monkeypatch)
    analysis.setCurrentParameterIndex(3)
    analysis.toggleParameterSection('type:layer')
    emitted.clear()

    analysis.setCurrentParameterIndex(0)
    assert analysis.currentParameterIndex == 2
    assert emitted == ['index']
    emitted.clear()
    analysis.setCurrentParameterIndex(1)
    assert analysis.currentParameterIndex == 2
    assert emitted == []

    analysis.toggleParameterSection('type:material')
    analysis.toggleParameterSection('type:experiment')
    assert analysis.currentParameterIndex == -1
    analysis.setCurrentParameterIndex(0)
    assert analysis.currentParameterIndex == -1
