"""Runtime check that the Analysis chart draws one experiment once on a log q axis (reflectometry-lib#485).

On a log q axis the single-experiment Analysis chart draws copies of its measured and calculated
series on the log axis and hides the originals, which stay on the hidden linear q axis. Every
plot refresh (after a fit, a parameter edit or a selection) showed the originals again: the
chart then drew the data twice, once on each q axis, and after a zoom and Reset axes, which
resets the log axis only, the curve on the still-zoomed linear axis became a line along the
bottom of the chart.

This loads the real view with the real backend and a shipped single-experiment example, steps
through log q, a refresh, a zoom and Reset axes, and lists the drawn series and their q axis.
A QApplication cannot coexist with the QCoreApplication the other tests share, so the harness
runs in a subprocess (as in test_qml_plot_transforms.py).
"""

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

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
    from PySide6.QtCore import QObject, QTimer, QUrl, qInstallMessageHandler
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonType
    from PySide6.QtWidgets import QApplication

    QML = """
    import QtQuick
    import Gui.Globals as Globals

    Window {
        width: 800
        height: 700
        visible: true

        Loader { anchors.fill: parent; source: "%s" }

        function chart() {
            return Globals.References.pages.analysis.mainContent.analysisView
        }

        function act(action) {
            const view = chart()
            const area = view.plotArea
            if (action === 'load') Globals.BackendWrapper.projectLoadExample(examplePath)
            else if (action === 'log q on') Globals.Variables.logarithmicQAxis = true
            else if (action === 'log q off') Globals.Variables.logarithmicQAxis = false
            // Selecting the experiment again refreshes the charts as a fit does.
            else if (action === 'refresh') Globals.BackendWrapper.analysisSelectExperiments([0])
            else if (action === 'zoom') view.zoomIn(Qt.rect(area.x + area.width / 2, area.y + area.height / 2,
                                                             area.width / 3, area.height / 3))
            else if (action === 'reset axes') view.resetAxes()
        }

        // The names of the drawn series.
        function measure() {
            const view = chart()
            const names = []
            for (let i = 0; i < view.count; i++) {
                const serie = view.series(i)
                if (serie.visible && serie.count) names.push(serie.name)
            }
            return names
        }
    }
    """ % (app_dir / 'Gui' / 'Pages' / 'Analysis' / 'MainContent' / 'CombinedView.qml').as_uri()

    STEPS = ['load', 'log q on', 'refresh', 'zoom', 'reset axes', 'log q off', 'refresh']
    # Steps after which the drawn series are listed (loading only sets the stage).
    MEASURED_FROM = 1

    def report_warnings(mode, context, message):
        if 'CombinedView.qml' in str(context.file) and mode.name != 'QtDebugMsg':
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
    engine.rootContext().setContextProperty('examplePath', sys.argv[2])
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
        QTimer.singleShot(1500 if index == 0 else 500, lambda: measure(index))

    def measure(index):
        if index >= MEASURED_FROM:
            results.append({'after': ' > '.join(STEPS[MEASURED_FROM:index + 1]), 'drawn': call('measure')})
        step(index + 1)

    QTimer.singleShot(500, lambda: step(0))
    QTimer.singleShot(120000, lambda: (print('HARNESS: timed out'), os._exit(3)))
    sys.exit(app.exec())
    '''
)


def test_single_experiment_is_drawn_once_on_a_log_q_axis(tmp_path):
    pytest.importorskip('PySide6.QtCharts')
    pytest.importorskip('EasyApplication')
    script = tmp_path / 'analysis_log_q_harness.py'
    script.write_text(HARNESS, encoding='utf-8')
    environment = dict(os.environ)
    environment.setdefault('QT_QPA_PLATFORM', 'offscreen')
    environment.setdefault('QT_QUICK_BACKEND', 'software')

    completed = subprocess.run(  # noqa: S603 - our own interpreter running our own script
        [sys.executable, str(script), str(APP), str(APP / 'Examples' / 'PolymerFilm' / 'project.json')],
        capture_output=True,
        text=True,
        encoding='utf-8',
        timeout=180,
        env=environment,
    )
    output = completed.stdout + completed.stderr
    assert completed.returncode == 0, output[-4000:]
    assert [line for line in completed.stdout.splitlines() if line.startswith('QMLWARNING')] == []
    results = json.loads(completed.stdout.split('RESULT ', 1)[1].splitlines()[0])

    assert len(results) == 6
    for result in results:
        # Measured points, calculated curve and the two error bounds, once each. On a log q axis
        # the points and the curve are the log axis' copies; the error bounds follow the q axis.
        if 'log q off' in result['after']:
            expected = ['', '', '', 'measured_scatter']
        else:
            expected = ['', '', 'calculated_log', 'measured_log']
        assert sorted(result['drawn']) == expected, result
