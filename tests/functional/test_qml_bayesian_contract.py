"""The Bayesian parts of the GUI: the backend contract, and what the real charts draw.

The second half samples a shipped example with the real backend and reads the series of the real
charts. A QApplication cannot coexist with the QCoreApplication the other tests share, so that
harness runs in a subprocess (as in test_qml_volume_fraction.py).
"""

import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.functional.qml_harness import harness_environment

APP = Path(__file__).resolve().parents[2] / 'src' / 'easyreflectometry_app'
MAIN_CONTENT = APP / 'Gui' / 'Pages' / 'Analysis' / 'MainContent'


def _read(*parts) -> str:
    return APP.joinpath(*parts).read_text(encoding='utf-8')


def _exposed(source: str) -> set[str]:
    """The Bayesian properties, slots and signals of a Python backend class that QML uses."""
    names = re.findall(r'@(?:Property|Slot)\([^\n]*\)\n    def (\w+)', source)
    return {name for name in names if re.search(r'bayesian|posterior|continueSampling', name, re.IGNORECASE)}


@pytest.mark.parametrize('part, mock', [('analysis', 'Analysis.qml'), ('plotting_1d', 'Plotting.qml')])
def test_the_wrapper_and_the_mock_follow_the_backend(part, mock):
    exposed = _exposed(_read('Backends', 'Py', f'{part}.py')) - {'clearBayesianResults'}  # not for QML
    assert len(exposed) >= 3
    wrapper = _read('Gui', 'Globals', 'BackendWrapper.qml')
    target = 'analysis' if part == 'analysis' else 'plotting'
    mocked = _read('Backends', 'Mock', mock)
    assert {name for name in exposed if f'activeBackend.{target}.{name}' not in wrapper} == set()
    assert {name for name in exposed if not re.search(rf'(function|property \w+) {name}\b', mocked)} == set()
    for signal in {'analysis': ['posteriorViewRejected'], 'plotting_1d': ['posteriorBandsChanged']}[part]:
        assert f'signal {signal}(' in mocked


def test_what_was_replaced_is_gone():
    removed = re.compile(
        r'posteriorPredictive(Q|Median|Lower|Upper|Sld|Data|Ready|Cleared)|rhatThreshold|rhatStatus|bayesianComputeHeatmap '
        r'|_POLARIZED_SAMPLE_MESSAGE|_has_polarized_experiments|_acceptance_rate|_chain_draws|TODO: Thread-safety'
    )
    sources = [path for suffix in ('*.py', '*.qml', '*.js') for path in APP.rglob(suffix)]
    assert [path.name for path in sources if removed.search(path.read_text(encoding='utf-8'))] == []


def test_only_the_analysis_page_shows_profile_bands():
    assert 'property bool showPosteriorBand: false' in _read('Gui', 'SldChart.qml')
    assert 'showPosteriorBand: true' in (MAIN_CONTENT / 'SldView.qml').read_text(encoding='utf-8')
    assert 'showPosteriorBand' not in _read('Gui', 'Pages', 'Sample', 'MainContent', 'CombinedView.qml')


def test_a_failure_is_shown_also_while_an_earlier_posterior_remains():
    dialog = _read('Gui', 'Pages', 'Analysis', 'Sidebar', 'Basic', 'Popups', 'FitStatusDialog.qml')
    assert re.search(r'showsPosterior: Globals\.BackendWrapper\.bayesianResultAvailable\s*'
                     r'&& Globals\.BackendWrapper\.analysisFitErrorMessage === ""', dialog)
    assert 'title: showsPosterior' in dialog
    assert ('visible: !Globals.BackendWrapper.analysisFitSuccess && '
            'Globals.BackendWrapper.analysisFitErrorMessage !== ""') in dialog


