from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from easyreflectometry_app.Backends.Py import plotting_1d as plotting_module
from easyreflectometry_app.Backends.Py.logic.experiment_selection import ExperimentSelection
from easyreflectometry_app.Backends.Py.plotting_1d import MEASURED_SERIES
from easyreflectometry_app.Backends.Py.plotting_1d import Plotting1d


class FakeSeries:
    def __init__(self):
        self.clears = 0
        self.points = []

    def clear(self):
        self.clears += 1
        self.points.clear()

    def append(self, x, y):
        self.points.append((x, y))

    def replaceNp(self, x, y):
        self.points = list(zip(x, y, strict=True))


class FakeData:
    def __init__(self, x=None, y=None, ye=None, model=None):
        self.x = np.asarray([] if x is None else x)
        self.y = np.asarray([] if y is None else y)
        self.ye = np.asarray([] if ye is None else ye)
        self.model = model

    def data_points(self):
        if self.ye.size > 0:
            return list(zip(self.x, self.y, self.ye, strict=False))
        return list(zip(self.x, self.y, strict=False))


class FakeProject:
    def __init__(self):
        self.current_model_index = 0
        self.current_experiment_index = 0
        self.q_min = 0.01
        self.q_max = 0.5
        self.models = [
            SimpleNamespace(color='#111111', scale=SimpleNamespace(value=0.0), background=SimpleNamespace(value=0.0)),
            SimpleNamespace(color='#222222', scale=SimpleNamespace(value=2.0), background=SimpleNamespace(value=1e-6)),
        ]
        self._experiments = {0: SimpleNamespace(name='E0'), 1: SimpleNamespace(name='E1')}
        self._materials = []
        self._sample = {
            0: FakeData(x=[0.1, 0.2], y=[1.0, 2.0]),
            1: FakeData(x=[0.05, 0.4], y=[3.0, 4.0]),
        }
        self._sld = {
            0: FakeData(x=[1.0, 2.0], y=[-0.5, 0.5]),
            1: FakeData(x=[1.5, 3.0], y=[-1.0, 1.0]),
        }
        self._exp = {
            0: FakeData(x=[0.1, 0.2], y=[1e-6, 1e-5], ye=[1e-8, 1e-8], model=self.models[0]),
            1: FakeData(x=[0.15, 0.3], y=[2e-6, 3e-5], ye=[1e-8, 1e-8], model=self.models[1]),
        }

    def sample_data_for_model_at_index(self, index):
        return self._sample[index]

    def model_data_for_model_at_index(self, index, q_values=None, channel=None, resolution_function=None):
        if q_values is None:
            return FakeData(x=[0.1, 0.2], y=[1e-6, 2e-6])
        return FakeData(x=q_values, y=np.ones_like(q_values) * 2e-6)

    def sld_data_for_model_at_index(self, index):
        return self._sld[index]

    def experimental_data_for_model_at_index(self, index):
        return self._exp[index]


def _make_plotting(selected=None):
    project = FakeProject()
    selection = ExperimentSelection([0] if selected is None else selected)
    plotting = Plotting1d(project, selection=selection)
    for page in ('experimentPage', 'analysisPage'):
        for serie in MEASURED_SERIES:
            plotting._chartRefs['QtCharts'][page][serie] = FakeSeries()
    plotting._chartRefs['QtCharts']['analysisPage']['calculatedSerie'] = FakeSeries()
    return plotting, project


def test_plotting_mode_and_axis_toggles_emit_signals(qcore_application):
    plotting, _project = _make_plotting()
    counts = {'plot': 0, 'axis': 0, 'sld': 0, 'ref': 0}
    plotting.plotModeChanged.connect(lambda: counts.__setitem__('plot', counts['plot'] + 1))
    plotting.axisTypeChanged.connect(lambda: counts.__setitem__('axis', counts['axis'] + 1))
    plotting.sldAxisReversedChanged.connect(lambda: counts.__setitem__('sld', counts['sld'] + 1))
    plotting.referenceLineVisibilityChanged.connect(lambda: counts.__setitem__('ref', counts['ref'] + 1))

    assert plotting.plotRQ4 is False
    assert plotting.yMainAxisTitle == 'log<sub>10</sub>(R(q))'
    plotting.togglePlotRQ4()
    assert plotting.plotRQ4 is True
    assert plotting.yMainAxisTitle == 'log<sub>10</sub>(R(q)×q<sup>4</sup>)'

    assert plotting.xAxisType == 'linear'
    plotting.toggleXAxisType()
    assert plotting.xAxisType == 'log'

    assert plotting.sldXDataReversed is False
    plotting.reverseSldXData()
    assert plotting.sldXDataReversed is True

    assert plotting.scaleShown is False
    assert plotting.bkgShown is False
    plotting.flipScaleShown()
    plotting.flipBkgShown()
    assert plotting.scaleShown is True
    assert plotting.bkgShown is True
    assert counts == {'plot': 1, 'axis': 1, 'sld': 1, 'ref': 2}


