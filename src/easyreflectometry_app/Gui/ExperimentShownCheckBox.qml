import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Components as EaComponents

import Gui.Globals as Globals

// Table cell showing or hiding an experiment on the charts while several are
// selected. Hiding keeps it selected and in the fit; only a selected row can
// be hidden, since only selected experiments are drawn.
EaComponents.TableViewCheckBox {
    id: box

    // The experiment's row in the experiment tables
    required property int row
    // Whether the row is selected
    required property bool rowSelected

    width: EaStyle.Sizes.tableRowHeight
    enabled: rowSelected
    checked: Globals.BackendWrapper.analysisExperimentsShown[row] ?? true
    ToolTip.text: rowSelected
                  ? qsTr("Draw this experiment on the charts; it stays selected and in the fit when hidden")
                  : qsTr("Select this experiment (Ctrl+Click) to show or hide it")
    onToggled: {
        Globals.BackendWrapper.analysisSetExperimentShown(row, checked)
        // Toggling replaces the binding; restore it so the box follows the backend.
        checked = Qt.binding(() => Globals.BackendWrapper.analysisExperimentsShown[row] ?? true)
    }

    // Whether a press on the row's MouseArea, which covers every cell, lands on
    // this box while it can be toggled. The row must then leave the selection
    // alone: selecting this row only would hide the column and every other
    // experiment.
    function takesPress(area, mouse) {
        return box.visible && box.enabled && box.contains(area.mapToItem(box, mouse.x, mouse.y))
    }
}
