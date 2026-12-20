"""Source-level assertions on the Structure tab QML, and one runtime check of its layout.

The layout check loads the real StructureView with the Mock backend and its own stack. A
QGuiApplication cannot coexist with the QCoreApplication the other tests share, so the
harness runs in a subprocess (as in test_qml_tutorial_panel.py).
"""

import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GUI = ROOT / 'src' / 'easyreflectometry_app' / 'Gui'


def test_sample_page_declares_structure_tab():
    layout_qml = (GUI / 'Pages' / 'Sample' / 'Layout.qml').read_text(encoding='utf-8')

    assert re.search(r"EaElements\.TabButton \{[^}]*text: qsTr\('Structure'\)", layout_qml)
    assert 'MainContent/StructureView.qml' in layout_qml


def test_structure_view_binds_to_backend_contract():
    view_qml = (GUI / 'Pages' / 'Sample' / 'MainContent' / 'StructureView.qml').read_text(encoding='utf-8')

    assert 'Globals.BackendWrapper.sampleStructure' in view_qml
    assert 'Globals.BackendWrapper.sampleStructureLegend' in view_qml
    assert 'Globals.BackendWrapper.sampleStructureTotalThickness' in view_qml
    # Click-to-select wiring
    assert 'sampleSetCurrentAssemblyIndex(modelData.assembly_index)' in view_qml
    assert 'sampleSetCurrentLayerIndex(modelData.layer_index)' in view_qml
    # Empty state and overflow handling
    assert "qsTr('No layers defined')" in view_qml
    assert 'Flickable' in view_qml


def test_backend_wrapper_and_mock_expose_structure_properties():
    wrapper_qml = (GUI / 'Globals' / 'BackendWrapper.qml').read_text(encoding='utf-8')
    mock_qml = (ROOT / 'src' / 'easyreflectometry_app' / 'Backends' / 'Mock' / 'Sample.qml').read_text(encoding='utf-8')

    for name in ('structure', 'structureLegend', 'structureTotalThickness'):
        assert f'activeBackend.sample.{name}' in wrapper_qml
        assert name in mock_qml
    # Mock must keep the numeric thickness convention (not the all-string layers style)
    assert "'thickness': 2.5" in mock_qml


def test_structure_view_draws_a_top_view_dial_only_for_magnetic_layers():
    view_qml = (GUI / 'Pages' / 'Sample' / 'MainContent' / 'StructureView.qml').read_text(encoding='utf-8')

    assert 'Gui.MomentDial {' in view_qml
    assert 'visible: modelData.magnetic === true' in view_qml
    assert 'phi: modelData.phi ?? 0' in view_qml
    assert 'hasMoment: modelData.has_moment === true' in view_qml
    # The side-view boxes draw no arrow: one frame per view.
    assert 'MagnetizationArrow' not in view_qml
    assert 'readonly property real dialColumnPx: anyBoxMagnetic ? ' in view_qml


def test_captions_and_guide_field_legend_are_gated_on_a_magnetic_box():
    view_qml = (GUI / 'Pages' / 'Sample' / 'MainContent' / 'StructureView.qml').read_text(encoding='utf-8')

    assert "qsTr('Side view')" in view_qml
    assert "qsTr('Top view')" in view_qml
    assert 'Gui.GuideFieldLegend {' in view_qml
    assert view_qml.count('visible: root.anyBoxMagnetic') == 2
    assert 'boxes.some(box => box.magnetic === true)' in view_qml


def test_magnetic_tooltip_leads_with_the_angle_the_arrow_draws():
    view_qml = (GUI / 'Pages' / 'Sample' / 'MainContent' / 'StructureView.qml').read_text(encoding='utf-8')

    assert "qsTr('Moment: %1° in the sample plane (θM %2°, ρM %3)')" in view_qml
    assert "qsTr('Magnetic, no moment (ρM %1)')" in view_qml
    assert 'Along the field %1, across %2 (mostly spin flip)' in view_qml