def test_fit_preview_redraws_the_analysis_page_at_once_and_keeps_other_caches(qcore_application):
    """The fit waits only while refreshFitPreview runs: every signal it emits must be
    drawn synchronously, and caches it does not redraw keep serving their data."""
    plotting, _project = _make_plotting()
    sample_cache = {0: 'pre-fit sample curve'}
    plotting._sample_data = sample_cache
    plotting._magnetic_profile_cache = {0: 'pre-fit profile'}
    emitted = []
    for name in ('sampleChartRangesChanged', 'sldChartRangesChanged', 'fitPreviewChanged', 'samplePageDataChanged'):
        getattr(plotting, name).connect(lambda name=name: emitted.append(name))

    plotting.refreshFitPreview()

    assert sorted(emitted) == ['fitPreviewChanged', 'sampleChartRangesChanged', 'sldChartRangesChanged']
    assert plotting._chartRefs['QtCharts']['analysisPage']['calculatedSerie'].points  # refilled
    assert plotting._sample_data is sample_cache
    assert plotting._magnetic_profile_cache == {}


def test_linear_y_axis_and_rq4_are_mutually_exclusive(qcore_application):
    plotting, _project = _make_plotting()
    changes = []
    plotting.plotModeChanged.connect(lambda: changes.append(None))

    plotting.togglePlotRQ4()
    plotting.toggleYAxisLog()
    assert (plotting.yAxisLog, plotting.plotRQ4, plotting.yMainAxisTitle) == (False, False, 'R(q)')

    plotting.togglePlotRQ4()
    assert (plotting.yAxisLog, plotting.plotRQ4) == (True, True)
    assert len(changes) == 3


def test_linear_y_axis_draws_reflectivity_unchanged(qcore_application):
    plotting, project = _make_plotting()
    project._exp[0] = FakeData(x=[0.1, 0.2], y=[-1e-6, 1e-5], ye=[4e-12, 1e-12], model=project.models[0])
    plotting.toggleYAxisLog()

    assert plotting.getSampleDataPointsForModel(0) == [{'x': 0.1, 'y': 1.0}, {'x': 0.2, 'y': 2.0}]
    assert (plotting.sampleMinY, plotting.sampleMaxY) == (1.0, 4.0)
    # A linear axis keeps the non-positive points a log axis drops, and their full error bars
    points = plotting.getExperimentDataPoints(0)
    assert [point['y'] for point in points] == [-1e-6, 1e-5]
    assert points[0]['errorLower'] == pytest.approx(-3e-6)
    assert (plotting.experimentMinY, plotting.experimentMaxY) == (-1e-6, 1e-5)

    plotting.toggleYAxisLog()
    assert [point['y'] for point in plotting.getExperimentDataPoints(0)] == [pytest.approx(-5.0)]
    assert plotting.experimentMinY == pytest.approx(-5.0)


def test_plotting_reference_lines_use_defaults_and_visibility(qcore_application):
    plotting, _project = _make_plotting()

    assert plotting.getBackgroundData() == []
    assert plotting.getScaleData() == []

    plotting.flipBkgShown()
    plotting.flipScaleShown()
    bkg = plotting.getBackgroundData()
    scale = plotting.getScaleData()

    assert len(bkg) == 2
    assert len(scale) == 2
    assert bkg[0]['y'] == -10.0
    assert scale[0]['y'] == 0.0

    bkg_analysis = plotting.getBackgroundDataForAnalysis()
    scale_analysis = plotting.getScaleDataForAnalysis()
    assert len(bkg_analysis) == 2
    assert len(scale_analysis) == 2


def test_reference_lines_follow_the_plot_mode(qcore_application):
    plotting, project = _make_plotting()
    model = project.models[plotting._current_experiment_model_index()]
    model.scale.value = 2.0
    model.background.value = 0.0
    plotting.flipScaleShown()
    plotting.flipBkgShown()
    [start, end] = plotting.getScaleData()
    assert (start['y'], end['y']) == pytest.approx((np.log10(2.0),) * 2)

    # R(q)×q⁴: the constant scale R = 2 is drawn as log10(2 q⁴), a curve.
    plotting.togglePlotRQ4()
    scale = plotting.getScaleData()
    assert len(scale) == plotting_module.REFERENCE_LINE_POINTS
    assert (scale[0]['x'], scale[-1]['x']) == pytest.approx((start['x'], end['x']))
    assert [point['y'] for point in scale] == pytest.approx([np.log10(2.0 * point['x'] ** 4) for point in scale])
    # A zero background has no place on a log axis, q⁴ or not.
    assert {point['y'] for point in plotting.getBackgroundData()} == {plotting_module.LOG_FLOOR}

    # Linear axis (which turns R(q)×q⁴ off): the value itself.
    plotting.toggleYAxisLog()
    assert [point['y'] for point in plotting.getScaleData()] == [2.0, 2.0]
    assert [point['y'] for point in plotting.getBackgroundData()] == [0.0, 0.0]


