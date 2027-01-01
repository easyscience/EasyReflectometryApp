# SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
# SPDX-License-Identifier: BSD-3-Clause
"""Bayesian sampling through the analysis backend, on the real library, worker and sampler.

The worker runs in the calling thread, so a test sees the state right after a run.
"""

import dataclasses
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from unittest.mock import patch

import numpy as np
import pytest
from easyreflectometry import Minimizers as MinimizerEnum
from easyreflectometry import Project as RealProject
from easyreflectometry.analysis import bayesian as lib_bayesian
from easyreflectometry.contrasts import ReplaceMaterial
from easyreflectometry.data import DataSet1D
from easyreflectometry.fitting import MultiFitter
from easyreflectometry.sample import Material
from easyscience import global_object
from PySide6.QtCore import QUrl

from easyreflectometry_app.Backends.Py import analysis as analysis_module
from easyreflectometry_app.Backends.Py.plotting_1d import Plotting1d
from easyreflectometry_app.Backends.Py.workers import FitterWorker

Q = np.linspace(0.01, 0.25, 30)


@pytest.fixture(autouse=True)
def _clean_registry(monkeypatch):
    global_object.registry.clear()
    monkeypatch.setattr(FitterWorker, 'start', FitterWorker.run)
    yield
    global_object.registry.clear()


@pytest.fixture
def project() -> RealProject:
    """Two contrasts with an experiment each and a third experiment left out of the fit; one thickness is free."""
    project = RealProject()
    project.default_model()
    project.add_contrast(0, 'H2O', [ReplaceMaterial(project._materials[1], Material(sld=-0.56, isld=0, name='H2O'))])
    for parameter in project.parameters:
        if parameter.independent:
            parameter.fixed = True
    thickness = _thickness(project)
    thickness.fixed = False
    thickness.min, thickness.max = 50, 200
    experiments = {}
    for key, (name, model) in enumerate((('first', 0), ('second', 1), ('left out', 0))):
        y = project.model_data_for_model_at_index(model, q_range=Q).y
        experiments[key] = DataSet1D(
            name=name, x=Q, y=y, ye=(0.03 * y) ** 2, model=project.models[model], auto_background=False
        )
    experiments[2].include_in_fit = False
    project.experiments = experiments
    project.q_min, project.q_max = 0.0, 0.2
    project.minimizer = MinimizerEnum.Bumps_simplex
    project.fit_settings.mode = 'sample'
    project.fit_settings.sampling = dataclasses.replace(project.fit_settings.sampling, samples=600, burn=10, seed=1)
    return project


def _thickness(project):
    return project.models[0].sample[1].layers[0].thickness


@pytest.fixture
def analysis(project, tmp_path, monkeypatch, qcore_application):
    analysis = analysis_module.Analysis(project)
    monkeypatch.setattr(analysis, '_plot_file_path', lambda stem, ext='png': tmp_path / f'{stem}.{ext}')
    analysis.plotting = Plotting1d(project_lib=project, parent=None)
    # Connected as PyBackend connects them.
    analysis.posteriorBandsReady.connect(analysis.plotting.set_posterior_bands)
    analysis.posteriorBandsCleared.connect(analysis.plotting.clear_posterior_bands)
    return analysis


@pytest.fixture
def sampled(analysis):
    analysis.fittingStartStop()
    assert analysis.bayesianResultAvailable, analysis.fitErrorMessage
    return analysis


def _spy(signal) -> list:
    received = []
    signal.connect(lambda *args: received.append(args))
    return received


def _stop_after(monkeypatch, n_reports):
    """The user cancels once the worker has reported ``n_reports`` generations."""
    original = FitterWorker._progress_callback
    seen = []

    def report(self, payload):
        seen.append(payload)
        if len(seen) == n_reports:
            self.stop()
            self.parent()._fitting_logic.stop_fit()
        original(self, payload)

    monkeypatch.setattr(FitterWorker, '_progress_callback', report)


# ----- settings -----


