import logging
import math
import time
from pathlib import Path
from typing import List
from typing import Optional

import numpy as np
from easyreflectometry import Project as ProjectLib
from easyreflectometry.analysis import ChainSelection
from easyreflectometry.analysis.chain import OUTLIER_TESTS
from easyreflectometry.data import datasets_of
from easyreflectometry.fitting import MIN_CHAINS
from PySide6.QtCore import Property
from PySide6.QtCore import QCoreApplication
from PySide6.QtCore import QObject
from PySide6.QtCore import Qt
from PySide6.QtCore import QThread
from PySide6.QtCore import QUrl
from PySide6.QtCore import Signal
from PySide6.QtCore import Slot

from .logic.bayesian import VALID_INITIALIZERS
from .logic.bayesian import Bayesian as BayesianLogic
from .logic.calculators import Calculators as CalculatorsLogic
from .logic.experiment_selection import ExperimentSelection
from .logic.experiments import Experiments as ExperimentLogic
from .logic.experiments import ordered_experiments
from .logic.fitting import Fitting as FittingLogic
from .logic.minimizers import Minimizers as MinimizersLogic
from .logic.parameters import Parameters as ParametersLogic
from .workers import FitterWorker

logger = logging.getLogger(__name__)

#: Shown for an experiment that has no model.
NO_MODEL_COLOR = '#A5A5A5'

DEFAULT_PREVIEW_INTERVAL_S = FitterWorker.DEFAULT_PREVIEW_INTERVAL_S

#: Longest wait for a running fit or sampling to stop when the application quits; the
#: wait ends as soon as it has. A stop lands after the current lmfit/DFO evaluation or
#: BUMPS step, but DREAM checks it only once per generation, which evaluates the whole
#: population: 3-4 s for the three-contrast film example, longer for larger models.
QUIT_WAIT_S = 30.0


def _lacks_finite_bounds(param: dict) -> bool:
    """The library's rule for minimizers that need bounds (differential evolution)."""
    return not (math.isfinite(param['min']) and math.isfinite(param['max']))


def _parsed_int(text: str) -> int | str:
    """The integer a field holds, or the text itself for the setting's own check to refuse."""
    try:
        return int(text)
    except ValueError:
        return text


