import sys
from types import ModuleType
from types import SimpleNamespace

import numpy as np
from easyreflectometry import Minimizers as MinimizerEnum
from easyreflectometry.fit_settings import FitSettings

from easyreflectometry_app.Backends.Py.logic import fitting as fitting_module
from tests.unit.factories import make_experiment
from tests.unit.factories import make_fit_result
from tests.unit.factories import make_model
from tests.unit.factories import make_project


class StubMinimizersLogic:
    def __init__(self, selected=None, tolerance=1e-5, max_iterations=250):
        self._selected = selected
        self.tolerance = tolerance
        self.max_iterations = max_iterations

    def selected_minimizer_enum(self):
        return self._selected


class FakeEasyScienceMultiFitter:
    def __init__(self):
        self.switched_to = None
        self.tolerance = None
        self.max_evaluations = None
        self.minimizer = SimpleNamespace(package='fake-engine', _method='fake-method')

    def switch_minimizer(self, value):
        self.switched_to = value


class FakeMultiFitter:
    def __init__(self, *models):
        self.models = models
        self.easy_science_multi_fitter = FakeEasyScienceMultiFitter()
        self.fit_datasets = []
        self.fit_channels = []

    @classmethod
    def for_experiments(cls, experiments, objective='hybrid'):
        """Mirror the library factory: one dataset per measured spin channel."""
        models = []
        datasets = []
        channels = []
        for experiment in experiments:
            model = experiment.model
            if not any(model is known for known in models):
                models.append(model)
            experiment_channels = getattr(experiment, 'available_channels', None)
            if experiment_channels is None:
                datasets.append(experiment)
                channels.append(None)
                continue
            for channel in experiment_channels:
                datasets.append(experiment[channel])
                channels.append(channel)
        fitter = cls(*models)
        fitter.fit_datasets = datasets
        fitter.fit_channels = channels
        return fitter


def install_fake_multifitter(monkeypatch):
    # Inject a fake module into sys.modules because the real easyreflectometry.fitting
    # module pulls in heavy calculator backends at import time. Using monkeypatch.setitem
    # ensures the original module is restored automatically after the test.
    fake_module = ModuleType('easyreflectometry.fitting')
    fake_module.MultiFitter = FakeMultiFitter
    monkeypatch.setitem(sys.modules, 'easyreflectometry.fitting', fake_module)


def test_prepare_threaded_fit_handles_empty_experiments():
    project = make_project(experiments={})
    logic = fitting_module.Fitting(project)

    result = logic.prepare_threaded_fit(StubMinimizersLogic())

    assert result is None
    assert logic.fit_error_message == 'No experiments to fit'
    assert logic.fit_finished is True
    assert logic.show_results_dialog is True


def test_prepare_threaded_fit_asks_the_project_for_a_run_and_keeps_its_warnings():
    import warnings

    model_a = make_model(name='A')
    model_b = make_model(name='B')
    experiments = {
        5: make_experiment('Exp B', model=model_b, x=np.array([5.0, 6.0]), y=np.array([7.0, 8.0]), ye=np.array([9.0, 16.0])),
        2: make_experiment('Exp A', model=model_a, x=np.array([1.0, 2.0, 3.0]), y=np.array([4.0, 5.0, 6.0]), ye=np.array([1.0, 0.0, 4.0])),
    }
    project = make_project(experiments=experiments)
    prepared = SimpleNamespace(
        core_fitter=SimpleNamespace(minimizer=SimpleNamespace(name='Bumps_simplex', package='bumps'), max_evaluations=None),
        objective='hybrid',
    )
    seen = {}

    def prepare_fit():
        seen['asked'] = True
        warnings.warn('Applied Mighell substitution to 1 zero-variance point(s) in Exp A during fitting.', UserWarning)
        return prepared

    project.prepare_fit = prepare_fit
    experiments[5].include_in_fit = False
    logic = fitting_module.Fitting(project)

    # The library decides the scope (the included experiments) and does the zero-variance handling
    assert logic.prepare_threaded_fit(StubMinimizersLogic()) is prepared
    assert seen['asked']
    assert 'Mighell substitution' in logic.fit_notes
    assert 'Not included in this fit: Exp B.' in logic.fit_notes