@pytest.mark.parametrize(
    'setter, getter, value, bad',
    [
        ('setBayesianSamples', 'bayesianSamples', 500, 0),
        ('setBayesianBurnIn', 'bayesianBurnIn', 0, -1),
        ('setBayesianPopulation', 'bayesianPopulation', 7, 0),
        ('setBayesianThinning', 'bayesianThinning', 3, 0),
        ('setBayesianInitializer', 'bayesianInitializer', 'lhs', 'best'),
        ('setBayesianCredibleLevel', 'bayesianCredibleLevel', 57.0, 150.0),
    ],
)
def test_a_setting_marks_the_project_modified_unless_refused(analysis, setter, getter, value, bad):
    reread, saved = _spy(analysis.minimizerChanged), _spy(analysis.externalFitSettingsChanged)
    getattr(analysis, setter)(value)
    assert getattr(analysis, getter) == value
    assert len(reread) == len(saved) == 1
    getattr(analysis, setter)(bad)
    assert getattr(analysis, getter) == value
    assert len(reread) == 2 and len(saved) == 1  # the field is read again, the project is unchanged


def test_seed_property_and_run(analysis):
    for text, seed in (('12', 12), ('abc', 12), ('-3', 12), (' ', None), ('0', 0)):
        analysis.setBayesianSeed(text)
        assert analysis.bayesianSeed == seed

    analysis.fittingStartStop()
    assert analysis.bayesianDiagnostics['run']['seed'] == 0
    analysis.setBayesianSeed('')
    analysis.fittingStartStop()
    first = analysis.bayesianDiagnostics['run']['seed']
    analysis.fittingStartStop()
    assert isinstance(first, int) and analysis.bayesianDiagnostics['run']['seed'] != first
    assert analysis.bayesianSeed is None


def test_chains_note(analysis, project):
    changes = _spy(analysis.bayesianChainsNoteChanged)
    assert analysis.bayesianChainsNote == '10 chains, 60 generations each'
    analysis.setBayesianPopulation(6)
    assert analysis.bayesianChainsNote == '6 chains: DREAM needs at least 7'
    assert changes
    _thickness(project).fixed = True
    assert analysis.bayesianChainsNote == 'No free parameters'
    changes.clear()
    analysis.parametersChanged.emit()
    analysis.experimentsChanged.emit()
    assert len(changes) == 2


# ----- a run -----


def test_nothing_is_there_before_a_run(analysis):
    assert analysis.bayesianPosterior is None
    assert analysis.bayesianMarginals == analysis.bayesianParamNames == []
    assert analysis.bayesianDiagnostics == analysis.bayesianPosteriorView == {}
    assert analysis.bayesianCornerPlotUrl == analysis.bayesianTracePlotUrl == analysis.bayesianDistributionPlotUrl == ''
    assert analysis.bayesianExtendBlocker == 'No chain to extend.'
    analysis.computeBayesianHeatmap(0, 0)
    assert analysis.bayesianHeatmapData is None and analysis.bayesianHeatmapPlotUrl == ''


def test_a_run_fills_every_view_and_leaves_the_project_as_it_was(analysis, project):
    before = _thickness(project).value
    dirty, ended = _spy(analysis.externalFittingChanged), _spy(analysis.samplingEnded)
    saves = _spy(analysis.checkpointRequested)

    analysis.fittingStartStop()

    assert _thickness(project).value == before
    assert dirty == [] and len(ended) == 1
    assert saves == [('before a fit',)]
    assert not analysis.fittingRunning and analysis.showFitResultsDialog
    assert analysis.bayesianPosterior['nDraws'] == project.last_sample.n_draws
    assert analysis.bayesianPosterior['paramNames'] == analysis.bayesianParamNames != project.last_sample.parameters
    for url in (analysis.bayesianCornerPlotUrl, analysis.bayesianTracePlotUrl, analysis.bayesianDistributionPlotUrl):
        assert Path(QUrl(url).path().lstrip('/')).name.endswith('.html')
    assert analysis.bayesianExtendBlocker == ''
    (marginal,) = analysis.bayesianMarginals
    assert marginal['ci_low'] < before < marginal['ci_high']
    assert len(marginal['binCenters']) == len(marginal['counts']) == 40

    analysis.computeBayesianHeatmap(0, 0)
    assert len(analysis.bayesianHeatmapData['xCenters']) == 50
    assert analysis.bayesianHeatmapPlotUrl.startswith('file:')