class Analysis(QObject):
    minimizerChanged = Signal()
    # The inequality-constraint notices depend on the selected minimizer *and*
    # on which inequality constraints are enabled; this fires for both events
    # (minimizerChanged is forwarded in __init__, the sample backend's
    # constraintsChanged is forwarded by PyBackend). A dedicated signal keeps
    # constraint edits from re-notifying every minimizer-bound property, which
    # would reset e.g. the minimizer combo box model on every layer change.
    inequalityContextChanged = Signal()
    calculatorChanged = Signal()
    # Emitted with the reason when a calculator cannot be selected.
    calculatorChangeRejected = Signal(str)
    experimentsChanged = Signal()
    parametersChanged = Signal()
    parametersIndexChanged = Signal()
    fittingChanged = Signal()
    # The running operation's progress. Kept apart from fittingChanged, which also
    # notifies the results and the posterior: a progress tick re-reads only these.
    # Every fittingChanged (a lifecycle transition) emits it too.
    fitProgressChanged = Signal()
    fitPreviewIntervalChanged = Signal()
    # The parameters hold a running fit's best point and the worker waits (blocking
    # connection) until the slot emitting this returns. PyBackend redraws the Analysis
    # page from them synchronously: a model read deferred with Qt.callLater would run
    # after the worker resumed, while it writes the parameters again.
    fitPreviewReady = Signal()
    heatmapChanged = Signal()
    fitFailed = Signal(str)  # Emitted with error message when fitting fails
    prefitCheckFailed = Signal(str, str)  # Emitted with (title, message) when a fit is refused before starting
    stopFit = Signal()  # Signal to request fitting stop
    # A good moment for an automatic save, with the reason: just before a fit or a calculator
    # switch rewrites the models, and right after a successful run. Emitted synchronously, so a
    # "before" checkpoint has finished when the action starts. PyBackend connects it to
    # Project.autosave, which decides whether anything is written.
    checkpointRequested = Signal(str)
    # Posterior predictive curves for the charts, as numpy arrays: (q, median, lower, upper) and
    # (z, median, lower, upper). PyBackend connects them to Plotting1d.
    #: (reflectivity bands, profile bands, credible level), see `Plotting1d.set_posterior_bands`.
    posteriorBandsReady = Signal(object, object, float)
    posteriorBandsCleared = Signal()
    #: The posterior in use changed without a run: another view of the chain, or another level.
    posteriorRefreshed = Signal()
    #: Another view of the chain was refused, with the reason.
    posteriorViewRejected = Signal(str)
    bayesianExtendBlockerChanged = Signal()
    bayesianChainsNoteChanged = Signal()
    #: A sampling run ended. Unlike a fit it leaves the project as it was.
    samplingEnded = Signal()

    externalMinimizerChanged = Signal()
    # Tolerance, budget, objective or a method option edited by the user; all
    # are saved with the project.
    externalFitSettingsChanged = Signal()
    externalParametersChanged = Signal()
    externalCalculatorChanged = Signal()
    externalFittingChanged = Signal()
    externalExperimentChanged = Signal()

    def __init__(self, project_lib: ProjectLib, parent=None, selection: ExperimentSelection | None = None):
        super().__init__(parent)
        self._project_lib = project_lib
        self._parameters_logic = ParametersLogic(project_lib)
        self._parameters_logic.set_group_by('type')
        self._fitting_logic = FittingLogic(project_lib)
        self._calculators_logic = CalculatorsLogic(project_lib)
        self._experiments_logic = ExperimentLogic(project_lib)
        self._minimizers_logic = MinimizersLogic(project_lib)
        self._bayesian_logic = BayesianLogic(project_lib)
        self._extend_blocker = self._find_extend_blocker()
        self._sampling_fitter = None  # of the running fresh run, until it has a result
        self._cached_enabled_parameters = None
        self._cached_table_rows = None
        # Thread management for background fitting
        self._fitter_thread = None
        self._fit_preview_interval_s = DEFAULT_PREVIEW_INTERVAL_S
        # Connect stopFit signal to slot
        self.stopFit.connect(self._onStopFit)
        # Start, stop, finish and failure change the progress as well.
        self.fittingChanged.connect(self.fitProgressChanged)
        # A minimizer switch changes the inequality-constraint notices.
        self.minimizerChanged.connect(self.inequalityContextChanged)
        for signal in (self.fittingChanged, self.parametersChanged, self.experimentsChanged, self.calculatorChanged):
            signal.connect(self._update_extend_blocker)
        for signal in (self.minimizerChanged, self.parametersChanged, self.experimentsChanged):
            signal.connect(self.bayesianChainsNoteChanged)
        # The selected experiments, shared with Plotting1d.
        self._selection = selection if selection is not None else ExperimentSelection()
        # Every experiment by default: all the data on the charts
        self._selection.select_all(len(self._experiments_logic.available()))
        # A running worker must stop before the app destroys it, or Qt aborts.
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._stop_workers_for_quit)

    ########################
    ## Fitting
    @Property(str, notify=fittingChanged)
    def fittingStatus(self) -> str:
        return self._fitting_logic.status

    @Property(bool, notify=fittingChanged)
    def fittingRunning(self) -> bool:
        return self._fitting_logic.running

    @Property(bool, notify=fittingChanged)
    def isFitFinished(self) -> bool:
        return self._fitting_logic.fit_finished

    @Property(bool, notify=fittingChanged)
    def showFitResultsDialog(self) -> bool:
        return self._fitting_logic.show_results_dialog

    @Slot(bool)
    def setShowFitResultsDialog(self, value: bool) -> None:
        self._fitting_logic.show_results_dialog = value
        self.fittingChanged.emit()

    @Property(bool, notify=fittingChanged)
    def fitSuccess(self) -> bool:
        return self._fitting_logic.fit_success

    @Property(bool, notify=fittingChanged)
    def fitCancelled(self) -> bool:
        """The last run ended because the user cancelled it (until the next one starts)."""
        return self._fitting_logic.fit_cancelled

    @Property(str, notify=fittingChanged)
    def fitErrorMessage(self) -> str:
        return self._fitting_logic.fit_error_message

    @Property(int, notify=fittingChanged)
    def fitNumRefinedParams(self) -> int:
        return self._fitting_logic.fit_n_pars

    @Property(float, notify=fittingChanged)
    def fitChi2(self) -> float:
        return self._fitting_logic.fit_chi2

    @Property('QVariantMap', notify=fitProgressChanged)
    def fitProgress(self) -> dict:
        """The running operation's progress (phase, fraction, count, ...), see ``Fitting.progress_snapshot``."""
        return self._fitting_logic.progress_snapshot()

    @Property(int, notify=fitPreviewIntervalChanged)
    def fitPreviewInterval(self) -> int:
        """Shortest time (whole seconds) between two redraws of the curves during a fit; 0: no preview."""
        return self._fit_preview_interval_s

    # A float slot, so that QML's 2.5 arrives as 2.5 and is rejected instead of truncated.
    @Slot(float)
    def setFitPreviewInterval(self, value: float) -> None:
        """Set the preview interval of the next fit, in whole seconds.

        Anything but a non-negative whole number is ignored: each preview pauses the
        fit for a full redraw, so a fraction of a second would slow it down too much.
        """
        if float(value).is_integer() and value >= 0 and value != self._fit_preview_interval_s:
            self._fit_preview_interval_s = int(value)
        # Also on a rejected value, so the field shows the stored one again.
        self.fitPreviewIntervalChanged.emit()

    @Slot()
    def resetFitPreviewInterval(self) -> None:
        self.setFitPreviewInterval(DEFAULT_PREVIEW_INTERVAL_S)

    @Property(bool, notify=fittingChanged)
    def fitCancelPending(self) -> bool:
        """A cancelled fit's best point is in the parameters; QML asks to keep or revert it."""
        return self._fitting_logic.fit_cancel_pending

    @Property('QVariantMap', notify=fittingChanged)
    def fitCancelledAt(self) -> dict:
        """``reducedChi2``, ``count`` and ``unit`` of the cancelled fit asked about or kept; {} otherwise."""
        return self._fitting_logic.fit_cancelled_at

    @Slot()
    def keepCancelledFit(self) -> None:
        self._fitting_logic.keep_cancelled_fit()
        self._on_cancelled_fit_resolved()

    @Slot()
    def revertCancelledFit(self) -> None:
        self._fitting_logic.revert_cancelled_fit()
        self._on_cancelled_fit_resolved()

    def _on_cancelled_fit_resolved(self) -> None:
        self.fittingChanged.emit()
        self._clearCacheAndEmitParametersChanged()
        self.externalFittingChanged.emit()

    @Property('QVariantMap', notify=fittingChanged)
    def fitResults(self) -> dict:
        """Return fit results as a dict for QML consumption."""
        return {
            'success': self._fitting_logic.fit_success,
            'nvarys': self._fitting_logic.fit_n_pars,
            'chi2': self._fitting_logic.fit_chi2,
            'classicalChi2': self._fitting_logic.fit_classical_reduced_chi2,
            'evaluations': self._fitting_logic.fit_evaluations,
            'message': self._fitting_logic.fit_message,
            'notes': self._fitting_logic.fit_notes,
            # One row per fitted dataset (or spin channel), from the project's run record
            'datasets': self._fitting_logic.fit_dataset_rows,
        }

    # ------------------------------------------------------------------
    # Bayesian sampling properties
    # ------------------------------------------------------------------

    @Property(bool, notify=minimizerChanged)
    def isBayesianSelected(self) -> bool:
        return self._minimizers_logic.is_bayesian_selected()

    # ------------------------------------------------------------------
    # Inequality constraints (BUMPS-only fit penalties)
    # ------------------------------------------------------------------

    @Property(bool, notify=inequalityContextChanged)
    def minimizerSupportsInequalities(self) -> bool:
        """True when the selected engine (or Bayesian sampling) enforces inequality constraints."""
        return self._minimizers_logic.supports_inequalities()

    @Property(str, notify=inequalityContextChanged)
    def inequalityConstraintsWarning(self) -> str:
        """Notice shown next to the minimizer / constraints when inequalities are active."""
        return self._fitting_logic.inequality_constraints_warning(self._minimizers_logic)

    @Property(bool, notify=fittingChanged)
    def fitInfeasible(self) -> bool:
        """Whether the last progress report came from the BUMPS penalty plateau."""
        return self._fitting_logic.fit_infeasible

    # ------------------------------------------------------------------
    # Bayesian sampling parameter properties
    # ------------------------------------------------------------------

    @Property(int, notify=minimizerChanged)
    def bayesianSamples(self) -> int:
        return self._bayesian_logic.samples

    def _set_bayesian_attr(self, attr: str, value) -> bool:
        """Assign a Bayesian setting, tolerating invalid input; whether it changed.

        The ``Bayesian`` setters raise ``ValueError`` on invalid values. Letting
        that propagate out of a Qt slot prints a stderr traceback and leaves the
        UI without feedback. Instead we log the rejection and always re-emit
        ``minimizerChanged`` so QML re-reads the property and the input reverts
        to the last valid value.
        """
        before = getattr(self._bayesian_logic, attr)
        try:
            setattr(self._bayesian_logic, attr, value)
        except ValueError as exc:
            logger.warning('Rejected invalid Bayesian %s value %r: %s', attr, value, exc)
        self.minimizerChanged.emit()
        changed = getattr(self._bayesian_logic, attr) != before
        if changed:
            self.externalFitSettingsChanged.emit()
        return changed

    @Slot(int)
    def setBayesianSamples(self, value: int) -> None:
        self._set_bayesian_attr('samples', value)

    @Property(int, notify=minimizerChanged)
    def bayesianBurnIn(self) -> int:
        return self._bayesian_logic.burn

    @Slot(int)
    def setBayesianBurnIn(self, value: int) -> None:
        self._set_bayesian_attr('burn', value)

    @Property(int, notify=minimizerChanged)
    def bayesianPopulation(self) -> int:
        return self._bayesian_logic.population

    @Slot(int)
    def setBayesianPopulation(self, value: int) -> None:
        self._set_bayesian_attr('population', value)

    @Property(int, notify=minimizerChanged)
    def bayesianThinning(self) -> int:
        return self._bayesian_logic.thin

    @Slot(int)
    def setBayesianThinning(self, value: int) -> None:
        self._set_bayesian_attr('thin', value)

    @Property(str, notify=minimizerChanged)
    def bayesianInitializer(self) -> str:
        return self._bayesian_logic.initializer

    @Slot(str)
    def setBayesianInitializer(self, value: str) -> None:
        self._set_bayesian_attr('initializer', value)

    @Property('QVariantList', notify=minimizerChanged)
    def bayesianInitializerOptions(self) -> list:
        return list(VALID_INITIALIZERS)

    # 'QVariant': None (a new seed for every run) must reach QML as undefined.
    @Property('QVariant', notify=minimizerChanged)
    def bayesianSeed(self) -> int | None:
        return self._bayesian_logic.seed

    @Slot(str)
    def setBayesianSeed(self, text: str) -> None:
        """Set the seed from the field's text; empty: a new seed for every run."""
        text = text.strip()
        self._set_bayesian_attr('seed', _parsed_int(text) if text else None)

    @Property(str, notify=bayesianChainsNoteChanged)
    def bayesianChainsNote(self) -> str:
        """What Population and Samples amount to for the experiments included in the fit."""
        n_parameters = len(self._project_lib.fit_parameters())
        if not n_parameters:
            return 'No free parameters'
        n_chains = self._bayesian_logic.population * n_parameters
        if n_chains < MIN_CHAINS:
            return f'{n_chains} chains: DREAM needs at least {MIN_CHAINS}'
        return f'{n_chains} chains, {math.ceil(self._bayesian_logic.samples / n_chains)} generations each'

    @Property(float, notify=minimizerChanged)
    def bayesianCredibleLevel(self) -> float:
        """The credible level in percent, as shown (0.57 * 100 is 56.99999999999999)."""
        return round(100 * self._bayesian_logic.credible_level, 6)

    @Slot(float)
    def setBayesianCredibleLevel(self, percent: float) -> None:
        """Change the width of every interval and band; the model is not evaluated again."""
        if self._fitting_logic.running:
            return
        if self._set_bayesian_attr('credible_level', percent / 100) and self._bayesian_logic.has_result:
            self._refresh_posterior(evaluate=False)

    @Property(bool, notify=fittingChanged)
    def bayesianResultAvailable(self) -> bool:
        return self._bayesian_logic.has_result

    @Property(bool, notify=fittingChanged)
    def bayesianLastRunStopped(self) -> bool:
        """Whether the draws shown end with an extension the user stopped."""
        return self._bayesian_logic.last_stopped

    @Property(str, notify=bayesianExtendBlockerChanged)
    def bayesianExtendBlocker(self) -> str:
        """Why the chain can be neither continued nor viewed differently; '' when it can."""
        return self._extend_blocker

    @Property('QVariantList', constant=True)
    def bayesianOutlierTests(self) -> list:
        return list(OUTLIER_TESTS)

    @Property('QVariantMap', notify=fittingChanged)
    def bayesianPosteriorView(self) -> dict:
        """Which of the stored draws are in use; {} without a run."""
        run = self._project_lib.last_sample
        if run is None:
            return {}
        return {
            'discard': run.discard,
            'discardIsAutomatic': run.discard_is_automatic,
            'thin': run.view_thin,
            'outliers': run.outliers,
            'storedGenerations': run.stored_generations,
        }

    # 'QVariant', not 'QVariantMap': None must reach QML as undefined.
    @Property('QVariant', notify=fittingChanged)
    def bayesianPosterior(self) -> dict | None:
        p = self._bayesian_logic.posterior
        if p is None:
            return None
        return {
            'paramNames': self._bayesian_display_name_list(),
            'nDraws': len(p.draws),
        }

    @Property('QVariantList', notify=fittingChanged)
    def bayesianMarginals(self) -> list:
        if not self._bayesian_logic.has_result:
            return []

        p = self._bayesian_logic.posterior
        display_names = self._bayesian_display_name_list()
        tail = (1 - self._bayesian_logic.credible_level) / 2
        out = []
        for k, name in enumerate(display_names):
            col = p.draws[:, k]
            counts, edges = np.histogram(col, bins=40, density=True)
            centers = 0.5 * (edges[:-1] + edges[1:])
            out.append(
                dict(
                    name=name,
                    mean=float(col.mean()),
                    std=float(col.std()),
                    ci_low=float(np.quantile(col, tail)),
                    ci_high=float(np.quantile(col, 1 - tail)),
                    binCenters=centers.tolist(),
                    counts=counts.tolist(),
                )
            )
        return out

    # Phase 2: corner/trace plot PNGs, diagnostics, heatmap

    def _bayesian_display_names(self) -> dict[str, str]:
        """Build mapping from unique_name to human-readable display name.

        Uses the unfiltered parameter list (``all_parameters()``) so that every
        sampled parameter can be resolved, independent of the current table
        filter state.
        """
        mapping: dict[str, str] = {}
        try:
            for p in self._parameters_logic.all_parameters():
                unique = p.get('unique_name', '')
                display = p.get('name', unique)
                if unique:
                    mapping[unique] = display
        except Exception:
            logger.exception('Failed to build Bayesian parameter display-name mapping')
        return mapping

    def _bayesian_display_name_list(self) -> list[str]:
        """Return the posterior parameter names translated to display names."""
        posterior = self._bayesian_logic.posterior
        if posterior is None:
            return []
        mapping = self._bayesian_display_names()
        result: list[str] = []
        for name in posterior.param_names:
            result.append(mapping.get(name) or name)
        return result

    @Property(str, notify=fittingChanged)
    def bayesianCornerPlotUrl(self) -> str:
        """File URL of the corner plot HTML, or ''; rendered when sampling finishes, never on read."""
        return self._bayesian_logic.corner_plot_url

    @Property(str, notify=fittingChanged)
    def bayesianTracePlotUrl(self) -> str:
        """File URL of the trace plot HTML, or ''; rendered when sampling finishes, never on read."""
        return self._bayesian_logic.trace_plot_url

    @Property(str, notify=fittingChanged)
    def bayesianDistributionPlotUrl(self) -> str:
        """File URL of the distribution plot HTML, or ''; rendered when sampling finishes, never on read."""
        return self._bayesian_logic.distribution_plot_url

    @Property('QVariantMap', notify=fittingChanged)
    def bayesianDiagnostics(self) -> dict:
        """The run and its convergence, from the library's record of it; {} without one.

        ``run`` (settings, seed, counts), ``extensions`` and ``messages`` (lines of text),
        ``parameters`` (the statistics and status of each) and ``thresholds``.
        """
        return self._bayesian_logic.diagnostics

    @Property('QVariantList', notify=fittingChanged)
    def bayesianParamNames(self) -> list:
        """Return parameter names for heatmap axis dropdowns (display names)."""
        return self._bayesian_display_name_list()

    # 'QVariant', not 'QVariantMap': None must reach QML as undefined.
    @Property('QVariant', notify=heatmapChanged)
    def bayesianHeatmapData(self) -> dict | None:
        """Return 2D histogram data for the heatmap view."""
        return self._bayesian_logic.heatmap_data

    @Property(str, notify=heatmapChanged)
    def bayesianHeatmapPlotUrl(self) -> str:
        """Return a file URL for the rendered 2D heatmap PNG, or empty string."""
        return self._bayesian_logic.heatmap_plot_url

    @Slot(int, int)
    def computeBayesianHeatmap(self, paramX: int, paramY: int) -> None:
        """Compute 2D histogram for the selected parameter pair."""
        posterior = self._bayesian_logic.posterior
        if posterior is None:
            return
        draws = posterior.draws
        x = draws[:, paramX]
        y = draws[:, paramY]
        display_names = self._bayesian_display_name_list()
        H, xedges, yedges = np.histogram2d(x, y, bins=50, density=True)
        self._bayesian_logic.heatmap_data = {
            'xLabel': display_names[paramX] if paramX < len(display_names) else posterior.param_names[paramX],
            'yLabel': display_names[paramY] if paramY < len(display_names) else posterior.param_names[paramY],
            'xCenters': (0.5 * (xedges[:-1] + xedges[1:])).tolist(),
            'yCenters': (0.5 * (yedges[:-1] + yedges[1:])).tolist(),
            'zValues': H.T.tolist(),
        }
        self._render_heatmap_plot(paramX, paramY)
        self.heatmapChanged.emit()

    # ------------------------------------------------------------------
    # Fitting start / stop (classical + Bayesian dispatch)
    # ------------------------------------------------------------------

    @Slot()
    def fittingStartStop(self) -> None:
        # If already running, stop the fit
        if self._fitting_logic.running:
            self.stopFit.emit()
            return

        # Make sure we can run the fitting; QML shows the reason to the user
        errors = self._prefit_errors()
        if errors:
            self.prefitCheckFailed.emit('Invalid Parameter Bounds', '\n\n'.join(errors))
            return

        # The fit overwrites the parameter values: put the starting point on disk first.
        self.checkpointRequested.emit('before a fit')

        # Use threaded fitting for non-blocking UI
        self._start_threaded_fit()

    def _start_threaded_fit(self) -> None:
        """Start fitting in a background thread, dispatching to sampling when Bayesian is selected."""
        if self._minimizers_logic.is_bayesian_selected():
            self._start_threaded_sample()
            return

        # Classical fitting path
        # Discard any previous Bayesian posterior so the results dialog and the
        # posterior-predictive chart overlays reflect this fit, not a stale run.
        self._clear_bayesian_results()
        # Reset flags and prepare for fit using proper encapsulation
        self._fitting_logic.reset_stop_flag()
        self._fitting_logic.prepare_for_threaded_fit()
        self.fittingChanged.emit()

        # Prepare the run over all experiments, from a snapshot of the fit settings
        prepared = self._fitting_logic.prepare_threaded_fit(self._minimizers_logic)

        if prepared is None:
            # Error already set in fitting logic
            self.fittingChanged.emit()
            if self._fitting_logic.fit_error_message:
                self.fitFailed.emit(self._fitting_logic.fit_error_message)
            return

        # Create and configure worker. The inequality constraints are snapshotted
        # here so edits made while the fit runs cannot change what it enforces.
        self._fitter_thread = FitterWorker(
            fitter=prepared.core_fitter,
            method_name='fit',
            args=(prepared.x, prepared.y),
            kwargs={'weights': prepared.weights, **prepared.call_kwargs(**self._constraints_kwargs())},
            parent=self,
            preview_interval_s=self._fit_preview_interval_s,
        )
        self._fitter_thread.finished.connect(self._on_fit_finished)
        self._fitter_thread.failed.connect(self._on_fit_failed)
        self._fitter_thread.progressDetail.connect(self._on_fit_progress)
        # Blocking: the worker waits between evaluations until the preview is drawn,
        # so nothing writes the parameters while the GUI reads the model.
        self._fitter_thread.previewRequested.connect(self._on_fit_preview, Qt.BlockingQueuedConnection)
        self._fitter_thread.finished.connect(self._fitter_thread.deleteLater)
        self._fitter_thread.failed.connect(self._fitter_thread.deleteLater)
        self._fitter_thread.start()

    def _constraints_kwargs(self) -> dict:
        """``{'constraints_factory': ...}`` for the worker when inequality constraints are active, else ``{}``.

        The factory is built *now* (a snapshot of the enabled constraints) so
        that edits made while the fit runs cannot change what it enforces.
        """
        factory = self._fitting_logic.snapshot_constraints_factory()
        return {'constraints_factory': factory} if factory is not None else {}

    def _is_stale_worker_signal(self) -> bool:
        """Return True when a worker signal comes from a superseded worker.

        A cancelled run's thread outlives the cancellation until the engine
        finishes its current evaluation or step; its late signals must not
        clobber the state of a newer run. Signals from the current worker — and
        direct calls, where ``sender()`` is None — are processed normally.
        """
        sender = self.sender()
        if sender is not None and sender is not self._fitter_thread:
            logger.info('Ignoring signal from a superseded fit worker')
            return True
        return False

    @Slot(dict)
    def _on_fit_progress(self, payload: dict) -> None:
        """Handle in-flight progress payloads emitted from the worker thread."""
        if self._is_stale_worker_signal():
            return
        if payload.get('sampling'):
            self._fitting_logic.on_sample_progress(payload)
        else:
            self._fitting_logic.on_fit_progress(payload)
        # Progress only: neither fittingChanged (results, posterior) nor
        # externalFittingChanged (plot refresh).
        self.fitProgressChanged.emit()

    @Slot(dict)
    def _on_fit_preview(self, values: dict) -> None:
        """Draw the running fit's best point. The worker waits until this returns
        (blocking connection), and its next evaluation overwrites the values again."""
        if self._is_stale_worker_signal():
            return
        try:
            self._fitting_logic.apply_parameter_values(values)
            self.fitPreviewReady.emit()
        except Exception:
            # The fit must go on whatever the preview does.
            logger.exception('Fit preview failed')

    @Slot(list)
    def _on_fit_finished(self, results: list) -> None:
        """Handle successful completion of threaded fit."""
        if self._is_stale_worker_signal():
            return
        self._fitting_logic.on_fit_finished(results)
        # The worker executed a prepared run: record it on the project, whose run
        # record the results dialog and the summary read.
        try:
            self._fitting_logic.record_on_project(self._fitting_logic.last_fit_results)
        except Exception:
            logger.exception('Failed to record the fit on the project')
        self._fitter_thread = None
        self.fittingChanged.emit()
        self._clearCacheAndEmitParametersChanged()
        self.externalFittingChanged.emit()
        # After externalFittingChanged, which marks the project dirty. A fit that ran to the end
        # without converging still rewrote the parameters, but is not a result worth keeping
        # unasked.
        if self._fitting_logic.fit_success:
            self.checkpointRequested.emit('after a successful fit')

    @Slot(str)
    def _on_fit_failed(self, error_message: str) -> None:
        """Handle failed threaded fit."""
        if self._is_stale_worker_signal():
            return
        is_user_cancel = self._fitting_logic.fit_cancelled and 'cancel' in error_message.lower()
        # Not recorded on the project here: a failure leaves the record describing the last
        # completed fit; a cancelled one is recorded if the user keeps it (keepCancelledFit).
        if is_user_cancel:
            error_message = 'Fitting cancelled by user'
            # The worker has finished, so its best point can be put in the parameters.
            # None for a sampling worker, and when called with no worker.
            best = getattr(self._fitter_thread, 'best_progress', None)
            self._fitting_logic.on_fit_cancelled(error_message, best)
        else:
            self._fitting_logic.on_fit_failed(error_message)
        self._fitter_thread = None
        self.fittingChanged.emit()
        self._clearCacheAndEmitParametersChanged()
        if self._fitting_logic.is_sampling:
            self.samplingEnded.emit()
        else:
            self.externalFittingChanged.emit()
        if not is_user_cancel:
            self.fitFailed.emit(error_message)

    @Slot()
    def _onStopFit(self) -> None:
        """Request the running fit or sampling to stop.

        The parameters are not refreshed here: the worker may still be writing
        them until it exits, and its exit handlers emit externalFittingChanged.
        """
        self._fitting_logic.stop_fit()
        if self._fitter_thread is not None:
            self._fitter_thread.stop()
        self.fittingChanged.emit()

    @Slot()
    def _stop_workers_for_quit(self) -> None:
        """Stop every running fit or sampling and wait for its thread before Qt tears down.

        Called on ``aboutToQuit``: the event loop has stopped.
        Besides the current, a cancelled worker can still be finishing its last
        evaluation. Each worker is detached so its preview, finished and failed signals
        are stale and return immediately.
        """
        workers = [worker for worker in self.findChildren(QThread) if worker.isRunning()]
        if not workers:
            return
        self._fitter_thread = None
        self._fitting_logic.stop_fit()
        for worker in workers:
            for signal in (worker.finished, worker.failed):
                try:
                    signal.disconnect(worker.deleteLater)
                except (RuntimeError, TypeError):
                    pass
            worker.stop()
        deadline = time.monotonic() + QUIT_WAIT_S
        for worker in workers:
            while not worker.wait(50):  # ms
                QCoreApplication.processEvents()
                if time.monotonic() > deadline:
                    logger.warning('A fit was still running %.0f s after quitting', QUIT_WAIT_S)
                    return

    # ------------------------------------------------------------------
    # Bayesian sampling dispatch and result handling
    # ------------------------------------------------------------------

    def _clear_bayesian_results(self) -> None:
        """Discard the stored posterior, rendered assets and chart overlays.

        Without this, a previous run's posterior keeps the "Bayesian Sampling
        Results" dialog branch, the credible-interval chart overlays and the
        posterior tab alive after the model, minimizer or project has changed.
        """
        had_result = self._bayesian_logic.has_result
        self._bayesian_logic.clear()
        self._project_lib.clear_last_sample()
        self.posteriorBandsCleared.emit()
        if had_result:
            self.fittingChanged.emit()
            self.heatmapChanged.emit()

    @Slot()
    def clearBayesianResults(self) -> None:
        """Public entry point for discarding Bayesian results.

        Connected by PyBackend to project create/load/reset signals so results
        from one project can never be displayed against another.
        """
        self._clear_bayesian_results()

    def _start_threaded_sample(self) -> None:
        """Start Bayesian MCMC sampling in a background thread."""
        # A fresh run invalidates the previous posterior immediately; if the
        # run fails, the UI must not keep presenting the old result as current.
        self._clear_bayesian_results()
        self._fitting_logic.prepare_for_threaded_sample(self._bayesian_logic.burn)
        self.fittingChanged.emit()

        multi_fitter = self._fitting_logic.prepare_threaded_sample(self._minimizers_logic)

        if multi_fitter is None:
            self.fittingChanged.emit()
            if self._fitting_logic.fit_error_message:
                self.fitFailed.emit(self._fitting_logic.fit_error_message)
            return

        self._sampling_fitter = multi_fitter
        # No settings here: the fitter carries a snapshot of the project's. No DataGroup
        # either: it samples the experiments it was prepared for.
        self._start_sampling_worker(multi_fitter, 'mcmc_sample', (), self._constraints_kwargs())

    def _start_sampling_worker(self, fitter, method_name: str, args: tuple, kwargs: dict) -> None:
        self._fitter_thread = FitterWorker(
            fitter=fitter,  # the high-level reflectometry MultiFitter
            method_name=method_name,
            args=args,
            kwargs=kwargs,
            parent=self,
        )
        self._fitter_thread.finished.connect(self._on_sample_finished)
        self._fitter_thread.failed.connect(self._on_fit_failed)
        self._fitter_thread.progressDetail.connect(self._on_fit_progress)
        self._fitter_thread.finished.connect(self._fitter_thread.deleteLater)
        self._fitter_thread.failed.connect(self._fitter_thread.deleteLater)
        self._fitter_thread.start()

    @Slot(int)
    def continueSampling(self, additional: int) -> None:
        """Add `additional` samples to the chain, keeping the results shown until they are there."""
        if self._fitting_logic.running:
            return
        reason = 'Additional samples must be at least 1.' if additional < 1 else self._extend_blocker
        if reason:
            self.prefitCheckFailed.emit('Cannot Continue Sampling', reason)
            return
        self._fitting_logic.prepare_for_threaded_sample(0)
        # Before the worker starts: this locks the controls and tells the charts a run is active.
        self.fittingChanged.emit()
        self._start_sampling_worker(self._bayesian_logic.fitter, 'mcmc_extend', (additional,), {})

    @Slot(str, int, str)
    def applyPosteriorView(self, discard: str, thin: int, outliers: str) -> None:
        """Use other draws of the stored chain; an empty `discard` leaves it to BUMPS."""
        if self._fitting_logic.running:
            return
        if self._extend_blocker:
            self.posteriorViewRejected.emit(self._extend_blocker)
            return
        discard = discard.strip()
        try:
            if discard and not discard.isdecimal():
                raise ValueError(f'The generations to discard must be a whole number, got {discard!r}.')
            selection = ChainSelection(int(discard) if discard else None, thin, outliers)
            self._bayesian_logic.fitter.select_posterior(selection)
        except ValueError as error:
            self.posteriorViewRejected.emit(str(error))
            return
        self._refresh_posterior(evaluate=True)

    @Slot(list)
    def _on_sample_finished(self, results: list) -> None:
        """Handle the end of a sampling run or of an extension, also one the user stopped."""
        if self._is_stale_worker_signal():
            return
        result = results[0] if results else None
        if not isinstance(result, dict) or 'posterior' not in result:
            # A malformed worker result is a failed run, not a finished one with no posterior.
            logger.error('Bayesian sampling returned no usable posterior: %r', results)
            self._on_fit_failed('Bayesian sampling returned no posterior')
            return
        if self._sampling_fitter is not None:
            self._bayesian_logic.fitter, self._sampling_fitter = self._sampling_fitter, None
        self._bayesian_logic.last_stopped = result['stopped']
        self._fitting_logic.on_sample_finished()
        self._fitter_thread = None
        self._refresh_posterior(evaluate=True)
        self.samplingEnded.emit()

    def _find_extend_blocker(self) -> str:
        fitter = self._bayesian_logic.fitter
        if fitter is None:
            return 'No chain to extend.'
        loaded = [dataset for experiment in ordered_experiments(self._project_lib) for dataset in datasets_of(experiment)]
        if not all(any(dataset is known for known in loaded) for dataset in fitter.fit_datasets):
            return 'A sampled experiment was removed.'
        return fitter.extend_blocker()

    @Slot()
    def _update_extend_blocker(self) -> None:
        """Follow an edit of the model: the draws, and the bands made of them, may no longer belong to it."""
        if self._fitting_logic.running:
            return  # the worker is writing the parameters this compares
        blocker = self._find_extend_blocker()
        if blocker == self._extend_blocker:
            return
        self._extend_blocker = blocker
        self.bayesianExtendBlockerChanged.emit()
        if self._bayesian_logic.has_result:
            self._publish_bands()

    def _publish_bands(self) -> None:
        """Hand the bands to the charts; none while the model is not the one that was sampled."""
        logic = self._bayesian_logic
        current = not self._extend_blocker
        self.posteriorBandsReady.emit(
            logic.reflectivity if current else [], logic.profiles if current else [], logic.credible_level
        )

    def report_bands(self) -> dict:
        """The reflectivity bands for the report, as the library's ``Summary.bands`` takes them."""
        if self._extend_blocker:
            return {}
        bands = {}
        for experiment, channel, samples in self._bayesian_logic.reflectivity:
            key = next((key for key, known in self._project_lib.experiments.items() if known is experiment), None)
            _median, lower, upper = samples.band(self._bayesian_logic.credible_level)
            bands[(key, channel or None)] = (samples.x, lower, upper)
        return bands

    def _refresh_posterior(self, evaluate: bool) -> None:
        """Bring everything shown in line with the draws in use and the credible level.

        :param evaluate: Whether the draws changed, so that the model must be evaluated for the bands.
        """
        logic = self._bayesian_logic
        steps = [self._record_sampling, self._render_corner_plot, self._render_trace_plot, self._render_distribution_plot]
        if evaluate:
            # Emptied first: a failure must not leave bands of the previous draws.
            logic.reflectivity, logic.profiles, logic.missing_bands = [], [], []
            steps = [self._calculate_reflectivity_bands, self._calculate_profile_bands, *steps]
        logic.posterior = logic.fitter.select_posterior()
        # Each step runs on its own, so one failing does not skip the others.
        for step in steps:
            try:
                step()
            except Exception:
                logger.exception('Bayesian post-processing step %s failed', getattr(step, '__name__', step))
        logic.clear_heatmap()
        # Before the bands are published: they are held back while there is a blocker.
        self._extend_blocker = self._find_extend_blocker()
        self.bayesianExtendBlockerChanged.emit()
        self._publish_bands()
        self.fittingChanged.emit()
        self.heatmapChanged.emit()
        self.posteriorRefreshed.emit()

    def _calculate_reflectivity_bands(self) -> None:
        logic = self._bayesian_logic
        owners = {
            id(dataset): experiment
            for experiment in ordered_experiments(self._project_lib)
            for dataset in datasets_of(experiment)
        }
        fitter = logic.fitter
        for dataset, channel, samples in zip(fitter.fit_datasets, fitter.fit_channels, fitter.predictive_reflectivity()):
            experiment = owners[id(dataset)]
            name = '' if channel is None else channel.value
            if samples is None:
                logic.missing_bands.append(f'{experiment.name} ({name})' if name else experiment.name)
            else:
                logic.reflectivity.append((experiment, name, samples))

    def _calculate_profile_bands(self) -> None:
        from easyreflectometry.analysis import predictive_magnetic_sld
        from easyreflectometry.analysis import predictive_sld
        from easyreflectometry.analysis import predictive_volume_fraction

        logic = self._bayesian_logic
        draws, parameters = logic.posterior.draws, logic.fitter.sampled_parameters()

        def sld(model) -> list[tuple]:
            if model.has_magnetism:
                try:
                    return [(kind, '', band) for kind, band in predictive_magnetic_sld(draws, parameters, model).items()]
                except Exception:
                    logger.exception('No magnetic SLD band for %s', model.name)
            return [('sld', '', predictive_sld(draws, parameters, model))]

        def volume_fraction(model) -> list[tuple]:
            bands = predictive_volume_fraction(draws, parameters, model)
            return [('volume_fraction', key, band) for key, band in bands.items()]

        for model in logic.fitter.sampled_models():
            for what, calculate in (('SLD', sld), ('volume fraction', volume_fraction)):
                try:
                    logic.profiles.extend((model, *entry) for entry in calculate(model))
                except Exception:
                    logger.exception('No %s band for %s', what, model.name)
                    logic.missing_bands.append(f'the {what} of {model.name}')

    def _record_sampling(self) -> None:
        """Record the run on the project, where the report finds it, and read its diagnostics back."""
        self._bayesian_logic.diagnostics = {}
        try:
            run = self._project_lib.record_sample(self._bayesian_logic.fitter)
        except Exception:
            self._project_lib.clear_last_sample()
            raise
        names = self._bayesian_display_names()
        diagnostics = run.diagnostics
        self._bayesian_logic.diagnostics = {
            'run': {
                'status': run.status,
                'seed': run.settings['seed'],
                'samples': run.settings['samples'],
                'burnIn': run.settings['burn'],
                'thin': run.thinning,
                'population': run.settings['population'],
                'chains': run.n_chains,
                'droppedChains': run.dropped_chains,
                'storedGenerations': run.stored_generations,
                'discarded': f'{run.discard} (auto)' if run.discard_is_automatic else str(run.discard),
                'nDraws': run.n_draws,
                'nParams': run.n_parameters,
                'acceptanceRate': '—' if run.acceptance_rate is None else f'{100 * run.acceptance_rate:.1f}%',
            },
            'extensions': [
                f'{extension["requested"]} samples, {extension["generations"]} generations, seed {extension["seed"]}'
                + (', stopped' if extension['stopped'] else '')
                for extension in run.extensions
            ],
            'parameters': [
                {**parameter, 'name': names.get(parameter['name']) or parameter['name']}
                for parameter in diagnostics['parameters']
            ],
            'thresholds': diagnostics['thresholds'],
            'messages': [
                *diagnostics['messages'],
                *(f'No band could be calculated for {name}.' for name in self._bayesian_logic.missing_bands),
            ],
        }

    def _plot_file_path(self, stem: str, ext: str = 'png'):
        """Return a stable temporary file path for a rendered Bayesian plot."""
        import tempfile

        out_dir = Path(tempfile.gettempdir()) / 'EasyReflectometryApp' / 'bayesian'
        out_dir.mkdir(parents=True, exist_ok=True)
        return out_dir / f'{stem}.{ext}'

    def _plot_file_url(self, stem: str) -> str:
        """Return a stable temporary file URL for a rendered Bayesian plot."""
        return self._plot_file_path(stem).as_uri()

    def _render_corner_plot(self) -> None:
        """Render corner plot to interactive HTML and expose it as a file URL."""
        posterior = self._bayesian_logic.posterior
        if posterior is None:
            self._bayesian_logic.corner_plot_url = ''
            return
        try:
            from easyreflectometry.analysis.bayesian import plot_corner

            display_names = self._bayesian_display_name_list()
            fig = plot_corner(posterior.draws, display_names)
            if fig is None:
                self._bayesian_logic.corner_plot_url = ''
                logger.info('Plotly unavailable — corner plot not rendered')
                return

            html = fig.to_html(
                include_plotlyjs=True,
                full_html=True,
                config={'responsive': True},
            )
            path = self._plot_file_path('corner', 'html')
            path.write_text(html, encoding='utf-8')
            self._bayesian_logic.corner_plot_url = path.as_uri() + f'?t={time.time_ns()}'
        except ImportError:
            self._bayesian_logic.corner_plot_url = ''
            logger.info('Plotly not installed — corner plot unavailable')
        except Exception:
            self._bayesian_logic.corner_plot_url = ''
            logger.exception('Failed to render corner plot')

    def _render_distribution_plot(self) -> None:
        """Render marginal distribution plot to interactive HTML and expose it as a file URL."""
        posterior = self._bayesian_logic.posterior
        if posterior is None:
            self._bayesian_logic.distribution_plot_url = ''
            return
        try:
            from easyreflectometry.analysis.bayesian import plot_distribution

            display_names = self._bayesian_display_name_list()
            fig = plot_distribution(
                posterior.draws, display_names, return_figure=True, credible_level=self._bayesian_logic.credible_level
            )
            if fig is None:
                self._bayesian_logic.distribution_plot_url = ''
                logger.info('Plotly unavailable — distribution plot not rendered')
                return

            html = fig.to_html(
                include_plotlyjs=True,
                full_html=True,
                config={'responsive': True},
            )
            path = self._plot_file_path('distribution', 'html')
            path.write_text(html, encoding='utf-8')
            self._bayesian_logic.distribution_plot_url = path.as_uri() + f'?t={time.time_ns()}'
        except ImportError:
            self._bayesian_logic.distribution_plot_url = ''
            logger.info('Plotly not installed — distribution plot unavailable')
        except Exception:
            self._bayesian_logic.distribution_plot_url = ''
            logger.exception('Failed to render distribution plot')

    def _render_trace_plot(self) -> None:
        """Render MCMC trace plot to interactive HTML and expose it as a file URL."""
        posterior = self._bayesian_logic.posterior
        if posterior is None:
            self._bayesian_logic.trace_plot_url = ''
            return
        try:
            from easyreflectometry.analysis.bayesian import plot_trace

            stored = self._bayesian_logic.fitter.stored_chain()
            fig = plot_trace(
                stored.chains,
                self._bayesian_display_name_list(),
                return_figure=True,
                generations=stored.generations,
                kept_from=posterior.generations[0],
                dropped_chains=posterior.dropped_chains,
                histogram_draws=posterior.draws,
            )
            if fig is None or not hasattr(fig, 'to_html'):
                self._bayesian_logic.trace_plot_url = ''
                logger.info('Plotly unavailable — trace plot not rendered')
                return

            html = fig.to_html(  # type: ignore[union-attr]
                include_plotlyjs=True,
                full_html=True,
                config={'responsive': True},
            )
            path = self._plot_file_path('trace', 'html')
            path.write_text(html, encoding='utf-8')
            self._bayesian_logic.trace_plot_url = path.as_uri() + f'?t={time.time_ns()}'
        except ImportError:
            self._bayesian_logic.trace_plot_url = ''
            logger.info('Plotly not installed — trace plot unavailable')
        except Exception:
            self._bayesian_logic.trace_plot_url = ''
            logger.exception('Failed to render trace plot')

    def _render_heatmap_plot(self, paramX: int, paramY: int) -> None:
        """Render selected 2D posterior density heatmap to PNG and expose it as a file URL."""
        posterior = self._bayesian_logic.posterior
        if posterior is None:
            self._bayesian_logic.heatmap_plot_url = ''
            return
        try:
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt

            draws = posterior.draws
            x = draws[:, paramX]
            y = draws[:, paramY]
            display_names = self._bayesian_display_name_list()
            x_label = display_names[paramX] if paramX < len(display_names) else posterior.param_names[paramX]
            y_label = display_names[paramY] if paramY < len(display_names) else posterior.param_names[paramY]

            fig, axis = plt.subplots(figsize=(8, 6))
            heatmap = axis.hist2d(x, y, bins=60, density=True, cmap='viridis')
            fig.colorbar(heatmap[3], ax=axis, label='Posterior density')
            axis.set_xlabel(x_label)
            axis.set_ylabel(y_label)
            axis.set_title(f'Joint posterior: {x_label} vs {y_label}')
            axis.grid(False)
            fig.tight_layout()

            path = self._plot_file_path(f'heatmap_{paramX}_{paramY}')
            fig.savefig(path, format='png', dpi=100, bbox_inches='tight')
            plt.close(fig)
            self._bayesian_logic.heatmap_plot_url = path.as_uri() + f'?t={time.time_ns()}'
        except Exception:
            self._bayesian_logic.heatmap_plot_url = ''
            logger.exception('Failed to render Bayesian heatmap')

    def _prefit_errors(self) -> List[str]:
        """
        Check that the free parameters can be fitted with the current minimizer.
        Returns one message per problem found; an empty list means the fit can start.
        """
        errors = []
        fit_params = self._free_parameters()

        # 1. wrong bounds on parameters
        for param in fit_params:
            if param['min'] >= param['max']:
                errors.append(
                    f"Parameter '{param['name']}' has invalid bounds: "
                    f'min ({param["min"]}) must be less than max ({param["max"]}).'
                )

        # 2. some minimizers (differential evolution) need finite bounds on all parameters
        if self._minimizers_logic.requires_finite_bounds():
            bad_params = [param['name'] for param in fit_params if _lacks_finite_bounds(param)]
            if bad_params:
                joined = '\n' + ',\n'.join(bad_params) + '\n'
                errors.append(
                    f'Parameters {joined} have infinite bounds, which '
                    f'{self._minimizers_logic.selected_minimizer_enum().name} does not allow.'
                )

        return errors

    def _free_parameters(self) -> List[dict]:
        """The parameters the next fit varies, each once.

        Read from the unfiltered list: the table's name and free/fixed filters
        must not change what the fit-wide checks see. A parameter shared by
        several models is listed once per model, hence the identity check. The
        library says which parameters the included experiments' fit varies
        (``Project.fit_parameters``), so a model left out does not block it.
        """
        fit_parameters = getattr(self._project_lib, 'fit_parameters', None)
        in_fit = None if fit_parameters is None else {id(parameter) for parameter in fit_parameters()}
        unique = {}
        for param in self._parameters_logic.all_parameters():
            if param['fit'] and param.get('enabled', True) and (in_fit is None or id(param['object']) in in_fit):
                unique.setdefault(id(param['object']), param)
        return list(unique.values())

    ########################
    ## Calculators
    @Property('QVariantList', notify=calculatorChanged)
    def calculatorsAvailable(self) -> List[str]:
        return self._calculators_logic.available()

    @Property(int, notify=calculatorChanged)
    def calculatorCurrentIndex(self) -> int:
        return self._calculators_logic.current_index()

    @Slot(int)
    def setCalculatorCurrentIndex(self, new_value: int) -> None:
        if new_value != self._calculators_logic.current_index():
            self.checkpointRequested.emit('before switching the calculation engine')
        try:
            changed = self._calculators_logic.set_current_index(new_value)
        except NotImplementedError as exception:
            # A calculator that cannot model the sample's magnetism would raise
            # deep inside the library; report it and keep the current engine.
            logger.warning('Cannot change the calculator: %s', exception)
            self.calculatorChangeRejected.emit(str(exception))
            self.calculatorChanged.emit()
            return
        if changed:
            self.calculatorChanged.emit()
            self.externalCalculatorChanged.emit()

    ########################
    ## Experiments
    @Property('QVariantList', notify=experimentsChanged)
    def experimentsAvailable(self) -> List[str]:
        return self._experiments_logic.available()

    @Property('QVariantList', notify=experimentsChanged)
    def experimentsPolarized(self) -> List[bool]:
        """Per-experiment flag: True for polarized (per-channel) experiments."""
        return self._experiments_logic.polarized_flags()

    @Property('QVariantList', notify=experimentsChanged)
    def experimentsChannelCount(self) -> List[int]:
        """Per-experiment number of measured spin channels (0 when unpolarized)."""
        return self._experiments_logic.channel_counts()

    @Property(int, notify=experimentsChanged)
    def experimentCurrentIndex(self) -> int:
        return self._experiments_logic.current_index()

    @Slot(int)
    def setExperimentCurrentIndex(self, new_value: int) -> None:
        if self._experiments_logic.set_current_index(new_value):
            self.experimentsChanged.emit()
            self.externalExperimentChanged.emit()

    @Slot(int, int)
    def setModelOnExperiment(self, index: int, model_index: int) -> None:
        """Bind the experiment in row `index` to the model at `model_index`."""
        if self._experiments_logic.set_model_on_experiment(index, model_index):
            self.experimentsChanged.emit()
            self.externalExperimentChanged.emit()

    @Property('QVariantList', notify=experimentsChanged)
    def experimentsModelIndices(self) -> List[int]:
        """Per experiment, the index of its model (-1 when it has none)."""
        return self._experiments_logic.model_indices()

    @Property('QVariantList', notify=experimentsChanged)
    def experimentsIncludedInFit(self) -> List[bool]:
        return self._experiments_logic.included_in_fit()

    @Slot(int, bool)
    def setExperimentIncludedInFit(self, index: int, included: bool) -> None:
        if self._experiments_logic.set_included_in_fit(index, included):
            self.experimentsChanged.emit()
            self.externalExperimentChanged.emit()

    @Property('QVariantList', notify=experimentsChanged)
    def experimentsShown(self) -> List[bool]:
        """Per experiment, whether the charts draw it when several experiments are selected."""
        return [self._selection.is_shown(index) for index in range(len(self._experiments_logic.available()))]

    @Slot(int, bool)
    def setExperimentShown(self, index: int, shown: bool) -> None:
        """Show or hide an experiment on the charts, keeping it selected (and in the fit)."""
        if not 0 <= index < len(self._experiments_logic.available()):
            return
        if self._selection.set_shown(index, shown):
            # experimentsChanged reaches the charts through PyBackend.multiExperimentSelectionChanged.
            self.experimentsChanged.emit()

    @Slot(str)
    def setExperimentName(self, new_name: str) -> None:
        self._experiments_logic.set_experiment_name(new_name)
        self.experimentsChanged.emit()
        self.externalExperimentChanged.emit()

    @Slot(int, str)
    def setExperimentNameAtIndex(self, index: int, new_name: str) -> None:
        self._experiments_logic.set_experiment_name_at_index(index, new_name)
        self.experimentsChanged.emit()
        self.externalExperimentChanged.emit()

    @Property(int, notify=experimentsChanged)
    def modelIndexForExperiment(self) -> int:
        """The model index of the current experiment (-1 when it has none)."""
        return self._experiments_logic.model_index_on_experiment()

    @Property(int, notify=experimentsChanged)
    def volumeFractionModelIndex(self) -> int:
        """The model the volume fraction tab shows; -1 when no selected experiment is shown.

        The current experiment's model, so the tab never shows a model the SLD tab has
        taken off: when several experiments are selected and the current one is hidden
        from the charts, the first shown one's. Without an experiment, or with one that
        has no model, the current model.
        """
        experiment = self._experiments_logic.current_index()
        if self._selection.is_multi and not self._selection.is_shown(experiment):
            drawn = self._selection.drawn_indices
            if not drawn:
                return -1
            experiment = drawn[0]
        models = self._experiments_logic.model_indices()
        model = models[experiment] if 0 <= experiment < len(models) else -1
        return model if model >= 0 else self._project_lib.current_model_index

    @Property('QVariantList', notify=experimentsChanged)
    def modelNamesForExperiment(self) -> list:
        """Per experiment, its model's name ('' when it has none)."""
        experiments = ordered_experiments(self._project_lib)
        return [experiment.model.name if experiment.model is not None else '' for experiment in experiments]

    @Property('QVariantList', notify=experimentsChanged)
    def modelColorsForExperiment(self) -> list:
        """Per experiment, its model's colour (grey when it has none)."""
        experiments = ordered_experiments(self._project_lib)
        return [experiment.model.color if experiment.model is not None else NO_MODEL_COLOR for experiment in experiments]

    @Slot(int)
    def removeExperiment(self, index: int) -> None:
        """
        Remove the experiment at the given index.
        """
        if 0 <= index < len(self._experiments_logic.available()):
            self.follow_rekeyed_experiments(self._experiments_logic.remove_experiment(index))
        else:
            logger.warning('Experiment index %s is out of range.', index)

    ########################
    ## Multi-experiment selection support

    @property
    def selection(self) -> ExperimentSelection:
        return self._selection

    @Property(int, notify=experimentsChanged)
    def experimentsSelectedCount(self) -> int:
        """Return the count of currently selected experiments."""
        return len(self._selection.indices)

    @Property('QVariantList', notify=experimentsChanged)
    def selectedExperimentIndices(self) -> List[int]:
        """Return the list of selected experiment indices."""
        return self._selection.indices

    @Slot(int)
    def showImportedExperiment(self, index: int) -> None:
        """Select every experiment, the one just imported at `index` the current one.

        All the data are shown by default; without this an imported experiment was only
        added to the list while the charts stayed on the previous selection.
        """
        count = len(self._experiments_logic.available())
        changed = self._selection.select_all(count)
        if 0 <= index < count:
            changed = self._experiments_logic.set_current_index(index) or changed
            self._project_lib.current_experiment_index = index
        elif changed:
            self._sync_current_experiment_to_selection()
        if changed:
            self.experimentsChanged.emit()
            self.externalExperimentChanged.emit()

    @Slot('QVariantList')
    def setSelectedExperimentIndices(self, indices: List[int]) -> None:
        """Set multiple selected experiment indices."""
        if self._selection.set_indices(list(indices), len(self._experiments_logic.available())):
            self._sync_current_experiment_to_selection()
            self.experimentsChanged.emit()
            self.externalExperimentChanged.emit()

    def follow_rekeyed_experiments(self, keys: dict) -> None:
        """The selection follows removed experiments, by the library's old -> new key table
        (the removed ones are not in it). The experiment list changed, so it is announced
        whether or not the selection did."""
        if self._selection.remap(keys, len(self._experiments_logic.available())):
            self._sync_current_experiment_to_selection()
        self.experimentsChanged.emit()
        self.externalExperimentChanged.emit()

    def prune_selected_experiments(self) -> bool:
        """Drop selected experiments that no longer exist, e.g. after a model and its
        experiment were removed. Returns whether the selection changed; the caller notifies."""
        changed = self._selection.prune(len(self._experiments_logic.available()))
        if changed:
            self._sync_current_experiment_to_selection()
        return changed

    def reset_selected_experiments(self) -> bool:
        """Select every experiment, after a project was loaded, created or reset: all the data
        are shown by default. The current experiment stays the project's own. Returns whether
        the selection changed; the caller notifies."""
        return self._selection.reset(len(self._experiments_logic.available()))

    def _sync_current_experiment_to_selection(self) -> None:
        """The current experiment is the first selected one."""
        indices = self._selection.indices
        if indices:
            self._experiments_logic.set_current_index(indices[0])
            self._project_lib.current_experiment_index = indices[0]

    ########################
    ## Minimizers
    @Property('QVariantList', notify=minimizerChanged)
    def minimizersAvailable(self) -> List[str]:
        return self._minimizers_logic.minimizers_available()

    @Property(int, notify=minimizerChanged)
    def minimizerCurrentIndex(self) -> int:
        return self._minimizers_logic.minimizer_current_index()

    @Slot(int)
    def setMinimizerCurrentIndex(self, new_value: int) -> None:
        if self._minimizers_logic.set_minimizer_current_index(new_value):
            self.minimizerChanged.emit()
            self.externalMinimizerChanged.emit()
            # The switch stands; a setting that does not suit the new minimizer is
            # reported now rather than when the fit is refused.
            error = self._minimizers_logic.settings_error()
            if error:
                logger.warning('Minimizer settings invalid after switch: %s', error)
                self.prefitCheckFailed.emit(
                    'Invalid Minimizer Setting',
                    f'{self._minimizers_logic.selected_minimizer_enum().name} is selected, but its settings '
                    f'are not valid for it:\n\n{error}\n\nCorrect them before fitting.',
                )

    @Property('QVariant', notify=minimizerChanged)
    def minimizerTolerance(self) -> Optional[float]:
        """The tolerance, or None (QML: undefined) for the engine default."""
        return self._minimizers_logic.tolerance

    @Property('QVariant', notify=minimizerChanged)
    def minimizerMaxIterations(self) -> Optional[int]:
        """The budget, or None (QML: undefined) for the engine default."""
        return self._minimizers_logic.max_iterations

    def _apply_fit_setting(self, setter, *args) -> None:
        """Apply a fit-settings edit; an invalid one is reported and the field reverts."""
        try:
            changed = setter(*args)
        except ValueError as error:
            logger.warning('Rejected fit setting: %s', error)
            self.prefitCheckFailed.emit('Invalid Minimizer Setting', str(error))
            changed = False
        # Always re-read: a rejected or unchanged edit must show the stored value again.
        self.minimizerChanged.emit()
        if changed:
            self.externalFitSettingsChanged.emit()

    @Slot(float)
    def setMinimizerTolerance(self, new_value: float) -> None:
        self._apply_fit_setting(self._minimizers_logic.set_tolerance, new_value)

    @Slot()
    def resetMinimizerTolerance(self) -> None:
        self._apply_fit_setting(self._minimizers_logic.set_tolerance, None)

    @Slot(float)
    def setMinimizerMaxIterations(self, new_value: float) -> None:
        self._apply_fit_setting(self._minimizers_logic.set_max_iterations, new_value)

    @Slot()
    def resetMinimizerMaxIterations(self) -> None:
        self._apply_fit_setting(self._minimizers_logic.set_max_iterations, None)

    @Property('QVariantList', notify=minimizerChanged)
    def fitObjectives(self) -> List[str]:
        return self._minimizers_logic.objectives

    @Property(str, notify=minimizerChanged)
    def fitObjective(self) -> str:
        return self._minimizers_logic.objective

    @Slot(str)
    def setFitObjective(self, new_value: str) -> None:
        self._apply_fit_setting(self._minimizers_logic.set_objective, new_value)

    @Property('QVariantList', notify=minimizerChanged)
    def minimizerOptions(self) -> list:
        """Method-specific options of the selected minimizer, for a generic editor."""
        return self._minimizers_logic.options()

    @Slot(str, str)
    def setMinimizerOption(self, name: str, text: str) -> None:
        """Set an option from its text; empty text clears it (engine default)."""
        self._apply_fit_setting(self._set_option_from_text, name, text)

    def _set_option_from_text(self, name: str, text: str) -> bool:
        kind = next((option['kind'] for option in self._minimizers_logic.options() if option['name'] == name), None)
        text = text.strip()
        if text == '':
            value = None
        elif kind in ('int', 'float'):
            try:
                value = int(text) if kind == 'int' else float(text)
            except ValueError:
                raise ValueError(f'{name} must be a number, got {text!r}.') from None
        else:
            value = text
        return self._minimizers_logic.set_option(name, value)

    @Property(bool, notify=minimizerChanged)
    def minimizerRequiresFiniteBounds(self) -> bool:
        return self._minimizers_logic.requires_finite_bounds()

    @Property(int, notify=parametersChanged)
    def unboundedFreeParametersCount(self) -> int:
        """Free parameters lacking a finite min or max (relevant when the minimizer needs them)."""
        return sum(1 for param in self._free_parameters() if _lacks_finite_bounds(param))

    @Slot()
    def showFreeParameters(self) -> None:
        """Show only the free parameters, e.g. to correct the bounds a fit was refused for."""
        index_before = self._parameters_logic.current_index()
        self._parameters_logic.set_name_filter_criteria('')
        self._parameters_logic.set_variability_filter_criteria('free')
        self._parameters_logic.expand_all_sections()
        self._refreshTable(index_before)

    @Slot()
    def onProjectLoaded(self) -> None:
        """A loaded or reset project brings its own fit settings: re-read every bound control."""
        self.minimizerChanged.emit()
        # ... and no fit record: the status bar's chi² (or cancelled note) is the old project's.
        self.fittingChanged.emit()

    #############
    ## Parameters
    @Property('QVariantList', notify=parametersChanged)
    def enabledParameters(self) -> list[dict[str]]:
        if self._cached_enabled_parameters is not None:
            return self._cached_enabled_parameters
        self._cached_enabled_parameters = self._parameters_logic.parameters
        return self._cached_enabled_parameters

    @Property('QVariantList', notify=parametersChanged)
    def parameterTableRows(self) -> list[dict]:
        """The table's rows: section headers, and parameters as indices into `enabledParameters`."""
        if self._cached_table_rows is None:
            self._cached_table_rows = self._parameters_logic.table_rows(self.enabledParameters)
        return self._cached_table_rows

    @Property(str, notify=parametersChanged)
    def parameterGroupBy(self) -> str:
        """How the table's rows are put in sections: 'type', 'model' or 'none'."""
        return self._parameters_logic.group_by

    @Slot(str)
    def setParameterGroupBy(self, new_value: str) -> None:
        """Put the table's rows in sections by 'type' or 'model', or in none ('none')."""
        index_before = self._parameters_logic.current_index()
        if self._parameters_logic.set_group_by(new_value):
            self._refreshTable(index_before)

    @Slot(str)
    def toggleParameterSection(self, key: str) -> None:
        """Collapse or expand the table section with this key."""
        self._parameters_logic.toggle_section(key)
        self._clearCacheAndEmitParametersChanged()

    @Property(str, notify=parametersChanged)
    def nameFilterCriteria(self) -> str:
        return self._parameters_logic.name_filter_criteria

    @Property(str, notify=parametersChanged)
    def variabilityFilterCriteria(self) -> str:
        return self._parameters_logic.variability_filter_criteria

    @Slot(str)
    def setNameFilterCriteria(self, new_value: str) -> None:
        index_before = self._parameters_logic.current_index()
        if self._parameters_logic.set_name_filter_criteria(new_value):
            self._refreshTable(index_before)

    @Slot(str)
    def setVariabilityFilterCriteria(self, new_value: str) -> None:
        index_before = self._parameters_logic.current_index()
        if self._parameters_logic.set_variability_filter_criteria(new_value):
            self._refreshTable(index_before)

    @Property(int, notify=parametersIndexChanged)
    def currentParameterIndex(self) -> int:
        return self._parameters_logic.current_index()

    @Slot(int)
    def setCurrentParameterIndex(self, new_value: int) -> None:
        index_before = self._parameters_logic.current_index()
        self._parameters_logic.set_current_index(new_value)
        # A row in a collapsed section cannot be made current
        self._parameters_logic.normalise_current_index(self.enabledParameters)
        if self._parameters_logic.current_index() != index_before:
            self.parametersIndexChanged.emit()

    @Property(int, notify=parametersChanged)
    def freeParametersCount(self) -> int:
        """Rows the 'free' variability choice shows (free counts in the table, not the library)."""
        return self._parameters_logic.variability_counts()['free']

    @Property(int, notify=parametersChanged)
    def fixedParametersCount(self) -> int:
        """Rows the 'fixed' variability choice shows: active parameters left out of the fit."""
        return self._parameters_logic.variability_counts()['fixed']

    @Property(int, notify=parametersChanged)
    def activeParametersCount(self) -> int:
        """Rows the default 'active' choice shows: those that can be edited and fitted."""
        return self._parameters_logic.variability_counts()['active']

    @Property(int, notify=parametersChanged)
    def allParametersCount(self) -> int:
        """Rows the 'all' choice shows, including constrained, derived and inactive ones."""
        return self._parameters_logic.variability_counts()['all']

    # The name filter counts follow the variability filter, so each choice is
    # labelled with the number of rows it would show.
    @Property(int, notify=parametersChanged)
    def modelParametersCount(self) -> int:
        rows = [parameter for parameter in self._parameters_logic.all_parameters() if not parameter['experiment']]
        return self._parameters_logic.count_rows_matching_variability(rows)

    @Property(int, notify=parametersChanged)
    def experimentParametersCount(self) -> int:
        rows = [parameter for parameter in self._parameters_logic.all_parameters() if parameter['experiment']]
        return self._parameters_logic.count_rows_matching_variability(rows)

    @Slot(float)
    def setCurrentParameterValue(self, new_value: float) -> None:
        if self._parameters_logic.set_current_parameter_value(new_value):
            self._clearCacheAndEmitParametersChanged()
            self.externalParametersChanged.emit()

    @Slot(str, float)
    def setParameterValue(self, alias: str, new_value: float) -> None:
        """Set a parameter by its alias, as an edit in the table would (a tutorial's Show me)."""
        if self._parameters_logic.set_parameter_value(alias, new_value):
            self._clearCacheAndEmitParametersChanged()
            self.externalParametersChanged.emit()

    @Slot(str, bool)
    def setParameterFit(self, alias: str, new_value: bool) -> None:
        """Tick or untick Fit by alias, as the table's checkbox would (a tutorial's Show me)."""
        if self._parameters_logic.set_parameter_fit(alias, new_value):
            self._clearCacheAndEmitParametersChanged()

    @Slot(bool)
    def setAllParametersFit(self, new_value: bool) -> None:
        """Tick or untick Fit for every row the filters keep, also in collapsed sections."""
        if self._parameters_logic.set_all_fit(self.enabledParameters, new_value):
            self._clearCacheAndEmitParametersChanged()

    @Slot(float)
    def setCurrentParameterMin(self, new_value: float) -> None:
        if self._parameters_logic.set_current_parameter_min(new_value):
            self._clearCacheAndEmitParametersChanged()

    @Slot(float)
    def setCurrentParameterMax(self, new_value: float) -> None:
        if self._parameters_logic.set_current_parameter_max(new_value):
            self._clearCacheAndEmitParametersChanged()

    @Slot(bool)
    def setCurrentParameterFit(self, new_value: bool) -> None:
        if self._parameters_logic.set_current_parameter_fit(new_value):
            self._clearCacheAndEmitParametersChanged()

    def _clearCacheAndEmitParametersChanged(self):
        self._refreshTable(self._parameters_logic.current_index())

    def _refreshTable(self, index_before: int) -> None:
        """Refresh the table; `index_before` is the index QML has (a filter change moves it first).

        QML gets the new list before the new index, which counts its rows.
        """
        self._cached_enabled_parameters = None
        self._cached_table_rows = None
        self._parameters_logic.normalise_current_index(self.enabledParameters)
        self.parametersChanged.emit()
        if self._parameters_logic.current_index() != index_before:
            self.parametersIndexChanged.emit()

    # ------------------------------------------------------------------
    # Bayesian plot saving
    # ------------------------------------------------------------------

    @staticmethod
    def _local_path_from_url(url: str) -> Optional[Path]:
        """Return the local path of a ``file://`` URL, ignoring any query string."""
        if not url or not url.startswith('file://'):
            return None
        # Strip query string (e.g. ?t=<timestamp> used for cache-busting)
        # QUrl handles both file:///C:/... (Windows) and file:///tmp/... (POSIX)
        local_file = QUrl(url.split('?')[0]).toLocalFile()
        return Path(local_file) if local_file else None

    @Slot(str, result=str)
    def bayesianPlotSuggestedFileUrl(self, source_url: str) -> str:
        """Suggested ``file://`` URL in the home folder for saving a rendered Bayesian plot."""
        source_path = self._local_path_from_url(source_url)
        suggested = source_path.name if source_path is not None and source_path.name else 'bayesian_plot.png'
        return QUrl.fromLocalFile(str(Path.home() / suggested)).toString()

    @Slot(str, str, result=bool)
    def saveBayesianPlot(self, source_url: str, destination_url: str) -> bool:
        """Copy a rendered Bayesian plot to a destination chosen by the user in QML.

        :param source_url: ``file://`` URL of the rendered plot (e.g. from
            ``bayesianCornerPlotUrl``, ``bayesianTracePlotUrl``,
            ``bayesianHeatmapPlotUrl``).
        :param destination_url: ``file://`` URL to save the plot to.
        :returns: ``True`` if the file was saved successfully.
        """
        import shutil

        source_path = self._local_path_from_url(source_url)
        if source_path is None:
            logger.warning('Invalid Bayesian plot URL for saving: %s', source_url)
            return False

        if not source_path.exists():
            logger.warning('Bayesian plot file not found: %s', source_path)
            return False

        save_path = self._local_path_from_url(destination_url)
        if save_path is None:
            logger.warning('Invalid destination URL for saving Bayesian plot: %s', destination_url)
            return False

        try:
            shutil.copy2(str(source_path), save_path)
            logger.info('Bayesian plot saved to %s', save_path)
            return True
        except OSError:
            logger.exception('Failed to save Bayesian plot to %s', save_path)
            return False