def test_on_fit_finished_keeps_the_results_for_success_and_message():
    project = make_project()
    logic = fitting_module.Fitting(project)

    logic.prepare_for_threaded_fit()
    logic.on_fit_finished([
        make_fit_result(success=True, chi2=4.0, n_pars=2, x=[1, 2, 3], reduced_chi2=1.1),
        make_fit_result(success=True, chi2=6.0, n_pars=2, x=[1, 2, 3, 4], reduced_chi2=1.2),
    ])
    assert logic.fit_finished is True
    assert logic.fit_success is True

    logic.on_fit_finished(make_fit_result(success=False, chi2=9.0, n_pars=1, x=[1, 2], reduced_chi2=4.5))
    assert logic.fit_success is False


def test_last_fit_results_reflects_stored_results():
    project = make_project()
    logic = fitting_module.Fitting(project)

    assert logic.last_fit_results is None

    multi_results = [
        make_fit_result(success=True, chi2=2.0, n_pars=1, x=[1, 2], reduced_chi2=1.0),
        make_fit_result(success=True, chi2=3.0, n_pars=1, x=[1, 2, 3], reduced_chi2=1.5),
    ]
    logic.on_fit_finished(multi_results)
    assert logic.last_fit_results is multi_results

    logic.on_fit_finished(make_fit_result(success=True, chi2=1.0, n_pars=1, x=[1], reduced_chi2=1.0))
    assert len(logic.last_fit_results) == 1


def test_statistics_are_read_from_the_projects_run_record():
    project = make_project()
    logic = fitting_module.Fitting(project)
    assert (logic.fit_n_pars, logic.fit_chi2, logic.fit_classical_reduced_chi2, logic.fit_dataset_rows) == (0, 0.0, None, [])

    project.last_fit = SimpleNamespace(
        n_free_parameters=2,
        pooled={'objective_reduced_chi2': 2.0, 'classical_reduced_chi2': None},
        inputs=((0, 'D2O', None), (1, 'Polarized', 'pp')),
        per_dataset=(
            {
                'objective_n_points': 3,
                'classical_n_points': 3,
                'objective_chi2': 4.0,
                'objective_chi2_per_point': 4 / 3,
                'share_of_objective': 0.4,
            },
            {
                'objective_n_points': 4,
                'classical_n_points': 5,
                'objective_chi2': 6.0,
                'objective_chi2_per_point': 1.5,
                'share_of_objective': 0.6,
            },
        ),
    )

    assert (logic.fit_n_pars, logic.fit_chi2, logic.fit_classical_reduced_chi2) == (2, 2.0, None)
    assert [row['name'] for row in logic.fit_dataset_rows] == ['D2O', 'Polarized (pp)']
    assert [row['share'] for row in logic.fit_dataset_rows] == [0.4, 0.6]
    assert [(row['points'], row['measuredPoints']) for row in logic.fit_dataset_rows] == [(3, 3), (4, 5)]


def test_a_completed_run_is_recorded_once():
    project = make_project()
    recorded = []
    project.record_fit = lambda prepared, results: recorded.append((prepared, results))
    logic = fitting_module.Fitting(project)
    logic._prepared = 'prepared'

    logic.record_on_project(['result'])
    logic.record_on_project(['again'])  # the prepared run is used up

    assert recorded == [('prepared', ['result'])]


def test_a_failure_or_a_sampling_run_cannot_be_recorded_against_a_previous_fit():
    project = make_project()
    recorded = []
    project.record_fit = lambda prepared, results: recorded.append((prepared, results))
    logic = fitting_module.Fitting(project)

    logic._prepared = 'prepared'
    logic.on_fit_failed('boom')
    logic.record_on_project(['result'])
    logic._prepared = 'prepared'
    logic.prepare_for_threaded_sample()
    logic.record_on_project(['result'])

    assert recorded == []


