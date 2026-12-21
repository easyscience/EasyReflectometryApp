"""Runtime check of the Add contrast dialog's Scale choice (reflectometry-lib#493).

The dialog opens with "follow reference" every time and passes the choice to the backend: a
tied scale, or an own one that starts fixed. This loads the real model selector with the real
backend, opens the dialog three times and reports the choice shown and the new model's scale.
The harness runs in a subprocess (see test_qml_resolution_selector.py).
"""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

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
    from PySide6.QtCore import Q_ARG, QMetaObject, QObject, QTimer, QUrl
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonType
    from PySide6.QtWidgets import QApplication
    from qml_harness import settle

    QML = """
    import QtQuick

    Window {
        width: 700
        height: 600
        visible: true

        Loader { anchors.fill: parent; source: "%s" }
    }
    """ % (app_dir / 'Gui' / 'Pages' / 'Sample' / 'Sidebar' / 'Basic' / 'Groups' / 'ModelSelector.qml').as_uri()

    # Open the dialog (and report the choice it shows), pick a choice, press OK.
    STEPS = ['ask', 'accept', 'ask', 1, 'accept', 'ask']

    app = QApplication(sys.argv[:1])
    from Backends.Py import PyBackend

    backends = []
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

    def act(action):
        dialog = window.findChild(QObject, 'sample.addContrastDialog')
        if action == 'ask':
            QMetaObject.invokeMethod(dialog, 'ask', Q_ARG('QVariant', 0))
        elif action == 'accept':
            QMetaObject.invokeMethod(dialog, 'accept')
        else:
            window.findChild(QObject, 'sample.addContrastScale').setProperty('currentIndex', action)

    def measure():
        scale = backends[0]._project_lib.models[-1].scale
        return {
            'choice': window.findChild(QObject, 'sample.addContrastScale').property('currentIndex'),
            'models': len(backends[0]._project_lib.models),
            'independent': scale.independent,
            'fixed': scale.fixed,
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


def test_the_scale_choice_starts_at_follow_reference_and_reaches_the_backend(tmp_path):
    pytest.importorskip('EasyApplication')
    script = tmp_path / 'add_contrast_dialog_harness.py'
    script.write_text(HARNESS, encoding='utf-8')

    completed = subprocess.run(  # noqa: S603 - our own interpreter running our own script
        [sys.executable, str(script), str(APP)],
        capture_output=True,
        text=True,
        encoding='utf-8',
        timeout=180,
        env=harness_environment(),
    )
    output = completed.stdout + completed.stderr
    assert completed.returncode == 0, output[-4000:]
    steps = json.loads(completed.stdout.split('RESULT ', 1)[1].splitlines()[0])
    by_step = [(step['after'], step['choice'], step['models'], step['independent'], step['fixed']) for step in steps]

    assert by_step[0][:3] == ('ask', 0, 1)
    assert by_step[1][1:4] == (0, 2, False)  # follow reference: the scale is tied
    assert by_step[4] == ('accept', 1, 3, True, True)  # own: independent and fixed
    assert by_step[5][:3] == ('ask', 0, 3)  # back at follow reference