def test_the_worker_gets_its_settings_from_the_fitter(analysis):
    with patch.object(MultiFitter, 'mcmc_sample', side_effect=RuntimeError('stop here')) as run:
        analysis.fittingStartStop()
    assert set(run.call_args.kwargs) == {'progress_callback', 'abort_test'}
    assert analysis.fitErrorMessage == 'stop here'
    assert not analysis.bayesianResultAvailable


def test_diagnostics_map(sampled, project):
    diagnostics = sampled.bayesianDiagnostics
    run = project.last_sample
    assert diagnostics['run']['nDraws'] == run.n_draws
    assert diagnostics['run']['chains'] == 10
    assert diagnostics['run']['status'] == 'completed'
    assert diagnostics['run']['discarded'] == f'{run.discard} (auto)'
    assert diagnostics['extensions'] == []
    (parameter,) = diagnostics['parameters']
    assert parameter['name'] == sampled.bayesianParamNames[0]
    assert parameter['status'] == run.diagnostics['parameters'][0]['status']
    assert diagnostics['thresholds']['rhat_fail'] == 1.1
    assert diagnostics['messages'] == run.diagnostics['messages']


def test_bands_per_experiment(analysis, monkeypatch):
    original = MultiFitter._bind

    def bind(item, resolution_function=None):
        if item.label == 'second' and analysis.plotting.broken:
            return lambda x: 1 / 0
        return original(item, resolution_function)

    monkeypatch.setattr(MultiFitter, '_bind', staticmethod(bind))
    analysis.plotting.broken = False
    analysis.fittingStartStop()
    bands = [analysis.plotting.getPosteriorBand(index, '') for index in range(3)]
    assert bands[2] == analysis.plotting.getPosteriorBand(9, '') == analysis.plotting.getPosteriorBand(-1, '') == {}
    for index, band in enumerate(bands[:2]):
        points = analysis.plotting.getAnalysisDataPoints(index, '')
        assert band['x'] == [point['x'] for point in points]  # the same q range
        calculated = np.array([point['calculated'] for point in points])
        assert np.all(np.array(band['lower']) <= calculated + 1e-6)
        assert np.all(calculated <= np.array(band['upper']) + 1e-6)
    assert bands[0]['median'] != bands[1]['median']

    changed = _spy(analysis.plotting.posteriorBandsChanged)
    analysis.plotting.togglePlotRQ4()
    assert changed
    np.testing.assert_allclose(
        analysis.plotting.getPosteriorBand(0, '')['median'],
        np.array(bands[0]['median']) + 4 * np.log10(bands[0]['x']),
    )

    # One curve that fails does not take the other band with it, nor leaves its own old one.
    analysis.plotting.broken = True
    analysis.applyPosteriorView('5', 1, 'iqr')
    assert analysis.plotting.getPosteriorBand(0, '') and analysis.plotting.getPosteriorBand(1, '') == {}
    assert 'No band could be calculated for second.' in analysis.bayesianDiagnostics['messages']


def test_bands_are_held_back_while_the_model_differs(sampled, project):
    assert set(sampled.report_bands()) == {(0, None), (1, None)}
    changed = _spy(sampled.bayesianExtendBlockerChanged)
    scale = project.models[0].scale
    scale.value = 0.9
    sampled.parametersChanged.emit()
    assert sampled.bayesianExtendBlocker.startswith(scale.display_name)
    assert len(changed) == 1
    assert sampled.plotting.getPosteriorBand(0, '') == sampled.plotting.getPosteriorProfileBand(0, 'sld') == {}
    assert sampled.report_bands() == {}

    scale.value = 1.0
    sampled.parametersChanged.emit()
    assert sampled.bayesianExtendBlocker == ''
    assert sampled.plotting.getPosteriorBand(0, '')