def test_fit_progress_updates_transient_state():
    project = make_project()
    logic = fitting_module.Fitting(project)

    logic.prepare_for_threaded_fit()
    logic.on_fit_progress(
        {
            'iteration': 12,
            'chi2': 4.25,
            'reduced_chi2': 1.75,
            'parameter_values': {'alpha': 2.0},
            'finished': False,
        }
    )

    assert logic.fit_iteration == 12
    assert logic.fit_interim_chi2 == 4.25
    assert logic.fit_interim_reduced_chi2 == 1.75
    assert logic.fit_has_interim_update is True


def test_fit_progress_state_resets_on_finish_failure_and_stop():
    project = make_project()
    logic = fitting_module.Fitting(project)

    logic.prepare_for_threaded_fit()
    logic.on_fit_progress({'iteration': 3, 'chi2': 8.0, 'parameter_values': {'beta': 1.0}})
    logic.on_fit_finished(make_fit_result(success=True, chi2=8.0, n_pars=1, x=[1, 2], reduced_chi2=4.0))

    assert logic.fit_iteration == 0
    assert logic.fit_has_interim_update is False

    logic.prepare_for_threaded_fit()
    logic.on_fit_progress({'iteration': 4, 'chi2': 7.0})
    logic.on_fit_failed('boom')

    assert logic.fit_iteration == 0
    assert logic.fit_has_interim_update is False

    logic.prepare_for_threaded_fit()
    logic.on_fit_progress({'iteration': 5, 'chi2': 6.0})
    logic.stop_fit()

    # stop_fit only requests cancellation; progress stays visible while the
    # worker thread is still winding down and is cleared when it exits.
    assert logic.fit_iteration == 5
    logic.on_fit_cancelled('Fitting cancelled by user', None)

    assert logic.fit_iteration == 0
    assert logic.fit_has_interim_update is False


def _cancel_scene():
    """A project with a free, a fixed and a dependent parameter, a fit started and cancelled."""
    from easyscience import Parameter

    free = Parameter(10.0, display_name='thickness')
    free.free = True
    free.error = 0.5
    fixed = Parameter(3.0, display_name='roughness')
    fixed.free = False
    dependent = Parameter(20.0, display_name='double')
    dependent.make_dependent_on('2 * a', {'a': free})
    project = make_project()
    project.parameters = [free, fixed, dependent]
    recorded = []
    project.record_fit = lambda prepared, results, status='completed': recorded.append((prepared, results, status)) or 'run'
    project.last_fit = None
    logic = fitting_module.Fitting(project)
    logic.prepare_for_threaded_fit()
    logic._run_unit = 'steps'
    logic._prepared = 'prepared-run'
    # The engine moved the parameter before it was cancelled (lmfit and DFO put it back).
    free.value = 12.0
    logic.stop_fit()
    return logic, project, free, fixed, dependent, recorded


_BEST = {'chi2': 8.0, 'reduced_chi2': 0.8, 'parameter_values': {}, 'iterations': 42}


def test_cancel_puts_the_best_point_in_the_parameters_and_asks():
    logic, _project, free, fixed, dependent, _recorded = _cancel_scene()

    logic.on_fit_cancelled('Fitting cancelled by user', {**_BEST, 'parameter_values': {free.unique_name: 11.0}})

    assert (free.value, free.error, dependent.value) == (11.0, None, 22.0)
    assert fixed.value == 3.0
    assert logic.fit_cancel_pending is True
    assert logic.fit_cancelled_at == {'reducedChi2': 0.8, 'count': 42, 'unit': 'steps'}
    # The question replaces the results dialog.
    assert logic.show_results_dialog is False


