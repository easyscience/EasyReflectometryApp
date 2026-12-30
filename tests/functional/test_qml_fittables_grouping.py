"""Runtime check of the fit table's sections, Group by choice and compact rows (reflectometry-lib#425).

Loads the real Fittables group with the real backend and the *Film in three water contrasts*
example, and drives it as a user would: its controls, header presses, row presses, Select All.
The harness runs once, in a subprocess (see test_qml_resolution_selector.py), each test reading
its part of the observations.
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
    from PySide6.QtCore import QMetaObject, QObject, QPointF, Qt, QTimer, QUrl, Q_ARG
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonType
    from PySide6.QtQuick import QQuickWindow  # noqa: F401 - the root object then is one, with contentItem()
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from qml_harness import settle

    # Tall enough for the table to create every row
    QML = """
    import QtQuick
    import Gui.Globals as Globals

    Window {
        id: applicationWindow
        width: 600
        height: 2600
        visible: true

        readonly property var wrapper: Globals.BackendWrapper
        readonly property bool compact: Globals.Variables.compactParameterTable
        readonly property alias group: loader.item
        readonly property string currentName: group && group.currentParameter ? group.currentParameter.unique_name : ''

        function foldInTable(table, key) { table.toggleSection(key) }

        Loader { id: loader; anchors.fill: parent; source: "%s" }

        Component.onCompleted: {
            Globals.BackendWrapper.projectLoadExample(examplePath)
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
    analysis = backends[-1].analysis
    wrapper = window.property('wrapper')

    def items(item, matches):
        if matches(item):
            yield item
        for child in item.childItems():
            yield from items(child, matches)

    def named(name):
        return next(items(window.contentItem(), lambda item: item.objectName() == name))

    table = named('analysis.parameterTable')
    selector = named('analysis.parameterGroupBy')
    compact_box = named('analysis.compactRows')
    slider = named('analysis.parameterSlider')

    def rows():
        """The table's row delegates, top to bottom."""
        found = items(table.property('contentItem'), lambda item: item.property('paramIndex') is not None)
        return sorted((row for row in found if row.isVisible()), key=lambda row: row.y())

    def is_section(row):
        return row.property('isSection')

    def cells(row):
        return row.childItems()[0].childItems()

    def header_text(row):
        return next(items(row, lambda item: item.objectName() == 'analysis.parameterSection')).property('text')

    def observe():
        content = {
            'headers': [header_text(row) for row in rows() if is_section(row)],
            'count': table.property('count'),
            'groupBy': analysis.parameterGroupBy,
            'selector': selector.property('displayText'),
            'index': analysis.currentParameterIndex,
            'qmlIndex': wrapper.property('analysisCurrentParameterIndex'),
            'current': window.property('currentName'),
            'compact': window.property('compact'),
            'tableHeight': table.height(),
            'rowHeight': rows()[0].height() if rows() else None,
            'contentY': table.property('contentY'),
            'maxContentY': table.property('originY') + table.property('contentHeight') - table.height(),
            'originY': table.property('originY'),
        }
        return content

    def centre(item):
        return item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()

    def press(item):
        point = centre(item)  # taken once: folding a section replaces the pressed row
        QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, point)
        yield  # the table delays a press (pressDelay)
        QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, point)
        return (yield)

    def header(title):
        return next(row for row in rows() if is_section(row) and title in header_text(row))

    def first_row_under(title):
        listed = rows()
        return listed[listed.index(header(title)) + 1]

    def call(target, method, *arguments):
        QMetaObject.invokeMethod(target, method, Qt.DirectConnection, *[Q_ARG('QVariant', value) for value in arguments])

    def slider_state():
        return [slider.property(name) for name in ('from', 'value', 'to')]

    def values():
        return {row['unique_name']: row['value'] for row in analysis._parameters_logic.all_parameters()}

    def changed_values(before):
        return {name: value for name, value in values().items() if value != before[name]}

    def active_fits():
        return [row['fit'] for row in analysis._parameters_logic.all_parameters()
                if row['enabled'] and row['kind'] == 'parameter' and row['independent']]

    def scenario():
        """Each `yield` waits for the window to settle and gives what it then shows."""
        result = {}
        result['loaded'] = yield
        result['headerCellsVisible'] = [cell.isVisible() for cell in cells(rows()[0])]
        result['rowCellsVisible'] = [cell.isVisible() for cell in cells(rows()[1])]
        result['firstNumber'] = cells(rows()[1])[0].property('text')

        call(wrapper, 'analysisToggleParameterSection', 'type:layer')
        result['folded'] = yield
        result['foldedFirstNumber'] = cells(first_row_under('Materials'))[0].property('text')
        call(wrapper, 'analysisToggleParameterSection', 'type:layer')
        result['unfolded'] = yield

        # Group by: from the selector, then from the backend
        analysis.setCurrentParameterIndex(12)
        result['beforeGroupBy'] = yield
        QMetaObject.invokeMethod(selector, 'activated', Qt.DirectConnection, Q_ARG(int, 1))
        result['byModel'] = yield
        analysis.setParameterGroupBy('none')
        result['ungrouped'] = yield
        analysis.setParameterGroupBy('type')
        yield

        # Presses
        yield from press(header('Materials'))
        result['pressedHeader'] = yield
        yield from press(header('Materials'))
        yield
        row = first_row_under('Materials')
        yield from press(cells(row)[1])
        result['pressedRow'] = {'paramIndex': row.property('paramIndex'), 'index': analysis.currentParameterIndex}
        before = [entry['fit'] for entry in analysis.enabledParameters]
        yield from press(cells(row)[7])
        after = [entry['fit'] for entry in analysis.enabledParameters]
        result['pressedFit'] = [i for i, fit in enumerate(before) if fit != after[i]]

        analysis._fitting_logic._running = True
        analysis.fittingChanged.emit()
        before = yield
        after = yield from press(header('Materials'))
        result['pressedWhileFitting'] = [before['headers'], after['headers']]
        analysis._fitting_logic._running = False
        analysis.fittingChanged.emit()
        yield

        # A filter puts another parameter in the current row, at the same index
        analysis.setVariabilityFilterCriteria('active')
        analysis.setCurrentParameterIndex(0)
        before = yield
        result['sliderBefore'] = [before['current'], *slider_state()]
        analysis.setNameFilterCriteria('background')
        after = yield
        result['sliderAfter'] = [after['current'], *slider_state()]
        result['sliderExpected'] = analysis.enabledParameters[0]['value']
        result['sliderIndices'] = [before['index'], after['index']]
        yield from press(slider)
        result['sliderReleased'] = analysis.enabledParameters[0]['value']
        analysis.setNameFilterCriteria('')
        yield

        # A value typed without Enter goes to its own row when another row's field or a header is pressed
        def type_value(*keys):
            yield from press(cells(first_row_under('Layers'))[1])
            field = cells(first_row_under('Layers'))[2]
            field.forceActiveFocus()
            field.selectAll()
            for key in keys:
                QTest.keyClick(window, key)
            return field.property('text'), values()

        typed, before = yield from type_value(Qt.Key_2, Qt.Key_Period, Qt.Key_5)
        for _ in range(2):  # the first press makes the row current, the second reaches the field
            yield from press(cells(first_row_under('Materials'))[2])
        result['typedThenRow'] = [typed, changed_values(before)]
        typed, before = yield from type_value(Qt.Key_3, Qt.Key_Period, Qt.Key_5)
        yield from press(header('Layers'))
        yield from press(header('Layers'))
        result['typedThenHeader'] = [typed, changed_values(before)]
        result['typedRow'] = analysis.enabledParameters[0]['unique_name']

        # Select All
        analysis.setVariabilityFilterCriteria('active')
        call(wrapper, 'analysisToggleParameterSection', 'type:layer')
        yield
        analysis.setCurrentParameterIndex(len(analysis.enabledParameters) - 1)
        before = yield
        changes = []
        analysis.parametersChanged.connect(lambda: changes.append(1))
        call(wrapper, 'analysisSetAllParametersFit', False)
        after = yield
        result['selectNoneSignals'] = len(changes)
        result['selectNone'] = {'fits': active_fits(), 'indices': [before['index'], after['index']]}
        analysis.setVariabilityFilterCriteria('fixed')
        yield
        call(wrapper, 'analysisSetAllParametersFit', True)
        yield
        result['selectAllFixed'] = active_fits()
        call(wrapper, 'analysisToggleParameterSection', 'type:layer')
        analysis.setVariabilityFilterCriteria('all')

        # A window the table does not fit in: it scrolls
        window.setProperty('height', 900)
        yield
        table.setProperty('contentY', observe()['maxContentY'])
        result['scrolled'] = yield
        call(window, 'foldInTable', table, 'type:experiment')
        result['scrolledFolded'] = yield
        call(window, 'foldInTable', table, 'type:experiment')
        yield

        table.setProperty('contentY', table.property('originY'))
        result['normalRows'] = yield
        yield from press(compact_box)
        result['compactRows'] = yield
        result['fitBoxHeight'] = cells(rows()[1])[7].height()
        return result

    running = scenario()

    def advance(observation=None):
        try:
            running.send(observation)
        except StopIteration as stop:
            print('RESULT ' + json.dumps(stop.value), flush=True)
            app.quit()
        except Exception:
            import traceback
            traceback.print_exc()
            os._exit(4)
        else:
            settle(observe, advance)

    QTimer.singleShot(500, advance)
    QTimer.singleShot(150000, lambda: (print('HARNESS: timed out'), os._exit(3)))
    sys.exit(app.exec())
    '''
)


@pytest.fixture(scope='module')
def observed(tmp_path_factory):
    pytest.importorskip('EasyApplication')
    script = tmp_path_factory.mktemp('fittables') / 'fittables_grouping_harness.py'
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
    assert 'Fittables.qml' not in completed.stderr, completed.stderr[-4000:]  # no QML warnings from it
    return json.loads(completed.stdout.split('RESULT ', 1)[1].splitlines()[0])


def _starts(headers, *starts):
    assert len(headers) == len(starts), headers
    assert all(header.startswith(start) for header, start in zip(headers, starts)), headers


def test_sections_fold_and_unfold(observed):
    loaded = observed['loaded']
    _starts(loaded['headers'], '▾ Layers (10', '▾ Materials (12', '▾ Experiment (8')
    assert any(header.endswith(' free)') for header in loaded['headers'])
    assert loaded['count'] == 33
    assert observed['headerCellsVisible'] == [False] * 8
    assert observed['rowCellsVisible'] == [True] * 8
    assert observed['firstNumber'] == '1'

    folded = observed['folded']
    _starts(folded['headers'], '▸ Layers (10', '▾ Materials (12', '▾ Experiment (8')
    assert folded['count'] == 23
    assert observed['foldedFirstNumber'] == '11'  # numbers do not change with folding
    assert observed['unfolded']['headers'] == loaded['headers']
    assert observed['unfolded']['count'] == 33


def test_group_by_model_and_none(observed):
    assert observed['loaded']['selector'] == 'Group by type'
    before = observed['beforeGroupBy']

    by_model = observed['byModel']
    assert by_model['groupBy'] == 'model'
    _starts(by_model['headers'], '▾ Shared (', '▾ Film in D2O (', '▾ Film in H2O (', '▾ Film in CMSi (')
    assert by_model['count'] == 34

    ungrouped = observed['ungrouped']
    assert (ungrouped['groupBy'], ungrouped['selector']) == ('none', 'No grouping')
    assert (ungrouped['headers'], ungrouped['count']) == ([], 30)

    assert len({before['index'], by_model['index'], ungrouped['index']}) > 1  # the row did move
    for state in (by_model, ungrouped):
        assert state['qmlIndex'] == state['index']
        assert state['current'] == before['current'] != ''


def test_presses_act_on_the_row_under_the_pointer(observed):
    _starts(observed['pressedHeader']['headers'], '▾ Layers', '▸ Materials', '▾ Experiment')
    row = observed['pressedRow']
    assert row['paramIndex'] == row['index'] == 10
    assert observed['pressedFit'] == [10]
    before, after = observed['pressedWhileFitting']
    assert before == after


def test_slider_follows_a_filter_that_keeps_the_index(observed):
    assert observed['sliderIndices'] == [0, 0]
    assert observed['sliderBefore'][0] != observed['sliderAfter'][0]
    _, start, value, end = observed['sliderAfter']
    assert start <= value <= end
    assert value == pytest.approx(observed['sliderExpected'])
    # A press and release on the middle of the slider
    assert observed['sliderReleased'] == pytest.approx(observed['sliderExpected'], rel=0.11)


def test_unfinished_edit_goes_to_its_own_row(observed):
    row = observed['typedRow']
    assert observed['typedThenRow'] == ['2.5', {row: 2.5}]
    assert observed['typedThenHeader'] == ['3.5', {row: 3.5}]


def test_select_all_reaches_collapsed_and_fixed_rows(observed):
    none = observed['selectNone']
    assert none['fits'] and not any(none['fits'])
    assert none['indices'][0] == none['indices'][1] > 0
    assert all(observed['selectAllFixed'])
    assert observed['selectNoneSignals'] == 1


def test_folding_keeps_the_scroll_position(observed):
    assert observed['scrolled']['contentY'] > observed['scrolled']['originY']
    folded = observed['scrolledFolded']
    assert folded['headers'][-1].startswith('▸ Experiment')
    assert folded['originY'] < folded['contentY'] <= folded['maxContentY'] + 0.5


def test_compact_rows_lower_the_table_rows(observed):
    normal, compact = observed['normalRows'], observed['compactRows']
    assert (normal['compact'], compact['compact']) == (False, True)
    assert compact['rowHeight'] < normal['rowHeight']
    assert abs(compact['tableHeight'] - normal['tableHeight']) < normal['rowHeight']
    assert compact['tableHeight'] / compact['rowHeight'] > normal['tableHeight'] / normal['rowHeight']
    assert observed['fitBoxHeight'] <= compact['rowHeight']
