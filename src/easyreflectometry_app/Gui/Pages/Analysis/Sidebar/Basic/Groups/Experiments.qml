import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements

import Gui as Gui
import Gui.Globals as Globals

EaElements.GroupBox {
    title: selectedCount <= 1 ? qsTr("Data Explorer") : qsTr("Data Explorer (%1 selected)").arg(selectedCount)
    visible: true
    collapsed: false

    readonly property int selectedCount: Globals.BackendWrapper.analysisSelectedExperimentIndices.length

    Gui.ExperimentsTable {
        fitColumn: true
        maxRowCountShow: 5  // the parameters below need the room

        // One call: the first selected experiment becomes the current one and its model the
        // current model (one without a model leaves the current model alone), and the charts
        // are refreshed once for all of it.
        onSelectionRequested: (indices) => Globals.BackendWrapper.analysisSelectExperiments(indices)

        // Staggered view, its own setting on this page
        Row {
            spacing: EaStyle.Sizes.fontPixelSize * 0.5
            visible: selectedCount > 1

            EaElements.CheckBox {
                id: staggeredCheckBox
                checked: Globals.Variables.staggerAnalysis
                text: qsTr("Staggered view")
                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.75
                ToolTip.text: qsTr("Shift each further experiment down, to compare them more easily")
                onToggled: Globals.Variables.staggerAnalysis = checked
            }

            EaElements.Slider {
                width: EaStyle.Sizes.fontPixelSize * 6
                anchors.verticalCenter: parent.verticalCenter
                from: 0.0
                to: 5.0
                stepSize: 0.05
                value: Globals.Variables.analysisStaggerDecades
                enabled: staggeredCheckBox.checked
                ToolTip.text: qsTr("Shift between experiments: %1 decades").arg(Number(value).toFixed(2))
                ToolTip.delay: Globals.Variables.toolTipDelay
                ToolTip.visible: hovered
                onMoved: Globals.Variables.analysisStaggerDecades = value
            }
        }
    }
}