def test_keeping_a_cancelled_fit_records_it_as_cancelled():
    logic, project, free, _fixed, _dependent, recorded = _cancel_scene()
    logic.on_fit_cancelled('Fitting cancelled by user', {**_BEST, 'parameter_values': {free.unique_name: 11.0}})

    logic.keep_cancelled_fit()
    project.last_fit = 'run'

    assert recorded == [('prepared-run', None, 'cancelled')]
    assert (free.value, free.error) == (11.0, None)
    assert logic.fit_cancel_pending is False
    # Shown while that record is the project's last run, not after the next one.
    assert logic.fit_cancelled_at == {'reducedChi2': 0.8, 'count': 42, 'unit': 'steps'}
    project.last_fit = 'a later run'
    assert logic.fit_cancelled_at == {}


def test_reverting_a_cancelled_fit_puts_back_the_starting_values_and_errors():
    logic, _project, free, _fixed, dependent, recorded = _cancel_scene()
    logic.on_fit_cancelled('Fitting cancelled by user', {**_BEST, 'parameter_values': {free.unique_name: 11.0}})

    logic.revert_cancelled_fit()

    assert (free.value, free.error, dependent.value) == (10.0, 0.5, 20.0)
    assert recorded == []
    assert logic.fit_cancel_pending is False
    assert logic.fit_cancelled_at == {}


def test_a_cancel_before_any_progress_reverts_without_asking():
    logic, _project, free, _fixed, _dependent, recorded = _cancel_scene()

    logic.on_fit_cancelled('Fitting cancelled by user', None)

    assert (free.value, free.error) == (10.0, 0.5)
    assert logic.fit_cancel_pending is False
    assert logic.show_results_dialog is True
    assert recorded == []


def test_a_failure_leaves_the_parameters_where_the_engine_left_them():
    logic, _project, free, _fixed, _dependent, recorded = _cancel_scene()

    logic.on_fit_failed('boom')

    assert (free.value, free.error) == (12.0, 0.5)
    assert logic.fit_cancel_pending is False
    assert logic.fit_error_message == 'boom'
    assert recorded == []


def test_a_cancelled_sampling_run_has_no_point_to_keep():
    logic, _project, free, _fixed, _dependent, _recorded = _cancel_scene()
    logic.prepare_for_threaded_sample(burn=10)
    logic.stop_fit()

    logic.on_fit_cancelled('Fitting cancelled by user', {**_BEST, 'parameter_values': {free.unique_name: 11.0}})

    assert free.value == 12.0
    assert logic.fit_cancel_pending is False
    assert logic.show_results_dialog is True
    # Reported as a cancelled sampling run (the dialog says "Cancelled", not "Refinement Failed").
    assert logic.fit_cancelled is True
    assert logic.fit_error_message == 'Sampling cancelled by user'


def test_fit_failure_and_cancellation_state_transitions():
    project = make_project()
    logic = fitting_module.Fitting(project)

    logic.on_fit_failed('boom')
    assert logic.fit_error_message == 'boom'
    assert logic.fit_finished is True
    assert logic.show_results_dialog is True

    logic.prepare_for_threaded_fit()
    logic.stop_fit()
    # stop_fit only requests cancellation; the lifecycle state is finalised by
    # on_fit_cancelled when the worker thread actually exits. Keeping ``running``
    # True until then keeps the UI locked against starting a second fit.
    assert logic.fit_cancelled is True
    assert logic.running is True
    assert logic.fit_finished is False

    logic.on_fit_cancelled('Fitting cancelled by user', None)
    assert logic.running is False
    assert logic.fit_finished is True
    assert logic.fit_error_message == 'Fitting cancelled by user'

    logic.reset_stop_flag()
    assert logic.fit_cancelled is False


# ===================================================================
# Progress snapshot
# ===================================================================

def _prepared_fit(package, max_evaluations):
    core_fitter = SimpleNamespace(minimizer=SimpleNamespace(name='engine', package=package), max_evaluations=max_evaluations)
    return SimpleNamespace(core_fitter=core_fitter, objective='hybrid')


