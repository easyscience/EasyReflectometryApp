"""The interactive tutorial as seen from QML: the run of logic.tutorial wired to the other backend parts.

QML loads the tutorial's example first (through `replaceSessionWithExample` in
ApplicationWindow.qml) and then calls `start`; it performs the **Show me** actions itself and
reports the UI state the conditions read with `reportUi`.
"""

import logging
from types import SimpleNamespace

from PySide6.QtCore import Property
from PySide6.QtCore import QObject
from PySide6.QtCore import QTimer
from PySide6.QtCore import QUrl
from PySide6.QtCore import Signal
from PySide6.QtCore import Slot

from .logic.tutorial import DATA_DIR
from .logic.tutorial import Name
from .logic.tutorial import NameMap
from .logic.tutorial import ParameterFacts
from .logic.tutorial import TutorialRun
from .logic.tutorial import available_tutorials
from .logic.tutorial import names

logger = logging.getLogger(__name__)

SESSION_REPLACED = 'Another project was loaded or the app was reset, so the tutorial stopped.'
SHOW_ME_FROM_START = (
    'You have already changed the project in this step, and Show me would do the step again on '
    'top of that. Finish it by hand, or restart the tutorial.'
)
AUTO_ADVANCE_MS = 1000


def _number(text: str) -> float:
    """The backend's table values are strings; one that is not a number reads as NaN."""
    try:
        return float(text)
    except (TypeError, ValueError):
        return float('nan')