def test_analysis_curve_and_reference_lines_follow_the_experiments_model(qcore_application):
    """Re-pairing the experiment in the Data Explorer leaves the Sample page's current model
    alone; the Analysis curve and the background/scale lines must still be the new model's."""
    plotting, project = _make_plotting()
    project.model_data_for_model_at_index = lambda index, q, **kwargs: FakeData(x=q, y=np.full(len(q), index + 1.0))
    project.current_model_index = 0
    project._exp[0].model = project.models[1]  # experiment 0 re-paired with model 1
    plotting.flipBkgShown()
    calculated = plotting._chartRefs['QtCharts']['analysisPage']['calculatedSerie']

    plotting.drawCalculatedAndMeasuredOnAnalysisChart()
    assert [y for _x, y in calculated.points] == [pytest.approx(np.log10(2.0))] * 2
    # Model 1's background (1e-6), not model 0's (0, drawn at the log floor)
    assert plotting.getBackgroundDataForAnalysis()[0]['y'] == pytest.approx(-6.0)
    assert plotting.getBackgroundData()[0]['y'] == pytest.approx(-6.0)

    # Unpaired: no curve and no line, rather than another model's
    project._exp[0].model = None
    plotting.refreshAnalysisPage()  # what a re-pairing ends in: the kept curves are dropped
    assert calculated.points == []
    assert plotting.getBackgroundDataForAnalysis() == []


def test_plotting_empty_range_fallbacks_and_experiment_min_y(qcore_application):
    plotting, project = _make_plotting()
    project._sample = {0: FakeData(), 1: FakeData()}
    project._sld = {0: FakeData(), 1: FakeData()}
    project._exp = {0: FakeData(x=[0.1, 0.2], y=[0.0, -1.0], ye=[0.0, 0.0])}

    assert plotting.sampleMinX == 0.0
    assert plotting.sampleMaxX == 1.0
    assert plotting.sampleMinY == -10.0
    assert plotting.sampleMaxY == 0.0

    assert plotting.sldMinX == 0.0
    assert plotting.sldMaxX == 1.0
    assert plotting.sldMinY == -1.0
    assert plotting.sldMaxY == 1.0
    # No model yielded a profile: the range is a placeholder, and says so
    assert plotting.sldRangeForModels(None)[4] is False

    assert plotting.experimentMinY == -10.0


def test_chart_ranges_cover_only_the_shown_models(qcore_application):
    # A chart showing one model fits its axes to that model, not to all of them
    plotting, _project = _make_plotting()

    assert plotting.sldRangeForModels(None) == pytest.approx([1.0, 3.0, -1.0, 1.0, True])
    assert plotting.sldRangeForModels([0]) == pytest.approx([1.0, 2.0, -0.5, 0.5, True])
    # -1: an experiment without a model, which draws no SLD curve
    assert plotting.sldRangeForModels([1, -1]) == pytest.approx([1.5, 3.0, -1.0, 1.0, True])
    assert plotting.sampleRangeForModels([1]) == pytest.approx([0.05, 0.4, np.log10(3.0), np.log10(4.0)])


def test_a_models_curves_are_calculated_once_until_the_caches_are_dropped(qcore_application):
    # Each chart binds four range properties per axis pair and asks for the points as well;
    # calculating every model's curve for each of them made selecting an experiment take seconds.
    plotting, project = _make_plotting()
    calls = {'sample': 0, 'sld': 0}
    sample, sld = project.sample_data_for_model_at_index, project.sld_data_for_model_at_index

    def count(kind, read):
        def counted(index):
            calls[kind] += 1
            return read(index)

        return counted

    project.sample_data_for_model_at_index = count('sample', sample)
    project.sld_data_for_model_at_index = count('sld', sld)

    for _ in range(3):
        _ = (plotting.sampleMinX, plotting.sampleMaxX, plotting.sampleMinY, plotting.sampleMaxY)
        _ = (plotting.sldMinX, plotting.sldMaxX, plotting.sldMinY, plotting.sldMaxY)
        _ = (plotting.getSampleDataPointsForModel(1), plotting.getSldDataPointsForModel(1))
        _ = (plotting.sample_data, plotting.sld_data)
    assert calls == {'sample': 2, 'sld': 2}  # once per model

    # A changed parameter drops the caches, and the curves are calculated again.
    project._sample[1] = FakeData(x=[0.05, 0.8], y=[3.0, 4.0])
    plotting.reset_data()
    assert plotting.sampleMaxX == pytest.approx(0.8)
    assert calls['sample'] == 4


def test_plotting_multi_experiment_mode_refreshes_via_signal(qcore_application):
    plotting, _project = _make_plotting(selected=[0, 1])
    count = {'changed': 0}
    plotting.experimentDataChanged.connect(lambda: count.__setitem__('changed', count['changed'] + 1))

    assert plotting.isMultiExperimentMode is True
    assert len(plotting.individualExperimentDataList) == 2

    plotting.drawMeasuredOnExperimentChart()
    plotting.drawCalculatedAndMeasuredOnAnalysisChart()

    assert count['changed'] == 2


def test_a_hidden_experiment_is_left_out_of_the_charts(qcore_application):
    plotting, _project = _make_plotting(selected=[0, 1])

    plotting._selection.set_shown(1, False)

    assert plotting.isMultiExperimentMode is True  # still two selected
    assert [row['index'] for row in plotting.individualExperimentDataList] == [0]
    assert plotting._residual_experiment_indices() == [0]


def test_plotting_analysis_refresh_skips_when_series_not_registered(qcore_application):
    plotting, _project = _make_plotting()
    plotting._chartRefs['QtCharts']['analysisPage']['measuredSerie'] = None
    plotting._chartRefs['QtCharts']['analysisPage']['calculatedSerie'] = None

    plotting.drawCalculatedAndMeasuredOnAnalysisChart()


