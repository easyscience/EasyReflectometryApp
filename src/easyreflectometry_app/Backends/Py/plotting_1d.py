import inspect

import numpy as np

# Registers the QtCharts wrapper types with shiboken: without this, a series
# passed in from QML arrives as a bare QObject (no append/replaceNp methods)
# and every one-call series fill silently falls back to the slow path.
import PySide6.QtCharts  # noqa: F401
from EasyApplication.Logic.Logging import console
from easyreflectometry import Project as ProjectLib
from easyreflectometry.data import DataSet1D
from easyreflectometry.model import PercentageFwhm
from PySide6.QtCore import Property
from PySide6.QtCore import QObject
from PySide6.QtCore import Signal
from PySide6.QtCore import Slot

from .helpers import IO
from .helpers import from_qml
from .logic.experiment_data import concatenated_experiment_data
from .logic.experiment_data import individual_experiment_data_list
from .logic.experiment_selection import ExperimentSelection
from .logic.experiments import CHANNEL_COLORS
from .logic.experiments import CHANNEL_LABELS
from .logic.experiments import Experiments as ExperimentsLogic
from .logic.experiments import experiment_channel_values
from .logic.experiments import flatten_polarized
from .logic.experiments import flattened_channel
from .logic.volume_fraction import profile_grid
from .logic.volume_fraction import volume_fraction_series
from .logic.volume_fraction import z_window

PLOT_BACKEND = 'QtCharts'

#: Where a non-positive reflectivity goes on a log10 y axis, which has no place for it.
LOG_FLOOR = -10.0

#: Points of a scale or background reference line in R(q)×q⁴ mode, where it is a curve.
REFERENCE_LINE_POINTS = 100

#: A page's single-experiment measured points and their upper and lower error bounds.
MEASURED_SERIES = ('measuredSerie', 'errorUpperSerie', 'errorLowerSerie')