def test_profile_bands(sampled, monkeypatch):
    plotting = sampled.plotting
    for model in (0, 1):
        band = plotting.getPosteriorProfileBand(model, 'sld')
        assert len(band['x']) == len(band['lower']) == 500
        assert np.max(np.subtract(band['upper'], band['lower'])) > 0
    assert plotting.getPosteriorProfileBand(0, 'rho_m') == plotting.getPosteriorProfileBand(-1, 'sld') == {}
    components = plotting.volumeFractionProfile('analysis', 0, float('nan'), float('nan'))['components']
    assert components
    for component in components:
        assert plotting.getPosteriorVolumeFractionBand(0, component['key'])['x']
    assert plotting.getPosteriorVolumeFractionBand(-1, components[0]['key']) == {}

    broken = MagicMock(side_effect=ValueError('no profile'))
    monkeypatch.setattr('easyreflectometry.analysis.predictive_volume_fraction', broken)
    sampled.applyPosteriorView('', 1, 'none')
    assert plotting.getPosteriorProfileBand(0, 'sld')
    assert plotting.getPosteriorVolumeFractionBand(0, components[0]['key']) == {}


# ----- other draws of the chain -----


def test_apply_posterior_view(sampled, project):
    stored = project.last_sample.stored_generations
    sampled.computeBayesianHeatmap(0, 0)
    refreshed, shown = _spy(sampled.posteriorRefreshed), _spy(sampled.fittingChanged)
    rejected = _spy(sampled.posteriorViewRejected)
    old_band = sampled.plotting.getPosteriorBand(0, '')

    with patch.object(FitterWorker, 'start', side_effect=AssertionError('a worker was started')):
        sampled.applyPosteriorView('20', 2, 'none')
        n_draws = 10 * -(-(stored - 20) // 2)
        assert sampled.bayesianPosterior['nDraws'] == sampled.bayesianDiagnostics['run']['nDraws'] == n_draws
        assert sampled.bayesianPosteriorView == {
            'discard': 20, 'discardIsAutomatic': False, 'thin': 2, 'outliers': 'none', 'storedGenerations': stored,
        }
        assert sampled.plotting.getPosteriorBand(0, '') != old_band
        assert len(refreshed) == len(shown) == 1
        assert sampled.bayesianHeatmapData is None and sampled.bayesianHeatmapPlotUrl == ''

        for arguments, message in (
            ((str(stored), 1, 'iqr'), f'0 to {stored - 1}'),
            (('ten', 1, 'iqr'), 'whole number'),
            (('', 0, 'iqr'), 'thinning'),
        ):
            sampled.applyPosteriorView(*arguments)
            assert message in rejected[-1][0]
        assert len(refreshed) == 1 and sampled.bayesianPosterior['nDraws'] == n_draws

        sampled._fitting_logic._running = True
        sampled.applyPosteriorView('', 1, 'iqr')
        sampled._fitting_logic._running = False
        assert len(refreshed) == 1 and len(rejected) == 3

        project.models[0].scale.value = 0.9
        sampled.parametersChanged.emit()
        sampled.applyPosteriorView('', 1, 'iqr')
        assert rejected[-1][0] == sampled.bayesianExtendBlocker != ''
        assert len(refreshed) == 1


def test_credible_level_does_not_evaluate(sampled, project):
    band = sampled.plotting.getPosteriorBand(0, '')
    (marginal,) = sampled.bayesianMarginals
    with patch.object(lib_bayesian, 'predictive_curves', side_effect=AssertionError('evaluated')):
        with patch('easyreflectometry.fitting.predictive_curves', side_effect=AssertionError('evaluated')):
            sampled.setBayesianCredibleLevel(50)
    narrow = sampled.plotting.getPosteriorBand(0, '')
    assert narrow['median'] == band['median']
    assert np.all(np.array(narrow['upper']) <= band['upper']) and narrow['upper'] != band['upper']
    assert sampled.bayesianMarginals[0]['ci_low'] > marginal['ci_low']
    assert project.last_sample.credible_level == 0.5
    assert '50% credible interval' in Path(QUrl(sampled.bayesianDistributionPlotUrl).toLocalFile()).read_text('utf-8')

    refreshed = _spy(sampled.posteriorRefreshed)
    sampled.setBayesianCredibleLevel(150)
    assert sampled.bayesianCredibleLevel == 50 and refreshed == []


# ----- continuing -----


def test_continue_sampling_and_its_blocker(sampled, project):
    refused, dirty, started = _spy(sampled.prefitCheckFailed), _spy(sampled.externalFittingChanged), []
    before = project.last_sample.stored_generations
    sampled.fittingChanged.connect(lambda: started.append(sampled.fittingRunning))

    sampled.continueSampling(100)

    assert started[0] is True  # the controls are locked before the worker writes the model
    assert project.last_sample.stored_generations == before + 10
    assert sampled.bayesianDiagnostics['extensions'][0].startswith('100 samples, 10 generations, seed ')
    assert dirty == refused == []

    sampled.continueSampling(0)
    assert 'at least 1' in refused[-1][1]
    sampled._fitting_logic._running = True
    sampled.continueSampling(100)
    sampled._fitting_logic._running = False
    assert len(refused) == 1
    _thickness(project).fixed = True
    sampled.parametersChanged.emit()
    sampled.continueSampling(100)
    assert refused[-1][1] == 'The free parameters changed since the chain was sampled.'
    _thickness(project).fixed = False
    sampled.parametersChanged.emit()
    assert sampled.bayesianExtendBlocker == ''

    project.remove_experiment(1)
    sampled.experimentsChanged.emit()
    sampled.continueSampling(100)
    assert refused[-1][1] == 'A sampled experiment was removed.'
    assert project.last_sample.stored_generations == before + 10


def test_a_cancelled_continue_keeps_its_draws(sampled, project, monkeypatch):
    before = project.last_sample.stored_generations
    _stop_after(monkeypatch, 5)
    sampled.continueSampling(1000)
    assert project.last_sample.stored_generations == before + 5
    assert sampled.bayesianDiagnostics['run']['status'] == 'cancelled'
    assert sampled.bayesianDiagnostics['extensions'][0].endswith(', stopped')
    assert sampled.bayesianLastRunStopped is True
    assert sampled.fitCancelled is False and sampled.fitErrorMessage == '' and sampled.showFitResultsDialog
    sampled.applyPosteriorView('0', 1, 'none')
    assert sampled.bayesianPosterior['nDraws'] == 10 * (before + 5)


def test_a_cancelled_run_leaves_nothing(sampled, project, monkeypatch):
    before = _thickness(project).value
    _stop_after(monkeypatch, 5)
    ended = _spy(sampled.samplingEnded)
    sampled.fittingStartStop()
    assert not sampled.bayesianResultAvailable and project.last_sample is None
    assert sampled.plotting.getPosteriorBand(0, '') == {}
    assert sampled.fitErrorMessage == 'Sampling cancelled by user'
    assert _thickness(project).value == before
    assert len(ended) == 1


def test_a_failed_extension_keeps_the_posterior(sampled, project):
    record = project.last_sample
    failed = _spy(sampled.fitFailed)
    with patch.object(MultiFitter, 'mcmc_extend', side_effect=RuntimeError('no luck')):
        sampled.continueSampling(100)
    assert failed == [('no luck',)] and sampled.fitErrorMessage == 'no luck'
    assert sampled.bayesianResultAvailable and project.last_sample is record
    assert sampled.plotting.getPosteriorBand(0, '')


# ----- what discards a result, and failures on the way -----


def test_clearing_and_a_classical_fit_discard_the_result(sampled, project):
    shown = _spy(sampled.fittingChanged)
    project.fit_settings.mode = 'minimize'
    with patch.object(sampled._fitting_logic, 'prepare_threaded_fit', return_value=None):
        sampled.fittingStartStop()
    assert not sampled.bayesianResultAvailable and project.last_sample is None
    assert sampled.plotting.getPosteriorBand(0, '') == {} and sampled.bayesianDiagnostics == {}
    assert sampled.bayesianExtendBlocker == 'No chain to extend.'
    assert shown
    shown.clear()
    sampled.clearBayesianResults()
    assert shown == []


@pytest.mark.parametrize('results', [[], [None], [{'param_names': ['a']}]])
def test_malformed_result_is_reported_as_failure(analysis, results):
    failed = _spy(analysis.fitFailed)
    analysis._on_sample_finished(results)
    assert failed == [('Bayesian sampling returned no posterior',)]
    assert analysis.bayesianResultAvailable is False


def test_failing_steps_do_not_skip_the_others(analysis, project, caplog):
    with (
        caplog.at_level(logging.ERROR),
        patch('easyreflectometry.analysis.bayesian.plot_corner', side_effect=RuntimeError('no plot')),
        patch.object(project, 'record_sample', side_effect=RuntimeError('no record')),
    ):
        analysis.fittingStartStop()
    assert analysis.bayesianCornerPlotUrl == '' and analysis.bayesianDiagnostics == {}
    assert analysis.bayesianTracePlotUrl and analysis.plotting.getPosteriorBand(0, '')
    assert '_record_sampling failed' in caplog.text


def test_only_the_progress_is_announced_while_sampling(analysis):
    fitting, progress = _spy(analysis.fittingChanged), _spy(analysis.fitProgressChanged)
    analysis._on_fit_progress({'sampling': True, 'iteration': 42, 'total_steps': 1000})
    assert analysis._fitting_logic.sample_step == 42 and analysis._fitting_logic.sample_total_steps == 1000
    assert fitting == [] and len(progress) == 1


def test_display_names_fall_back_to_the_unique_name(analysis):
    analysis._bayesian_logic.posterior = SimpleNamespace(param_names=['known', 'blank', 'unknown'])
    parameters = [{'unique_name': 'known', 'name': 'Thickness'}, {'unique_name': 'blank', 'name': ''}]
    with patch.object(analysis._parameters_logic, 'all_parameters', return_value=parameters):
        assert analysis.bayesianParamNames == ['Thickness', 'blank', 'unknown']
    with patch.object(analysis._parameters_logic, 'all_parameters', side_effect=RuntimeError):
        assert analysis.bayesianParamNames == ['known', 'blank', 'unknown']


# ----- plot files -----


def test_plot_files_go_to_the_temporary_folder(project, qcore_application):
    analysis = analysis_module.Analysis(project)
    path = analysis._plot_file_path('corner', 'html')
    assert path.name == 'corner.html' and path.parent.parts[-2:] == ('EasyReflectometryApp', 'bayesian')
    assert analysis._plot_file_url('heatmap_0_1').startswith('file:///')


class TestSaveBayesianPlot:
    @pytest.fixture
    def source_file(self, tmp_path):
        # Create a source PNG inside tmp_path (avoids polluting system temp dir)
        src_dir = tmp_path / 'bayesian'
        src_dir.mkdir(parents=True, exist_ok=True)
        src_file = src_dir / 'test_save.png'
        src_file.write_text('fake-png-content')
        return src_file

    def test_returns_false_for_invalid_source_url(self, analysis, tmp_path):
        dest_url = (tmp_path / 'out.png').resolve().as_uri()
        assert analysis.saveBayesianPlot('', dest_url) is False
        assert analysis.saveBayesianPlot('not-a-url', dest_url) is False

    def test_returns_false_for_nonexistent_source(self, analysis, tmp_path):
        dest_url = (tmp_path / 'out.png').resolve().as_uri()
        assert analysis.saveBayesianPlot('file:///nonexistent/path/plot.png', dest_url) is False

    def test_returns_false_for_invalid_destination_url(self, analysis, source_file):
        url = source_file.resolve().as_uri()
        assert analysis.saveBayesianPlot(url, '') is False
        assert analysis.saveBayesianPlot(url, 'not-a-url') is False

    def test_saves_file_successfully(self, analysis, source_file, tmp_path):
        # Cache-busting query string on the source must be ignored
        url = source_file.resolve().as_uri() + '?t=123'
        save_dest = tmp_path / 'saved_plot.png'

        assert analysis.saveBayesianPlot(url, save_dest.resolve().as_uri()) is True
        assert save_dest.read_text() == 'fake-png-content'

    def test_returns_false_when_copy_fails(self, analysis, source_file, tmp_path):
        url = source_file.resolve().as_uri()
        dest_url = (tmp_path / 'missing_dir' / 'out.png').resolve().as_uri()

        assert analysis.saveBayesianPlot(url, dest_url) is False

    def test_suggested_file_url_uses_source_name_in_home(self, analysis, source_file):
        url = source_file.resolve().as_uri() + '?t=123'

        suggested = analysis.bayesianPlotSuggestedFileUrl(url)

        assert Path(QUrl(suggested).toLocalFile()) == Path.home() / 'test_save.png'

    def test_suggested_file_url_falls_back_for_invalid_source(self, analysis):
        suggested = analysis.bayesianPlotSuggestedFileUrl('')

        assert Path(QUrl(suggested).toLocalFile()) == Path.home() / 'bayesian_plot.png'