HARNESS = textwrap.dedent(
    '''
    import json
    import os
    import sys
    from pathlib import Path

    from PySide6.QtCore import QMetaObject, QTimer, QUrl, Q_ARG, Q_RETURN_ARG
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    import EasyApplication

    gui = Path(sys.argv[1])

    QML = """
    import QtQuick
    import "Pages/Sample/MainContent"

    Window {
        width: 1200
        height: 800
        visible: true

        StructureView {
            id: view
            height: 600
        }

        function box(kind, thickness, magnetic, repetitions) {
            const b = { label: kind, material: kind, color: '#DE8F05', color_end: '', sld: '1.00', isld: '0.00',
                        thickness: thickness, roughness: '1.0', assembly: 'A', assembly_index: 0, layer_index: 0,
                        kind: kind, repetitions: repetitions }
            const moment = { magnetic: true, has_moment: true, phi: 90, rho_m: 1, theta_m: 0, m_par: 0, m_perp: 1 }
            return magnetic ? Object.assign(b, moment) : b
        }

        function rect(item) {
            const p = item.mapToItem(view, 0, 0)
            return { x: p.x, y: p.y, w: item.width, h: item.height, visible: item.visible }
        }

        function find(items, test) {
            return Array.from(items).find(test)
        }

        // Thin magnetic layers next to each other and to a repeat badge, and a magnetic substrate
        function measure(width, magnetic) {
            view.width = width
            view.boxes = [box('superphase', 0, false, 1), box('layer', 1, magnetic, 1), box('layer', 1, magnetic, 1),
                          box('layer', 1, false, 3), box('layer', 500, false, 1), box('subphase', 0, magnetic, 1)]
            const flickable = find(view.children, c => c.flickableDirection !== undefined)
            const topRows = find(view.children, c => String(c).startsWith('QQuickColumn'))
            const stack = flickable.contentItem.children[0]
            stack.forceLayout()
            topRows.forceLayout()
            const rows = Array.from(stack.children).filter(c => c.selected !== undefined).map(b => ({
                box: rect(b),
                dial: rect(find(b.children, c => c.hasMoment !== undefined)),
                badge: rect(find(b.children, c => String(c.text).startsWith('×'))),
            }))
            const top = [].concat(...Array.from(topRows.children).map(row => Array.from(row.children))).map(rect)
            return { dialColumnPx: view.dialColumnPx, flickable: rect(flickable), rows: rows, top: top }
        }
    }
    """

    app = QGuiApplication(sys.argv)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty('isTestMode', False)
    engine.addImportPath(str(gui.parent))
    engine.addImportPath(str(Path(EasyApplication.__path__[0]).parent))
    engine.loadData(QML.encode(), QUrl.fromLocalFile(str(gui / 'harness.qml')))
    if not engine.rootObjects():
        print('HARNESS: QML failed to load')
        sys.exit(2)
    window = engine.rootObjects()[0]

    def measure(width, magnetic):
        value = QMetaObject.invokeMethod(
            window, 'measure', Q_RETURN_ARG('QVariant'), Q_ARG('QVariant', width), Q_ARG('QVariant', magnetic)
        )
        return value.toVariant() if hasattr(value, 'toVariant') else value

    def start():
        # 1200 px: the stack width is 0.4 x width; 250 px: it is width less the margins.
        result = {'wide': measure(1200, True), 'narrow': measure(250, True), 'plain': measure(1200, False)}
        print('RESULT ' + json.dumps(result), flush=True)
        app.quit()

    QTimer.singleShot(100, start)
    QTimer.singleShot(20000, lambda: (print('HARNESS: timed out'), os._exit(3)))
    sys.exit(app.exec())
    '''
)


@pytest.fixture(scope='module')
def layout(tmp_path_factory):
    pytest.importorskip('PySide6.QtQml')
    pytest.importorskip('EasyApplication')
    script = tmp_path_factory.mktemp('structure_view') / 'structure_view_harness.py'
    script.write_text(HARNESS, encoding='utf-8')
    environment = dict(os.environ)
    environment.setdefault('QT_QPA_PLATFORM', 'offscreen')
    environment.setdefault('QT_QUICK_BACKEND', 'software')
    environment['QT_FORCE_STDERR_LOGGING'] = '1'

    completed = subprocess.run(  # noqa: S603 - our own interpreter running our own script
        [sys.executable, str(script), str(GUI)],
        capture_output=True,
        text=True,
        encoding='utf-8',
        timeout=90,
        env=environment,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert [line for line in completed.stderr.splitlines() if 'StructureView.qml' in line or 'MomentDial.qml' in line] == []
    return json.loads(completed.stdout.split('RESULT ', 1)[1].splitlines()[0])


def centre_y(rect):
    return rect['y'] + rect['h'] / 2


#: Centre anchors snap to whole pixels (anchors.alignWhenCentered), so an item whose
#: height differs from its box's by an odd number of pixels sits half a pixel off.
CENTRE_TOLERANCE = 0.5


def overlap(a, b):
    return a['x'] < b['x'] + b['w'] and b['x'] < a['x'] + a['w'] and a['y'] < b['y'] + b['h'] and b['y'] < a['y'] + a['h']


@pytest.mark.parametrize('width', ['wide', 'narrow'])
def test_each_dial_is_centred_on_its_box_and_inside_the_view(layout, width):
    flickable = layout[width]['flickable']
    dials = [row for row in layout[width]['rows'] if row['dial']['visible']]
    assert len(dials) == 3  # two adjacent 22 px layers and the substrate
    for row in dials:
        assert abs(centre_y(row['dial']) - centre_y(row['box'])) <= CENTRE_TOLERANCE, row
        dial = row['dial']
        assert flickable['x'] <= dial['x'] and dial['x'] + dial['w'] <= flickable['x'] + flickable['w'], row


@pytest.mark.parametrize('width', ['wide', 'narrow'])
def test_header_legend_and_captions_do_not_overlap_or_reach_the_stack(layout, width):
    top = [rect for rect in layout[width]['top'] if rect['visible']]
    assert len(top) == 4  # model name (the mock has several models), H reference, two captions
    assert not any(overlap(a, b) for i, a in enumerate(top) for b in top[i + 1 :]), top
    assert all(rect['y'] + rect['h'] <= layout[width]['flickable']['y'] for rect in top), top


def test_the_repeat_badge_sits_on_its_own_box_right_of_the_dial_column(layout):
    wide = layout['wide']
    (row,) = [row for row in wide['rows'] if row['badge']['visible']]
    # The badge's height follows the font: 19 px in a 22 px box on Linux and macOS
    assert abs(centre_y(row['badge']) - centre_y(row['box'])) <= CENTRE_TOLERANCE, row
    assert row['badge']['x'] >= row['box']['x'] + row['box']['w'] + wide['dialColumnPx'], row


def test_a_stack_with_no_magnetic_layer_has_no_dial_column(layout):
    plain = layout['plain']
    assert plain['dialColumnPx'] == 0
    assert not any(row['dial']['visible'] for row in plain['rows'])
    assert [rect['visible'] for rect in plain['top']] == [True, False, False, False]  # only the model name
