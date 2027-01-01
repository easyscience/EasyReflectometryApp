from contextlib import contextmanager

from EasyApplication.Logic.Logging import LoggerLevelHandler
from easyreflectometry import Project as ProjectLib
from PySide6.QtCore import Property
from PySide6.QtCore import QObject
from PySide6.QtCore import Signal
from PySide6.QtCore import Slot

from .analysis import Analysis
from .experiment import Experiment
from .home import PYPROJECT
from .home import Home
from .logic.experiment_selection import ExperimentSelection
from .plotting_1d import Plotting1d
from .project import Project
from .sample import Sample
from .status import Status
from .summary import Summary
from .tutorial import Tutorial
from .updater import Updater

# Signals whose emission changes what `Project.save()` would write to disk. Every one of them
# marks the project dirty (see `_connect_dirty_tracking`). The inventory is explicit rather than
# derived from a naming convention because the `external*` relays do not cover every mutation:
# reordering layers or editing a repeated assembly's repetitions emits only `externalRefreshPlot`,
# and the free/fixed checkbox emits only `parametersChanged`. Missing one of those means the close
# prompt does not fire and the user loses work, so anything doubtful belongs in this list rather
# than out of it.
#
# `Project`'s own signals are absent on purpose: its setters call `markDirty` directly, because
# create, load and reset fan out through those same signal names and must end up clean.
DIRTYING_SIGNALS = {
    '_sample': (
        'externalSampleChanged',
        'externalRefreshPlot',
        'materialsTableChanged',
        'modelsTableChanged',
        'constraintsChanged',
        'calculationEngineChanged',  # stored as 'calculator' in the project file
        'qRangeChanged',
    ),
    '_experiment': (
        'externalExperimentChanged',
        'experimentLoaded',
        'qRangeUpdated',
    ),
    '_analysis': (
        'externalCalculatorChanged',
        'externalExperimentChanged',
        'externalFittingChanged',  # a finished fit rewrites parameter values
        'externalMinimizerChanged',  # stored in 'fit_settings' in the project file
        'externalFitSettingsChanged',  # tolerance, budget, objective, options: also 'fit_settings'
        'externalParametersChanged',
        'parametersChanged',
    ),
}

# `external*` signals deliberately left out of dirty tracking, with the reason. Together with
# DIRTYING_SIGNALS this must account for every `external*` signal on every backend part;
# tests/unit/test_py_backend.py fails if a new one appears in neither, so it cannot silently skip
# dirty tracking.
NON_DIRTYING_EXTERNAL_SIGNALS = {
    '_project': (
        # Project lifecycle, not project content: create/load/reset end in a clean project and
        # the setters mark dirty themselves.
        'externalCreatedChanged',
        'externalNameChanged',
        'externalProjectLoaded',
        'externalProjectReset',
    ),
}


