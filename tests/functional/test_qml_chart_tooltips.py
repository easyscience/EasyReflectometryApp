"""Runtime check of the coordinates tooltip on the reflectivity charts (reflectometry-lib#483).

The Analysis chart's tooltip followed the calculated line only and gave its raw chart
coordinates, "x" and "y" = log10(R), shifted by the stagger: it did not say what it showed,
and the measured points could not be read at all. Both reflectivity charts now snap to the
nearest visible point, name it (measured or calculated, and of which experiment), and give
q and R itself (or R·q⁴).

This loads the real Analysis and Experiment views with the real backend and a shipped
two-experiment example, hovers exact point positions, and checks the tooltip text against
the backend's data points. It runs in a subprocess, as test_qml_analysis_log_q.py does.
"""

import json
import math
import re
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
    from PySide6.QtCore import QObject, QTimer, QUrl, qInstallMessageHandler
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonType
    from PySide6.QtWidgets import QApplication
    from qml_harness import settle

    pages = app_dir / 'Gui' / 'Pages'
    QML = """
    import QtQuick
    import Gui.Globals as Globals
    import "%s" as ChartHover

    Window {
        width: 1600
        height: 700
        visible: true

        Row {
            anchors.fill: parent
            Loader { width: 800; height: 700; source: "%s" }
            Loader { width: 800; height: 700; source: "%s" }
        }

        function act(action) {
            const vars = Globals.Variables
            if (action === 'load') Globals.BackendWrapper.projectLoadExample(examplePath)
            else if (action === 'single') Globals.BackendWrapper.analysisSelectExperiments([0])
            else if (action === 'multi') {
                vars.staggerAnalysis = true
                vars.useStaggeredPlotting = true
                Globals.BackendWrapper.analysisSelectExperiments([0, 1])
            }
            else if (action === 'rq4') Globals.BackendWrapper.plottingTogglePlotRQ4()
        }

        // Hover the middle point of `serie` and return the tooltip text, with the R the
        // backend gives that point (chart y back to linear) for comparison.
        function probe(view, serie, expectedChartY) {
            const k = Math.floor(serie.count / 2)
            const pos = view.mapToPosition(serie.at(k), serie)
            view.updateHoverTooltip(pos)  // the view's own path: any error shows as a warning
            const hit = ChartHover.nearest(view, view.hoverCandidates(), pos, view.hoverRadius)
            const yLog = Globals.BackendWrapper.plottingYAxisLog
            return {
                text: hit ? ChartHover.reflectivityText(hit.candidate.label, hit.point, hit.candidate.shift,
                                                        yLog, Globals.BackendWrapper.plottingPlotRQ4) : '',
                expected: expectedChartY === undefined ? null
                          : (yLog ? Math.pow(10, expectedChartY(k)) : expectedChartY(k))
            }
        }

        function measure() {
            const backend = Globals.BackendWrapper
            const analysis = Globals.References.pages.analysis.mainContent.analysisView
            const experiment = Globals.References.pages.experiment.mainContent.experimentView
            const out = {}
            if (analysis.multiExperimentSeries.length) {
                out.analysis = analysis.multiExperimentSeries.map(s => ({
                    measured: probe(analysis, s.measuredSerie,
                                    k => backend.plottingGetAnalysisDataPoints(s.expIndex, s.channel)[k].measured),
                    calculated: probe(analysis, s.calculatedSerie,
                                      k => backend.plottingGetAnalysisDataPoints(s.expIndex, s.channel)[k].calculated),
                    shift: s.offset }))
                out.experiment = experiment.multiExperimentSeries.map(s => ({
                    measured: probe(experiment, s.measuredSerie,
                                    k => backend.plottingGetExperimentDataPoints(s.expIndex)[k].y),
                    shift: s.shift }))
            } else {
                out.analysis = [{ measured: probe(analysis, analysis.measuredScatterSerie),
                                  calculated: probe(analysis, analysis.calculated) }]
                out.experiment = [{ measured: probe(experiment, experiment.measuredScatterSerie) }]
            }
            return out
        }
    }
    """ % ((app_dir / 'Gui' / 'Logic' / 'ChartHover.js').as_uri(),
           (pages / 'Analysis' / 'MainContent' / 'CombinedView.qml').as_uri(),
           (pages / 'Experiment' / 'MainContent' / 'ExperimentView.qml').as_uri())

    STEPS = ['load', 'single', 'multi', 'rq4']
    MEASURED_FROM = 1

    def report_warnings(mode, context, message):
        if Path(str(context.file)).name in ('CombinedView.qml', 'ExperimentView.qml', 'ChartHover.js') \\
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
        settle(lambda: call('measure'), lambda probes: record(index, probes))

    def record(index, probes):
        if index >= MEASURED_FROM:
            results[STEPS[index]] = probes
        step(index + 1)

    QTimer.singleShot(500, lambda: step(0))
    QTimer.singleShot(120000, lambda: (print('HARNESS: timed out'), os._exit(3)))
    sys.exit(app.exec())
    '''
)

TEXT = re.compile(r'<b>(?P<label>[^<]+)</b><br/>q: (?P<q>[-\d.]+) Å⁻¹<br/>(?P<name>R|R·q⁴ \(Å⁻⁴\)): (?P<value>\S+)</p>')


def parse(probe):
    match = TEXT.search(probe['text'])
    assert match, probe
    return match['label'], match['name'], float(match['value'])


@pytest.fixture(scope='module')
def results(tmp_path_factory):
    pytest.importorskip('PySide6.QtCharts')
    pytest.importorskip('EasyApplication')
    script = tmp_path_factory.mktemp('tooltips') / 'chart_tooltips_harness.py'
    script.write_text(HARNESS, encoding='utf-8')
    environment = harness_environment()
    completed = subprocess.run(  # noqa: S603 - our own interpreter running our own script
        [sys.executable, str(script), str(APP), str(APP / 'Examples' / 'FilmContrasts' / 'project.json')],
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


def test_single_experiment_tooltip_names_the_series_and_gives_r(results):
    (analysis,) = results['single']['analysis']
    (experiment,) = results['single']['experiment']
    for probe, label in ((analysis['measured'], 'Measured'), (analysis['calculated'], 'Calculated'),
                         (experiment['measured'], 'Measured')):
        got_label, name, value = parse(probe)
        assert (got_label, name) == (label, 'R')
        assert 0 < value < 2  # a reflectivity, not its log10


def test_staggered_tooltips_undo_the_stagger(results):
    analysis = results['multi']['analysis']
    experiment = results['multi']['experiment']
    assert len(analysis) == 2 and len(experiment) == 2
    # The second series is drawn shifted; the tooltip still gives its own R.
    assert analysis[1]['shift'] != 0 and experiment[1]['shift'] != 0
    for series in analysis + experiment:
        for kind in ('measured', 'calculated'):
            if kind not in series:
                continue
            label, name, value = parse(series[kind])
            assert label.endswith(' - ' + kind.capitalize())
            assert name == 'R'
            assert math.isclose(value, series[kind]['expected'], rel_tol=1e-3), series[kind]


def test_rq4_tooltip_says_r_q4(results):
    for series in results['rq4']['analysis'] + results['rq4']['experiment']:
        _, name, value = parse(series['measured'])
        assert name == 'R·q⁴ (Å⁻⁴)'
        assert math.isclose(value, series['measured']['expected'], rel_tol=1e-3)