def test_plotting_get_model_color_fallback(qcore_application):
    plotting, _project = _make_plotting()

    assert plotting.getModelColor(0) == '#111111'
    assert plotting.getModelColor(100) == '#000000'


# ===========================================================================
# Stub-based unit tests for residual / analysis helper methods.
# These run without a live QCoreApplication because Plotting1d is instantiated
# via __new__ with all internals set directly (no Qt signal machinery needed
# for the pure-Python helper methods under test).
# ===========================================================================

class _DataSet1DStub:
    """Minimal DataSet1D for stub-based tests (no PySide6 required)."""
    def __init__(self, name='', x=None, y=None, ye=None, xe=None):
        self.x = x if x is not None else np.empty(0)
        self.y = y if y is not None else np.empty(0)
        self.ye = ye if ye is not None else np.empty(0)
        self.xe = xe if xe is not None else np.empty(0)

    def data_points(self):
        for i in range(len(self.x)):
            yield (self.x[i], self.y[i],
                   self.ye[i] if len(self.ye) > i else 0.0)


def _make_exp_data_stub(q, r, ye=None):
    if ye is None:
        ye = np.zeros_like(r)
    return _DataSet1DStub(name='test', x=q, y=r, ye=ye)


def _make_project_stub(q, r_exp, r_calc, q_min=0.0, q_max=1.0, ye=None):
    proj = MagicMock()
    proj.q_min = q_min
    proj.q_max = q_max
    proj.current_experiment_index = 0
    proj.current_model_index = 0
    proj.models = [MagicMock()]
    experiment = _make_exp_data_stub(q, r_exp, ye)
    experiment.model = proj.models[0]  # plots pair an experiment with its own model only
    proj.experimental_data_for_model_at_index.return_value = experiment
    proj.model_data_for_model_at_index.return_value = _DataSet1DStub(name='calc', x=q, y=r_calc)
    proj.sample_data_for_model_at_index.return_value = _DataSet1DStub(name='sample', x=np.array([q_min, q_max]), y=np.array([1.0, 1.0]))
    return proj


def _make_plotting_stub(project, rq4=False):
    p = Plotting1d.__new__(Plotting1d)
    p._project_lib = project
    p._selection = ExperimentSelection([0])
    p._plot_rq4 = rq4
    p._x_axis_log = False
    p._sld_x_reversed = False
    p._scale_shown = False
    p._bkg_shown = False
    p._sample_data = {}
    p._sld_data = {}
    p._analysis_curves = {}
    p._residual_range_cache = None
    p._chartRefs = {'QtCharts': {'samplePage': {}, 'experimentPage': {}, 'analysisPage': {}}}
    return p


# ---------------------------------------------------------------------------
# _get_aligned_analysis_values
# ---------------------------------------------------------------------------

class TestGetAlignedAnalysisValues:
    def test_returns_correct_q_count(self):
        q = np.array([0.05, 0.10, 0.15, 0.20])
        r_exp = np.array([1e-1, 1e-2, 1e-3, 1e-4])
        r_calc = np.array([1.1e-1, 1.1e-2, 1.1e-3, 1.1e-4])
        proj = _make_project_stub(q, r_exp, r_calc, q_min=0.0, q_max=0.25)
        p = _make_plotting_stub(proj)

        result = p._get_aligned_analysis_values(0)
        assert len(result) == len(q)

    def test_filters_outside_q_range(self):
        q = np.array([0.01, 0.05, 0.10, 0.50])
        r_exp = np.array([1e-1, 1e-2, 1e-3, 1e-4])
        r_calc = np.array([1.1e-1, 1.1e-2, 1.1e-3, 1.1e-4])
        proj = _make_project_stub(q, r_exp, r_calc, q_min=0.02, q_max=0.40)
        p = _make_plotting_stub(proj)

        result = p._get_aligned_analysis_values(0)
        returned_q = [pt['q'] for pt in result]
        assert 0.01 not in returned_q
        assert 0.50 not in returned_q
        assert 0.05 in returned_q
        assert 0.10 in returned_q

    def test_keys_present(self):
        q = np.array([0.05, 0.10])
        r_exp = np.array([1e-2, 1e-3])
        r_calc = np.array([1.1e-2, 1.1e-3])
        proj = _make_project_stub(q, r_exp, r_calc)
        p = _make_plotting_stub(proj)

        result = p._get_aligned_analysis_values(0)
        for pt in result:
            assert 'q' in pt
            assert 'measured' in pt
            assert 'calculated' in pt
            assert 'sigma' in pt

    def test_linear_space_no_log(self):
        q = np.array([0.10])
        r_exp = np.array([1e-2])
        r_calc = np.array([2e-2])
        proj = _make_project_stub(q, r_exp, r_calc)
        p = _make_plotting_stub(proj)

        result = p._get_aligned_analysis_values(0)
        assert len(result) == 1
        assert pytest.approx(result[0]['measured'], rel=1e-6) == 1e-2
        assert pytest.approx(result[0]['calculated'], rel=1e-6) == 2e-2

    def test_rq4_applied_in_linear_space(self):
        q = np.array([0.10])
        r_exp = np.array([1e-2])
        r_calc = np.array([2e-2])
        proj = _make_project_stub(q, r_exp, r_calc)
        p = _make_plotting_stub(proj, rq4=True)

        result = p._get_aligned_analysis_values(0)
        expected_meas = 1e-2 * (0.10 ** 4)
        expected_calc = 2e-2 * (0.10 ** 4)
        assert pytest.approx(result[0]['measured'], rel=1e-6) == expected_meas
        assert pytest.approx(result[0]['calculated'], rel=1e-6) == expected_calc