HARNESS = textwrap.dedent(
    '''
    import dataclasses
    import json
    import os
    import sys
    from pathlib import Path

    sys.stdout.reconfigure(encoding='utf-8')
    app_dir = Path(sys.argv[1])
    sys.path.insert(0, str(app_dir))

    import EasyApplication
    from PySide6.QtCore import QObject, QTimer, QUrl, qInstallMessageHandler
    from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonType
    from PySide6.QtWidgets import QApplication
    from qml_harness import settle

    QML = """
    import QtQuick
    import QtCharts
    import Gui.Globals as Globals

    Window {
        width: 1200
        height: 1600
        visible: true

        Column {
            anchors.fill: parent
            Loader { width: 1200; height: 700; source: "%s" }
            Loader { width: 1200; height: 400; source: "%s" }
            Loader { objectName: 'diagnosticsLoader'; width: 1200; height: 400; source: "%s" }
            Loader { objectName: 'controlsLoader'; width: 400; height: 100; source: "%s" }
            Loader { width: 400; height: 1; source: "%s" }
        }

        function series(chart) {
            const found = []
            for (let i = 0; i < chart.count; i++) {
                const s = chart.series(i)
                const points = s.upperSeries !== undefined ? s.upperSeries : s
                if (/band|interval|median/i.test(s.name)) {
                    found.push({name: s.name, points: points?.count ?? 0, visible: s.visible,
                                first: points?.count ? points.at(0).y : null})
                }
            }
            return found
        }

        function texts(item, found) {
            if (item.text !== undefined && item.visible) found.push(String(item.text))
            for (let i = 0; i < (item.children?.length ?? 0); i++) texts(item.children[i], found)
            return found
        }

        function observe(vf, sld, sampleSld, diagnostics, controls) {
            const chart = Globals.References.pages.analysis.mainContent.analysisView
            return {
                main: series(chart), legend: chart.bandDrawn, dynamic: chart.useDynamicSeries, label: chart.bandLabel,
                sld: series(sld.chartView), sample: series(sampleSld.chartView), volume: series(vf.chartView),
                diagnostics: texts(diagnostics.item, []), controls: texts(controls.item, []),
            }
        }

        function level(percent) { Globals.BackendWrapper.setBayesianCredibleLevel(percent) }
        function stagger(on) { Globals.Variables.staggerAnalysis = on }
    }
    """ % tuple((app_dir / 'Gui' / 'Pages' / page).as_uri() for page in (
        'Analysis/MainContent/CombinedView.qml', 'Sample/MainContent/CombinedView.qml',
        'Analysis/MainContent/BayesianDiagnosticsView.qml', 'Analysis/Sidebar/Advanced/Groups/Minimizer.qml',
        'Analysis/Sidebar/Basic/Popups/FitStatusDialog.qml'))

    CHECKED = ('VolumeFractionChart', 'SldChart', 'SldView', 'CombinedView', 'PosteriorBand', 'BayesianDiagnosticsView',
               'Minimizer', 'FitStatusDialog')

    def report_warnings(mode, context, message):
        if any(name in str(context.file) for name in CHECKED) and mode.name != 'QtDebugMsg':
            print(f'QMLWARNING {Path(str(context.file)).name}:{context.line}: {message}', flush=True)

    qInstallMessageHandler(report_warnings)
    app = QApplication(sys.argv[:1])
    from Backends.Py import PyBackend
    from Backends.Py import analysis as analysis_module

    # In this thread, so that the run is over when the call returns.
    analysis_module.FitterWorker.start = analysis_module.FitterWorker.run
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
    backend = backends[0]
    results = {}

    def child(name):
        found = window.findChild(QObject, name)
        assert found is not None, name
        return found

    def call(name, *arguments):
        value = QMetaObject.invokeMethod(window, name, Q_RETURN_ARG('QVariant'), *(Q_ARG('QVariant', a) for a in arguments))
        return value.toVariant() if hasattr(value, 'toVariant') else value

    def observe():
        return call('observe', child('analysis.volumeFractionChart'), child('analysis.sldChart'), child('sample.sldChart'),
                    child('diagnosticsLoader'), child('controlsLoader'))

    def load(name):
        backend.project.loadExample(str(app_dir / 'Examples' / name / 'project.json'))

    def sample():
        project = backend._project_lib
        settings = project.fit_settings
        settings.sampling = dataclasses.replace(settings.sampling, samples=600, burn=5, seed=1)
        free = 0
        for parameter in project.parameters:
            if parameter.independent:
                parameter.fixed = free == 1 or not (parameter.free and 'hickness' in parameter.display_name)
                free += not parameter.fixed
        backend.analysis.setMinimizerCurrentIndex(0)
        backend.analysis.fittingStartStop()
        assert backend.analysis.bayesianResultAvailable, backend.analysis.fitErrorMessage

    STEPS = [
        (lambda: load('FilmContrasts'), 'before'),
        (sample, 'all'),
        (lambda: call('stagger', True), 'staggered'),
        (lambda: call('stagger', False), None),
        (lambda: backend.analysisSelectExperiments([1]), 'single'),
        (lambda: child('analysis.plotTabBar').setProperty('currentIndex', 1), None),
        (lambda: call('level', 50), 'level'),
        (lambda: backend.analysis.continueSampling(100), 'continued'),
        (lambda: backend.analysis.clearBayesianResults(), 'cleared'),
    ]

    def step(index):
        if index == len(STEPS):
            print('RESULT ' + json.dumps(results), flush=True)
            app.quit()
            return
        action, label = STEPS[index]
        action()
        settle(observe, lambda observed: record(index, label, observed))

    def record(index, label, observed):
        if label is not None:
            results[label] = observed
        step(index + 1)

    QTimer.singleShot(500, lambda: step(0))
    QTimer.singleShot(120000, lambda: (print('HARNESS: timed out'), os._exit(3)))
    sys.exit(app.exec())
    '''
)