def _logic_with_prepared_fit(package='lmfit', max_evaluations=None):
    """A fit started the way Analysis starts one, prepared with the given engine and budget."""
    project = make_project(experiments={0: make_experiment('Exp A', model=make_model(name='A'))})
    project.prepare_fit = lambda: _prepared_fit(package, max_evaluations)
    logic = fitting_module.Fitting(project)
    logic.reset_stop_flag()
    logic.prepare_for_threaded_fit()
    assert logic.prepare_threaded_fit(StubMinimizersLogic()) is not None
    return logic


def test_progress_snapshot_is_idle_when_nothing_runs():
    logic = fitting_module.Fitting(make_project())

    assert logic.progress_snapshot() == fitting_module._IDLE_PROGRESS
    assert None not in logic.progress_snapshot().values()


def test_progress_snapshot_of_a_fit_has_no_fraction():
    logic = _logic_with_prepared_fit('lmfit', max_evaluations=1000)
    assert logic.progress_snapshot()['phase'] == 'starting'
    assert logic.progress_snapshot()['startedAtMs'] > 0

    # lmfit counts evaluations from -1
    logic.on_fit_progress({'iteration': -1, 'chi2': 4.0, 'reduced_chi2': 2.0})
    assert logic.progress_snapshot()['count'] == 0
    logic.on_fit_progress({'iteration': 132, 'chi2': 4.0, 'reduced_chi2': 2.0})

    snapshot = logic.progress_snapshot()
    assert snapshot == {
        'phase': 'fitting',
        'kind': 'fit',
        'fraction': -1.0,
        'count': 132,
        'total': 1000,
        'unit': 'evaluations',
        'reducedChi2': 2.0,
        'startedAtMs': snapshot['startedAtMs'],
    }


def test_progress_snapshot_unit_and_budget_come_from_the_prepared_run():
    snapshot = _logic_with_prepared_fit('bumps', max_evaluations=None).progress_snapshot()

    assert snapshot['unit'] == 'steps'
    assert snapshot['total'] == 0  # engine default: not shown


def test_progress_snapshot_replaces_a_non_finite_chi2():
    logic = _logic_with_prepared_fit()
    logic.on_fit_progress({'iteration': 3, 'chi2': float('nan'), 'reduced_chi2': float('inf')})

    assert logic.progress_snapshot()['reducedChi2'] == 0.0


def test_progress_snapshot_of_sampling_is_determinate_with_a_burn_in_phase():
    logic = fitting_module.Fitting(make_project())
    logic.prepare_for_threaded_sample(burn=400)
    assert logic.progress_snapshot()['phase'] == 'starting'
    assert logic.progress_snapshot()['fraction'] == -1.0

    logic.on_sample_progress({'sampling': True, 'iteration': 400, 'total_steps': 2000})
    snapshot = logic.progress_snapshot()
    assert (snapshot['phase'], snapshot['fraction']) == ('burn', 0.2)
    assert (snapshot['unit'], snapshot['kind']) == ('generations', 'sample')

    logic.on_sample_progress({'sampling': True, 'iteration': 401, 'total_steps': 2000})
    assert logic.progress_snapshot()['phase'] == 'sampling'

    # A run can report one generation past its total: the fraction is clamped
    logic.on_sample_progress({'sampling': True, 'iteration': 2001, 'total_steps': 2000})
    assert logic.progress_snapshot()['fraction'] == 1.0


def test_progress_snapshot_without_a_total_is_indeterminate():
    logic = fitting_module.Fitting(make_project())
    logic.prepare_for_threaded_sample(burn=10)
    logic.on_sample_progress({'sampling': True, 'iteration': 50, 'total_steps': 0})

    assert logic.progress_snapshot()['fraction'] == -1.0


def test_progress_snapshot_cancelling_survives_later_payloads_and_ends_idle():
    logic = fitting_module.Fitting(make_project())
    logic.prepare_for_threaded_sample(burn=10)
    logic.on_sample_progress({'sampling': True, 'iteration': 50, 'total_steps': 100})

    logic.stop_fit()
    logic.on_sample_progress({'sampling': True, 'iteration': 51, 'total_steps': 100})

    assert logic.progress_snapshot()['phase'] == 'cancelling'
    assert logic.progress_snapshot()['fraction'] == -1.0
    logic.on_fit_cancelled('Fitting cancelled by user', None)
    assert logic.progress_snapshot()['phase'] == ''


