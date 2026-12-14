"""Runtime check of the Experiment page's resolution selector (#272).

The selector shows what smears the selected experiment, changes the project only when the user
picks an entry, and offers *From data* only for data with a resolution column. This loads the
real Instrumental parameters group with the real backend and reports, after each step, what the
selector and the percentage field show and what the project holds. A QApplication cannot coexist
with the QCoreApplication the other tests share, so the harness runs in a subprocess (as in
test_qml_plot_transforms.py).
"""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import numpy as np
import pytest

from tests.functional.qml_harness import harness_environment

pytestmark = pytest.mark.slow

APP = Path(__file__).resolve().parents[2] / 'src' / 'easyreflectometry_app'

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
    from PySide6.QtCore import Q_ARG, QMetaObject, QObject, QTimer, QUrl, qInstallMessageHandler
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonType
    from PySide6.QtWidgets import QApplication
    from qml_harness import settle

    QML = """
    import QtQuick
    import Gui.Globals as Globals

    Window {
        width: 700
        height: 300
        visible: true

        Loader { anchors.fill: parent; source: "%s" }

        function act(action) {
            if (action === 'load polymer') Globals.BackendWrapper.projectLoadExample(polymerPath)
            else if (action === 'refresh') Globals.BackendWrapper.analysisSetExperimentsCurrentIndex(0)
            else if (action === 'reset') Globals.BackendWrapper.projectReset()
            else if (action === 'load bare') Globals.BackendWrapper.experimentLoad(barePath)
        }
    }
    """ % (app_dir / 'Gui' / 'Pages' / 'Experiment' / 'Sidebar' / 'Basic' / 'Groups' / 'InstrumentParameters.qml').as_uri()

    # A number picks that entry, as a user's choice does (activated).
    STEPS = ['load polymer', 'refresh', 0, 'refresh', 1, 'reset', 'load bare', 1]

    def report_warnings(mode, context, message):
        if 'InstrumentParameters.qml' in str(context.file) and mode.name != 'QtDebugMsg':
            print(f'QMLWARNING {Path(str(context.file)).name}:{context.line}: {message}', flush=True)

    qInstallMessageHandler(report_warnings)
    app = QApplication(sys.argv[:1])
    from Backends.Py import PyBackend

    backends = []
    # Before any QML engine exists (see main.py).
    qmlRegisterSingletonType(QObject, 'Backends', 1, 0, 'PyBackend',
                             lambda engine: backends.append(PyBackend()) or backends[-1])
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty('isTestMode', False)
    engine.rootContext().setContextProperty('polymerPath', sys.argv[2])
    engine.rootContext().setContextProperty('barePath', QUrl.fromLocalFile(sys.argv[3]).toString())
    engine.addImportPath(str(app_dir))
    engine.addImportPath(str(Path(EasyApplication.__path__[0]).parent))
    engine.loadData(QML.encode(), QUrl.fromLocalFile(str(app_dir / 'Gui' / 'harness.qml')))
    if not engine.rootObjects():
        print('HARNESS: QML failed to load')
        sys.exit(2)
    window = engine.rootObjects()[0]
    results = []

    def act(action):
        if isinstance(action, int):
            combo = window.findChild(QObject, 'experiment.resolutionKind')
            QMetaObject.invokeMethod(combo, 'activated', Q_ARG('int', action))
        else:
            QMetaObject.invokeMethod(window, 'act', Q_ARG('QVariant', action))

    def measure():
        combo = window.findChild(QObject, 'experiment.resolutionKind')
        field = window.findChild(QObject, 'experiment.resolution')
        project = backends[0]._project_lib
        kinds = [project.experiment_resolution_kind(key) for key in sorted(project.experiments)]
        return {
            'index': combo.property('currentIndex'),
            'shown': combo.property('displayText'),
            'field': field.property('text') if field.property('visible') else None,
            'from_data_available': backends[0]._experiment.resolutionFromDataAvailable,
            'project': kinds,
        }

    def step(index):
        if index == len(STEPS):
            print('RESULT ' + json.dumps(results), flush=True)
            app.quit()
            return
        act(STEPS[index])
        settle(measure, lambda observed: record(index, observed))

    def record(index, observed):
        results.append({'after': str(STEPS[index]), **observed})
        step(index + 1)

    QTimer.singleShot(500, lambda: step(0))
    QTimer.singleShot(120000, lambda: (print('HARNESS: timed out'), os._exit(3)))
    sys.exit(app.exec())
    '''
)


def test_resolution_selector_follows_the_project_and_changes_it_on_a_choice_only(tmp_path):
    pytest.importorskip('PySide6.QtCharts')
    pytest.importorskip('EasyApplication')
    script = tmp_path / 'resolution_selector_harness.py'
    script.write_text(HARNESS, encoding='utf-8')
    bare = tmp_path / 'bare.txt'
    q = np.linspace(0.01, 0.3, 30)
    np.savetxt(bare, np.column_stack([q, np.exp(-40 * q), 0.05 * np.exp(-40 * q)]))
    environment = harness_environment()

    completed = subprocess.run(  # noqa: S603 - our own interpreter running our own script
        [sys.executable, str(script), str(APP), str(APP / 'Examples' / 'PolymerFilm' / 'project.json'), str(bare)],
        capture_output=True,
        text=True,
        encoding='utf-8',
        timeout=180,
        env=environment,
    )
    output = completed.stdout + completed.stderr
    assert completed.returncode == 0, output[-4000:]
    steps = json.loads(completed.stdout.split('RESULT ', 1)[1].splitlines()[0])
    by_step = [(step['after'], step['index'], step['shown'], step['field'], step['project']) for step in steps]

    assert by_step == [
        ('load polymer', 1, 'From data', None, ['data']),
        ('refresh', 1, 'From data', None, ['data']),  # a refresh changes nothing
        ('0', 0, 'Constant dq/q', '5', ['constant']),
        ('refresh', 0, 'Constant dq/q', '5', ['constant']),
        ('1', 1, 'From data', None, ['data']),
        ('reset', -1, '', None, []),  # no experiment: nothing selected (the group is hidden)
        ('load bare', 0, 'Constant dq/q', '5', ['constant']),
        ('1', 0, 'Constant dq/q', '5', ['constant']),  # no resolution column: refused
    ], output[-4000:]
    assert [step['from_data_available'] for step in steps][-2:] == [False, False]
    assert [line for line in completed.stdout.splitlines() if line.startswith('QMLWARNING')] == []
