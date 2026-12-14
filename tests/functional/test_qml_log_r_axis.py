"""Runtime check that the reflectivity charts label a log R axis in R itself (reflectometry-lib#482).

The charts draw log10(R) on a linear axis, which was labelled -1, -2, ... and titled
log10(R(q)): reading a background of 0.003 off it took a calculation. LogRAxis.qml hides
that axis and labels the same range 10⁻¹, 10⁻², ..., adding 2× and 5× labels when zoomed
into less than a few decades, and gives way to the plain axis on a linear R axis.

This loads the real Analysis, Experiment and Sample views with the real backend and a
shipped example, and reads the labels after loading, a zoom, Reset axes and the switch to a
linear R axis. It runs in a subprocess, as test_qml_analysis_log_q.py does.
"""

import json
import math
import os
import re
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

    pages = app_dir / 'Gui' / 'Pages'
    QML = """
    import QtQuick
    import Gui.Globals as Globals

    Window {
        width: 2400
        height: 700
        visible: true

        Row {
            anchors.fill: parent
            Loader { width: 800; height: 700; source: "%s" }
            Loader { width: 800; height: 700; source: "%s" }
            Loader { width: 800; height: 700; source: "%s" }
        }

        function charts() {
            const pages = Globals.References.pages
            return {
                analysis: pages.analysis.mainContent.analysisView,
                experiment: pages.experiment.mainContent.experimentView,
                sample: pages.sample.mainContent.sampleView
            }
        }

        function logRAxis(chart) {
            for (const child of chart.children)
                if (child.minorValues !== undefined) return child
            return null
        }

        function act(action) {
            const view = charts().analysis
            const area = view.plotArea
            if (action === 'load') Globals.BackendWrapper.projectLoadExample(examplePath)
            else if (action === 'zoom') view.zoomIn(Qt.rect(area.x, area.y + area.height / 2,
                                                             area.width, area.height / 10))
            else if (action === 'reset axes') view.resetAxes()
            else if (action === 'linear R') Globals.BackendWrapper.plottingToggleYAxisLog()
        }

        function measure() {
            const out = {}
            const all = charts()
            for (const name in all) {
                const chart = all[name]
                const item = chart ? logRAxis(chart) : null
                if (!item) { out[name] = null; continue }
                out[name] = {
                    labels: item.axis.categoriesLabels,
                    shown: item.axis.visible,
                    sourceShown: item.source.visible,
                    min: item.axis.min, max: item.axis.max,
                    sourceMin: item.source.min, sourceMax: item.source.max,
                    minors: item.minorValues.length,
                    title: item.axis.titleText
                }
            }
            return out
        }
    }
    """ % ((pages / 'Analysis' / 'MainContent' / 'CombinedView.qml').as_uri(),
           (pages / 'Experiment' / 'MainContent' / 'ExperimentView.qml').as_uri(),
           (pages / 'Sample' / 'MainContent' / 'CombinedView.qml').as_uri())

    STEPS = ['load', 'zoom', 'reset axes', 'linear R']

    def report_warnings(mode, context, message):
        if Path(str(context.file)).name in ('CombinedView.qml', 'ExperimentView.qml', 'LogRAxis.qml') \\
                and mode.name != 'QtDebugMsg':
            print(f'QMLWARNING {Path(str(context.file)).name}:{context.line}: {message}', flush=True)

    qInstallMessageHandler(report_warnings)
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
    results = {}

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
        QTimer.singleShot(2000 if index == 0 else 600, lambda: measure(index))

    def measure(index):
        results[STEPS[index]] = call('measure')
        step(index + 1)

    QTimer.singleShot(500, lambda: step(0))
    QTimer.singleShot(120000, lambda: (print('HARNESS: timed out'), os._exit(3)))
    sys.exit(app.exec())
    '''
)

DECADE = re.compile(r'^10<sup>(-?\d+)</sup>$')
MULTIPLE = re.compile(r'^(?:(\d)×)?10<sup>(-?\d+)</sup>$')


def label_value(label):
    """log10 of the R a label stands for."""
    match = MULTIPLE.match(label)
    assert match, label
    return int(match[2]) + math.log10(int(match[1] or 1))


@pytest.fixture(scope='module')
def results(tmp_path_factory):
    pytest.importorskip('PySide6.QtCharts')
    pytest.importorskip('EasyApplication')
    script = tmp_path_factory.mktemp('log_r_axis') / 'log_r_axis_harness.py'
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
    return json.loads(completed.stdout.split('RESULT ', 1)[1].splitlines()[0])


def assert_follows_source(axis):
    assert axis['shown'] and not axis['sourceShown']
    assert (axis['min'], axis['max']) == (axis['sourceMin'], axis['sourceMax'])
    values = [label_value(label) for label in axis['labels']]
    assert values == sorted(values)
    assert all(axis['min'] <= value <= axis['max'] for value in values)
    return values


@pytest.mark.parametrize('chart', ['analysis', 'experiment', 'sample'])
def test_log_axis_is_labelled_in_decades_of_r(results, chart):
    axis = results['load'][chart]
    assert axis is not None
    values = assert_follows_source(axis)
    # Every decade in the window, each labelled 10ⁿ, with minor grid lines between them
    assert all(DECADE.match(label) for label in axis['labels'])
    assert values == list(range(math.ceil(axis['min']), math.floor(axis['max']) + 1))
    assert len(values) >= 3
    assert axis['minors'] > 0
    assert 'log<sub>10</sub>(R(q))' in axis['title']


def test_zoomed_axis_labels_multiples_of_the_decade(results):
    axis = results['zoom']['analysis']
    assert assert_follows_source(axis)
    assert axis['max'] - axis['min'] < 2
    assert len(axis['labels']) >= 3
    assert any('×' in label for label in axis['labels'])


def test_reset_axes_returns_to_decades(results):
    assert results['reset axes']['analysis'] == results['load']['analysis']


@pytest.mark.parametrize('chart', ['analysis', 'experiment', 'sample'])
def test_linear_r_axis_shows_the_plain_axis(results, chart):
    axis = results['linear R'][chart]
    assert not axis['shown'] and axis['sourceShown']
    assert 'log' not in axis['title']