# ===================================================================
# Bayesian sampling preparation
# ===================================================================

def test_prepare_threaded_sample_handles_empty_experiments():
    project = make_project(experiments={})
    logic = fitting_module.Fitting(project)

    result = logic.prepare_threaded_sample(StubMinimizersLogic())

    assert result is None
    assert logic.fit_error_message == 'No experiments to sample'
    assert logic.fit_finished is True
    assert logic.show_results_dialog is True


def test_prepare_threaded_sample_asks_the_project_for_an_experiment_fitter(monkeypatch):
    install_fake_multifitter(monkeypatch)
    model_a = make_model(name='A')
    experiments = {
        0: make_experiment('Exp A', model=model_a,
                           x=np.array([1.0, 2.0]), y=np.array([4.0, 5.0]), ye=np.array([0.1, 0.2])),
    }
    project = make_project(experiments=experiments)
    project.fit_settings = FitSettings(minimizer=MinimizerEnum.Bumps_simplex, mode='sample')
    logic = fitting_module.Fitting(project)

    multi_fitter = logic.prepare_threaded_sample(StubMinimizersLogic())

    # Built by `Project.prepare_sample` over the experiments themselves, so each
    # dataset is sampled with its own resolution (no hand-built DataGroup).
    assert ('prepare_sample', [experiments[0]]) in project.calls
    assert multi_fitter.models == (model_a,)
    assert multi_fitter.fit_datasets == [experiments[0]]
    # Sampled with a snapshot of the project's settings, taken before the worker starts
    assert multi_fitter.settings == project.fit_settings
    project.fit_settings.minimizer = MinimizerEnum.LMFit_leastsq
    project.fit_settings.mode = 'minimize'
    project.fit_settings.objective = 'mighell'
    project.fit_settings.engine_options['LMFit_leastsq'] = {'epsfcn': 1e-3}
    assert multi_fitter.settings == FitSettings(minimizer=MinimizerEnum.Bumps_simplex, mode='sample')


def test_sampling_covers_the_included_experiments_only(monkeypatch):
    install_fake_multifitter(monkeypatch)
    model_a, model_b = make_model(name='A'), make_model(name='B')
    experiments = {0: make_experiment('Exp A', model=model_a), 1: make_experiment('Exp B', model=model_b)}
    project = make_project(experiments=experiments)
    project.fit_settings = FitSettings(minimizer=MinimizerEnum.Bumps_simplex, mode='sample')
    logic = fitting_module.Fitting(project)

    experiments[0].include_in_fit = False
    multi_fitter = logic.prepare_threaded_sample(StubMinimizersLogic())
    assert multi_fitter.models == (model_b,)
    assert multi_fitter.fit_datasets == [experiments[1]]

    experiments[1].include_in_fit = False
    assert logic.prepare_threaded_sample(StubMinimizersLogic()) is None
    assert 'tick Fit' in logic.fit_error_message

    experiments[1].include_in_fit = True
    experiments[1].model = None
    assert logic.prepare_threaded_sample(StubMinimizersLogic()) is None
    assert 'no model' in logic.fit_error_message


def test_data_without_uncertainties_is_refused_in_terms_of_the_gui(monkeypatch):
    install_fake_multifitter(monkeypatch)
    x, y = np.array([1.0, 2.0, 3.0]), np.array([4.0, 5.0, 6.0])
    experiments = {
        0: make_experiment('No errors', model=make_model(name='A'), x=x, y=y, ye=np.zeros(3)),
        1: make_experiment('Some errors', model=make_model(name='B'), x=x, y=y, ye=np.array([0.0, 0.1, 0.2])),
    }
    project = make_project(experiments=experiments)
    project.fit_settings = FitSettings(minimizer=MinimizerEnum.Bumps_simplex, mode='sample')
    logic = fitting_module.Fitting(project)

    assert logic.prepare_threaded_sample(StubMinimizersLogic()) is None
    assert logic.fit_error_message.startswith("'No errors': every point has zero uncertainty")
    assert 'Zero-variance points' in logic.fit_error_message
    assert 'Some errors' not in logic.fit_error_message

    # Mighell needs no uncertainties, and a dataset with some is sampled as it is.
    project.fit_settings.objective = 'mighell'
    assert logic.prepare_threaded_sample(StubMinimizersLogic()) is not None
    project.fit_settings.objective = 'hybrid'
    experiments[0].include_in_fit = False
    assert logic.prepare_threaded_sample(StubMinimizersLogic()) is not None