class Plotting1d(QObject):
    chartRefsChanged = Signal()
    sldChartRangesChanged = Signal()
    sampleChartRangesChanged = Signal()
    experimentChartRangesChanged = Signal()
    # The Analysis and residual chart ranges: they follow the models, the plot mode and
    # the experiments drawn.
    analysisChartRangesChanged = Signal()
    experimentDataChanged = Signal()
    samplePageDataChanged = Signal()  # Signal for QML to refresh sample page charts
    samplePageResetAxes = Signal()  # Signal for QML to reset chart axes after data load
    # A fit preview: redraw from the model *now* (no Qt.callLater), while the fit waits.
    fitPreviewChanged = Signal()

    # New signals for plot mode properties
    plotModeChanged = Signal()
    axisTypeChanged = Signal()
    sldAxisReversedChanged = Signal()
    referenceLineVisibilityChanged = Signal()

    # Posterior predictive signal
    posteriorPredictiveDataChanged = Signal()
    posteriorPredictiveSldDataChanged = Signal()

    # Polarized-experiment channel selection.
    # channelSelectionChanged: the visible-channel set changed.
    # experimentChannelsChanged: the current experiment (and therefore its
    #   polarization state and channel list) changed. QML properties depending
    #   on the current experiment must be notified by this one; it is emitted
    #   from PyBackend whenever experiment selection/addition/removal happens.
    channelSelectionChanged = Signal()
    experimentChannelsChanged = Signal()

    # Magnetic depth profiles (Phase 5a).
    # magneticProfileChanged: which magnetic curves are drawn, or whether any
    #   model is magnetic at all, changed — the SLD chart rebuilds its series,
    #   and so do the sample charts for the model spin cross-sections.
    magneticProfileChanged = Signal()
    # Spin asymmetry (Phase 5b/5c): availability or content of the SA charts.
    spinAsymmetryChanged = Signal()

    # Magnetic SLD curves drawn on top of the nuclear profile. The spin-up and
    # spin-down potentials are on by default: where a layer is non-magnetic they
    # collapse onto the nuclear curve, so a weakly magnetic sample still looks
    # like the familiar chart. rho_m/theta_m are parameter views and are opt-in.
    _visible_sld_curves: frozenset = frozenset({'spin_up', 'spin_down'})
    # Why the magnetic profiles of a magnetic model could not be computed
    # ('' = no failure). Class-level default for test stubs without __init__.
    _magnetic_profile_error: str = ''
    # The spin cross-sections ('pp', 'pm', 'mp', 'mm') the sample chart draws
    # next to a magnetic model's curve. None by default, unlike the SLD pair:
    # those collapse onto the curve they sit next to where a layer is
    # non-magnetic, while a cross-section genuinely departs from the
    # unpolarized curve — so the headline chart of an existing project stays
    # as it was until the user asks for one.
    _shown_model_channels: frozenset = frozenset()
    # Cached result of the library channel-API check (None = not checked yet).
    _channel_api_error = None
    # Reflectivity y axis: log10 (the default) or linear. Class-level default for test stubs.
    _y_axis_log: bool = True
    # A fit or sampling run writes the parameters while this is True; the model may then
    # be read only inside a fit preview (see refreshFitPreview). Class-level defaults for test stubs.
    _fit_running: bool = False
    _fit_is_sampling: bool = False
    _in_fit_preview: bool = False

    def __init__(self, project_lib: ProjectLib, parent=None, selection: ExperimentSelection | None = None):
        super().__init__(parent)
        self._project_lib = project_lib
        # Selected experiments and visible spin channels, shared with Analysis (PyBackend
        # passes the same instance). Analysis changes the selection, this class the channels.
        self._selection = selection if selection is not None else ExperimentSelection()
        self._experiments_logic = ExperimentsLogic(project_lib)
        self._currentLib1d = 'QtCharts'
        self._sample_data = {}
        self._sld_data = {}
        self._drop_analysis_curves()

        # Plot mode state
        self._plot_rq4 = False
        self._y_axis_log = True
        self._x_axis_log = False
        self._sld_x_reversed = False
        self._scale_shown = False
        self._bkg_shown = False
        self._residual_range_cache = None
        # (key, range) of the Analysis chart; see _get_analysis_range.
        self._analysis_range_cache = None

        # Magnetic profile curves shown on the SLD chart (both pages share it).
        self._visible_sld_curves = frozenset({'spin_up', 'spin_down'})
        # Spin asymmetry per experiment index; cleared with the other plot data.
        self._spin_asymmetry_cache: dict = {}
        # Magnetic depth profiles per model index; a refl1d evaluation each, and
        # every chart refresh reads them several times.
        self._magnetic_profile_cache: dict = {}
        self._magnetic_profile_error = ''
        # Model cross-sections on the sample chart, and their cache (keyed by
        # model index and channel; cleared with the other plot data).
        self._shown_model_channels = frozenset()
        self._model_channel_cache: dict = {}
        # Volume fraction profiles per (model index, z window); cleared with the other plot
        # data. The last window each page's chart asked for: during a fit every model is
        # profiled on it, so that switching model mid-fit never needs to read the model.
        self._volume_fraction_cache: dict = {}
        self._volume_fraction_windows: dict = {}

        # Posterior predictive state
        self._posterior_q: list = []
        self._posterior_median: list = []
        self._posterior_lower: list = []
        self._posterior_upper: list = []

        # Posterior predictive SLD state
        self._posterior_sld_z: list = []
        self._posterior_sld_median: list = []
        self._posterior_sld_lower: list = []
        self._posterior_sld_upper: list = []
        self._chartRefs = {
            'QtCharts': {
                'samplePage': {
                    'sampleSerie': None,
                    'sldSerie': None,
                },
                'experimentPage': {
                    'measuredSerie': None,
                    'errorUpperSerie': None,
                    'errorLowerSerie': None,
                },
                'analysisPage': {
                    'calculatedSerie': None,
                    'measuredSerie': None,
                    'errorUpperSerie': None,
                    'errorLowerSerie': None,
                    'sldSerie': None,
                },
            }
        }

    @property
    def _visible_channels(self) -> frozenset:
        """Spin channels shown for polarized experiments (channel-value strings)."""
        return self._selection.visible_channels

    @_visible_channels.setter
    def _visible_channels(self, channels) -> None:
        self._selection.visible_channels = channels

    def reset_data(self):
        self._sample_data = {}
        self._sld_data = {}
        self._residual_range_cache = None
        self._spin_asymmetry_cache = {}
        self._magnetic_profile_cache = {}
        self._model_channel_cache = {}
        self._volume_fraction_cache = {}
        self._analysis_range_cache = None
        self._drop_analysis_curves()
        console.debug(IO.formatMsg('sub', 'Sample and SLD data cleared'))

    def _apply_rq4(self, x, y):
        """Apply R(q)×q⁴ transformation if enabled.

        Works with both numpy arrays and scalar values.
        """
        if self._plot_rq4:
            return y * (x**4)
        return y

    def _axis_y(self, y, floor: float = LOG_FLOOR):
        """Place reflectivity values on the y axis: log10 of them, or unchanged on a linear axis.

        On a log axis a non-positive value goes to `floor`.
        """
        if not self._y_axis_log:
            return y
        y = np.asarray(y, dtype=float)
        positive = y > 0
        return np.where(positive, np.log10(np.where(positive, y, 1.0)), floor)

    def _to_chart_y(self, x, y):
        """Reflectivity as drawn: R(q)×q⁴ if asked for, then placed on the y axis."""
        return self._axis_y(self._apply_rq4(np.asarray(x, dtype=float), np.asarray(y, dtype=float)))

    def _chart_y_extent(self, x, y) -> tuple | None:
        """(min, max) of a reflectivity curve as drawn, None when nothing of it is drawn.

        A log axis draws the positive values only; they are the ones that set its range.
        """
        y = np.asarray(y, dtype=float)
        if y.size == 0:
            return None
        y = self._apply_rq4(np.asarray(x, dtype=float), y)
        y = y[y > 0] if self._y_axis_log else y[np.isfinite(y)]
        if y.size == 0:
            return None
        return float(self._axis_y(y.min())), float(self._axis_y(y.max()))

    def _reflectivity_points(self, data) -> list:
        """{x, y} points of a reflectivity curve as drawn."""
        y = self._to_chart_y(data.x, data.y)
        return [{'x': float(x), 'y': float(value)} for x, value in zip(data.x, y)]

    def _qtcharts_series_ref(self, page: str, serie: str):
        return self._chartRefs['QtCharts'].get(page, {}).get(serie)

    def _clear_qtcharts_series(self, page: str, *series_names: str) -> bool:
        missing_series = []
        for series_name in series_names:
            series_ref = self._qtcharts_series_ref(page, series_name)
            if series_ref is None:
                missing_series.append(series_name)
                continue
            series_ref.clear()

        if missing_series:
            console.debug(
                IO.formatMsg(
                    'sub',
                    f'{page} series unavailable',
                    ', '.join(missing_series),
                    'skipping redraw',
                )
            )
            return False

        return True

    # R(q)×q⁴ mode
    @Property(bool, notify=plotModeChanged)
    def plotRQ4(self) -> bool:
        """Return whether R(q)×q⁴ mode is enabled."""
        return self._plot_rq4

    @Slot()
    def togglePlotRQ4(self) -> None:
        """Toggle R(q)×q⁴ plotting mode. It is a log-axis view, so turning it on makes the y axis log."""
        rq4 = not self._plot_rq4
        self._set_plot_mode(rq4=rq4, y_axis_log=self._y_axis_log or rq4)

    # Y-axis type (log/linear)
    @Property(bool, notify=plotModeChanged)
    def yAxisLog(self) -> bool:
        """Return whether the reflectivity y axis is log10."""
        return self._y_axis_log

    @Slot()
    def toggleYAxisLog(self) -> None:
        """Toggle between a log10 and a linear reflectivity y axis. A linear one turns R(q)×q⁴ off."""
        y_axis_log = not self._y_axis_log
        self._set_plot_mode(rq4=self._plot_rq4 and y_axis_log, y_axis_log=y_axis_log)

    def _set_plot_mode(self, rq4: bool, y_axis_log: bool) -> None:
        """Set how reflectivity is drawn and redraw every chart that shows it."""
        self._plot_rq4 = rq4
        self._y_axis_log = y_axis_log
        self.plotModeChanged.emit()
        # Refresh all charts with new mode
        self.sampleChartRangesChanged.emit()
        self.experimentChartRangesChanged.emit()
        self.analysisChartRangesChanged.emit()
        self.samplePageDataChanged.emit()
        # Notify QML to re-read posterior predictive properties
        # so transforms are re-applied with the new plot mode.
        self.posteriorPredictiveDataChanged.emit()

    @Property(str, notify=plotModeChanged)
    def yMainAxisTitle(self) -> str:
        """Return Y-axis title based on current plot mode.

        Rich text, as chart axis titles render it: the app font has no ₀ or ⁴ glyph.
        """
        quantity = 'R(q)×q<sup>4</sup>' if self._plot_rq4 else 'R(q)'
        return f'log<sub>10</sub>({quantity})' if self._y_axis_log else quantity

    # X-axis type (log/linear)
    @Property(bool, notify=axisTypeChanged)
    def xAxisLog(self) -> bool:
        """Return whether X-axis is logarithmic."""
        return self._x_axis_log

    @Slot()
    def toggleXAxisType(self) -> None:
        """Toggle between linear and logarithmic X-axis."""
        self._x_axis_log = not self._x_axis_log
        self.axisTypeChanged.emit()

    @Property(str, notify=axisTypeChanged)
    def xAxisType(self) -> str:
        """Return X-axis type as string for QML."""
        return 'log' if self._x_axis_log else 'linear'

    # SLD X-axis reversal
    @Property(bool, notify=sldAxisReversedChanged)
    def sldXDataReversed(self) -> bool:
        """Return whether SLD X-axis is reversed."""
        return self._sld_x_reversed

    @Slot()
    def reverseSldXData(self) -> None:
        """Toggle SLD X-axis reversal."""
        self._sld_x_reversed = not self._sld_x_reversed
        self.sldAxisReversedChanged.emit()
        self.sldChartRangesChanged.emit()

    # Reference line visibility
    @Property(bool, notify=referenceLineVisibilityChanged)
    def scaleShown(self) -> bool:
        """Return whether scale reference line is shown."""
        return self._scale_shown

    @Slot()
    def flipScaleShown(self) -> None:
        """Toggle scale line visibility."""
        self._scale_shown = not self._scale_shown
        self.referenceLineVisibilityChanged.emit()

    @Property(bool, notify=referenceLineVisibilityChanged)
    def bkgShown(self) -> bool:
        """Return whether background reference line is shown."""
        return self._bkg_shown

    @Slot()
    def flipBkgShown(self) -> None:
        """Toggle background line visibility."""
        self._bkg_shown = not self._bkg_shown
        self.referenceLineVisibilityChanged.emit()

    def _get_reference_line_data(self, param_attr: str, default_log: float, use_analysis_range: bool) -> list:
        """Build the reference line of a parameter of the current experiment's model, as drawn.

        A horizontal line at the value; in R(q)×q⁴ mode the constant R becomes
        value×q⁴, a curve sampled at `REFERENCE_LINE_POINTS` points.
        No line for an unpaired experiment: another model's value would pass for its own.

        :param param_attr: Model attribute name ('background' or 'scale')
        :param default_log: Where a parameter <= 0 goes on a log10 axis
        :param use_analysis_range: If True, use sample/analysis x-range; if False, use experimental data x-range
        """
        try:
            model_idx = self._current_experiment_model_index()
            if model_idx is None:
                return []
            model = self._project_lib.models[model_idx]

            if use_analysis_range:
                x_min, x_max = self._get_all_models_sample_range()[0:2]
                if x_min == float('inf') or x_max == float('-inf'):
                    return []
            else:
                exp_idx = self._project_lib.current_experiment_index
                exp_data = flatten_polarized(
                    self._project_lib.experimental_data_for_model_at_index(exp_idx), self._visible_channels
                )
                if exp_data.x is None or len(exp_data.x) == 0:
                    return []
                x_min, x_max = float(exp_data.x[0]), float(exp_data.x[-1])

            value = float(getattr(model, param_attr).value)
            if self._plot_rq4:
                # Spaced evenly on a log q axis too, where the curve is a straight line.
                spacing = np.geomspace if x_min > 0 else np.linspace
                x = spacing(x_min, x_max, REFERENCE_LINE_POINTS)
                y = self._axis_y(self._apply_rq4(x, np.full_like(x, value)), floor=default_log)
                return [{'x': float(q), 'y': float(r)} for q, r in zip(x, y)]
            y = float(self._axis_y(value, floor=default_log))
            return [{'x': float(x_min), 'y': y}, {'x': float(x_max), 'y': y}]
        except (IndexError, AttributeError, TypeError) as e:
            console.debug(f'Error getting {param_attr} reference line data: {e}')
            return []

    @Slot(result='QVariantList')
    def getBackgroundData(self) -> list:
        """Return background reference line data for the Experiment chart."""
        if not self._bkg_shown:
            return []
        return self._get_reference_line_data('background', LOG_FLOOR, use_analysis_range=False)

    @Slot(result='QVariantList')
    def getScaleData(self) -> list:
        """Return scale reference line data for the Experiment chart."""
        if not self._scale_shown:
            return []
        return self._get_reference_line_data('scale', 0.0, use_analysis_range=False)

    @Slot(result='QVariantList')
    def getBackgroundDataForAnalysis(self) -> list:
        """Return background reference line data for the Analysis chart (sample x-range)."""
        if not self._bkg_shown:
            return []
        return self._get_reference_line_data('background', LOG_FLOOR, use_analysis_range=True)

    @Slot(result='QVariantList')
    def getScaleDataForAnalysis(self) -> list:
        """Return scale reference line data for the Analysis chart (sample x-range)."""
        if not self._scale_shown:
            return []
        return self._get_reference_line_data('scale', 0.0, use_analysis_range=True)

    def _sample_data_for_model(self, idx: int) -> DataSet1D:
        """A model's reflectivity curve, calculated once until the plot caches are dropped.

        The charts read their ranges through four properties per axis pair and each chart
        binds them, so without this every notification calculated every model's curve
        dozens of times. Raises as the library does for an index that names no model.
        """
        data = self._sample_data.get(idx)
        if data is None:
            data = self._project_lib.sample_data_for_model_at_index(idx)
            self._sample_data[idx] = data
        return data

    def _sld_data_for_model(self, idx: int) -> DataSet1D:
        """A model's SLD profile, calculated once until the plot caches are dropped."""
        data = self._sld_data.get(idx)
        if data is None:
            data = self._project_lib.sld_data_for_model_at_index(idx)
            self._sld_data[idx] = data
        return data

    @property
    def sample_data(self) -> DataSet1D:
        try:
            return self._sample_data_for_model(self._project_lib.current_model_index)
        except IndexError:
            return DataSet1D(name='Sample Data empty', x=np.empty(0), y=np.empty(0))

    def _current_experiment_model_index(self) -> int | None:
        """Index of the model the current experiment is paired with; None without one."""
        index = self._project_lib.current_experiment_index
        try:
            experiment = self._project_lib.experimental_data_for_model_at_index(index)
        except IndexError:
            return None
        return self._get_experiment_model_index(index, experiment)

    @property
    def sld_data(self) -> DataSet1D:
        try:
            return self._sld_data_for_model(self._project_lib.current_model_index)
        except IndexError:
            return DataSet1D(name='SLD Data empty', x=np.empty(0), y=np.empty(0))

    @property
    def experiment_data(self) -> DataSet1D:
        try:
            if self._selection.is_multi:
                # Return concatenated data for multiple experiments (legacy support)
                return concatenated_experiment_data(
                    self._project_lib,
                    self._experiments_logic.available(),
                    self._selection.drawn_indices,
                    self._visible_channels,
                )
            # Default single experiment behavior. Polarized experiments are
            # flattened to the first visible channel here; the experiment page
            # uses the channel-aware slots for full per-channel display.
            current_index = self._project_lib.current_experiment_index
            data = flatten_polarized(
                self._project_lib.experimental_data_for_model_at_index(current_index), self._visible_channels
            )
        except IndexError:
            data = DataSet1D(
                name='Experiment Data empty',
                x=np.empty(0),
                y=np.empty(0),
                ye=np.empty(0),
                xe=np.empty(0),
            )
        return data

    @property
    def is_multi_experiment_mode(self) -> bool:
        """Check if multiple experiments are selected."""
        return self._selection.is_multi

    @property
    def individual_experiment_data_list(self) -> list:
        """Get individual experiment data for multi-experiment plotting."""
        return self._individual_experiment_data_list(expand_channels=False)

    @property
    def individual_experiment_channel_data_list(self) -> list:
        """Like `individual_experiment_data_list`, one entry per visible spin channel."""
        return self._individual_experiment_data_list(expand_channels=True)

    def _individual_experiment_data_list(self, expand_channels: bool) -> list:
        try:
            return individual_experiment_data_list(
                self._project_lib,
                self._experiments_logic.available(),
                self._selection,
                expand_channels=expand_channels,
            )
        except Exception as e:
            console.debug(f'Error getting individual experiment data: {e}')
        return []

    # Sample
    @Property(float, notify=sampleChartRangesChanged)
    def sampleMaxX(self):
        return self._get_all_models_sample_range()[1]

    @Property(float, notify=sampleChartRangesChanged)
    def sampleMinX(self):
        return self._get_all_models_sample_range()[0]

    @Property(float, notify=sampleChartRangesChanged)
    def sampleMaxY(self):
        return self._get_all_models_sample_range()[3]

    @Property(float, notify=sampleChartRangesChanged)
    def sampleMinY(self):
        return self._get_all_models_sample_range()[2]

    def _model_indices(self, models=None) -> list:
        """The indices in `models` that name a model, or every model when it is None."""
        count = len(self._project_lib.models)
        models = from_qml(models)
        if models is None:
            return list(range(count))
        return [int(index) for index in models if 0 <= int(index) < count]

    @Slot('QVariant', result='QVariantList')
    def sampleRangeForModels(self, models) -> list:
        """[min_x, max_x, min_y, max_y] of the reflectivity curves of `models` (None: every model)."""
        # float(): numpy scalars do not reach QML through a QVariantList
        return [float(value) for value in self._get_all_models_sample_range(models)]

    @Slot('QVariant', result='QVariantList')
    def sldRangeForModels(self, models) -> list:
        """[min_x, max_x, min_y, max_y, valid] of the SLD curves of `models` (None: every model).

        `valid` is False when no model yielded a profile and the range is a fallback.
        """
        *extent, valid = self._get_all_models_sld_range(models)
        return [float(value) for value in extent] + [valid]

    def _get_all_models_sample_range(self, models=None):
        """Get combined X/Y ranges of the models' sample data (all models unless `models` is given)."""
        min_x, max_x = float('inf'), float('-inf')
        min_y, max_y = float('inf'), float('-inf')

        for idx in self._model_indices(models):
            try:
                data = self._sample_data_for_model(idx)
                if data.x.size > 0:
                    min_x = min(min_x, data.x.min())
                    max_x = max(max_x, data.x.max())
                extents = [self._chart_y_extent(data.x, data.y)]
                # The cross-sections drawn next to the curve: a spin-flip one
                # can lie decades below it.
                for channel in self._shown_model_channels:
                    channel_data = self._model_channel_data(idx, channel)
                    if channel_data is not None:
                        y = np.asarray(channel_data.y, dtype=float)
                        keep = y >= self.MODEL_CHANNEL_RANGE_FLOOR
                        extents.append(self._chart_y_extent(np.asarray(channel_data.x)[keep], y[keep]))
                for extent in extents:
                    if extent is not None:
                        min_y = min(min_y, extent[0])
                        max_y = max(max_y, extent[1])
            except (IndexError, ValueError):
                continue

        # Fallback to current model if no valid data found
        if min_x == float('inf'):
            min_x = self.sample_data.x.min() if self.sample_data.x.size > 0 else 0.0
        if max_x == float('-inf'):
            max_x = self.sample_data.x.max() if self.sample_data.x.size > 0 else 1.0
        if min_y == float('inf'):
            # min_y and max_y are always set together
            min_y, max_y = self._chart_y_extent(self.sample_data.x, self.sample_data.y) or (LOG_FLOOR, 0.0)

        return (min_x, max_x, min_y, max_y)

    # SLD
    @Property(float, notify=sldChartRangesChanged)
    def sldMaxX(self):
        return self._get_all_models_sld_range()[1]

    @Property(float, notify=sldChartRangesChanged)
    def sldMinX(self):
        return self._get_all_models_sld_range()[0]

    @Property(float, notify=sldChartRangesChanged)
    def sldMaxY(self):
        return self._get_all_models_sld_range()[3]

    @Property(float, notify=sldChartRangesChanged)
    def sldMinY(self):
        return self._get_all_models_sld_range()[2]

    def _get_all_models_theta_range(self) -> tuple:
        """(min, max) of theta_m over the magnetic models, for its own axis."""
        values = []
        for idx in range(len(self._project_lib.models)):
            profile = self._magnetic_sld_profiles(idx).get('theta_m')
            if profile is not None and profile.y.size > 0:
                values.extend([float(profile.y.min()), float(profile.y.max())])
        if not values:
            return (0.0, 360.0)
        low, high = min(values), max(values)
        if high - low < 1e-6:
            # A single-valued angle (every layer at the same theta_m, the usual
            # case) would collapse the axis.
            return (max(0.0, low - 10.0), min(360.0, high + 10.0))
        return (low, high)

    @Property(float, notify=magneticProfileChanged)
    def sldThetaMinY(self) -> float:
        return self._get_all_models_theta_range()[0]

    @Property(float, notify=magneticProfileChanged)
    def sldThetaMaxY(self) -> float:
        return self._get_all_models_theta_range()[1]

    def _get_all_models_sld_range(self, models=None):
        """Combined (min_x, max_x, min_y, max_y, valid) of the models' SLD data (all models unless `models` is given).

        `valid` is False when no model yielded a profile: the range is then the
        current model's, or a placeholder.
        """
        min_x, max_x = float('inf'), float('-inf')
        min_y, max_y = float('inf'), float('-inf')

        for idx in self._model_indices(models):
            try:
                datasets = [self._sld_data_for_model(idx)]
                # The magnetic curves are drawn on the same axes and rho + rhoM
                # exceeds rho, so they must be part of the range or they end up
                # silently clipped. theta_m lives on its own right-hand axis.
                profiles = self._magnetic_sld_profiles(idx)
                datasets += [
                    profiles[curve]
                    for curve in self._visible_sld_curves
                    if curve in profiles and curve != 'theta_m'
                ]
                for data in datasets:
                    if data.x.size > 0:
                        min_x = min(min_x, data.x.min())
                        max_x = max(max_x, data.x.max())
                    if data.y.size > 0:
                        min_y = min(min_y, data.y.min())
                        max_y = max(max_y, data.y.max())
            except (IndexError, ValueError):
                continue

        valid = min_x != float('inf')
        # Fallback to current model if no valid data found
        if min_x == float('inf'):
            min_x = self.sld_data.x.min() if self.sld_data.x.size > 0 else 0.0
        if max_x == float('-inf'):
            max_x = self.sld_data.x.max() if self.sld_data.x.size > 0 else 1.0
        if min_y == float('inf'):
            min_y = self.sld_data.y.min() if self.sld_data.y.size > 0 else -1.0
        if max_y == float('-inf'):
            max_y = self.sld_data.y.max() if self.sld_data.y.size > 0 else 1.0

        return (min_x, max_x, min_y, max_y, valid)

    # Experiment ranges
    def _experiment_range_datasets(self) -> list:
        """Datasets the experiment chart actually draws for the current selection.

        A polarized experiment shows one series per visible measured channel,
        and channel files need not share a q grid — so the axes must span all of
        them, not just the flattened first one. Multi-experiment selection keeps
        using the concatenated data.
        """
        try:
            if self.is_multi_experiment_mode:
                return [self.experiment_data]
            current_index = self._project_lib.current_experiment_index
            experiment = self._project_lib.experimental_data_for_model_at_index(current_index)
            channels = [
                channel for channel in experiment_channel_values(experiment) if channel in self._visible_channels
            ]
            if channels:
                return [experiment[channel] for channel in channels]
        except (IndexError, KeyError, AttributeError) as e:
            console.debug(f'Falling back to the flat experiment data for chart ranges: {e}')
        return [self.experiment_data]

    @Property(float, notify=experimentChartRangesChanged)
    def experimentMaxX(self):
        values = [data.x.max() for data in self._experiment_range_datasets() if data.x.size > 0]
        return max(values) if values else 1.0

    @Property(float, notify=experimentChartRangesChanged)
    def experimentMinX(self):
        values = [data.x.min() for data in self._experiment_range_datasets() if data.x.size > 0]
        return min(values) if values else 0.0

    def _experiment_y_extents(self) -> list:
        extents = (self._chart_y_extent(data.x, data.y) for data in self._experiment_range_datasets())
        return [extent for extent in extents if extent is not None]

    @Property(float, notify=experimentChartRangesChanged)
    def experimentMaxY(self):
        return max((extent[1] for extent in self._experiment_y_extents()), default=1.0)

    @Property(float, notify=experimentChartRangesChanged)
    def experimentMinY(self):
        return min((extent[0] for extent in self._experiment_y_extents()), default=LOG_FLOOR)

    # Residual ranges
    def _invalidate_residual_range_cache(self):
        """Clear the cached residual range so it is recomputed on next access."""
        self._residual_range_cache = None

    @staticmethod
    def _compute_residual(calculated: float, measured: float, sigma: float) -> float:
        """Compute residual value for a single data point.

        Uses a three-tier fallback: (calc−meas)/σ, then /meas,
        then plain difference when both are unavailable.
        """
        if sigma > 0.0:
            return (calculated - measured) / sigma
        if measured > 0.0:
            return (calculated - measured) / measured
        return calculated - measured

    def _get_residual_range(self) -> tuple:
        """Return (min_x, max_x, min_y, max_y) for the residual chart.

        X range matches the full analysis chart domain so residuals line up
        vertically with the reflectivity chart above, even when an experiment
        covers only part of the model q-range. Y range is computed from
        residual values across all currently selected experiments, with a
        10 % margin. Safe fallback values are returned when data is empty.

        The result is cached until invalidated by ``_invalidate_residual_range_cache``.
        """
        if self._residual_range_cache is not None:
            return self._residual_range_cache

        min_x, max_x = self._residual_analysis_x_range()
        min_y, max_y = float('inf'), float('-inf')
        for q, residual in self._residual_points():
            min_x, max_x = min(min_x, q), max(max_x, q)
            min_y, max_y = min(min_y, residual), max(max_y, residual)

        if min_x == float('inf'):
            min_x, max_x = 0.0, 1.0
        if min_y == float('inf'):
            # No residual to draw (no experiment, or none with a calculated curve). The x-range
            # can still come from the models; a margin around ±inf would make the y-range NaN.
            result = (min_x, max_x, -1.0, 1.0)
        else:
            y_margin = max(abs(min_y), abs(max_y)) * 0.10 or 0.1
            result = (min_x, max_x, min_y - y_margin, max_y + y_margin)

        self._residual_range_cache = result
        return result

    # Analysis ranges
    def _analysis_range_key(self) -> tuple:
        """What the analysis range depends on besides the plot caches (see `_get_analysis_range`)."""
        return (
            tuple(self._selection.drawn_indices),
            self.is_multi_experiment_mode,
            frozenset(getattr(self, '_visible_channels', ())),
            self._plot_rq4,
            self._y_axis_log,
            self._project_lib.q_min,
            self._project_lib.q_max,
        )

    def _get_analysis_range(self) -> tuple:
        """``(min_x, max_x, min_y, max_y)`` of what the Analysis chart draws.

        The range is that of the measured points and of the calculated curve at their q,
        so no data are cut off and the models' own q grid, which can extend well beyond
        the data (the DSPC example's data start at 0.05 Å⁻¹, its models at 0.001 Å⁻¹),
        leaves no empty space. A selection that draws no points keeps the models' range.

        Cached until the plot caches are dropped; the key covers selection and plot mode.
        """
        key = self._analysis_range_key()
        cached = getattr(self, '_analysis_range_cache', None)
        if cached is not None and cached[0] == key:
            return cached[1]
        result = self._analysis_points_range()
        if result is None:
            result = tuple(float(value) for value in self._get_all_models_sample_range())
        self._analysis_range_cache = (key, result)
        return result

    def _analysis_points_range(self) -> tuple | None:
        """Range of the measured and calculated points of the drawn series; None without any."""
        rows = self._individual_experiment_data_list(expand_channels=self._analysis_uses_channel_series())
        q_values, y_values = [], []
        for row in rows:
            try:
                points = self._get_aligned_analysis_values(row['index'], row['channel'])
            except Exception as e:
                console.debug(f'Analysis range: experiment {row["index"]} left out: {e}')
                continue
            for point in points:
                q_values.append(point['q'])
                y_values.append(point['measured'])
                if point['has_calculated']:
                    y_values.append(point['calculated'])
        if not q_values:
            return None
        # The points are already R·q⁴ where that mode is on: only the axis transform is left.
        y = np.asarray(y_values, dtype=float)
        y = y[y > 0] if self._y_axis_log else y[np.isfinite(y)]
        if y.size:
            min_y, max_y = float(self._axis_y(y.min())), float(self._axis_y(y.max()))
        else:
            min_y, max_y = (LOG_FLOOR, 0.0) if self._y_axis_log else (0.0, 1.0)
        return (float(min(q_values)), float(max(q_values)), min_y, max_y)

    @Property(float, notify=analysisChartRangesChanged)
    def analysisMinX(self) -> float:
        return self._get_analysis_range()[0]

    @Property(float, notify=analysisChartRangesChanged)
    def analysisMaxX(self) -> float:
        return self._get_analysis_range()[1]

    @Property(float, notify=analysisChartRangesChanged)
    def analysisMinY(self) -> float:
        return self._get_analysis_range()[2]

    @Property(float, notify=analysisChartRangesChanged)
    def analysisMaxY(self) -> float:
        return self._get_analysis_range()[3]

    @Slot()
    def refreshAnalysisRanges(self) -> None:
        """Announce the analysis and residual ranges again: the drawn experiments changed."""
        self._invalidate_residual_range_cache()
        self.analysisChartRangesChanged.emit()

    def _residual_analysis_x_range(self) -> tuple:
        """``(min_x, max_x)`` of the analysis chart, or ``(inf, -inf)`` when it has none."""
        no_range = float('inf'), float('-inf')
        try:
            min_x, max_x = self._get_analysis_range()[0:2]
        except Exception as e:
            console.debug(f'Error getting analysis x range for residuals: {e}')
            return no_range
        return no_range if no_range[0] == min_x or no_range[1] == max_x else (min_x, max_x)

    def _residual_experiment_indices(self) -> list:
        """The experiments the residual chart shows: the drawn ones of a selection, or the current one."""
        if self.is_multi_experiment_mode:
            return self._selection.drawn_indices
        return [self._project_lib.current_experiment_index]

    def _residual_points(self):
        """``(q, residual)`` of every point the residual chart draws, over all its experiments.

        An experiment that fails is logged and left out; the others still count.
        """
        try:
            indices = self._residual_experiment_indices()
        except Exception as e:
            console.debug(f'Error computing residual range: {e}')
            return
        for exp_idx in indices:
            try:
                yield from self._experiment_residual_points(exp_idx)
            except Exception as e:
                console.debug(f'Residual range error for experiment {exp_idx}: {e}')

    def _experiment_residual_points(self, exp_idx: int):
        """``(q, residual)`` of one experiment's points, for every visible spin channel.

        A polarized experiment draws one residual curve per visible spin channel (see
        ResidualsView.qml); the range must cover every one of them, not just the flattened
        first channel. Points without a calculated value are left out: ResidualsView does
        not draw them either.
        """
        experiment = self._project_lib.experimental_data_for_model_at_index(exp_idx)
        channels = [channel for channel in experiment_channel_values(experiment) if channel in self._visible_channels]
        for channel in channels or ['']:
            for item in self._get_aligned_analysis_values(exp_idx, channel):
                if item['has_calculated']:
                    yield item['q'], self._compute_residual(item['calculated'], item['measured'], item['sigma'])

    @Property(float, notify=analysisChartRangesChanged)
    def residualMinX(self) -> float:
        return self._get_residual_range()[0]

    @Property(float, notify=analysisChartRangesChanged)
    def residualMaxX(self) -> float:
        return self._get_residual_range()[1]

    @Property(float, notify=analysisChartRangesChanged)
    def residualMinY(self) -> float:
        return self._get_residual_range()[2]

    @Property(float, notify=analysisChartRangesChanged)
    def residualMaxY(self) -> float:
        return self._get_residual_range()[3]

    @Property('QVariantMap', notify=chartRefsChanged)
    def chartRefs(self) -> dict:
        return self._chartRefs

    @Property(bool, notify=experimentDataChanged)
    def isMultiExperimentMode(self) -> bool:
        """Return whether multiple experiments are selected for plotting."""
        return self.is_multi_experiment_mode

    @Property('QVariantList', notify=experimentDataChanged)
    def individualExperimentDataList(self) -> list:
        """Return list of individual experiment data for multi-experiment plotting."""
        return self._qml_experiment_data_list(self.individual_experiment_data_list)

    @Property('QVariantList', notify=experimentChannelsChanged)
    def individualExperimentChannelDataList(self) -> list:
        """Multi-experiment list with polarized experiments split per visible channel.

        Used by the experiment and analysis charts, which draw one series per
        channel; each row's `channel` selects the matching per-channel points.
        """
        return self._qml_experiment_data_list(self.individual_experiment_channel_data_list)

    @Property(bool, notify=experimentChannelsChanged)
    def analysisUsesChannelSeries(self) -> bool:
        """Whether the analysis chart must draw one series per spin channel.

        True as soon as any selected experiment is polarized: its measured data
        and calculated curve exist per channel, so the single measured/
        calculated pair of the ordinary path cannot represent it.
        """
        return self._analysis_uses_channel_series()

    def _analysis_uses_channel_series(self) -> bool:
        try:
            return any(self._project_lib.experiment_is_polarized_at_index(index) for index in self._selection.indices)
        except Exception as exception:  # noqa: BLE001 - a chart flag must never raise into QML
            console.debug(f'Error resolving analysis channel mode: {exception}')
            return False

    @staticmethod
    def _qml_experiment_data_list(data_list: list) -> list:
        # Convert to QML-friendly format
        qml_data_list = []
        for exp_data in data_list:
            qml_data_list.append(
                {
                    'name': exp_data['name'],
                    'color': exp_data['color'],
                    'index': exp_data['index'],
                    # Spin channel of a polarized experiment ('' when unpolarized);
                    # QML fetches the matching per-channel points with it.
                    'channel': exp_data.get('channel', ''),
                    'hasData': exp_data['data'].x.size > 0,
                }
            )
        return qml_data_list

    @Slot(str, str, 'QVariant')
    def setQtChartsSerieRef(self, page: str, serie: str, ref: QObject):
        self._chartRefs['QtCharts'][page][serie] = ref
        console.debug(IO.formatMsg('sub', f'{serie} on {page}: {ref}'))

    @Slot(int, result='QVariantList')
    def getSampleDataPointsForModel(self, model_index: int) -> list:
        """Get sample data points for a specific model for plotting."""
        try:
            return self._reflectivity_points(self._sample_data_for_model(model_index))
        except Exception as e:
            console.debug(f'Error getting sample data points for model {model_index}: {e}')
            return []

    @Slot(int, result='QVariantList')
    def getSldDataPointsForModel(self, model_index: int) -> list:
        """Get SLD data points for a specific model for plotting."""
        try:
            data = self._sld_data_for_model(model_index)
            points = []
            for point in data.data_points():
                points.append({'x': float(point[0]), 'y': float(point[1])})
            return points
        except Exception as e:
            console.debug(f'Error getting SLD data points for model {model_index}: {e}')
            return []

    # One-call fills for QML-owned series: a JS append() loop crosses the
    # QML/C++ boundary and re-signals per point; replaceNp() repaints once.
    @Slot('QVariant', int)
    def fillSampleSeriesForModel(self, series, model_index: int) -> None:
        """Fill a QML-owned series with a model's reflectivity in one call."""
        if series is None:
            return
        self._replace_series_points(series, self._xy(self.getSampleDataPointsForModel(model_index)))

    @Slot('QVariant', int)
    def fillSldSeriesForModel(self, series, model_index: int) -> None:
        """Fill a QML-owned series with a model's nuclear SLD profile in one call."""
        if series is None:
            return
        self._replace_series_points(series, self._xy(self.getSldDataPointsForModel(model_index)))

    @Slot('QVariant', int, str, int)
    def fillMagneticSldSegmentSeries(self, series, model_index: int, curve: str, segment: int) -> None:
        """Fill a QML-owned series with one piece of a magnetic curve in one call."""
        if series is None:
            return
        self._replace_series_points(series, self._xy(self.getMagneticSldSegment(model_index, curve, segment)))

    # Volume fraction profiles
    @Slot(str, int, float, float, result='QVariantMap')
    def volumeFractionProfile(self, page: str, model_index: int, zmin: float, zmax: float) -> dict:
        """What a page's volume fraction chart shows for a model on [zmin, zmax] (NaN: the default grid).

        Returns {components, x_range, y_range, notice, error, note}; see
        `logic.volume_fraction.volume_fraction_series` for the first five. `note` is
        set when a fit or sampling run is writing the parameters and the profile is
        not cached: there is nothing to show until the run lets the model be read.
        The traces themselves are filled by `fillVolumeFractionSeries`.
        """
        window = z_window(zmin, zmax)
        self._volume_fraction_windows[page] = window
        result = self._volume_fraction(model_index, window)
        if result is None:
            note = 'Updates when the run ends' if self._fit_is_sampling else 'Updates at the next fit preview'
            return {
                'components': [],
                'x_range': list(window or (0.0, 1.0)),
                'y_range': [-0.02, 1.05],
                'notice': '',
                'error': '',
                'note': note,
            }
        z = result['z']
        return {
            'components': result['components'],
            'x_range': [float(z[0]), float(z[-1])] if z.size else list(window or (0.0, 1.0)),
            'y_range': result['y_range'],
            'notice': result['notice'],
            'error': result['error'],
            'note': '',
        }

    @Slot('QVariant', 'QVariant', int, str, float, float)
    def fillVolumeFractionSeries(self, line, area, model_index: int, key: str, zmin: float, zmax: float) -> None:
        """Fill a component's line, and its area down to phi = 0, from the profile `volumeFractionProfile` cached."""
        if line is None or area is None:
            return
        result = self._volume_fraction_cache.get((model_index, z_window(zmin, zmax)))
        values = None if result is None else result['fractions'].get(key)
        if values is None:
            for series in (line, area.upperSeries(), area.lowerSeries()):
                series.clear()
            return
        z = result['z']
        line.replaceNp(z, values)
        area.upperSeries().replaceNp(z, values)
        area.lowerSeries().replaceNp(z[[0, -1]], np.zeros(2))

    def _volume_fraction(self, model_index: int, window: tuple | None) -> dict | None:
        """The cached profile of a model on a window, computed on a miss; None while a run forbids reading the model."""
        key = (model_index, window)
        if key in self._volume_fraction_cache:
            return self._volume_fraction_cache[key]
        if self._fit_running and not self._in_fit_preview:
            return None
        models = self._project_lib.models
        if not 0 <= model_index < len(models):
            return None
        result = volume_fraction_series(models[model_index], self._project_lib._materials, profile_grid(window))
        if result['error']:
            message = f'No volume fraction profile for model {model_index}: {result["error"]}'
            self._warn_once(('volume_fraction', model_index, result['error']), message)
        self._volume_fraction_cache[key] = result
        return result

    def _profile_all_models(self) -> None:
        """Profile every model on every page's last window, while the model may be read."""
        for window in set(self._volume_fraction_windows.values()):
            for model_index in range(len(self._project_lib.models)):
                self._volume_fraction(model_index, window)

    def set_fit_running(self, running: bool, sampling: bool = False) -> None:
        """Track a fit (`sampling` False) or sampling run.

        Called when it starts, before the worker does, and when it ends. At the start
        every model is profiled, so the volume fraction charts are served from the
        cache while the run writes the parameters.
        """
        if running and not self._fit_running:
            self._profile_all_models()
        self._fit_running = running
        self._fit_is_sampling = sampling

    # Magnetic depth profiles (Phase 5a)
    MAGNETIC_SLD_CURVES = ('spin_up', 'spin_down', 'rho_m', 'theta_m')

    def _magnetic_sld_profiles(self, model_index: int) -> dict:
        """Magnetic profiles of one model, or {} when it has none.

        A non-magnetic model, a calculator without magnetism, or a model index
        that no longer exists are all "nothing to draw" — the chart simply keeps
        the nuclear curve it draws today.

        Cached per model: one chart refresh reads the curves and four range
        properties, and each miss is a full refl1d profile evaluation. The cache
        is dropped with the other plot data and on every magnetic notification,
        so a parameter change is picked up immediately.
        """
        cache = getattr(self, '_magnetic_profile_cache', None)
        if cache is None:
            cache = self._magnetic_profile_cache = {}
        if model_index in cache:
            return cache[model_index]

        try:
            has_magnetism = bool(self._project_lib.model_has_magnetism_at_index(model_index))
        except AttributeError:
            has_magnetism = False
        if not has_magnetism:
            profiles = {}
        else:
            try:
                profiles = self._project_lib.magnetic_sld_data_for_model_at_index(model_index)
                self._magnetic_profile_error = ''
            except (IndexError, KeyError, ValueError, NotImplementedError, AttributeError) as e:
                # A magnetic model without curves is a real problem, and the GUI
                # user cannot read this log — record it for the sidebar too.
                console.error(f'No magnetic SLD profile for model {model_index}: {e}')
                self._magnetic_profile_error = str(e)
                profiles = {}
        cache[model_index] = profiles
        return profiles

    @Slot(int, result=bool)
    def modelHasMagnetism(self, model_index: int) -> bool:
        """Whether a model carries magnetism (drives the magnetic curves and controls)."""
        try:
            return bool(self._project_lib.model_has_magnetism_at_index(model_index))
        except AttributeError:
            return False

    @Property(bool, notify=magneticProfileChanged)
    def anyModelHasMagnetism(self) -> bool:
        """Whether any model is magnetic — the capability gate for the magnetic UI."""
        try:
            return any(self.modelHasMagnetism(index) for index in range(len(self._project_lib.models)))
        except (TypeError, AttributeError):
            return False

    @Slot(int, str, result='QVariantList')
    def getMagneticSldDataPointsForModel(self, model_index: int, curve: str) -> list:
        """Points of one magnetic profile curve of a model, [] when not applicable.

        `curve` is one of 'spin_up', 'spin_down', 'rho_m', 'theta_m'.
        """
        if curve not in self.MAGNETIC_SLD_CURVES:
            console.error(f'Unknown magnetic SLD curve {curve!r}.')
            return []
        profiles = self._magnetic_sld_profiles(model_index)
        data = profiles.get(curve)
        if data is None:
            return []
        return [{'x': float(x), 'y': float(y)} for x, y in zip(data.x, data.y)]

    def _magnetic_sld_segments(self, model_index: int, curve: str) -> list:
        """One point list per contiguous piece of a magnetic curve.

        `theta_m` exists only where there is a moment, so a sample with two
        magnetic layers separated by a spacer produces two pieces. Drawing them
        as one series would connect the ends with a line across the spacer,
        implying a moment rotation where there is no moment at all.
        """
        if curve not in self.MAGNETIC_SLD_CURVES:
            console.error(f'Unknown magnetic SLD curve {curve!r}.')
            return []
        data = self._magnetic_sld_profiles(model_index).get(curve)
        if data is None or data.x.size == 0:
            return []

        x = np.asarray(data.x, dtype=float)
        y = np.asarray(data.y, dtype=float)
        # The profile is on a uniform z grid; a gap is a step much larger than
        # the usual one.
        steps = np.diff(x)
        breaks = np.flatnonzero(steps > 2.0 * np.median(steps)) + 1 if steps.size else np.array([], dtype=int)
        return [
            [{'x': float(px), 'y': float(py)} for px, py in zip(piece_x, piece_y)]
            for piece_x, piece_y in zip(np.split(x, breaks), np.split(y, breaks))
            if piece_x.size > 0
        ]

    @Slot(int, str, result='QVariantList')
    def getMagneticSldSegmentsForModel(self, model_index: int, curve: str) -> list:
        """The pieces of one magnetic curve, as lists of points."""
        return self._magnetic_sld_segments(model_index, curve)

    @Slot(int, str, int, result='QVariantList')
    def getMagneticSldSegment(self, model_index: int, curve: str, segment: int) -> list:
        """Points of one piece of a magnetic curve ([] when it does not exist)."""
        segments = self._magnetic_sld_segments(model_index, curve)
        if 0 <= segment < len(segments):
            return segments[segment]
        return []

    @Property('QVariantList', notify=magneticProfileChanged)
    def visibleSldCurves(self) -> list:
        """Magnetic profile curves the user asked to see."""
        return [curve for curve in self.MAGNETIC_SLD_CURVES if curve in self._visible_sld_curves]

    @Property(str, notify=magneticProfileChanged)
    def magneticProfileError(self) -> str:
        """Why a magnetic model has no curves ('' when everything computed)."""
        return self._magnetic_profile_error

    @Slot(str, result=bool)
    def sldCurveVisible(self, curve: str) -> bool:
        """Whether one magnetic profile curve is shown."""
        return curve in self._visible_sld_curves

    @Slot(str, bool)
    def setSldCurveVisible(self, curve: str, visible: bool) -> None:
        """Show or hide one magnetic profile curve on both SLD tabs.

        The spin-up and spin-down potentials are a pair: they are only
        meaningful together, so one checkbox toggles both.
        """
        curves = {'spin_up', 'spin_down'} if curve in ('spin_up', 'spin_down') else {curve}
        unknown = curves - set(self.MAGNETIC_SLD_CURVES)
        if unknown:
            console.error(f'Unknown magnetic SLD curve(s) {sorted(unknown)}.')
            return

        visible_curves = set(self._visible_sld_curves)
        visible_curves |= curves if visible else set()
        visible_curves -= set() if visible else curves
        if visible_curves != set(self._visible_sld_curves):
            self._visible_sld_curves = frozenset(visible_curves)
            self.magneticProfileChanged.emit()
            self.sldChartRangesChanged.emit()

    # Model spin cross-sections on the sample chart.
    #
    # The plain model curve of a magnetic sample is the unpolarized
    # reflectivity: the calculator's polarization channel is never set from
    # here, so it stays None. These curves are drawn next to it; with no
    # spin-flip the plain curve is the mean of R↑↑ and R↓↓ (issue #499). All
    # four can be drawn, the spin-flip pair too (issue #501).
    MODEL_SPIN_CHANNELS = ('pp', 'pm', 'mp', 'mm')
    # Spin-flip cross-sections of a moment along the field are refl1d's
    # rounding noise (about 1e-16) rather than zero. A cross-section below this
    # reflectivity does not set the chart's y range, which it would otherwise
    # stretch over a dozen empty decades.
    MODEL_CHANNEL_RANGE_FLOOR = 1e-15

    def _model_channel_data(self, model_index: int, channel: str):
        """One spin cross-section of a model, or None when there is none.

        A non-magnetic model, a calculator without magnetism, and a model index
        that no longer exists are all "nothing to draw" — the chart keeps the
        single curve it draws today.

        Calculated without resolution smearing, like the plain curve from
        `sample_data_for_model_at_index`: the two are drawn in one chart and a
        smeared cross-section next to an ideal curve would compare the wrong
        things. The zero width is bound to this one calculation; the model's
        resolution is calculator state a fit in the worker thread reads, so it
        is never swapped.

        Cached per (model, channel): all four cross-sections come out of one
        refl1d evaluation, but each call still crosses the library, and a chart
        refresh asks for every curve twice (once to fill, once for the range).
        A miss while a fit runs draws nothing, uncached: the fit is writing the
        parameters (a cross-section switched on mid-fit appears afterwards).
        """
        cache = getattr(self, '_model_channel_cache', None)
        if cache is None:
            cache = self._model_channel_cache = {}
        key = (model_index, channel)
        if key in cache:
            return cache[key]
        if self._fit_running and not self._in_fit_preview:
            return None

        data = None
        if channel in self.MODEL_SPIN_CHANNELS and self.modelHasMagnetism(model_index):
            try:
                data = self._project_lib.model_data_for_model_at_index(
                    model_index, channel=channel, resolution_function=PercentageFwhm(0)
                )
            except (IndexError, KeyError, ValueError, NotImplementedError, AttributeError, TypeError) as e:
                # Same root cause as a magnetic model without depth profiles
                # (a calculator that lost its magnetism), and the sidebar group
                # above already reports that one.
                console.error(f'No {channel} cross-section for model {model_index}: {e}')
        cache[key] = data
        return data

    @Slot(int, str, result='QVariantList')
    def getSampleChannelDataPointsForModel(self, model_index: int, channel: str) -> list:
        """Points of one model cross-section, [] when not applicable.

        Same transformation as `getSampleDataPointsForModel`, so a cross-section
        sits on the plain curve's axis.
        """
        data = self._model_channel_data(model_index, channel)
        if data is None:
            return []
        return self._reflectivity_points(data)

    @Slot('QVariant', int, str)
    def fillSampleChannelSeriesForModel(self, series, model_index: int, channel: str) -> None:
        """Fill a QML-owned series with one model cross-section in one call."""
        if series is None:
            return
        self._replace_series_points(series, self._xy(self.getSampleChannelDataPointsForModel(model_index, channel)))

    @Property('QVariantList', notify=magneticProfileChanged)
    def shownModelChannels(self) -> list:
        """The cross-sections the sample chart draws for a magnetic model, in channel order."""
        return [channel for channel in self.MODEL_SPIN_CHANNELS if channel in self._shown_model_channels]

    @Slot(str, bool)
    def setModelChannelShown(self, channel: str, shown: bool) -> None:
        """Show or hide one cross-section on the sample chart; unknown channels are ignored."""
        if channel not in self.MODEL_SPIN_CHANNELS:
            console.debug(f'Not a spin channel: {channel!r}')
            return
        channels = self._shown_model_channels | {channel} if shown else self._shown_model_channels - {channel}
        if channels != self._shown_model_channels:
            self._shown_model_channels = frozenset(channels)
            # The set of series changes (rebuilt on this signal), and so may the y range.
            self.magneticProfileChanged.emit()
            self.sampleChartRangesChanged.emit()

    # Spin asymmetry (Phase 5b/5c)
    def _spin_asymmetry(self, experiment_index: int = None) -> dict:
        """SA of an experiment as ``{measured, calculated, masked_points}``, or {}.

        Empty when the experiment has no pp/mm pair — the charts are hidden in
        that case, so this is "nothing to draw", not an error.
        """
        if experiment_index is None:
            experiment_index = self._project_lib.current_experiment_index
        cached = getattr(self, '_spin_asymmetry_cache', None)
        if cached is None:
            cached = self._spin_asymmetry_cache = {}
        if experiment_index in cached:
            return cached[experiment_index]

        try:
            result = self._project_lib.spin_asymmetry_for_experiment_at_index(experiment_index)
        except (IndexError, KeyError, ValueError) as e:
            console.debug(f'No spin asymmetry for experiment {experiment_index}: {e}')
            result = {}
        except Exception as e:
            console.error(f'Failed to compute the spin asymmetry of experiment {experiment_index}: {e!r}')
            result = {}
        cached[experiment_index] = result
        return result

    @Property(bool, notify=spinAsymmetryChanged)
    def spinAsymmetryAvailable(self) -> bool:
        """Whether the current experiment measured both pp and mm, so SA exists."""
        try:
            return bool(
                self._project_lib.experiment_supports_spin_asymmetry_at_index(
                    self._project_lib.current_experiment_index
                )
            )
        except (IndexError, KeyError, AttributeError):
            return False

    @Property(bool, notify=spinAsymmetryChanged)
    def spinAsymmetryCalculatedAvailable(self) -> bool:
        """Whether a model SA curve can be drawn (needs a magnetic model)."""
        return self._spin_asymmetry().get('calculated') is not None

    @Property(int, notify=spinAsymmetryChanged)
    def spinAsymmetryMaskedPoints(self) -> int:
        """Measured points dropped because SA was noise over noise there."""
        return int(self._spin_asymmetry().get('masked_points', 0))

    @Property(int, notify=spinAsymmetryChanged)
    def spinAsymmetryOutOfOverlapPoints(self) -> int:
        """Measured points dropped because the two channels do not cover the same q."""
        return int(self._spin_asymmetry().get('out_of_overlap_points', 0))

    @Slot(int, result='QVariantList')
    def getSpinAsymmetryPoints(self, experiment_index: int) -> list:
        """Measured SA points with error bounds, ready for QML series."""
        data = self._spin_asymmetry(experiment_index).get('measured')
        if data is None or data.x.size == 0:
            return []
        # ye holds variances; the chart needs one standard deviation.
        sigma = np.sqrt(np.clip(np.asarray(data.ye, dtype=float), 0.0, None))
        if sigma.size != data.y.size:
            sigma = np.zeros_like(data.y)
        return [
            {
                'x': float(x),
                'y': float(y),
                'errorUpper': float(y + error),
                'errorLower': float(y - error),
            }
            # The chart shows the magnitude; the sign of SA is not displayed.
            for x, y, error in zip(data.x, np.abs(data.y), sigma)
        ]

    @Slot(int, result='QVariantList')
    def getSpinAsymmetryCalculatedPoints(self, experiment_index: int) -> list:
        """Model SA points, [] when the model is not magnetic."""
        data = self._spin_asymmetry(experiment_index).get('calculated')
        if data is None or data.x.size == 0:
            return []
        return [{'x': float(x), 'y': abs(float(y))} for x, y in zip(data.x, data.y)]

    def _spin_asymmetry_range(self) -> tuple:
        """(min_x, max_x, min_y, max_y) over the drawn SA curves."""
        result = self._spin_asymmetry()
        measured = result.get('measured')
        if measured is None or measured.x.size == 0:
            return (0.0, 1.0, -1.0, 1.0)
        sigma = np.sqrt(np.clip(np.asarray(measured.ye, dtype=float), 0.0, None))
        if sigma.size != measured.y.size:
            sigma = np.zeros_like(measured.y)
        min_y = float(np.min(measured.y - sigma))
        max_y = float(np.max(measured.y + sigma))
        calculated = result.get('calculated')
        if calculated is not None and calculated.y.size > 0:
            min_y = min(min_y, float(np.min(calculated.y)))
            max_y = max(max_y, float(np.max(calculated.y)))
        # SA lies in [-1, 1] only while both reflectivities are positive, which
        # background-subtracted data need not be. Start from that window so a
        # normal dataset always gets the same, comparable axis, but expand it
        # rather than drawing retained points off-canvas.
        return (
            float(np.min(measured.x)),
            float(np.max(measured.x)),
            min(-1.05, min_y),
            max(1.05, max_y),
        )

    @Property(float, notify=spinAsymmetryChanged)
    def spinAsymmetryMinX(self) -> float:
        return self._spin_asymmetry_range()[0]

    @Property(float, notify=spinAsymmetryChanged)
    def spinAsymmetryMaxX(self) -> float:
        return self._spin_asymmetry_range()[1]

    @Property(float, notify=spinAsymmetryChanged)
    def spinAsymmetryMinY(self) -> float:
        return self._spin_asymmetry_range()[2]

    @Property(float, notify=spinAsymmetryChanged)
    def spinAsymmetryMaxY(self) -> float:
        return self._spin_asymmetry_range()[3]

    @Slot()
    def notifySpinAsymmetryChanged(self) -> None:
        """Recompute the spin asymmetry and tell QML.

        Connected to everything that changes the data or the model: the SA
        depends on both the measured channels and (for the model curve) every
        fitted parameter.
        """
        self._spin_asymmetry_cache = {}
        self.spinAsymmetryChanged.emit()

    @Slot()
    def notifyMagneticProfileChanged(self) -> None:
        """Recompute the magnetic profiles and tell QML.

        Connected to the sample/parameter change relays: making a layer magnetic
        (or removing its magnetism) adds or removes curves and changes the SLD
        y-range, and moving rho_m/theta_m changes the curves themselves.
        """
        self._magnetic_profile_cache = {}
        # Magnetism appearing, disappearing or moving changes the model spin
        # cross-sections too, and they are drawn from the same notification.
        self._model_channel_cache = {}
        self.magneticProfileChanged.emit()
        self.sldChartRangesChanged.emit()

    @Slot(int, result=str)
    def getModelColor(self, model_index: int) -> str:
        """Get the color for a specific model."""
        try:
            return str(self._project_lib.models[model_index].color)
        except (IndexError, AttributeError):
            return '#000000'

    @Property(int, notify=sampleChartRangesChanged)
    def modelCount(self) -> int:
        """Return the number of models."""
        return len(self._project_lib.models)

    def _measured_points_from_dataset(self, data) -> list:
        """Measured points with error bands from one flat dataset, as drawn.

        A log axis drops the non-positive points and keeps the lower error bound positive.
        """
        q = np.asarray(data.x, dtype=float)
        r = np.asarray(data.y, dtype=float)
        # ye holds variances; the error band is one standard deviation.
        sigma = np.sqrt(np.clip(np.asarray(data.ye, dtype=float), 0.0, None))
        if sigma.size != r.size:
            sigma = np.zeros_like(r)
        lower = r - sigma
        if self._y_axis_log:
            keep = r > 0
            q, r, sigma, lower = q[keep], r[keep], sigma[keep], np.maximum(lower[keep], 1e-10)
        y, upper, lower = (self._to_chart_y(q, values) for values in (r, r + sigma, lower))
        return [
            {'x': float(x), 'y': float(value), 'errorUpper': float(high), 'errorLower': float(low)}
            for x, value, high, low in zip(q, y, upper, lower)
        ]

    @Slot(int, result='QVariantList')
    def getExperimentDataPoints(self, experiment_index: int) -> list:
        """Get data points for a specific experiment for plotting.

        For a polarized experiment this returns the first visible channel;
        per-channel series use `getExperimentChannelDataPoints` instead.
        """
        try:
            data = flatten_polarized(
                self._project_lib.experimental_data_for_model_at_index(experiment_index), self._visible_channels
            )
        except (IndexError, KeyError) as e:
            # Expected: no experiment loaded at this index.
            console.debug(f'No experiment data for index {experiment_index}: {e}')
            return []
        except Exception as e:
            # Anything else is a defect or an incompatible library, not "no data".
            console.error(f'Failed to read experiment {experiment_index}: {e!r}')
            return []
        return self._measured_points_from_dataset(data)

    @Slot(int, str, result='QVariantList')
    def getExperimentChannelDataPoints(self, experiment_index: int, channel: str) -> list:
        """Get data points of one spin channel of a polarized experiment."""
        try:
            self._require_channel_api()
            data = self._project_lib.experimental_data_for_model_at_index(experiment_index, channel=channel)
        except (IndexError, KeyError) as e:
            # Expected: no experiment at this index, or the channel was not measured.
            console.debug(f'No {channel} channel data for index {experiment_index}: {e}')
            return []
        except Exception as e:
            # A TypeError here means the library predates the channel argument;
            # silently returning [] would draw an empty chart instead.
            console.error(f'Failed to read {channel} channel of experiment {experiment_index}: {e!r}')
            return []
        return self._measured_points_from_dataset(data)

    def _require_channel_api(self) -> None:
        """Fail loudly when the installed library has no per-channel experiment API.

        The app and `easyreflectometry` must ship the same polarized API; an
        older library would otherwise turn every polarized chart into an empty
        one with no visible cause. Both halves are checked: the polarization
        predicate and the accessor's `channel` argument.
        """
        if self._channel_api_error is None:
            self._channel_api_error = self._check_channel_api()
        if self._channel_api_error:
            raise RuntimeError(self._channel_api_error)

    def _check_channel_api(self) -> str:
        """Return an error message when the library lacks the channel API, '' otherwise."""
        missing = 'The installed easyreflectometry library does not provide the per-channel experiment API'
        advice = (
            'Polarized data cannot be displayed; please install a library version that '
            'supports polarized experiments.'
        )
        if not hasattr(self._project_lib, 'experiment_is_polarized_at_index'):
            return f'{missing} (experiment_is_polarized_at_index is missing). {advice}'
        accessor = getattr(self._project_lib, 'experimental_data_for_model_at_index', None)
        try:
            parameters = inspect.signature(accessor).parameters
        except (TypeError, ValueError):  # builtins/C callables: assume it is fine
            return ''
        accepts_channel = 'channel' in parameters or any(
            parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters.values()
        )
        if not accepts_channel:
            return f'{missing} (experimental_data_for_model_at_index has no channel argument). {advice}'
        return ''

    @Slot(int, result='QVariantList')
    def getExperimentChannels(self, experiment_index: int) -> list:
        """Measured channels of an experiment as ``{channel, label, color, visible}`` rows.

        Empty for unpolarized experiments.
        """
        return [
            {
                'channel': channel,
                'label': CHANNEL_LABELS[channel],
                'color': CHANNEL_COLORS[channel],
                'visible': channel in self._visible_channels,
            }
            for channel in self._measured_channels(experiment_index)
        ]

    def _measured_channels(self, experiment_index: int = None) -> list:
        """Measured channel values of an experiment ([] when unpolarized or missing)."""
        if experiment_index is None:
            experiment_index = self._project_lib.current_experiment_index
        try:
            experiment = self._project_lib.experimental_data_for_model_at_index(experiment_index)
        except (IndexError, KeyError):
            return []
        return experiment_channel_values(experiment)

    @Property(bool, notify=experimentChannelsChanged)
    def currentExperimentIsPolarized(self) -> bool:
        """Whether the current experiment carries per-channel (polarized) data."""
        return bool(self._measured_channels())

    @Property('QVariantList', notify=experimentChannelsChanged)
    def experimentChannelList(self) -> list:
        """Channel rows of the current experiment for the channel selector UI."""
        return self.getExperimentChannels(self._project_lib.current_experiment_index)

    @Slot()
    def notifyExperimentChannelsChanged(self) -> None:
        """Tell QML the current experiment (and so its channel state) changed.

        Connected to every path that can change the current experiment —
        selection, load, removal, project open — so `currentExperimentIsPolarized`
        and `experimentChannelList` never keep a previous experiment's value.
        The visible-channel set is renormalized first, so a selection made on a
        previous experiment cannot leave the new one with nothing to draw.
        """
        if self._renormalize_visible_channels():
            self.channelSelectionChanged.emit()
            self.refreshAnalysisRanges()
        self.experimentChannelsChanged.emit()

    def _renormalize_visible_channels(self) -> bool:
        """Keep at least one measured channel of the current experiment visible.

        The selection is global (one selector for the whole app), so hiding
        channels on one experiment can leave another experiment with none of its
        measured channels selected — an empty chart the user cannot fix, because
        the last-visible guard only runs while *hiding*. When that happens, all
        measured channels of the new current experiment are switched back on.

        Returns True when the visible set changed.
        """
        measured = self._measured_channels()
        if not measured or any(channel in self._visible_channels for channel in measured):
            return False
        self._visible_channels = self._visible_channels | frozenset(measured)
        console.debug(f'No visible channel for the current experiment; showing {", ".join(measured)} again.')
        return True

    @Slot(str, bool)
    def setChannelVisible(self, channel: str, visible: bool) -> None:
        """Show or hide one spin channel on the experiment/analysis charts.

        At least one *measured* channel of the current experiment always stays
        visible: a two-channel pp/mm experiment must not be blanked by hiding
        pp and mm just because unmeasured pm/mp are still in the global set.
        """
        visible_channels = set(self._visible_channels)
        if visible:
            visible_channels.add(channel)
        else:
            measured = self._measured_channels()
            if measured:
                still_visible = [name for name in measured if name in visible_channels and name != channel]
                if not still_visible:
                    console.debug(f'Refusing to hide {channel}: it is the last visible measured channel.')
                    # The checkbox has already toggled itself; re-publish the
                    # channel rows so it rebinds to the unchanged state.
                    self.experimentChannelsChanged.emit()
                    return
            elif len(visible_channels) <= 1:
                # Unpolarized/no experiment: keep the old global invariant.
                self.experimentChannelsChanged.emit()
                return
            visible_channels.discard(channel)

        if visible_channels != set(self._visible_channels):
            self._visible_channels = frozenset(visible_channels)
            self.channelSelectionChanged.emit()
            self.experimentChannelsChanged.emit()
            self.experimentDataChanged.emit()
            self.refreshAnalysisRanges()

    def _get_experiment_model_index(self, experiment_index: int, experiment) -> int | None:
        """Index of the model `experiment` is paired with, or None when it is paired with none.

        Pairing is by the experiment's own `model`, the same one the fit uses. There is no
        fallback to "the model at the experiment's index" or to model 0: a curve from another
        model would look like a valid (if poor) fit of this experiment.
        """
        model = getattr(experiment, 'model', None)
        if model is not None:
            for idx, candidate in enumerate(self._project_lib.models):
                if candidate is model:
                    return idx
        self._warn_once(
            ('unpaired', experiment_index, id(model)),
            f'Experiment {experiment_index} is not paired with any model of the project; '
            'its calculated curve and residuals are not shown.',
        )
        return None

    def _warn_once(self, key, message: str) -> None:
        """Log `message` once per `key`: plots are recomputed on every refresh."""
        warned = getattr(self, '_warned_keys', None)
        if warned is None:
            warned = self._warned_keys = set()
        if key not in warned:
            warned.add(key)
            console.error(message)

    def _analysis_curve(self, experiment_index: int, channel: str = '') -> tuple | None:
        """``(q, measured, sigma, calculated)`` of one dataset on all of its measured q; None without points.

        The one place a dataset's calculated curve comes from: the single series, the overlays,
        the residuals and the ranges all read it, so they agree and share one model calculation.
        `calculated` is None when there is no curve to show. The arrays are as measured and
        calculated: the q range and the plot mode are applied by `_get_aligned_analysis_values`.

        With `channel`, both the measured points and the calculated curve come
        from that spin channel — the calculated curve must be the channel's own
        cross-section, not the channel-agnostic one. Without it a polarized
        experiment falls back to its first visible channel, for both: the
        channel-agnostic curve of a magnetic model is the unpolarized one.

        Kept per dataset until `_drop_analysis_curves`, which every refresh after a change of
        the data or of the model calls.
        """
        experiment = self._project_lib.experimental_data_for_model_at_index(experiment_index)
        if not channel:
            fallback = flattened_channel(experiment, self._visible_channels)
            channel = '' if fallback is None else fallback.value
        exp_data = experiment[channel] if channel else experiment
        # By dataset, not by row: rows are renumbered when an experiment is removed.
        key = (id(exp_data), channel)
        cached = self._analysis_curves.get(key)
        if cached is not None and cached[0] is exp_data:
            return cached[1]
        curve = self._calculate_analysis_curve(experiment_index, experiment, exp_data, channel)
        self._analysis_curves[key] = (exp_data, curve)
        return curve

    def _drop_analysis_curves(self) -> None:
        self._analysis_curves = {}

    def _calculate_analysis_curve(self, experiment_index: int, experiment, exp_data, channel: str) -> tuple | None:
        q_values = np.asarray(getattr(exp_data, 'x', np.empty(0)), dtype=float)
        measured_values = np.asarray(getattr(exp_data, 'y', np.empty(0)), dtype=float)
        variance_values = np.asarray(getattr(exp_data, 'ye', np.empty(0)), dtype=float)
        if q_values.size == 0 or measured_values.size == 0:
            return None
        if not variance_values.size:
            variance_values = np.zeros_like(measured_values)
        # ye holds variances (sigma**2), same convention as prepare_threaded_fit
        # and getSpinAsymmetryPoints; convert to one standard deviation here so
        # every consumer of 'sigma' (residuals, report error bars) agrees.
        sigma_values = np.sqrt(np.clip(variance_values, 0.0, None))

        # The stored experiment carries the pairing (a polarized one shares it across channels).
        model_index = self._get_experiment_model_index(experiment_index, experiment)
        # The curve the fit compares these points to: smeared with the
        # resolution the dataset (or spin channel) was measured with, not the
        # model's. They differ for every dataset of a model but the first.
        # Evaluated on all measured q and masked afterwards: a per-point
        # (Pointwise) resolution is exact only on its own q array, and a merged
        # dataset can hold one q twice with different widths, which a subset
        # would interpolate to the same width.
        resolution_function = getattr(exp_data, 'resolution_function', None)
        if model_index is None:
            calc_data = None
        elif channel:
            # A channel curve must be that channel's own cross-section: if it
            # cannot be computed (e.g. spin-flip on a non-magnetic model), show
            # the measured points alone rather than another channel's curve.
            try:
                calc_data = self._project_lib.model_data_for_model_at_index(
                    model_index, q_values, channel=channel, resolution_function=resolution_function
                )
            except Exception as exception:  # noqa: BLE001 - any backend refusal means "no curve"
                console.debug(f'No calculated curve for channel {channel}: {exception}')
                calc_data = None
        else:
            calc_data = self._project_lib.model_data_for_model_at_index(
                model_index, q_values, resolution_function=resolution_function
            )

        calc_values = np.asarray(getattr(calc_data, 'y', np.empty(0)), dtype=float)
        calc_q_values = np.asarray(getattr(calc_data, 'x', np.empty(0)), dtype=float)
        if calc_values.size == q_values.size and calc_values.size > 0:
            calculated = calc_values
        elif calc_q_values.size == calc_values.size and calc_values.size > 1:
            # Calculated on its own q grid: interpolate onto the measured q.
            calculated = np.interp(q_values, calc_q_values, calc_values)
        else:
            # Nothing calculated, or values that cannot be placed on the measured q. No guessing
            # (repeating or stretching values would draw a curve that was never calculated):
            # report "no curve" so plots and residuals leave it out.
            if calc_values.size:
                self._warn_once(
                    ('misaligned', experiment_index, channel, calc_values.size, q_values.size),
                    f'Calculated curve for experiment {experiment_index} has {calc_values.size} values '
                    f'for {q_values.size} measured points and no q to align them; it is not shown.',
                )
            calculated = None
        return q_values, measured_values, sigma_values, calculated

    def _get_aligned_analysis_values(self, experiment_index: int, channel: str = '') -> list[dict]:
        """Measured, calculated and sigma values of one dataset inside the q range, in the plot mode.

        See `_analysis_curve` for `channel` and for where the values come from.
        """
        curve = self._analysis_curve(experiment_index, channel)
        if curve is None:
            return []
        q_values, measured_values, sigma_values, calculated_values = curve
        q_mask = (q_values >= self._project_lib.q_min) & (q_values <= self._project_lib.q_max)
        q = q_values[q_mask]
        # False when there is no curve to show; 'calculated' is then NaN and must not be
        # drawn or used in a residual.
        has_calculated = calculated_values is not None
        calculated = calculated_values[q_mask] if has_calculated else np.full(q.size, np.nan)
        measured, calculated, sigma = (
            self._apply_rq4(q, values) for values in (measured_values[q_mask], calculated, sigma_values[q_mask])
        )
        return [
            {
                'q': float(q_value),
                'measured': float(measured_value),
                'calculated': float(calculated_value),
                'sigma': float(sigma_value),
                'has_calculated': has_calculated,
            }
            for q_value, measured_value, calculated_value, sigma_value in zip(q, measured, calculated, sigma)
        ]

    @Slot(int, result='QVariantList')
    @Slot(int, str, result='QVariantList')
    def getAnalysisDataPoints(self, experiment_index: int, channel: str = '') -> list:
        """Get measured and calculated data points for a specific experiment for analysis plotting.

        `channel` selects one spin channel of a polarized experiment; both the
        measured points and the calculated curve are then that channel's.
        """
        try:
            points = []
            for point in self._get_aligned_analysis_values(experiment_index, channel):
                measured = point['measured']
                calculated = point['calculated']
                sigma = point['sigma']
                points.append(
                    {
                        'x': point['q'],
                        'measured': float(self._axis_y(measured)),
                        'errorUpper': float(self._axis_y(measured + sigma)),
                        'errorLower': float(self._axis_y(measured - sigma)),
                        'calculated': float(self._axis_y(calculated)),
                        'hasCalculated': bool(point['has_calculated']),
                    }
                )
            return points
        except Exception as e:
            console.debug(f'Error getting analysis data points for index {experiment_index}: {e}')
            return []

    @Slot(int, result='QVariantList')
    @Slot(int, str, result='QVariantList')
    def getResidualDataPoints(self, experiment_index: int, channel: str = '') -> list:
        """Get residual data points for a specific experiment (optionally one spin channel)."""
        try:
            points = []
            for point in self._get_aligned_analysis_values(experiment_index, channel):
                if not point['has_calculated']:
                    # No cross-section: a residual of zero would look like a
                    # perfect fit, so report nothing at all.
                    continue
                residual = self._compute_residual(
                    point['calculated'], point['measured'], point['sigma'])
                points.append({'x': point['q'], 'y': float(residual)})
            return points
        except Exception as e:
            console.debug(f'Error getting residual data points for index {experiment_index}: {e}')
            return []

    @Slot('QVariant', 'QVariant', 'QVariant', 'QVariant', int, str, float)
    def fillAnalysisSeries(
        self, measured, error_upper, error_lower, calculated, experiment_index: int, channel: str, offset: float
    ) -> None:
        """Fill the QML-owned series of one experiment (or spin channel) on the Analysis chart.

        One call per series instead of one per point. `offset` (decades of the staggered
        view) is taken off every value.
        """
        points = self.getAnalysisDataPoints(experiment_index, channel)
        for series, key in ((measured, 'measured'), (error_upper, 'errorUpper'), (error_lower, 'errorLower')):
            self._replace_series_points(series, ((point['x'], point[key] - offset) for point in points))
        # A channel the model cannot calculate has no curve; its measured points still show.
        self._replace_series_points(
            calculated, ((point['x'], point['calculated'] - offset) for point in points if point['hasCalculated'])
        )

    @Slot('QVariant', int, str)
    def fillResidualSeries(self, series, experiment_index: int, channel: str) -> None:
        """Fill a QML-owned series with the residuals of one experiment (or spin channel) in one call."""
        self._replace_series_points(series, self._xy(self.getResidualDataPoints(experiment_index, channel)))

    def refreshSamplePage(self):
        # Clear cached data so it gets recalculated
        self._sample_data = {}
        self._sld_data = {}
        # The cross-sections follow every fitted parameter, exactly like the
        # curve they are drawn next to.
        self._model_channel_cache = {}
        self._volume_fraction_cache = {}
        self._drop_analysis_curves()
        # Emit signals to update ranges and trigger QML refresh
        self.sampleChartRangesChanged.emit()
        self.sldChartRangesChanged.emit()
        self.analysisChartRangesChanged.emit()
        self.samplePageDataChanged.emit()

    def refreshExperimentPage(self):
        self.drawMeasuredOnExperimentChart()

    def refreshAnalysisPage(self):
        self._drop_analysis_curves()
        self._invalidate_residual_range_cache()
        self._analysis_range_cache = None
        self.drawCalculatedAndMeasuredOnAnalysisChart()
        self.sampleChartRangesChanged.emit()
        self.analysisChartRangesChanged.emit()

    def refreshFitPreview(self):
        """Redraw the Analysis page from a running fit's best point, while the fit waits.

        Every model read must happen before this returns, so only signals whose QML
        handlers draw synchronously are emitted: the single-experiment curves and
        the residuals (refreshAnalysisPage), the SLD range, and fitPreviewChanged
        for the SLD and multi-experiment charts.

        Only the caches redrawn here are dropped: the others keep serving their
        pre-fit data to lazy readers instead of reading the model mid-evaluation.
        The volume fraction profiles of every model are computed again, on each
        page's latest window, so its charts are served from the cache until the
        next preview.
        """
        self._magnetic_profile_cache = {}
        self._volume_fraction_cache = {}
        self._in_fit_preview = True
        try:
            self.refreshAnalysisPage()
            self.sldChartRangesChanged.emit()
            self.fitPreviewChanged.emit()
            self._profile_all_models()
        finally:
            self._in_fit_preview = False

    def refreshExperimentRanges(self):
        """Emit signal to update experiment chart ranges when selection changes."""
        self.experimentChartRangesChanged.emit()

    @Slot()
    def drawCalculatedOnSampleChart(self):
        if PLOT_BACKEND == 'QtCharts':
            self.qtchartsReplaceCalculatedOnSampleChartAndRedraw()

    @staticmethod
    def _replace_series_points(series, points) -> int:
        """Replace a QtCharts series' content in one call.

        One ``replaceNp()`` re-signals and repaints once; per-point
        ``append()`` crosses the QML/C++ boundary and re-signals for every
        single point. (The ``replace(QList<QPointF>)`` overload is not
        exposed by PySide6 — only the numpy variants are.)
        """
        pts = list(points)
        if not pts:
            series.clear()
            return 0
        x = np.fromiter((point[0] for point in pts), dtype=np.float64, count=len(pts))
        y = np.fromiter((point[1] for point in pts), dtype=np.float64, count=len(pts))
        series.replaceNp(x, y)
        return len(pts)

    @staticmethod
    def _xy(points: list, y_key: str = 'y'):
        """(x, y) pairs of chart point maps, for `_replace_series_points`."""
        return ((point['x'], point[y_key]) for point in points)

    def qtchartsReplaceCalculatedOnSampleChartAndRedraw(self):
        if not self._clear_qtcharts_series('samplePage', 'sampleSerie'):
            return
        series = self._qtcharts_series_ref('samplePage', 'sampleSerie')
        nr_points = self._replace_series_points(series, self._xy(self._reflectivity_points(self.sample_data)))
        console.debug(IO.formatMsg('sub', 'Calc curve', f'{nr_points} points', 'on sample page', 'replaced'))

    @Slot()
    def drawCalculatedOnSldChart(self):
        if PLOT_BACKEND == 'QtCharts':
            self.qtchartsReplaceCalculatedOnSldChartAndRedraw()

    def qtchartsReplaceCalculatedOnSldChartAndRedraw(self):
        # Draw on sample page
        series = self._chartRefs['QtCharts']['samplePage']['sldSerie']
        if series is not None:
            nr_points = self._replace_series_points(series, self.sld_data.data_points())
            console.debug(IO.formatMsg('sub', 'Sld curve', f'{nr_points} points', 'on sample page', 'replaced'))

        # Draw on analysis page
        analysis_series = self._chartRefs['QtCharts']['analysisPage']['sldSerie']
        if analysis_series is not None:
            nr_points = self._replace_series_points(analysis_series, self.sld_data.data_points())
            console.debug(IO.formatMsg('sub', 'Sld curve', f'{nr_points} points', 'on analysis page', 'replaced'))

    @Slot()
    def drawMeasuredOnExperimentChart(self):
        if PLOT_BACKEND == 'QtCharts':
            if self.is_multi_experiment_mode:
                self.qtchartsReplaceMultiExperimentChartAndRedraw()
            else:
                self.qtchartsReplaceMeasuredOnExperimentChartAndRedraw()

    def _replace_measured_series(self, page: str) -> int:
        """Draw the current experiment's points and their error bounds on a page's measured series."""
        points = self._measured_points_from_dataset(self.experiment_data)
        for serie, y_key in zip(MEASURED_SERIES, ('y', 'errorUpper', 'errorLower')):
            self._replace_series_points(self._qtcharts_series_ref(page, serie), self._xy(points, y_key))
        return len(points)

    def qtchartsReplaceMeasuredOnExperimentChartAndRedraw(self):
        if not self._clear_qtcharts_series('experimentPage', *MEASURED_SERIES):
            return

        nr_points = self._replace_measured_series('experimentPage')
        console.debug(IO.formatMsg('sub', 'Measured curve', f'{nr_points} points', 'on experiment page', 'replaced'))

    def qtchartsReplaceMultiExperimentChartAndRedraw(self):
        """Draw multiple experiment series with distinct colors."""
        console.debug(IO.formatMsg('sub', 'Multi-experiment mode', 'drawing separate lines'))

        # Clear default series but don't use them for multi-experiment mode
        self._clear_qtcharts_series('experimentPage', *MEASURED_SERIES)

        # Individual experiment series are managed by QML
        # This method is called to trigger the refresh, actual drawing is handled by QML
        self.experimentDataChanged.emit()

    @Slot()
    def drawCalculatedAndMeasuredOnAnalysisChart(self):
        if PLOT_BACKEND == 'QtCharts':
            if self.is_multi_experiment_mode:
                self.qtchartsReplaceMultiExperimentAnalysisChartAndRedraw()
            else:
                self.qtchartsReplaceCalculatedAndMeasuredOnAnalysisChartAndRedraw()

    def qtchartsReplaceMultiExperimentAnalysisChartAndRedraw(self):
        """Clear default series and let QML handle multi-experiment drawing on analysis page."""
        console.debug(IO.formatMsg('sub', 'Multi-experiment mode', 'drawing separate lines on analysis page'))

        # Clear default series but don't use them for multi-experiment mode
        self._clear_qtcharts_series('analysisPage', *MEASURED_SERIES, 'calculatedSerie')

        # Individual experiment series are managed by QML
        # This method is called to trigger the refresh, actual drawing is handled by QML
        self.experimentDataChanged.emit()

    def qtchartsReplaceCalculatedAndMeasuredOnAnalysisChartAndRedraw(self):
        if not self._clear_qtcharts_series('analysisPage', *MEASURED_SERIES, 'calculatedSerie'):
            return

        series_calculated = self._qtcharts_series_ref('analysisPage', 'calculatedSerie')
        nr_points = self._replace_measured_series('analysisPage')
        console.debug(IO.formatMsg('sub', 'Measured curve', f'{nr_points} points', 'on analysis page', 'replaced'))

        # The same values as the overlays, the residuals and the ranges: the dataset's own q
        # and resolution, which are what the fit compares it to.
        calculated = [
            point
            for point in self.getAnalysisDataPoints(self._project_lib.current_experiment_index)
            if point['hasCalculated']
        ]
        nr_points = self._replace_series_points(series_calculated, self._xy(calculated, 'calculated'))
        console.debug(IO.formatMsg('sub', 'Calculated curve', f'{nr_points} points', 'on analysis page', 'replaced'))

    # ------------------------------------------------------------------
    # Posterior predictive (Bayesian)
    # ------------------------------------------------------------------

    @Property('QVariantList', notify=posteriorPredictiveDataChanged)
    def posteriorPredictiveQ(self) -> list:
        return self._posterior_q

    @Property('QVariantList', notify=posteriorPredictiveDataChanged)
    def posteriorPredictiveMedian(self) -> list:
        return self._transform_posterior_series(
            self._posterior_q, self._posterior_median)

    @Property('QVariantList', notify=posteriorPredictiveDataChanged)
    def posteriorPredictiveLower(self) -> list:
        return self._transform_posterior_series(
            self._posterior_q, self._posterior_lower)

    @Property('QVariantList', notify=posteriorPredictiveDataChanged)
    def posteriorPredictiveUpper(self) -> list:
        return self._transform_posterior_series(
            self._posterior_q, self._posterior_upper)

    def _transform_posterior_series(self, q_list: list, y_list: list) -> list:
        """Place a posterior predictive series on the chart's y axis.

        Transforms are applied at read time so that toggling plot mode
        (RQ4, log/linear) is reflected without re-publishing the data.
        """
        if not y_list:
            return []
        return np.asarray(self._to_chart_y(q_list, y_list), dtype=float).tolist()

    def set_posterior_predictive(self, q, median, lower, upper) -> None:
        """Publish posterior predictive reflectivity curves to QML.

        Applies the same chart-space transforms (R(q)×q⁴, log10 or linear) used by
        the existing analysis series, so the posterior overlay stays in sync
        with plot-mode toggles.
        """
        q = np.asarray(q, dtype=float)
        median = np.asarray(median, dtype=float)
        lower = np.asarray(lower, dtype=float)
        upper = np.asarray(upper, dtype=float)

        # Store linear data — transforms applied at read time in property getters
        # so that toggling RQ4 mode is reflected without re-publishing.
        self._posterior_q = q.tolist()
        self._posterior_median = median.tolist()
        self._posterior_lower = lower.tolist()
        self._posterior_upper = upper.tolist()
        self.posteriorPredictiveDataChanged.emit()

    def clear_posterior_predictive(self) -> None:
        """Clear the posterior predictive reflectivity data."""
        self._posterior_q = []
        self._posterior_median = []
        self._posterior_lower = []
        self._posterior_upper = []
        self.posteriorPredictiveDataChanged.emit()

    # ------------------------------------------------------------------
    # Posterior predictive SLD profile (Phase 2)
    # ------------------------------------------------------------------

    @Property('QVariantList', notify=posteriorPredictiveSldDataChanged)
    def posteriorPredictiveSldZ(self) -> list:
        return self._posterior_sld_z

    @Property('QVariantList', notify=posteriorPredictiveSldDataChanged)
    def posteriorPredictiveSldMedian(self) -> list:
        return self._posterior_sld_median

    @Property('QVariantList', notify=posteriorPredictiveSldDataChanged)
    def posteriorPredictiveSldLower(self) -> list:
        return self._posterior_sld_lower

    @Property('QVariantList', notify=posteriorPredictiveSldDataChanged)
    def posteriorPredictiveSldUpper(self) -> list:
        return self._posterior_sld_upper

    def set_posterior_predictive_sld(self, z, median, lower, upper) -> None:
        """Publish posterior predictive SLD profile curves to QML.

        Unlike reflectivity, SLD data is published without any chart-space
        transform, matching the existing SLD chart series convention.
        """
        z = np.asarray(z, dtype=float)
        median = np.asarray(median, dtype=float)
        lower = np.asarray(lower, dtype=float)
        upper = np.asarray(upper, dtype=float)

        self._posterior_sld_z = z.tolist()
        self._posterior_sld_median = median.tolist()
        self._posterior_sld_lower = lower.tolist()
        self._posterior_sld_upper = upper.tolist()
        self.posteriorPredictiveSldDataChanged.emit()

    def clear_posterior_predictive_sld(self) -> None:
        """Clear the posterior predictive SLD data."""
        self._posterior_sld_z = []
        self._posterior_sld_median = []
        self._posterior_sld_lower = []
        self._posterior_sld_upper = []
        self.posteriorPredictiveSldDataChanged.emit()
