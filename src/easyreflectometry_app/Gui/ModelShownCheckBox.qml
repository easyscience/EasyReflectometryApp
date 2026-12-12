import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Components as EaComponents

import Gui.Globals as Globals

// Table cell showing or hiding a model on the Sample page's charts while several
// are selected; the model counterpart of ExperimentShownCheckBox. Hiding keeps it
// selected; only a selected row can be hidden, since only selected models are drawn.
EaComponents.TableViewCheckBox {
    id: box

    // The model's row in the Models selector
    required property int row
    // Whether the row is selected
    required property bool rowSelected

    width: EaStyle.Sizes.tableRowHeight
    enabled: rowSelected
    checked: Globals.BackendWrapper.sampleModelsShown[row] ?? true
    ToolTip.text: rowSelected
                  ? qsTr("Draw this model on the charts; it stays selected when hidden")
                  : qsTr("Select this model (Ctrl+Click) to show or hide it")
    onToggled: {
        Globals.BackendWrapper.sampleSetModelShown(row, checked)
        // Toggling replaces the binding; restore it so the box follows the backend.
        checked = Qt.binding(() => Globals.BackendWrapper.sampleModelsShown[row] ?? true)
    }

    // Whether a press on the row's MouseArea, which covers every cell, lands on
    // this box while it can be toggled. The row must then leave the selection
    // alone: selecting this row only would hide the column and every other model.
    function takesPress(area, mouse) {
        return box.visible && box.enabled && box.contains(area.mapToItem(box, mouse.x, mouse.y))
    }
}
