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

    // The staggered view is for several experiments
    onSelectedCountChanged: if (selectedCount <= 1) Globals.Variables.useStaggeredPlotting = false

    function selectExperiments(indices) {
        Globals.BackendWrapper.analysisSetSelectedExperimentIndices(indices)
        // The first selected experiment is the current one. A changed selection has set it
        // already (and refreshed the charts); this covers a selection that did not change.
        Globals.BackendWrapper.analysisSetExperimentsCurrentIndex(indices[0])
    }

    Gui.ExperimentsTable {
        objectName: 'experiment.dataExplorer'  // a tutorial target
        maxRowCountShow: 10

        onSelectionRequested: (indices) => selectExperiments(indices)

        // Staggered view, its own setting on this page
        Row {
            spacing: EaStyle.Sizes.fontPixelSize * 0.5
            visible: selectedCount > 1

            EaElements.CheckBox {
                id: staggeredPlottingCheckbox
                checked: Globals.Variables.useStaggeredPlotting
                text: qsTr("Staggered view")
                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.75
                ToolTip.text: qsTr("Vertically offset experiment lines for easier comparison")
                onToggled: {
                    Globals.Variables.useStaggeredPlotting = checked
                    // Toggling replaces the binding; restore it so the box follows the setting.
                    checked = Qt.binding(() => Globals.Variables.useStaggeredPlotting)
                    // Re-send the selection, so the chart redraws
                    selectExperiments(Array.from(Globals.BackendWrapper.analysisSelectedExperimentIndices))
                }
            }

            EaElements.Slider {
                width: EaStyle.Sizes.fontPixelSize * 6
                anchors.verticalCenter: parent.verticalCenter
                from: 0.0
                to: 5.0
                value: Globals.Variables.staggeringFactor !== undefined ? Globals.Variables.staggeringFactor : 0.5
                stepSize: 0.05
                enabled: staggeredPlottingCheckbox.checked
                ToolTip.text: qsTr("Adjust staggering distance (%1)").arg(Number(value).toFixed(2))
                ToolTip.delay: Globals.Variables.toolTipDelay
                ToolTip.visible: hovered
                onValueChanged: Globals.Variables.staggeringFactor = value
            }
        }
    }
}