# ---------------------------------------------------------------------------
# Model/experiment pairing and the "no calculated curve" branches (#311, item 6)
# ---------------------------------------------------------------------------

class TestAnalysisPairingAndMissingCurve:
    Q = np.array([0.05, 0.10, 0.15, 0.20])
    R_EXP = np.array([1e-1, 1e-2, 1e-3, 1e-4])
    R_CALC = np.array([1.1e-1, 1.1e-2, 1.1e-3, 1.1e-4])

    def _setup(self, calc=None):
        proj = _make_project_stub(self.Q, self.R_EXP, self.R_CALC if calc is None else calc, q_max=0.25)
        return proj, _make_plotting_stub(proj)

    def _assert_no_curve(self, p):
        points = p._get_aligned_analysis_values(0)
        assert [pt['measured'] for pt in points] == pytest.approx(self.R_EXP)  # measured still shown
        assert all(pt['has_calculated'] is False for pt in points)
        assert all(np.isnan(pt['calculated']) for pt in points)
        assert all(pt['hasCalculated'] is False for pt in p.getAnalysisDataPoints(0))
        assert p.getResidualDataPoints(0) == []

    def test_curve_comes_from_the_experiments_own_model(self):
        # Experiment 0 paired with model 1: the curve must be model 1's, not model 0's.
        proj, p = self._setup()
        proj.models = [MagicMock(), MagicMock()]
        proj.experimental_data_for_model_at_index.return_value.model = proj.models[1]

        p._get_aligned_analysis_values(0)

        assert proj.model_data_for_model_at_index.call_args.args[0] == 1

    def test_experiment_without_a_model_has_no_curve(self):
        proj, p = self._setup()
        proj.experimental_data_for_model_at_index.return_value.model = None

        self._assert_no_curve(p)
        proj.model_data_for_model_at_index.assert_not_called()

    def test_experiment_paired_with_a_removed_model_has_no_curve(self):
        # Before: fell back to the model at the experiment's index (or model 0).
        proj, p = self._setup()
        proj.experimental_data_for_model_at_index.return_value.model = MagicMock()  # not in proj.models

        self._assert_no_curve(p)
        proj.model_data_for_model_at_index.assert_not_called()

    def test_unpaired_experiment_is_reported_once(self, monkeypatch):
        proj, p = self._setup()
        proj.experimental_data_for_model_at_index.return_value.model = None
        messages = []
        monkeypatch.setattr(plotting_module.console, 'error', messages.append)

        p._get_aligned_analysis_values(0)
        p._get_aligned_analysis_values(0)

        assert len(messages) == 1 and 'not paired' in messages[0]

    def test_empty_calculation_has_no_curve(self):
        # Before: the measured values were copied into 'calculated'.
        _, p = self._setup(calc=np.empty(0))
        self._assert_no_curve(p)

    def test_misaligned_calculation_without_q_has_no_curve(self):
        # Before: np.resize repeated the values to fill the measured points.
        proj, p = self._setup()
        proj.model_data_for_model_at_index.return_value = _DataSet1DStub(name='calc', y=np.array([1.0, 2.0, 3.0]))
        self._assert_no_curve(p)

    def test_single_calculated_value_is_not_spread_over_every_point(self):
        # Before: one value was broadcast to all measured points.
        proj, p = self._setup()
        proj.model_data_for_model_at_index.return_value = _DataSet1DStub(name='calc', y=np.array([0.5]))
        self._assert_no_curve(p)

    def test_calculation_on_its_own_q_grid_is_interpolated(self):
        proj, p = self._setup()
        calc_q = np.array([0.0, 0.25])
        proj.model_data_for_model_at_index.return_value = _DataSet1DStub(name='calc', x=calc_q, y=np.array([0.0, 1.0]))

        points = p._get_aligned_analysis_values(0)

        assert all(pt['has_calculated'] for pt in points)
        assert [pt['calculated'] for pt in points] == pytest.approx(self.Q / 0.25)


# ---------------------------------------------------------------------------
# getAnalysisDataPoints
# ---------------------------------------------------------------------------

