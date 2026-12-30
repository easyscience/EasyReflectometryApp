"""Runtime check of the Data Explorer's table: range selection, the name filter and actions on several rows.

The table lists the backend's experiments model through a name filter, so a row's place in
the table is not the experiment's index. This loads the real component with the real backend
and the twelve D2O files of the temperature series, and after each step reports which
experiments are listed, selected and in the fit. A QApplication cannot coexist with the
QCoreApplication the other tests share, so the harness runs in a subprocess (as in
test_qml_experiment_reset.py).
"""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.functional.qml_harness import harness_environment

pytestmark = pytest.mark.slow

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / 'src' / 'easyreflectometry_app'
SERIES = ROOT / 'examples' / 'datasets' / 'film_temperature_series'

HARNESS = textwrap.dedent(
    '''
    import json
    import os
    import sys
    from pathlib import Path

    sys.stdout.reconfigure(encoding='utf-8')
    app_dir = Path(sys.argv[1])
    sys.path.insert(0, str(app_dir))

    import EasyApplication
    from PySide6.QtCore import QObject, QTimer, QUrl
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonType
    from PySide6.QtWidgets import QApplication
    from qml_harness import settle

    QML = """
    import QtQuick
    import Gui as Gui
    import Gui.Globals as Globals

    Window {
        width: 600
        height: 700
        visible: true

        Gui.ExperimentsTable {
            id: table
            fitColumn: true
            onSelectionRequested: (indices) => Globals.BackendWrapper.analysisSelectExperiments(indices)
        }

        function act(action) {
            const verb = action.split(' ')[0]
            const argument = action.slice(verb.length + 1)
            if (verb === 'click') table.rowClicked(Number(argument), Qt.NoModifier)
            else if (verb === 'shift') table.rowClicked(Number(argument), Qt.ShiftModifier)
            else if (verb === 'ctrl') table.rowClicked(Number(argument), Qt.ControlModifier)
            else if (verb === 'filter') Globals.Variables.experimentsFilter = argument
            else if (verb === 'all') table.selectionRequested(table.listedExperiments())
            else if (verb === 'exclude') Globals.BackendWrapper.analysisSetExperimentsIncludedInFit(
                                             Globals.BackendWrapper.analysisSelectedExperimentIndices, false)
        }

        function measure() {
            return {
                listed: table.listedExperiments(),
                selected: Array.from(Globals.BackendWrapper.analysisSelectedExperimentIndices),
                inFit: Array.from(Globals.BackendWrapper.analysisExperimentsIncludedInFit),
            }
        }
    }
    """

    STEPS = ['click 2', 'shift 5', 'ctrl 8', 'filter 5 c', 'all', 'click 3', 'shift 9', 'exclude']

    app = QApplication(sys.argv[:1])
    from Backends.Py import PyBackend

    backends = []
    # Before any QML engine exists (see main.py).
    qmlRegisterSingletonType(QObject, 'Backends', 1, 0, 'PyBackend',
                             lambda engine: backends.append(PyBackend()) or backends[-1])
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty('isTestMode', False)
    engine.addImportPath(str(app_dir))
    engine.addImportPath(str(Path(EasyApplication.__path__[0]).parent))
    engine.loadData(QML.encode(), QUrl.fromLocalFile(str(app_dir / 'Gui' / 'harness.qml')))
    if not engine.rootObjects():
        print('HARNESS: QML failed to load')
        sys.exit(2)
    window = engine.rootObjects()[0]
    results = []

    def call(name, *args):
        from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject
        if args:
            QMetaObject.invokeMethod(window, name, Q_ARG('QVariant', args[0]))
            return None
        value = QMetaObject.invokeMethod(window, name, Q_RETURN_ARG('QVariant'))
        return value.toVariant() if hasattr(value, 'toVariant') else value

    def step(index):
        if index == len(STEPS):
            print('RESULT ' + json.dumps(results), flush=True)
            app.quit()
            return
        call('act', STEPS[index])
        # Until the filter's debounce (200 ms) has passed and the table has followed.
        settle(lambda: call('measure'), lambda state: record(index, state))

    def record(index, state):
        results.append(state)
        step(index + 1)

    def start():
        backends[0]._experiment.load([QUrl.fromLocalFile(path) for path in sys.argv[2:]])
        settle(lambda: call('measure'), lambda state: record(-1, state))

    QTimer.singleShot(500, start)
    QTimer.singleShot(120000, lambda: (print('HARNESS: timed out'), os._exit(3)))
    sys.exit(app.exec())
    '''
)


def test_range_selection_filter_and_actions_use_the_experiments_own_indices(tmp_path):
    pytest.importorskip('PySide6.QtCharts')
    pytest.importorskip('EasyApplication')
    script = tmp_path / 'experiments_table_harness.py'
    script.write_text(HARNESS, encoding='utf-8')
    files = sorted(str(path) for path in SERIES.glob('film_D2O_*.ort'))  # 20 C to 75 C, in order
    assert len(files) == 12

    completed = subprocess.run(  # noqa: S603 - our own interpreter running our own script
        [sys.executable, str(script), str(APP), *files],
        capture_output=True,
        text=True,
        encoding='utf-8',
        timeout=180,
        env=harness_environment(),
    )
    output = completed.stdout + completed.stderr
    assert completed.returncode == 0, output[-4000:]
    # A cell bound to a role the model does not have, or to the wrong `model`, warns here
    for problem in ('TypeError', 'ReferenceError', 'Unable to assign'):
        assert problem not in output, output[-4000:]
    loaded, click, shift, ctrl, filtered, select_all, click_filtered, shift_filtered, exclude = json.loads(
        completed.stdout.split('RESULT ', 1)[1].splitlines()[0]
    )
    everything = list(range(12))
    with_five = [1, 3, 5, 7, 9, 11]  # 25 C, 35 C, ... 75 C

    assert (loaded['listed'], loaded['selected']) == (everything, [11])  # more than the charts draw
    assert click['selected'] == [2]
    assert shift['selected'] == [2, 3, 4, 5]
    assert ctrl['selected'] == [2, 3, 4, 5, 8]
    # The filter changes what is listed, not what is selected
    assert (filtered['listed'], filtered['selected']) == (with_five, [2, 3, 4, 5, 8])
    assert select_all['selected'] == with_five
    assert click_filtered['selected'] == [3]
    assert shift_filtered['selected'] == [3, 5, 7, 9]  # the listed rows between them, not 3 to 9
    assert exclude['inFit'] == [index not in (3, 5, 7, 9) for index in everything]
    assert exclude['listed'] == with_five
