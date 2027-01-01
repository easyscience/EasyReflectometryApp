"""While a fit or a sampling runs, nothing in the GUI may change or evaluate the models it writes to."""

import re
from pathlib import Path

import pytest

GUI = Path(__file__).resolve().parents[2] / 'src' / 'easyreflectometry_app' / 'Gui'
LOCK = '!Globals.BackendWrapper.analysisFittingRunning'


@pytest.mark.parametrize(
    'path, anchor, count',
    [
        ('Pages/Project/Layout.qml', 'sideBar: EaComponents.SideBar {', 1),
        ('CalculationEngineControl.qml', 'Column {', 1),
        ('ExperimentModelComboBox.qml', 'required property int row', 1),
        ('ApplicationWindow.qml', 'enabled: Globals.References.resetActive', 1),
        ('Pages/Analysis/Sidebar/Basic/Groups/Fittables.qml', 'id: fitAllCheckBox', 1),
        ('Pages/Analysis/Sidebar/Basic/Groups/Fittables.qml', 'id: detachButton', 1),
        ('Pages/Summary/Sidebar/Basic/Layout.qml', 'enabled: Globals.BackendWrapper.summaryCreated', 3),
    ],
)
def test_the_control_is_locked(path, anchor, count):
    source = (GUI / path).read_text(encoding='utf-8')
    # The lock follows its anchor within the same object, before any child of it opens.
    locked = re.findall(re.escape(anchor) + r'[^{}]*?' + re.escape(LOCK), source)
    assert len(locked) == source.count(anchor) == count