class Tutorial(QObject):
    changed = Signal()
    # A tutorial finished without a skipped step; QML saves its id in the settings file.
    completed = Signal(str)

    def __init__(self, project, sample, analysis, status, plotting, parent=None):
        super().__init__(parent)
        self._project = project
        self._sample = sample
        self._analysis = analysis
        self._status = status
        self._plotting = plotting
        self._tutorials = {tutorial['id']: tutorial for tutorial in available_tutorials()}
        self._run = None
        # {step id: the project's content fingerprint when the run first entered the step},
        # for the steps whose Show me runs only from there (`show-me: from-start`)
        self._entry_fingerprints = {}
        # Kept between runs: QML reports changes only.
        self._ui = {'page': 'home', 'plot_tab': 'sld', 'sample_view': 'reflectivity', 'experiment_view': 'reflectivity'}
        self._fit_was_running = False

        self._auto_advance = QTimer(self)
        self._auto_advance.setSingleShot(True)
        self._auto_advance.setInterval(AUTO_ADVANCE_MS)
        self._auto_advance.timeout.connect(self._advance_automatically)

        # Not externalProjectLoaded: a sample import emits it too, and a tutorial may do one.
        project.sessionReplaced.connect(self._on_session_replaced)
        analysis.fittingChanged.connect(self._on_fitting_changed)
        analysis.prefitCheckFailed.connect(lambda _title, _message: self._on_fit_ended('refused'))
        for signal in (
            analysis.parametersChanged,
            analysis.minimizerChanged,
            analysis.experimentsChanged,
            sample.modelsTableChanged,
            sample.assembliesIndexChanged,
            sample.externalSampleChanged,  # magnetism and other sample edits
            plotting.magneticProfileChanged,  # the magnetic curves shown
            plotting.plotModeChanged,  # R(q)×q⁴
            plotting.experimentChannelsChanged,  # the spin channels shown
            project.externalCreatedChanged,
            project.externalNameChanged,
        ):
            signal.connect(self._evaluate)

    # QML interface

    @Property('QVariantList', constant=True)
    def available(self) -> list[dict]:
        """[{id, title, summary, minutes, examplePath}] in display order."""
        return [
            {key: tutorial[key] for key in ('id', 'title', 'summary', 'minutes', 'examplePath')}
            for tutorial in self._tutorials.values()
        ]

    @Property(str, constant=True)
    def dataFolder(self) -> str:
        """Where the data files of the tutorials are; `{data}` in a Show me action."""
        return DATA_DIR.as_posix()

    @Property(str, constant=True)
    def dataFolderUrl(self) -> str:
        """The same as a URL, for the file dialogs to open in while a tutorial runs."""
        return QUrl.fromLocalFile(str(DATA_DIR)).toString()

    @Property(str, notify=changed)
    def state(self) -> str:
        """idle | active | finished | stopped"""
        return self._run.state if self._run else 'idle'

    @Property(str, notify=changed)
    def stopReason(self) -> str:
        return self._run.stop_reason if self._run else ''

    @Property(str, notify=changed)
    def tutorialId(self) -> str:
        return self._run.definition['id'] if self._run else ''

    @Property(str, notify=changed)
    def title(self) -> str:
        return self._run.definition['title'] if self._run else ''

    @Property(str, notify=changed)
    def examplePath(self) -> str:
        return self._run.definition['examplePath'] if self._run else ''

    @Property(int, notify=changed)
    def stepIndex(self) -> int:
        return self._run.index if self._run else 0

    @Property(int, notify=changed)
    def stepCount(self) -> int:
        return len(self._run.steps) if self._run else 0

    @Property('QVariantMap', notify=changed)
    def step(self) -> dict:
        if self._run is None:
            return {}
        step = self._run.step
        return {
            **{
                key: step[key] for key in ('id', 'title', 'body', 'page', 'sidebarTab', 'target', 'actions', 'advance', 'more')
            },
            'hasCondition': bool(step['done']),
            'state': self._run.step_state,
            'message': self._run.message,
            'canNext': self._run.can_next,
            'isLast': self._run.index == len(self._run.steps) - 1,
        }

    @Slot(str)
    def start(self, tutorial_id: str) -> None:
        """Start a tutorial whose example QML has just loaded."""
        self._run = TutorialRun(self._tutorials[tutorial_id], self._facts)
        self._entry_fingerprints = {}
        self._fit_was_running = self._analysis.fittingRunning
        self._after_change()

    @Slot()
    def stop(self) -> None:
        self._run = None
        self._after_change()

    @Slot()
    def next(self) -> None:
        if self._run and self._run.next():
            if self._run.completed:
                self.completed.emit(self._run.definition['id'])
            self._after_change()

    @Slot()
    def previous(self) -> None:
        if self._run:
            self._run.previous()
            self._after_change()

    @Slot()
    def skip(self) -> None:
        if self._run:
            self._run.skip()
            self._after_change()

    @Slot(result=str)
    def showMeRefusal(self) -> str:
        """Why Show me must not run the current step's actions now, or '' when it may.

        The actions of a `show-me: from-start` step add or remove something (a material, a
        contrast, a dataset). On a step the user has partly done by hand they would do it a
        second time, so they run only while the project is as it was when the step began.
        """
        if self._run is None or self._run.state != 'active':
            return ''
        entry = self._entry_fingerprints.get(self._run.step['id'])
        now = self._fingerprint() if entry is not None else None
        return SHOW_ME_FROM_START if now is not None and now != entry else ''

    @Slot(str, str)
    def reportUi(self, key: str, value: str) -> None:
        """`ui.<key>` changed in the GUI ('page', 'plot_tab', 'sample_view', 'experiment_view')."""
        if self._ui.get(key) != value:
            self._ui[key] = value
            self._evaluate()

    # Facts and events

    def _facts(self) -> dict:
        # Names the user types are Names (or in NameMaps): conditions compare them
        # without regard to case.
        project, sample, analysis = self._project, self._sample, self._analysis
        return {
            'ui': SimpleNamespace(**self._ui),
            'project': SimpleNamespace(is_example=project.isExample, created=project.created, name=project.name),
            'models': SimpleNamespace(
                count=len(sample.modelsNames),
                names=names(sample.modelsNames),
                # {model name: the material of its subphase}: what a contrast replaced
                subphases=NameMap(
                    {model: Name(material) for model, material in sample._models_logic.subphase_materials.items()}
                ),
            ),
            'sample': SimpleNamespace(
                assembly=Name(sample.currentAssemblyName),
                assemblies=names(sample.assembliesNames),  # of the selected model
                material_slds=NameMap({material['label']: _number(material['sld']) for material in sample.materials}),
                # The layers of the selected assembly, in the order of the Layer editor
                layers=[
                    SimpleNamespace(
                        name=Name(layer['label']),
                        material=Name(layer['material']),
                        thickness=_number(layer['thickness']),
                        roughness=_number(layer['roughness']),
                    )
                    for layer in sample.layers
                ],
            ),
            'plot': SimpleNamespace(
                sld_curves=list(self._plotting.visibleSldCurves),
                rq4=self._plotting.plotRQ4,
                # The visible spin channels of the selected experiment, in the order pp, pm, mp, mm
                channels=[row['channel'] for row in self._plotting.experimentChannelList if row['visible']],
            ),
            'experiments': SimpleNamespace(
                count=len(analysis.experimentsAvailable),
                names=names(analysis.experimentsAvailable),
                # The model each experiment is paired with ('' for none)
                models=names(
                    sample.modelsNames[index] if 0 <= index < len(sample.modelsNames) else ''
                    for index in analysis.experimentsModelIndices
                ),
                # The measured spin channels of each experiment (0 for an unpolarised one)
                channels=list(analysis.experimentsChannelCount),
            ),
            'params': ParameterFacts(analysis.freeParametersCount, analysis._parameters_logic.all_parameters),
            'fit': SimpleNamespace(
                running=analysis.fittingRunning,
                minimizer=self._status.minimizer,
                reduced_chi2=analysis.fitChi2,
                success=analysis.fitSuccess,
                cancelled=analysis.fitCancelled,
                results_dialog_open=analysis.showFitResultsDialog,
            ),
        }

    def _evaluate(self) -> None:
        if self._run and self._run.state == 'active':
            self._run.evaluate()
            self._after_change()

    def _on_fitting_changed(self) -> None:
        running = self._analysis.fittingRunning
        if self._fit_was_running and not running:
            if self._analysis.fitSuccess:
                self._on_fit_ended('finished')
            else:
                self._on_fit_ended('cancelled' if self._analysis.fitCancelled else 'failed')
        else:
            self._evaluate()  # e.g. the results dialog was closed
        self._fit_was_running = running

    def _on_fit_ended(self, outcome: str) -> None:
        if self._run:
            self._run.fit_ended(outcome)
            self._after_change()

    def _on_session_replaced(self) -> None:
        if self._run:
            self._run.stop(SESSION_REPLACED)
            self._after_change()

    def _fingerprint(self) -> str | None:
        """The project's content fingerprint, or None when it cannot be taken (then Show me
        is not held back: nothing tells that the step was started)."""
        try:
            return self._project.content_fingerprint()
        except Exception:
            logger.debug('Could not fingerprint the project for Show me', exc_info=True)
            return None

    def _after_change(self) -> None:
        if self._run and self._run.state == 'active':
            step = self._run.step
            # Once per step and run: going back and forth must not move where the step began.
            if step['showMeFromStart'] and step['id'] not in self._entry_fingerprints:
                self._entry_fingerprints[step['id']] = self._fingerprint()
        if self._run and self._run.auto_advance:
            if not self._auto_advance.isActive():
                self._auto_advance.start()
        else:
            self._auto_advance.stop()
        self.changed.emit()

    def _advance_automatically(self) -> None:
        if self._run and self._run.auto_advance:
            self.next()