def test_a_project_refusal_is_reported_not_raised(monkeypatch):
    install_fake_multifitter(monkeypatch)
    experiments = {0: make_experiment('Exp A', model=make_model(name='A'))}
    project = make_project(experiments=experiments)
    logic = fitting_module.Fitting(project)

    def refuse(experiments, **kwargs):
        raise ValueError("'Exp A' cannot be sampled: no model of this project is assigned.")

    monkeypatch.setattr(project, 'prepare_sample', refuse)

    assert logic.prepare_threaded_sample(StubMinimizersLogic()) is None
    assert 'cannot be sampled' in logic.fit_error_message


def test_prepare_for_threaded_sample_sets_flags_and_starts_the_progress():
    project = make_project()
    logic = fitting_module.Fitting(project)
    # A previously cancelled fit must not leak its cancel flag into sampling.
    logic.stop_fit()

    logic.prepare_for_threaded_sample()

    assert logic.running is True
    assert logic.fit_finished is False
    assert logic.show_results_dialog is False
    assert logic.fit_cancelled is False
    assert (logic.progress_snapshot()['phase'], logic.progress_snapshot()['kind']) == ('starting', 'sample')


# ===================================================================
# Bayesian sampling progress
# ===================================================================

def test_on_sample_progress_updates_step_and_total():
    project = make_project()
    logic = fitting_module.Fitting(project)

    logic.on_sample_progress({'iteration': 42, 'total_steps': 1000})

    assert logic.sample_step == 42
    assert logic.sample_total_steps == 1000
    assert logic.sample_has_update is True


def test_on_sample_progress_handles_zero_defaults():
    project = make_project()
    logic = fitting_module.Fitting(project)

    logic.on_sample_progress({})

    assert logic.sample_step == 0
    assert logic.sample_total_steps == 0


def test_on_sample_progress_handles_none_values():
    project = make_project()
    logic = fitting_module.Fitting(project)

    logic.on_sample_progress({'iteration': None, 'total_steps': None})

    assert logic.sample_step == 0
    assert logic.sample_total_steps == 0


# ===================================================================
# Bayesian sampling completion lifecycle
# ===================================================================

def test_on_sample_finished_clears_fit_state_and_shows_dialog():
    project = make_project()
    logic = fitting_module.Fitting(project)

    # Simulate that a fit was running
    logic.prepare_for_threaded_sample()
    assert logic.running is True

    logic.on_sample_finished()

    assert logic.running is False
    assert logic.fit_finished is True
    assert logic.show_results_dialog is True
    assert logic.fit_error_message == ''
    assert logic.fit_success is False  # default
    assert logic.sample_step == 0      # cleared via clear_fit_progress
    assert logic.sample_has_update is False


def test_on_sample_finished_preserves_none_result():
    """on_sample_finished does not set a FitResult — Bayesian results are stored elsewhere."""
    project = make_project()
    logic = fitting_module.Fitting(project)

    logic.on_sample_finished()

    assert logic._result is None
    assert logic._results == []


def test_clear_sample_progress_works():
    project = make_project()
    logic = fitting_module.Fitting(project)

    logic.on_sample_progress({'iteration': 50, 'total_steps': 500})
    assert logic.sample_step == 50

    logic.clear_sample_progress()

    assert logic.sample_step == 0
    assert logic.sample_total_steps == 0
    assert logic.sample_has_update is False