class PyBackend(QObject):
    # Signal for multi-experiment selection changes
    multiExperimentSelectionChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)

        self._project_lib = ProjectLib()
        # Selected experiments and visible spin channels: one owner, read by Analysis and Plotting1d.
        self._experiment_selection = ExperimentSelection()

        # Page and Status bar backend parts
        self._home = Home()
        self._project = Project(self._project_lib)
        self._sample = Sample(self._project_lib)
        self._experiment = Experiment(self._project_lib)
        self._analysis = Analysis(self._project_lib, parent=self, selection=self._experiment_selection)
        self._summary = Summary(self._project_lib)
        self._status = Status(self._project_lib)

        # Plotting backend part
        self._plotting_1d = Plotting1d(self._project_lib, parent=self, selection=self._experiment_selection)

        # Not a project part: running a tutorial changes nothing the project saves, so it is in
        # neither DIRTYING_SIGNALS nor NON_DIRTYING_EXTERNAL_SIGNALS and has no external* signals.
        self._tutorial = Tutorial(self._project, self._sample, self._analysis, self._status, self._plotting_1d, parent=self)

        self._logger = LoggerLevelHandler(self)

        # Preferences > Updates: not a project part either.
        self._updater = Updater(PYPROJECT['project']['version'], parent=self)

        # Cross-page handlers held back while one user action emits several signals
        # (see _coalesced), in the order they were first asked for.
        self._coalescing = 0
        self._held_back = []

        # Wire cross-cutting references before connecting signals
        self._status._status_logic.set_minimizers_logic(self._analysis._minimizers_logic)

        # Must be last to ensure all backend parts are created
        self._connect_backend_parts()

    # Enable dot access in QML code to the page specific backend parts
    # Pages
    @Property('QVariant', constant=True)
    def home(self) -> Home:
        return self._home

    @Property('QVariant', constant=True)
    def project(self) -> Project:
        return self._project

    @Property('QVariant', constant=True)
    def sample(self) -> Sample:
        return self._sample

    @Property('QVariant', constant=True)
    def experiment(self) -> Experiment:
        return self._experiment

    @Property('QVariant', constant=True)
    def analysis(self) -> Analysis:
        return self._analysis

    @Property('QVariant', constant=True)
    def summary(self) -> Summary:
        return self._summary

    # Other elements
    @Property('QVariant', constant=True)
    def tutorial(self) -> Tutorial:
        return self._tutorial

    @Property('QVariant', constant=True)
    def status(self) -> Status:
        return self._status

    @Property('QVariant', constant=True)
    def plotting(self) -> Plotting1d:
        return self._plotting_1d

    @Property('QVariant', constant=True)
    def logger(self):
        return self._logger

    @Property('QVariant', constant=True)
    def updater(self) -> Updater:
        return self._updater

    # Analysis properties and methods for multi-experiment selection
    @Property(int, notify=multiExperimentSelectionChanged)
    def analysisExperimentsSelectedCount(self) -> int:
        """Return the count of currently selected experiments."""
        return self._analysis.experimentsSelectedCount

    @Property('QVariantList', notify=multiExperimentSelectionChanged)
    def analysisSelectedExperimentIndices(self) -> list:
        """Return the list of selected experiment indices."""
        return self._analysis.selectedExperimentIndices

    @Slot('QVariantList')
    def analysisSetSelectedExperimentIndices(self, indices) -> None:
        """Set multiple selected experiment indices."""
        # Convert QVariantList to Python list if needed
        python_indices = list(indices) if hasattr(indices, '__iter__') else []
        self._analysis.setSelectedExperimentIndices(python_indices)

        # Emit our local signal to notify QML properties
        self.multiExperimentSelectionChanged.emit()

    @Slot('QVariantList')
    def analysisSelectExperiments(self, indices) -> None:
        """Select experiments in the Analysis page's Data Explorer.

        The first one becomes the current experiment and its model the current model (an
        experiment without a model leaves the current model alone). Both changes ask for
        the same refresh of every chart and table; it is done once.
        """
        python_indices = list(indices) if hasattr(indices, '__iter__') else []
        with self._coalesced():
            self._analysis.setSelectedExperimentIndices(python_indices)
            if python_indices:
                # Already so after a changed selection; an unchanged one may have lost it.
                self._analysis.setExperimentCurrentIndex(int(python_indices[0]))
            model_index = self._analysis.modelIndexForExperiment
            if model_index >= 0:
                self._sample.setCurrentModelIndex(model_index)
        self.multiExperimentSelectionChanged.emit()

    @contextmanager
    def _coalesced(self):
        """Run the cross-page handlers once for everything changed inside the block.

        A click that changes both the experiment and the model emits a signal for each, and
        each one recalculated every curve and rebuilt the parameter table.
        """
        self._coalescing += 1
        try:
            yield
        finally:
            self._coalescing -= 1
            if not self._coalescing:
                held_back, self._held_back = self._held_back, []
                # The experiment relay does everything the sample relay does.
                if self._relay_experiment_page_experiment_changed in held_back:
                    held_back = [h for h in held_back if h != self._relay_sample_page_sample_changed]
                for handler in held_back:
                    handler()

    def _hold_back(self, handler) -> bool:
        """Whether `handler` must wait for the end of a _coalesced block (it is then noted)."""
        if not self._coalescing:
            return False
        if handler not in self._held_back:
            self._held_back.append(handler)
        return True

    # Plotting properties for multi-experiment support
    @Property(bool, notify=multiExperimentSelectionChanged)
    def plottingIsMultiExperimentMode(self) -> bool:
        """Return whether multiple experiments are selected for plotting."""
        return self._plotting_1d.isMultiExperimentMode

    @Property('QVariantList', notify=multiExperimentSelectionChanged)
    def plottingIndividualExperimentDataList(self) -> list:
        """Return list of individual experiment data for multi-experiment plotting."""
        return self._plotting_1d.individualExperimentDataList

    @Property('QVariantList', notify=multiExperimentSelectionChanged)
    def plottingIndividualExperimentChannelDataList(self) -> list:
        """Multi-experiment data with polarized experiments split per visible spin channel."""
        return self._plotting_1d.individualExperimentChannelDataList

    @Slot(int, result='QVariantList')
    def plottingGetExperimentDataPoints(self, experiment_index: int) -> list:
        """Get data points for a specific experiment for plotting."""
        return self._plotting_1d.getExperimentDataPoints(experiment_index)

    @Slot(int, result='QVariantList')
    @Slot(int, str, result='QVariantList')
    def plottingGetAnalysisDataPoints(self, experiment_index: int, channel: str = '') -> list:
        """Get measured and calculated data points for a specific experiment for analysis plotting.

        `channel` picks one spin channel of a polarized experiment.
        """
        return self._plotting_1d.getAnalysisDataPoints(experiment_index, channel)

    @Slot(int, result='QVariantList')
    @Slot(int, str, result='QVariantList')
    def plottingGetResidualDataPoints(self, experiment_index: int, channel: str = '') -> list:
        """Get residual data points for a specific experiment for residual plotting."""
        return self._plotting_1d.getResidualDataPoints(experiment_index, channel)

    @Property(bool, notify=multiExperimentSelectionChanged)
    def plottingAnalysisUsesChannelSeries(self) -> bool:
        """Whether the analysis/residual charts must draw one series per spin channel."""
        return self._plotting_1d.analysisUsesChannelSeries

    # Polarized experiment support
    @Slot(int, str, result='QVariantList')
    def plottingGetExperimentChannelDataPoints(self, experiment_index: int, channel: str) -> list:
        """Get data points of one spin channel of a polarized experiment."""
        return self._plotting_1d.getExperimentChannelDataPoints(experiment_index, channel)

    @Slot(int, result='QVariantList')
    def plottingGetExperimentChannels(self, experiment_index: int) -> list:
        """Measured spin channels of an experiment ({channel, label, color, visible} rows)."""
        return self._plotting_1d.getExperimentChannels(experiment_index)

    @Slot(str, bool)
    def plottingSetChannelVisible(self, channel: str, visible: bool) -> None:
        """Show or hide one spin channel on the charts."""
        self._plotting_1d.setChannelVisible(channel, visible)

    ######### Magnetic depth profiles (SLD chart, both pages)
    @Slot(int, result=bool)
    def plottingModelHasMagnetism(self, model_index: int) -> bool:
        """Whether one model carries magnetism."""
        return self._plotting_1d.modelHasMagnetism(model_index)

    @Slot(int, str, result='QVariantList')
    def plottingGetMagneticSldDataPointsForModel(self, model_index: int, curve: str) -> list:
        """Points of one magnetic profile curve ('spin_up', 'spin_down', 'rho_m', 'theta_m')."""
        return self._plotting_1d.getMagneticSldDataPointsForModel(model_index, curve)

    @Slot(int, str, result='QVariantList')
    def plottingGetMagneticSldSegmentsForModel(self, model_index: int, curve: str) -> list:
        """The contiguous pieces of one magnetic profile curve."""
        return self._plotting_1d.getMagneticSldSegmentsForModel(model_index, curve)

    @Slot(int, str, int, result='QVariantList')
    def plottingGetMagneticSldSegment(self, model_index: int, curve: str, segment: int) -> list:
        """Points of one piece of a magnetic profile curve."""
        return self._plotting_1d.getMagneticSldSegment(model_index, curve, segment)

    @Slot(str, result=bool)
    def plottingSldCurveVisible(self, curve: str) -> bool:
        """Whether one magnetic profile curve is shown."""
        return self._plotting_1d.sldCurveVisible(curve)

    @Slot(str, bool)
    def plottingSetSldCurveVisible(self, curve: str, visible: bool) -> None:
        """Show or hide one magnetic profile curve on both SLD tabs."""
        self._plotting_1d.setSldCurveVisible(curve, visible)

    ######### Spin asymmetry
    @Slot(int, result='QVariantList')
    def plottingGetSpinAsymmetryPoints(self, experiment_index: int) -> list:
        """Measured spin-asymmetry points with error bounds."""
        return self._plotting_1d.getSpinAsymmetryPoints(experiment_index)

    @Slot(int, result='QVariantList')
    def plottingGetSpinAsymmetryCalculatedPoints(self, experiment_index: int) -> list:
        """Calculated spin-asymmetry points ([] without a magnetic model)."""
        return self._plotting_1d.getSpinAsymmetryCalculatedPoints(experiment_index)

    ######### Connections to relay info between the backend parts
    def _connect_backend_parts(self) -> None:
        self._connect_project_page()
        self._connect_sample_page()
        self._connect_experiment_page()
        self._connect_analysis_page()
        self._connect_dirty_tracking()
        self._connect_autosave()

    def _connect_dirty_tracking(self) -> None:
        """Route every content-changing signal to the project's unsaved-changes flag."""
        for part_name, signal_names in DIRTYING_SIGNALS.items():
            part = getattr(self, part_name)
            for signal_name in signal_names:
                getattr(part, signal_name).connect(self._project.markDirty)

    def _connect_autosave(self) -> None:
        """Route the backend's save checkpoints to `Project.autosave`.

        Connected after dirty tracking, so that a checkpoint emitted right after a dirtying
        signal (a finished fit) sees the project already marked as changed. Leaving a page is the
        other trigger; it comes from QML.
        """
        # The fit thread writes into the very models a save serializes. The closure holds the
        # fitting logic rather than `self`, so it adds no backend -> project -> backend cycle.
        fitting_logic = self._analysis._fitting_logic
        self._project.add_autosave_blocker(lambda: fitting_logic.running)
        # `checkpoint`, not `autosave`: a slot with a result crashes when a signal invokes it.
        self._sample.checkpointRequested.connect(self._project.checkpoint)
        self._analysis.checkpointRequested.connect(self._project.checkpoint)

    ######### Forming connections between the backend parts
    def _connect_project_page(self) -> None:
        # The GUI's constraint rows live in the Sample backend; they are written into the project
        # before every save and rebuilt after every load/reset (see Sample.store_constraint_metadata).
        self._project.add_pre_save_hook(self._sample.store_constraint_metadata)
        self._project.add_post_load_hook(self._sample.reload_constraint_states)
        # A loaded or reset project starts with every experiment selected: all its data on the charts.
        self._project.add_post_load_hook(self._analysis.reset_selected_experiments)
        # Every part is built and every hook is in place: this is what a new project holds.
        self._project.record_default_content()
        self._project.externalNameChanged.connect(self._relay_project_page_name)
        self._project.externalCreatedChanged.connect(self._relay_project_page_created)
        self._project.externalProjectLoaded.connect(self._relay_project_page_project_changed)
        self._project.externalProjectReset.connect(self._relay_project_page_project_changed)
        # Bayesian posteriors belong to one project state: discard them on
        # create/load/reset so stale results are never shown against new data.
        self._project.externalCreatedChanged.connect(self._analysis.clearBayesianResults)
        self._project.externalProjectLoaded.connect(self._analysis.clearBayesianResults)
        self._project.externalProjectReset.connect(self._analysis.clearBayesianResults)
        # A loaded or reset project brings its own minimizer and fit settings.
        self._project.externalProjectLoaded.connect(self._analysis.onProjectLoaded)
        self._project.externalProjectReset.connect(self._analysis.onProjectLoaded)

    def _connect_sample_page(self) -> None:
        # Removing a model can remove its experiments. Connected first, so that every
        # handler below already sees a selection without them.
        self._sample.experimentsRekeyed.connect(self._analysis.follow_rekeyed_experiments)
        self._sample.modelsTableChanged.connect(self._analysis.prune_selected_experiments)
        self._sample.externalSampleChanged.connect(self._relay_sample_page_sample_changed)
        # Enabling magnetism can switch the project's calculation engine; the
        # Analysis page's selector and every calculated curve must follow.
        self._sample.calculationEngineChanged.connect(self._analysis.calculatorChanged)
        self._sample.calculationEngineChanged.connect(self._analysis.externalCalculatorChanged)
        self._sample.externalRefreshPlot.connect(self._refresh_plots)
        self._sample.modelsTableChanged.connect(self._analysis._clearCacheAndEmitParametersChanged)
        self._sample.modelsTableChanged.connect(self._analysis.experimentsChanged)
        # Connect sample changes to multi-experiment selection signal
        self._sample.modelsTableChanged.connect(self.multiExperimentSelectionChanged)
        # Structure view: refresh on any change to the stack. Signals overlap on some
        # paths (harmless); assembliesTableChanged is the only signal a repetitions
        # edit emits, modelsTableChanged the only one removeModel emits — keep both.
        for signal in (
            self._sample.layersChanged,
            self._sample.assembliesTableChanged,
            self._sample.materialsTableChanged,
            self._sample.modelsIndexChanged,
            self._sample.modelsTableChanged,
            self._sample.externalSampleChanged,
        ):
            signal.connect(self._sample._clearStructureCacheAndEmit)
        # Adding/removing/toggling an inequality constraint changes the
        # engine-support notices shown on the Analysis and Sample pages.
        self._sample.constraintsChanged.connect(self._analysis.inequalityContextChanged)

    def _connect_experiment_page(self) -> None:
        self._experiment.externalExperimentChanged.connect(self._relay_experiment_page_experiment_changed)
        self._experiment.externalExperimentChanged.connect(self._refresh_plots)
        # Loading/removing an experiment can change whether the current one is
        # polarized and which channels it has.
        self._experiment.externalExperimentChanged.connect(self._plotting_1d.notifyExperimentChannelsChanged)
        # A freshly imported experiment becomes the current one, and every experiment is
        # selected, so the charts show what was just loaded next to the rest.
        self._experiment.experimentLoaded.connect(self._analysis.showImportedExperiment)
        if hasattr(self._experiment, 'qRangeUpdated') and hasattr(self._sample, 'qRangeChanged'):
            self._experiment.qRangeUpdated.connect(self._sample.qRangeChanged)

    def _connect_analysis_page(self) -> None:
        # Bayesian results drawn on the charts.
        self._analysis.posteriorBandsReady.connect(self._plotting_1d.set_posterior_bands)
        self._analysis.posteriorBandsCleared.connect(self._plotting_1d.clear_posterior_bands)
        self._summary.set_bands_provider(self._analysis.report_bands)
        self._analysis.posteriorRefreshed.connect(self._summary.summaryChanged)
        # What was drawn while the sampler moved the parameters is drawn again.
        self._analysis.samplingEnded.connect(self._refresh_plots)
        self._analysis.externalMinimizerChanged.connect(self._relay_analysis_page)
        self._analysis.externalCalculatorChanged.connect(self._relay_analysis_page)
        self._analysis.externalParametersChanged.connect(self._relay_analysis_page)
        self._analysis.externalParametersChanged.connect(self._refresh_plots)
        self._analysis.externalFittingChanged.connect(self._refresh_plots)
        self._analysis.externalFittingChanged.connect(self._sample.magnetismChanged)
        self._analysis.fitPreviewReady.connect(self._plotting_1d.refreshFitPreview)
        # Emitted when a run starts (before its worker does) and when it ends.
        self._analysis.fittingChanged.connect(self._relay_fit_running)

        # A finished fit updates the goodness-of-fit; refresh the Summary tab's
        # HTML binding so it stops showing the stale pre-fit value.
        self._analysis.externalFittingChanged.connect(self._summary.summaryChanged)
        # An edit in the parameters table and a fit emit no Sample signal, but the Sample page
        # shows the same values: material SLDs, layer thicknesses and roughnesses, and the
        # Structure view (which follows materialsTableChanged).
        for signal in (self._analysis.externalParametersChanged, self._analysis.externalFittingChanged):
            signal.connect(self._sample.materialsTableChanged)
            signal.connect(self._sample._clearCacheAndEmitLayersChanged)
        self._analysis.externalExperimentChanged.connect(self._relay_experiment_page_experiment_changed)
        self._analysis.externalExperimentChanged.connect(self._refresh_plots)
        # Selecting another experiment changes the polarization state and the
        # channel list QML binds to, and with it whether spin asymmetry exists.
        self._analysis.experimentsChanged.connect(self._plotting_1d.notifyExperimentChannelsChanged)
        self._analysis.experimentsChanged.connect(self._plotting_1d.notifySpinAsymmetryChanged)
        # Update status bar when parameters change (e.g. fit checkbox toggle, post-fit)
        self._analysis.parametersChanged.connect(self._status.statusChanged)
        # Connect multi-experiment selection changes
        self._analysis.experimentsChanged.connect(self.multiExperimentSelectionChanged)
        # The Analysis chart spans the experiments it draws.
        self.multiExperimentSelectionChanged.connect(self._plotting_1d.refreshAnalysisRanges)

    def _relay_project_page_name(self):
        self._status.statusChanged.emit()

    #        self._summary.asHtmlChanged.emit()

    def _relay_project_page_created(self):
        self._summary.createdChanged.emit()
        self._summary.summaryChanged.emit()

    def _relay_project_page_project_changed(self):
        # Also reached by an ORSO sample import, which can replace models and their experiments
        # without a project load, so the selection may hold experiments that are gone.
        self._analysis.prune_selected_experiments()
        # A loaded, reset or imported sample starts with every model drawn.
        self._sample.reset_model_selection()
        # Clear layers cache first so that subsequent signal handlers
        # (e.g. ComboBox onModelChanged / onCurrentAssemblyNameChanged in
        # MultiLayer.qml) read up-to-date layer data.
        self._sample._clearCacheAndEmitLayersChanged()
        self._sample.materialsTableChanged.emit()
        self._sample.modelsTableChanged.emit()
        # Notify summary that paths have changed (project path changed)
        self._summary.refreshPaths()
        self._sample.modelsIndexChanged.emit()
        self._sample.assembliesTableChanged.emit()
        self._sample.assembliesIndexChanged.emit()
        self._experiment.experimentChanged.emit()
        self._analysis.experimentsChanged.emit()
        self._status.statusChanged.emit()
        self._summary.summaryChanged.emit()
        # _refresh_plots drops the plot caches itself before recomputing.
        self._refresh_plots()

    def _relay_sample_page_sample_changed(self):
        if self._hold_back(self._relay_sample_page_sample_changed):
            return
        # Non-plot consequences of a sample edit only. Every edit that changes
        # a curve also emits externalRefreshPlot (handled by _refresh_plots,
        # which invalidates and recomputes everything once); when this relay
        # also dropped the plot caches and re-notified the magnetic/spin
        # asymmetry charts, each edit computed every refl1d curve twice.
        self._analysis._clearCacheAndEmitParametersChanged()
        self._status.statusChanged.emit()
        self._summary.summaryChanged.emit()

    def _relay_experiment_page_experiment_changed(self):
        if self._hold_back(self._relay_experiment_page_experiment_changed):
            return
        # The Instrumental parameters show the selected experiment's model: another
        # selection, or another model for it, changes what they show.
        self._experiment.experimentChanged.emit()
        self._analysis.experimentsChanged.emit()
        self._analysis._clearCacheAndEmitParametersChanged()
        self._status.statusChanged.emit()
        self._summary.summaryChanged.emit()

    def _relay_fit_running(self):
        self._plotting_1d.set_fit_running(
            self._analysis.fittingRunning, sampling=self._analysis.fitProgress.get('kind') == 'sample'
        )

    def _relay_analysis_page(self):
        self._plotting_1d.reset_data()
        self._status.statusChanged.emit()
        self._experiment.experimentChanged.emit()
        self._summary.summaryChanged.emit()
        self._plotting_1d.samplePageResetAxes.emit()
        # Switching the calculator changes whether magnetism can be modelled at
        # all, which gates the Sample page's magnetism editor.
        self._sample.magnetismChanged.emit()

    def _refresh_plots(self):
        if self._hold_back(self._refresh_plots):
            return
        # The single invalidate-and-recompute pass: drop every plot cache
        # first, then notify each chart exactly once.
        self._plotting_1d.reset_data()
        # The magnetic profile and the spin asymmetry follow both the sample
        # (a layer became magnetic, a parameter moved) and the data, so they are
        # refreshed wherever the ordinary plots are.
        self._plotting_1d.notifyMagneticProfileChanged()
        self._plotting_1d.notifySpinAsymmetryChanged()
        self._plotting_1d.experimentChartRangesChanged.emit()
        # Announces the sample and SLD chart ranges itself.
        self._plotting_1d.refreshSamplePage()
        self._plotting_1d.refreshExperimentPage()
        self._plotting_1d.refreshAnalysisPage()
        self._plotting_1d.samplePageResetAxes.emit()
        # Emit signal for multi-experiment changes
        self.multiExperimentSelectionChanged.emit()