class TestGetAnalysisDataPoints:
    def test_applies_log10(self):
        q = np.array([0.10])
        r_exp = np.array([1e-2])
        r_calc = np.array([2e-2])
        proj = _make_project_stub(q, r_exp, r_calc)
        p = _make_plotting_stub(proj)

        result = p.getAnalysisDataPoints(0)
        assert len(result) == 1
        assert pytest.approx(result[0]['measured'], rel=1e-6) == np.log10(1e-2)
        assert pytest.approx(result[0]['calculated'], rel=1e-6) == np.log10(2e-2)

    def test_error_bounds_are_one_sigma_around_the_measured_point(self):
        # ye holds the variance: σ = 1e-3
        proj = _make_project_stub(np.array([0.10]), np.array([1e-2]), np.array([2e-2]), ye=np.array([1e-6]))
        p = _make_plotting_stub(proj)

        point = p.getAnalysisDataPoints(0)[0]
        assert point['errorUpper'] == pytest.approx(np.log10(1.1e-2))
        assert point['errorLower'] == pytest.approx(np.log10(0.9e-2))

    def test_returns_empty_on_error(self):
        proj = MagicMock()
        proj.experimental_data_for_model_at_index.side_effect = RuntimeError('boom')
        proj.q_min = 0.0
        proj.q_max = 1.0
        p = _make_plotting_stub(proj)
        assert p.getAnalysisDataPoints(0) == []


# ---------------------------------------------------------------------------
# getResidualDataPoints
# ---------------------------------------------------------------------------

class TestGetResidualDataPoints:
    def test_residual_is_calc_minus_meas(self):
        """Normalized residual = (calc − meas) / sigma when sigma is given."""
        q = np.array([0.10])
        r_exp = np.array([1e-2])
        r_calc = np.array([3e-2])
        ye = np.array([1e-3 ** 2])  # ye is variance; sigma = sqrt(ye) = 1e-3
        proj = _make_project_stub(q, r_exp, r_calc, ye=ye)
        p = _make_plotting_stub(proj)

        result = p.getResidualDataPoints(0)
        assert len(result) == 1
        expected = (3e-2 - 1e-2) / 1e-3  # 20.0
        assert pytest.approx(result[0]['y'], rel=1e-6) == expected

    def test_residual_rq4_mode(self):
        """Normalized residual is invariant under the rq4 transform because
        sigma scales the same way as (calc - meas), so the q^4 factor cancels.
        """
        q = np.array([0.10])
        r_exp = np.array([1e-2])
        r_calc = np.array([3e-2])
        ye = np.array([1e-3 ** 2])  # ye is variance
        proj = _make_project_stub(q, r_exp, r_calc, ye=ye)
        p_linear = _make_plotting_stub(proj, rq4=False)
        p_rq4 = _make_plotting_stub(proj, rq4=True)

        res_linear = p_linear.getResidualDataPoints(0)
        res_rq4 = p_rq4.getResidualDataPoints(0)
        assert pytest.approx(res_rq4[0]['y'], rel=1e-6) == res_linear[0]['y']

    def test_residual_zero_when_identical(self):
        q = np.array([0.05, 0.10, 0.15])
        r = np.array([1e-1, 1e-2, 1e-3])
        ye = np.array([0.01, 0.001, 0.0001])
        proj = _make_project_stub(q, r, r.copy(), ye=ye)
        p = _make_plotting_stub(proj)

        result = p.getResidualDataPoints(0)
        for pt in result:
            assert pytest.approx(pt['y'], abs=1e-12) == 0.0

    def test_residual_x_matches_q(self):
        q = np.array([0.05, 0.10, 0.15])
        r_exp = np.array([1e-1, 1e-2, 1e-3])
        r_calc = np.array([1.1e-1, 1.1e-2, 1.1e-3])
        proj = _make_project_stub(q, r_exp, r_calc)
        p = _make_plotting_stub(proj)

        result = p.getResidualDataPoints(0)
        returned_x = [pt['x'] for pt in result]
        assert returned_x == pytest.approx(list(q), rel=1e-6)

    def test_returns_empty_on_error(self):
        proj = MagicMock()
        proj.experimental_data_for_model_at_index.side_effect = RuntimeError('boom')
        proj.q_min = 0.0
        proj.q_max = 1.0
        p = _make_plotting_stub(proj)
        assert p.getResidualDataPoints(0) == []


# ---------------------------------------------------------------------------
# _get_residual_range
# ---------------------------------------------------------------------------