@pytest.fixture(scope='module')
def results(tmp_path_factory):
    pytest.importorskip('PySide6.QtCharts')
    pytest.importorskip('EasyApplication')
    script = tmp_path_factory.mktemp('bayesian') / 'bayesian_harness.py'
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
    assert [line for line in completed.stdout.splitlines() if line.startswith('QMLWARNING')] == []
    return json.loads(completed.stdout.split('RESULT ', 1)[1].splitlines()[0])


def _drawn(series) -> list[dict]:
    return [entry for entry in series if entry['points'] and entry['visible']]


@pytest.mark.slow
def test_no_band_before_a_run(results):
    before = results['before']
    assert not before['legend']
    assert _drawn(before['main']) == _drawn(before['sld']) == _drawn(before['volume']) == []
    assert 'No Bayesian results available.' in before['diagnostics']


@pytest.mark.slow
def test_every_experiment_and_model_has_its_band(results):
    observed = results['all']
    assert observed['dynamic'] and observed['legend']
    bands = [entry for entry in _drawn(observed['main']) if 'interval' in entry['name']]
    medians = [entry for entry in _drawn(observed['main']) if 'median' in entry['name']]
    assert len(bands) == len(medians) == len({entry['name'] for entry in bands}) > 1
    assert len([entry for entry in _drawn(observed['sld']) if entry['name'].endswith('sld band')]) == len(bands)
    assert observed['sample'] == []  # the Sample page has no bands

    # Each band is moved with its data.
    shifts = [
        round(before['first'] - after['first'], 6)
        for before, after in zip(bands, [e for e in _drawn(results['staggered']['main']) if 'interval' in e['name']])
    ]
    assert shifts[0] == 0 and shifts == sorted(shifts) and len(set(shifts)) == len(shifts)


@pytest.mark.slow
def test_one_experiment_shows_one_band_and_leaves_none_behind(results):
    single = results['single']
    assert not single['dynamic'] and single['legend']
    assert [entry['name'] for entry in _drawn(single['main'])] == ['Posterior median', '95% credible interval']
    assert [entry['name'].rsplit(' ', 1)[-1] for entry in _drawn(single['sld'])] == ['band', 'median']


@pytest.mark.slow
def test_the_level_and_more_draws_reach_the_charts_and_the_table(results):
    assert results['level']['label'] == '50% credible interval'
    assert results['level']['main'] != results['single']['main']
    volume = _drawn(results['level']['volume'])
    assert volume and all(entry['name'].endswith(' band') for entry in volume)
    texts = results['continued']['diagnostics']
    assert any(text.startswith('Extension 1: 100 samples, 10 generations, seed ') for text in texts)
    assert {'R̂', 'ESS bulk (est.)', 'τ (generations)', 'Geweke z', 'Status', 'Discard first stored generations'} <= set(texts)
    assert any('10 chains, 60 generations each' in text for text in results['continued']['controls'])


@pytest.mark.slow
def test_clearing_empties_every_chart(results):
    cleared = results['cleared']
    assert not cleared['legend']
    assert _drawn(cleared['main']) == _drawn(cleared['sld']) == _drawn(cleared['volume']) == []
