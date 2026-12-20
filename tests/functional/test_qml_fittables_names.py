"""Runtime check of the fit table's Name cell (reflectometry-lib#493).

A layer parameter of one model is named after that model, which the narrow Name column has no
room for: the middle of 'Film in D2O Subphase roughness' was elided, the layer with it. The cell
leaves the model out and the tooltip gives the full name. This loads the real Fittables group
with the real backend and the *Film in three water contrasts* example, and reports the name
labels' text and tooltip. The harness runs in a subprocess (see test_qml_resolution_selector.py).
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
    from PySide6.QtCore import QObject, QTimer, QUrl
    from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlProperty, qmlRegisterSingletonType
    from PySide6.QtQuick import QQuickWindow  # noqa: F401 - the root object then is one, with contentItem()
    from PySide6.QtWidgets import QApplication
    from qml_harness import settle

    QML = """
    import QtQuick
    import Gui.Globals as Globals

    Window {
        id: applicationWindow
        width: 600
        height: 900
        visible: true

        Loader { anchors.fill: parent; source: "%s" }

        Component.onCompleted: {
            Globals.BackendWrapper.projectLoadExample(examplePath)
            Globals.BackendWrapper.analysisSetNameFilterCriteria('roughness')
            Globals.BackendWrapper.analysisSetVariabilityFilterCriteria('all')
        }
    }
    """ % (app_dir / 'Gui' / 'Pages' / 'Analysis' / 'Sidebar' / 'Basic' / 'Groups' / 'Fittables.qml').as_uri()

    app = QApplication(sys.argv[:1])
    from Backends.Py import PyBackend

    backends = []
    qmlRegisterSingletonType(QObject, 'Backends', 1, 0, 'PyBackend',
                             lambda engine: backends.append(PyBackend()) or backends[-1])
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty('isTestMode', False)
    engine.rootContext().setContextProperty('examplePath', sys.argv[2])
    engine.addImportPath(str(app_dir))
    engine.addImportPath(str(Path(EasyApplication.__path__[0]).parent))
    engine.loadData(QML.encode(), QUrl.fromLocalFile(str(app_dir / 'Gui' / 'harness.qml')))
    if not engine.rootObjects():
        print('HARNESS: QML failed to load')
        sys.exit(2)
    window = engine.rootObjects()[0]

    def name_labels(item):
        if item.property('fullName') is not None:
            yield item
        for child in item.childItems():
            yield from name_labels(child)

    def measure():
        labels = []
        for label in name_labels(window.contentItem()):
            tooltip = QQmlProperty(label, 'ToolTip.text', QQmlEngine.contextForObject(label)).read()
            labels.append({'fullName': label.property('fullName'), 'text': label.property('text'), 'tooltip': tooltip})
        return sorted(labels, key=lambda label: label['fullName'])

    def finish(observed):
        print('RESULT ' + json.dumps(observed), flush=True)
        app.quit()

    QTimer.singleShot(500, lambda: settle(measure, finish))
    QTimer.singleShot(120000, lambda: (print('HARNESS: timed out'), os._exit(3)))
    sys.exit(app.exec())
    '''
)


def test_a_per_model_layer_row_leaves_its_model_to_the_tooltip(tmp_path):
    pytest.importorskip('EasyApplication')
    script = tmp_path / 'fittables_names_harness.py'
    script.write_text(HARNESS, encoding='utf-8')

    completed = subprocess.run(  # noqa: S603 - our own interpreter running our own script
        [sys.executable, str(script), str(APP), str(APP / 'Examples' / 'FilmContrasts' / 'project.json')],
        capture_output=True,
        text=True,
        encoding='utf-8',
        timeout=180,
        env=harness_environment(),
    )
    output = completed.stdout + completed.stderr
    assert completed.returncode == 0, output[-4000:]
    labels = {label['fullName']: label for label in json.loads(completed.stdout.split('RESULT ', 1)[1].splitlines()[0])}

    d2o = labels['Film in D2O Subphase roughness']
    assert d2o['text'] == 'Subphase roughness'
    assert d2o['tooltip'].startswith('Film in D2O Subphase roughness')
    assert labels['Film in H2O Subphase roughness']['text'] == 'Subphase roughness'
    assert labels['⇄ Film roughness']['text'] == '⇄ Film roughness'
    assert not any(label['text'].startswith('Film in ') for label in labels.values()), output[-4000:]