class TestGetResidualRange:
    def test_fallback_when_no_data(self):
        proj = MagicMock()
        proj.experimental_data_for_model_at_index.side_effect = RuntimeError('no data')
        proj.q_min = 0.0
        proj.q_max = 1.0
        proj.models = []
        p = _make_plotting_stub(proj)
        rng = p._get_residual_range()
        assert rng == (0.0, 1.0, -1.0, 1.0)

    def test_models_without_experiment_keep_x_range_and_default_y_range(self):
        # The models give the x-range, but no experiment gives a residual: the y-range
        # must fall back to [-1, 1], not become NaN from a margin around ±inf.
        proj = MagicMock()
        proj.experimental_data_for_model_at_index.side_effect = RuntimeError('no data')
        p = _make_plotting_stub(proj)
        p._get_all_models_sample_range = lambda: (0.0, 0.3, 1e-6, 1.0)
        assert p._get_residual_range() == (0.0, 0.3, -1.0, 1.0)

    def test_x_range_matches_q_domain(self):
        q = np.array([0.05, 0.10, 0.20])
        r_exp = np.array([1e-1, 1e-2, 1e-3])
        r_calc = np.array([1.1e-1, 1.1e-2, 1.1e-3])
        proj = _make_project_stub(q, r_exp, r_calc)
        p = _make_plotting_stub(proj)

        rng = p._get_residual_range()
        assert pytest.approx(rng[0], rel=1e-6) == 0.0
        assert pytest.approx(rng[1], rel=1e-6) == 1.0

    def test_x_range_uses_full_analysis_domain_when_experiment_is_subset(self):
        q = np.array([0.10, 0.20, 0.30])
        r_exp = np.array([1e-1, 1e-2, 1e-3])
        r_calc = np.array([1.1e-1, 1.1e-2, 1.1e-3])
        proj = _make_project_stub(q, r_exp, r_calc, q_min=0.0, q_max=1.0)
        p = _make_plotting_stub(proj)

        rng = p._get_residual_range()
        residual_points = p.getResidualDataPoints(0)

        assert pytest.approx(rng[0], rel=1e-6) == 0.0
        assert pytest.approx(rng[1], rel=1e-6) == 1.0
        assert [point['x'] for point in residual_points] == pytest.approx([0.10, 0.20, 0.30], rel=1e-6)

    def test_y_range_has_margin(self):
        q = np.array([0.10])
        r_exp = np.array([1e-2])
        r_calc = np.array([3e-2])
        ye = np.array([1e-3 ** 2])  # ye is variance; sigma = sqrt(ye) = 1e-3
        proj = _make_project_stub(q, r_exp, r_calc, ye=ye)
        p = _make_plotting_stub(proj)

        rng = p._get_residual_range()
        normalized_residual = (3e-2 - 1e-2) / 1e-3  # 20.0
        assert rng[2] < normalized_residual
        assert rng[3] > normalized_residual

    def test_rq4_affects_range(self):
        """Normalized residual range is identical in linear and rq4 modes."""
        q = np.array([0.10])
        r_exp = np.array([1e-2])
        r_calc = np.array([3e-2])
        ye = np.array([1e-3 ** 2])  # ye is variance
        proj = _make_project_stub(q, r_exp, r_calc, ye=ye)

        p_linear = _make_plotting_stub(proj, rq4=False)
        p_rq4 = _make_plotting_stub(proj, rq4=True)

        rng_linear = p_linear._get_residual_range()
        rng_rq4 = p_rq4._get_residual_range()
        assert pytest.approx(rng_linear, rel=1e-6) == rng_rq4


# ---------------------------------------------------------------------------
# _get_analysis_range
# ---------------------------------------------------------------------------

def _make_analysis_range_stub(selected, q_min=0.001, q_max=0.3):
    """Data at q 0.05-0.3, models calculated from 0.001: the DSPC example's layout."""
    q = np.array([0.05, 0.10, 0.30])
    proj = _make_project_stub(q, np.array([1e-4, 1e-5, 1e-6]), np.array([2e-4, 2e-5, 2e-6]), q_min=q_min, q_max=q_max)
    proj.experiment_is_polarized_at_index.return_value = False
    p = _make_plotting_stub(proj)
    p._selection = ExperimentSelection(selected)
    p._experiments_logic = SimpleNamespace(available=lambda: ['A', 'B'])
    return p


class TestGetAnalysisRange:
    def test_selection_of_several_spans_the_drawn_points_not_the_model_grid(self):
        p = _make_analysis_range_stub([0, 1])
        min_x, max_x, min_y, max_y = p._get_analysis_range()
        assert (min_x, max_x) == pytest.approx((0.05, 0.30))
        # measured down to 1e-6, calculated up to 2e-4 (log10 axis)
        assert (min_y, max_y) == pytest.approx((-6.0, np.log10(2e-4)))

    def test_residual_x_range_follows_the_analysis_chart(self):
        p = _make_analysis_range_stub([0, 1])
        assert p._get_residual_range()[0:2] == pytest.approx((0.05, 0.30))

    def test_single_experiment_spans_its_data_not_the_model_grid(self):
        # Issue reflectometry-lib#484: Reset axes fitted the model curve, which cut off
        # data below it and left empty space where the model's q grid outruns the data.
        p = _make_analysis_range_stub([0], q_max=0.8)
        p._get_all_models_sample_range = lambda: (0.001, 0.8, np.log10(2e-6), 0.0)
        min_x, max_x, min_y, max_y = p._get_analysis_range()
        assert (min_x, max_x) == pytest.approx((0.05, 0.30))
        # measured down to 1e-6, below the model curve's 2e-6
        assert (min_y, max_y) == pytest.approx((-6.0, np.log10(2e-4)))

    def test_hiding_experiments_changes_the_range(self):
        p = _make_analysis_range_stub([0, 1])
        p._get_analysis_range()
        p._selection.set_shown(0, False)
        p._selection.set_shown(1, False)
        # Nothing drawn: the models' range, not a stale cached one.
        assert p._get_analysis_range()[0:2] == pytest.approx((0.001, 0.3))



# Volume fraction chart: cache, refreshes and fits


class FakeAreaSeries:
    def __init__(self):
        self.upper, self.lower = FakeSeries(), FakeSeries()

    def upperSeries(self):
        return self.upper

    def lowerSeries(self):
        return self.lower


class NoProject:
    """Stands in for the project while a fit writes the parameters: any read fails the test."""

    def __getattr__(self, name):
        raise AssertionError(f'the model was read mid-fit ({name})')


