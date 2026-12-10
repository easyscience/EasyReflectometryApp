"""Runtime checks of the volume fraction tabs on the Sample and Analysis pages.

Loads the real Sample page charts and the Analysis lower panel with the real backend and a
shipped example, then checks what the volume fraction charts draw against the SLD charts beside
them: one trace per component in the Structure view's colours, the same z window (manual and
automatic) and axis reversal, and a ⚠ on the tab of an inadmissible profile while it is hidden.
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
    examples = app_dir / 'Examples'
    sys.path.insert(0, str(app_dir))

    import EasyApplication
    from PySide6.QtCore import QObject, QTimer, QUrl, qInstallMessageHandler
    from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonType
    from PySide6.QtWidgets import QApplication

    QML = """
    import QtQuick
    import Gui.Globals as Globals

    Window {
        width: 1000
        height: 1200
        visible: true

        Column {
            anchors.fill: parent
            Loader { width: 1000; height: 700; source: "%s" }
            Loader { width: 1000; height: 500; source: "%s" }
        }

        function act(action) {
            const name = action[0], value = action[1]
            if (name === 'load') Globals.BackendWrapper.projectLoadExample(value)
            else if (name === 'variable') Globals.Variables[value[0]] = value[1]
        }

        function observe(vf, sld, tabBar) {
            const buttons = []
            for (let i = 0; i < tabBar.count; i++) {
                const button = tabBar.itemAt(i)
                buttons.push({text: button.text, width: button.width})
            }
            return {
                tabs: buttons,
                current: tabBar.currentIndex,
                notice: vf.notice,
                note: vf.info.note,
                error: vf.info.error,
                components: vf.info.components.map(c => c.label),
                lines: vf.traces.map(t => ({color: t.line.color.toString(), count: t.line.count,
                                             area: t.area.upperSeries.count, visible: t.area.visible})),
                legend: Globals.BackendWrapper.sampleStructureLegend.map(e => ({label: e.label, color: e.color})),
                vfAxis: [vf.chartAxisX.min, vf.chartAxisX.max, vf.chartAxisX.reverse],
                sldAxis: [sld.chartAxisX.min, sld.chartAxisX.max, sld.chartAxisX.reverse],
                spinAsymmetry: Globals.BackendWrapper.plottingSpinAsymmetryAvailable,
            }
        }
    }
    """ % tuple((app_dir / 'Gui' / 'Pages' / page).as_uri() for page in
                ('Sample/MainContent/CombinedView.qml', 'Analysis/MainContent/SldView.qml'))

    def report_warnings(mode, context, message):
        if any(name in str(context.file) for name in ('VolumeFractionChart', 'SldChart', 'SldView', 'CombinedView',
                                                      'ChartInteraction')):
            if mode.name != 'QtDebugMsg':
                print(f'QMLWARNING {Path(str(context.file)).name}:{context.line}: {message}', flush=True)

    qInstallMessageHandler(report_warnings)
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
    results = {}

    def child(name):
        found = window.findChild(QObject, name)
        assert found is not None, name
        return found

    def observe(page):
        value = QMetaObject.invokeMethod(window, 'observe', Q_RETURN_ARG('QVariant'),
                                         Q_ARG('QVariant', child(f'{page}.volumeFractionChart')),
                                         Q_ARG('QVariant', child(f'{page}.sldChart')),
                                         Q_ARG('QVariant', child(f'{page}.plotTabBar')))
        return value.toVariant() if hasattr(value, 'toVariant') else value

    def act(*action):
        QMetaObject.invokeMethod(window, 'act', Q_ARG('QVariant', list(action)))

    def edit_model(edit):
        project = backends[0]._project_lib
        edit(project)
        backends[0]._refresh_plots()

    def thin_oxide(project):
        # A thin layer between very unequal roughnesses: its fraction dips below zero.
        layers = [layer for assembly in project.models[0].sample for layer in assembly.layers]
        layers[1].thickness.value = 2.0
        layers[2].roughness.value = 20.0

    def load(name):
        return lambda: act('load', str(examples / name / 'project.json'))

    # (action, label of the observation after it or None, wait in ms)
    STEPS = [
        (load('DspcMonolayer'), 'loaded', 1500),
        (lambda: child('sample.plotTabBar').setProperty('currentIndex', 1), 'sample tab', 500),
        (lambda: act('variable', ['reverseSldZAxis', True]), 'reversed', 500),
        (lambda: act('variable', ['reverseSldZAxis', False]), None, 500),
        (lambda: (act('variable', ['sldZMin', -50.0]), act('variable', ['sldZMax', 150.0]),
                  act('variable', ['sldZAuto', False])), 'manual', 500),
        (lambda: act('variable', ['sldZAuto', True]), None, 500),
        (lambda: act('variable', ['volumeFractionFill', False]), 'lines only', 500),
        (lambda: act('variable', ['volumeFractionFill', True]), None, 500),
        (lambda: child('sample.plotTabBar').setProperty('currentIndex', 0), None, 500),
        (load('PolymerFilm'), None, 1500),
        (lambda: edit_model(thin_oxide), 'hidden notice', 500),
        # NiTi's stack is several hundred Å; a new model's, a few tens: two models of different thickness.
        (load('NiTiMultilayer'), None, 1500),
        (lambda: (child('sample.plotTabBar').setProperty('currentIndex', 1), backends[0].sample.addNewModel()),
         'two thicknesses', 1000),
        (load('FePolarized'), 'polarized', 1500),
    ]

    def step(index):
        if index == len(STEPS):
            print('RESULT ' + json.dumps(results), flush=True)
            app.quit()
            return
        action, label, wait = STEPS[index]
        action()
        QTimer.singleShot(wait, lambda: record(index, label))

    def record(index, label):
        if label is not None:
            results[label] = {'sample': observe('sample'), 'analysis': observe('analysis')}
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
    script = tmp_path_factory.mktemp('volume_fraction') / 'volume_fraction_harness.py'
    script.write_text(HARNESS, encoding='utf-8')
    environment = dict(os.environ)
    environment.setdefault('QT_QPA_PLATFORM', 'offscreen')
    environment.setdefault('QT_QUICK_BACKEND', 'software')

    completed = subprocess.run(  # noqa: S603 - our own interpreter running our own script
        [sys.executable, str(script), str(APP)],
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


def test_the_sample_page_has_an_sld_and_a_volume_fraction_tab(results):
    sample = results['loaded']['sample']
    assert [tab['text'] for tab in sample['tabs']] == ['SLD', 'Volume fraction']
    assert sample['current'] == 0


def test_the_volume_fraction_tab_draws_each_component_in_its_structure_colour(results):
    sample = results['sample tab']['sample']
    assert sample['components'] == ['Air', 'C34D70', 'C10H18NO8P', 'D2O']
    legend = {entry['label'].split(' in ')[0]: entry['color'].lower() for entry in sample['legend']}
    assert [line['color'].lower() for line in sample['lines']] == [legend[label] for label in sample['components']]
    assert all(line['count'] >= 500 and line['area'] == line['count'] and line['visible'] for line in sample['lines'])
    assert (sample['notice'], sample['error'], sample['note']) == ('', '', '')


def test_both_charts_follow_reverse(results):
    for page in ('sample', 'analysis'):
        observed = results['reversed'][page]
        assert observed['vfAxis'][2] is True
        assert observed['sldAxis'][2] is True


def test_both_charts_share_a_manual_z_range(results):
    for page in ('sample', 'analysis'):
        observed = results['manual'][page]
        assert observed['vfAxis'][:2] == pytest.approx([-50.0, 150.0])
        assert observed['sldAxis'][:2] == pytest.approx([-50.0, 150.0])


def test_both_charts_share_the_automatic_range_of_every_shown_model(results):
    observed = results['two thicknesses']['sample']
    assert observed['vfAxis'][:2] == pytest.approx(observed['sldAxis'][:2])
    # The thicker first model sets the range, though only the current (new, thin) one is profiled.
    assert observed['sldAxis'][1] > 300
    assert observed['components'] != results['two thicknesses']['analysis']['components']


def test_fill_areas_off_draws_lines_only(results):
    assert not any(line['visible'] for line in results['lines only']['sample']['lines'])


def test_an_inadmissible_profile_marks_its_tab_while_hidden(results):
    sample = results['hidden notice']['sample']
    assert sample['current'] == 0  # the SLD tab is shown
    assert sample['notice'].startswith('Volume fraction outside [0, 1]')
    assert sample['tabs'][1]['text'] == 'Volume fraction ⚠'


def test_the_analysis_panel_has_the_volume_fraction_tab_and_keeps_spin_asymmetry(results):
    plain = results['loaded']['analysis']
    assert [tab['text'] for tab in plain['tabs']][:3] == ['SLD', 'Volume fraction', 'Residuals']
    assert plain['tabs'][3]['width'] == 0  # no spin asymmetry for an unpolarized experiment
    polarized = results['polarized']['analysis']
    assert polarized['spinAsymmetry'] is True
    assert polarized['tabs'][3]['text'] == 'Spin asymmetry'
    assert polarized['tabs'][3]['width'] > 0
    assert polarized['components'] == ['Vacuum', 'Fe', 'Si']
