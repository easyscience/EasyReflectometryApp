"""Runtime check of the tutorial panel's Show me (Gui/Tutorial/TutorialPanel.qml) in a real QML engine.

Show me runs a step's actions one per timer tick. An action naming a slot that does not exist (one
renamed since the tutorial was written), one that throws (e.g. a Python slot given arguments of the
wrong type) and one the backend refuses (a `{success: false, message}` result) must each end Show me
with a message: once, the timer retried a throwing action for ever and the panel never said why
nothing happened. A step the user has partly done by hand is refused before any action
runs (`show-me: from-start`, decided by the backend's showMeRefusal). A field left with the
focus (a cell of the parameter table) neither disables Show me nor keeps its text to write
over what Show me sets: its edit is finished first.

This loads the real panel with the Mock backend. A QGuiApplication cannot coexist with the
QCoreApplication the other tests share, so the harness runs in a subprocess (as in
test_qml_examples_ui.py).
"""

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

GUI = Path(__file__).resolve().parents[2] / 'src' / 'easyreflectometry_app' / 'Gui'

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
    import Gui.Globals as Globals
    import Gui.Tutorial as Tutorial

    Window {
        width: 1200
        height: 800
        visible: true

        Tutorial.TutorialPanel {
            id: panel
            height: 800
            targetRoot: parent
            restart: () => {}
            windowWidth: 1200
        }

        // Show me with these actions, tick by tick until it stops (at most 5 ticks)
        function run(name) {
            const cases = {
                missing: [{ verb: 'call', args: ['sample.noSuchSlot'] }],
                // A malformed action: reading its missing arguments throws
                throwing: [{ verb: 'click' }],
                refused: [{ verb: 'call', args: ['sample.addConstraint', -1, '=', 'x'] }],
                done: [{ verb: 'call', args: ['tutorial.reportUi', 'page', 'project'] }],
            }
            panel.showMeError = ''
            panel._actions = cases[name]
            panel._waits = 0
            panel.showingMe = true
            let ticks = 0
            while (panel.showingMe && ticks < 5) {
                panel.runNextAction()
                ticks++
            }
            return { showingMe: panel.showingMe, error: panel.showMeError, left: panel._actions.length, ticks: ticks }
        }

        TextInput {
            id: field
            x: 600
            width: 100
            height: 20
            property string committed: ''
            onEditingFinished: committed = text
        }

        // Show me while the user is typing in a field
        function typeAndShowMe(text) {
            const enabled = panel.showMeEnabled
            field.text = text
            field.forceActiveFocus()
            const before = { focused: field.activeFocus, enabledAsWithoutIt: panel.showMeEnabled === enabled }
            panel.showMe()
            const after = { focused: field.activeFocus, committed: field.committed, error: panel.showMeError }
            panel.stopShowMe()
            return { before: before, after: after }
        }

        function refuse(text) {
            Globals.BackendWrapper.activeBackend.tutorial.showMeRefusalText = text
            panel.showMeError = ''
            panel.showMe()
            return { showingMe: panel.showingMe, error: panel.showMeError }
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

    def call(name, arg):
        value = QMetaObject.invokeMethod(window, name, Q_RETURN_ARG('QVariant'), Q_ARG('QVariant', arg))
        return value.toVariant() if hasattr(value, 'toVariant') else dict(value)

    def start():
        result = {name: call('run', name) for name in ('missing', 'throwing', 'refused', 'done')}
        result['typing'] = call('typeAndShowMe', '1')
        result['refusal'] = call('refuse', 'Started by hand.')
        print('RESULT ' + json.dumps(result), flush=True)
        app.quit()

    QTimer.singleShot(100, start)
    QTimer.singleShot(20000, lambda: (print('HARNESS: timed out'), os._exit(3)))
    sys.exit(app.exec())
    '''
)


@pytest.fixture(scope='module')
def result(tmp_path_factory):
    pytest.importorskip('PySide6.QtQml')
    pytest.importorskip('EasyApplication')
    script = tmp_path_factory.mktemp('tutorial_panel') / 'tutorial_panel_harness.py'
    script.write_text(HARNESS, encoding='utf-8')
    environment = dict(os.environ)
    environment.setdefault('QT_QPA_PLATFORM', 'offscreen')
    environment.setdefault('QT_QUICK_BACKEND', 'software')
    # Without a console, Qt on Windows logs to the debugger instead of stderr.
    environment['QT_FORCE_STDERR_LOGGING'] = '1'

    completed = subprocess.run(  # noqa: S603 - our own interpreter running our own script
        [sys.executable, str(script), str(GUI)],
        capture_output=True,
        text=True,
        encoding='utf-8',
        timeout=90,
        env=environment,
    )
    output = completed.stdout + completed.stderr
    assert completed.returncode == 0, output
    # Qt reports QML errors in the file (bad assignments, unknown properties) on stderr.
    assert [line for line in completed.stderr.splitlines() if 'TutorialPanel.qml' in line and 'Show me' not in line] == []
    return json.loads(completed.stdout.split('RESULT ', 1)[1].splitlines()[0])


def test_an_action_naming_no_slot_ends_show_me_with_a_message(result):
    missing = result['missing']
    assert missing['showingMe'] is False and missing['ticks'] == 1, missing
    assert missing['error'] == 'The action "sample.noSuchSlot" does not exist.', missing
    assert missing['left'] == 1, missing  # not marked done


def test_an_action_that_throws_ends_show_me_with_a_message(result):
    throwing = result['throwing']
    assert throwing['showingMe'] is False and throwing['ticks'] == 1, throwing
    assert throwing['error'].startswith('Show me failed: TypeError'), throwing


def test_an_action_the_backend_refuses_ends_show_me_with_its_message(result):
    refused = result['refused']
    assert refused['showingMe'] is False and refused['ticks'] == 1, refused
    assert refused['error'] == 'Select a dependent parameter first.', refused


def test_actions_that_succeed_run_to_the_end_without_a_message(result):
    done = result['done']
    assert done == {'showingMe': False, 'error': '', 'left': 0, 'ticks': 2}, done


def test_a_refused_step_runs_no_action_and_says_why(result):
    assert result['refusal'] == {'showingMe': False, 'error': 'Started by hand.'}


def test_show_me_finishes_the_edit_of_a_field_left_with_the_focus(result):
    typing = result['typing']
    assert typing['before']['focused'] is True, typing
    # Once disabled while a field had the focus: a table cell clicked and left kept Show me
    # grey, with no reason given (and a binding loop on showMeEnabled).
    assert typing['before']['enabledAsWithoutIt'] is True, typing
    assert typing['after'] == {'focused': False, 'committed': '1', 'error': ''}, typing