@pytest.fixture
def vf_calls(monkeypatch):
    """Record every volume fraction computation; each returns a constant trace 'a' on its grid."""
    calls = []

    def fake_series(model, materials, grid):
        calls.append(model)
        z = np.linspace(0.0, 10.0, 3) if grid is None else grid
        return {
            'z': z,
            'fractions': {'a': np.full(z.size, 0.5)},
            'components': [{'key': 'a', 'label': 'A', 'color': '#000000', 'dashed': False}],
            'y_range': [-0.02, 1.05],
            'notice': 'outside',
            'error': '',
        }

    monkeypatch.setattr(plotting_module, 'volume_fraction_series', fake_series)
    return calls


def test_volume_fraction_profile_is_cached_per_model_and_window(qcore_application, vf_calls):
    plotting, project = _make_plotting()

    first = plotting.volumeFractionProfile('sample', 0, 0.0, 100.0)
    plotting.volumeFractionProfile('sample', 0, 0.0, 100.0)

    assert vf_calls == [project.models[0]]
    assert first['components'][0]['label'] == 'A'
    assert first['x_range'] == [0.0, 100.0]
    assert (first['notice'], first['error'], first['note']) == ('outside', '', '')
    plotting.volumeFractionProfile('sample', 0, 0.0, 50.0)
    plotting.volumeFractionProfile('sample', 1, 0.0, 50.0)
    assert len(vf_calls) == 3


def test_a_nan_window_uses_the_default_grid_and_is_cached_too(qcore_application, vf_calls):
    plotting, _project = _make_plotting()

    info = plotting.volumeFractionProfile('sample', 0, float('nan'), float('nan'))
    plotting.volumeFractionProfile('sample', 0, float('nan'), float('nan'))

    assert info['x_range'] == [0.0, 10.0]
    assert len(vf_calls) == 1


@pytest.mark.parametrize('refresh', ['reset_data', 'refreshSamplePage', 'refreshFitPreview'])
def test_refreshes_drop_the_volume_fraction_cache(qcore_application, vf_calls, refresh):
    plotting, _project = _make_plotting()
    plotting.volumeFractionProfile('sample', 0, 0.0, 100.0)
    before = plotting._volume_fraction_cache[(0, (0.0, 100.0))]

    getattr(plotting, refresh)()
    plotting.volumeFractionProfile('sample', 0, 0.0, 100.0)

    assert plotting._volume_fraction_cache[(0, (0.0, 100.0))] is not before


def test_fill_draws_the_line_and_the_area_down_to_zero(qcore_application, vf_calls):
    plotting, _project = _make_plotting()
    line, area = FakeSeries(), FakeAreaSeries()
    plotting.volumeFractionProfile('sample', 0, 0.0, 100.0)

    plotting.fillVolumeFractionSeries(line, area, 0, 'a', 0.0, 100.0)

    assert len(line.points) == 500
    assert area.upper.points == line.points
    assert area.lower.points == [(0.0, 0.0), (100.0, 0.0)]
    # an unknown component (or an uncached profile) leaves the series empty
    plotting.fillVolumeFractionSeries(line, area, 0, 'b', 0.0, 100.0)
    assert line.points == area.upper.points == area.lower.points == []


def test_a_fit_start_profiles_every_model_on_each_pages_last_window(qcore_application, vf_calls):
    plotting, project = _make_plotting()
    plotting.volumeFractionProfile('sample', 0, 0.0, 100.0)
    plotting.volumeFractionProfile('analysis', 1, -10.0, 50.0)

    plotting.set_fit_running(True)

    assert set(plotting._volume_fraction_cache) == {
        (model, window) for model in (0, 1) for window in ((0.0, 100.0), (-10.0, 50.0))
    }
    # switching model mid-fit is a cache hit: the model is not read
    plotting._project_lib = NoProject()
    assert plotting.volumeFractionProfile('analysis', 0, -10.0, 50.0)['components']


@pytest.mark.parametrize(
    ('sampling', 'note'), [(False, 'Updates at the next fit preview'), (True, 'Updates when the run ends')]
)
def test_a_miss_mid_run_shows_a_note_without_reading_the_model(qcore_application, vf_calls, sampling, note):
    plotting, _project = _make_plotting()
    plotting.set_fit_running(True, sampling=sampling)
    plotting._project_lib = NoProject()

    info = plotting.volumeFractionProfile('analysis', 0, 0.0, 30.0)

    assert info['note'] == note
    assert info['components'] == []
    assert info['x_range'] == [0.0, 30.0]


def test_a_fit_preview_profiles_every_model_again_and_the_run_end_reads_freely(qcore_application, vf_calls):
    plotting, _project = _make_plotting()
    plotting.volumeFractionProfile('analysis', 0, 0.0, 100.0)
    plotting.set_fit_running(True)
    calls_at_start = len(vf_calls)

    plotting.refreshFitPreview()

    assert len(vf_calls) == calls_at_start + 2
    assert set(plotting._volume_fraction_cache) == {(0, (0.0, 100.0)), (1, (0.0, 100.0))}
    plotting.set_fit_running(False)
    plotting.volumeFractionProfile('analysis', 0, 0.0, 70.0)
    assert len(vf_calls) == calls_at_start + 3
