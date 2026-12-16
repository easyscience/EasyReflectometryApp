import QtQuick 2.14
import QtQuick.Controls 2.14

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements
import EasyApplication.Gui.Components as EaComponents

import Gui as Gui
import Gui.Globals as Globals

EaElements.GroupBox {
    title: selectedExperimentIndices.length <= 1 ? 
           qsTr("Data Explorer") : 
           qsTr("Data Explorer (%1 selected)").arg(selectedExperimentIndices.length)
    visible: true
    collapsed: false
    
    // The backend's selection, shared with the Analysis page; all experiments by default
    readonly property var selectedExperimentIndices: Globals.BackendWrapper.analysisSelectedExperimentIndices
    // The Show column, while several experiments are selected; it takes its width from Name
    readonly property bool showColumnVisible: selectedExperimentIndices.length > 1

    // EasyApp's TableView sizes the flexible Name column once, counting the Show
    // column even while it is hidden, and copies the header widths to the rows'
    // cells once, replacing their own width bindings. Redo both when the Show
    // column comes or goes, or the rows' cells drift right of their headers.
    onShowColumnVisibleChanged: Qt.callLater(layoutColumns)

    Connections {
        target: dataTable
        function onHeaderLabelItemsChanged() { Qt.callLater(layoutColumns) }
        function onCountChanged() { Qt.callLater(layoutColumns) }
    }

    function layoutColumns() {
        if (!dataTable.headerItem) {
            return
        }
        const labels = dataTable.headerLabelItems
        let fixedWidth = 0
        let columnCount = 0
        for (const label of labels) {
            if (label.objectName === 'showHeaderLabel' && !showColumnVisible) {
                continue
            }
            columnCount++
            if (!label.flexibleWidth) {
                fixedWidth += label.width
            }
        }
        const nameWidth = dataTable.width - fixedWidth
                          - EaStyle.Sizes.tableColumnSpacing * (columnCount - 1)
                          - EaStyle.Sizes.borderThickness * 2
        for (const label of labels) {
            if (label.flexibleWidth) {
                label.width = nameWidth
            }
        }
        dataTable.setAllColumnsWidthAndAlignment()
    }
    
    // Watch for changes in selection to automatically disable staggered mode
    onSelectedExperimentIndicesChanged: {
        if (selectedExperimentIndices.length <= 1 && Globals.Variables.useStaggeredPlotting) {
            console.log(`🔄 Selection changed to single experiment - disabling staggered plotting`)
            Globals.Variables.useStaggeredPlotting = false
        }
    }
    
    Column {
        spacing: EaStyle.Sizes.fontPixelSize * 0.5
        
        // Multi-selection controls
        Row {
            spacing: EaStyle.Sizes.fontPixelSize * 0.5
            visible: Globals.BackendWrapper.analysisExperimentsAvailable.length > 1
            
            // Helper text for multi-selection
            EaElements.Label {
                text: qsTr("Ctrl+Click for multi-select")
                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.75
                color: EaStyle.Colors.themeForegroundMinor
                anchors.verticalCenter: parent.verticalCenter
            }
            
            // Select all button
            EaElements.TabButton {
                height: EaStyle.Sizes.fontPixelSize * 1.5
                width: height * 2
                borderColor: EaStyle.Colors.chartAxis
                fontIcon: "check-double"
                ToolTip.text: qsTr("Select all experiments")
                onClicked: selectAllExperiments()
                enabled: selectedExperimentIndices.length < Globals.BackendWrapper.analysisExperimentsAvailable.length
            }
            
            // Clear selection button
            EaElements.TabButton {
                height: EaStyle.Sizes.fontPixelSize * 1.5
                width: height * 2
                borderColor: EaStyle.Colors.chartAxis
                fontIcon: "times"
                ToolTip.text: qsTr("Clear selection")
                onClicked: selectSingleExperiment(0)
                enabled: selectedExperimentIndices.length > 1
            }
            
            // The charts draw a limited number of experiments, the fit uses the ticked ones
            EaElements.Label {
                text: qsTr("%1 plotted · %2 selected · %3 in fit")
                      .arg(Globals.BackendWrapper.analysisDrawnExperimentIndices.length)
                      .arg(selectedExperimentIndices.length)
                      .arg(Globals.BackendWrapper.analysisExperimentsIncludedInFit.filter(Boolean).length)
                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.7
                color: EaStyle.Colors.themeAccent
                anchors.verticalCenter: parent.verticalCenter
                visible: selectedExperimentIndices.length > 1
            }
        }

        // Staggered plotting toggle
        Row {
            spacing: EaStyle.Sizes.fontPixelSize * 0.5
            visible: selectedExperimentIndices.length > 1

            EaElements.CheckBox {
                id: staggeredPlottingCheckbox
                enabled: selectedExperimentIndices.length > 1
                checked: Globals.Variables.useStaggeredPlotting && selectedExperimentIndices.length > 1
                text: qsTr("Staggered view")
                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.75
                ToolTip.text: qsTr("Vertically offset experiment lines for easier comparison")
                onCheckedChanged: {
                    if (selectedExperimentIndices.length > 1) {
                        Globals.Variables.useStaggeredPlotting = checked
                        console.log(`📊 Staggered plotting mode changed to: ${checked}`)
                        console.log(`🔄 Updating backend with multi-experiment selection`)
                        updateBackendWithSelectedExperiments()
                    } else {
                        console.log(`⚠️ Single experiment mode - staggering not applicable`)
                    }
                }
            }

            // Staggering distance slider
            EaElements.Slider {
                id: staggeringSlider
                width: EaStyle.Sizes.fontPixelSize * 6
                anchors.verticalCenter: parent.verticalCenter
                from: 0.0
                to: 5.0
                value: Globals.Variables.staggeringFactor !== undefined ? Globals.Variables.staggeringFactor : 0.5
                stepSize: 0.05
                enabled: staggeredPlottingCheckbox.checked && selectedExperimentIndices.length > 1
                ToolTip.text: "Adjust staggering distance (" + Number(value).toFixed(2) + ")"
                ToolTip.delay: Globals.Variables.toolTipDelay
                ToolTip.visible: hovered

                onValueChanged: {
                    // Always update the global variable to trigger watchers
                    Globals.Variables.staggeringFactor = value
                    // console.log(`📏 Staggering factor changed to: ${value.toFixed(2)}`)
                }
            }
        }

        Row {
            spacing: EaStyle.Sizes.fontPixelSize

            EaComponents.TableView {
                id: dataTable
                objectName: 'experiment.dataExplorer'  // a tutorial target
                defaultInfoText: qsTr("No Experiments Loaded")
                // The backend keeps the selection to the experiments that exist
                model: Globals.BackendWrapper.analysisExperimentsAvailable.length

            // Headers
            header: EaComponents.TableViewHeader {

                EaComponents.TableViewLabel {
                    text: qsTr('No.')
                    width: EaStyle.Sizes.fontPixelSize * 2.5
                }

                EaComponents.TableViewLabel {
                    flexibleWidth: true
                    horizontalAlignment: Text.AlignLeft
                    text: qsTr('Name')
                }

                EaComponents.TableViewLabel {
                    width: EaStyle.Sizes.fontPixelSize * 9.5
                    horizontalAlignment: Text.AlignHCenter
                    text: "Model"
                }

                // Placeholder for row color
                EaComponents.TableViewLabel {
                    id: colorLab
                    text: "Color"
                    width: EaStyle.Sizes.fontPixelSize * 2.5
                }

                EaComponents.TableViewLabel {
                    objectName: 'showHeaderLabel'  // the header's ids are out of reach here
                    visible: showColumnVisible
                    text: qsTr("Show")
                    width: EaStyle.Sizes.tableRowHeight
                }

                // Placeholder for row delete button
                EaComponents.TableViewLabel {
                    text: "Del."
                    width: EaStyle.Sizes.tableRowHeight
                }
            }

            delegate: EaComponents.TableViewDelegate {

                // Property to track if this row is selected
                property bool isSelected: {
                    for (var i = 0; i < selectedExperimentIndices.length; i++) {
                        if (selectedExperimentIndices[i] === index) {
                            return true
                        }
                    }
                    return false
                }

                EaComponents.TableViewLabel {
                    id: noLabel
                    width: EaStyle.Sizes.fontPixelSize * 3.5
                    // '⇅N' badge marks polarized experiments and their measured channel count
                    text: (index + 1) + (Globals.BackendWrapper.analysisExperimentsPolarized[index]
                                         ? ' ⇅' + (Globals.BackendWrapper.analysisExperimentsChannelCount[index] ?? '')
                                         : '')
                    ToolTip.text: Globals.BackendWrapper.analysisExperimentsPolarized[index]
                                  ? qsTr("Polarized experiment: %1 spin channel(s)").arg(Globals.BackendWrapper.analysisExperimentsChannelCount[index] ?? 0)
                                  : ""

                    // Selection background overlay - placed as child to avoid layout interference
                    Rectangle {
                        visible: isSelected
                        anchors.fill: parent
                        color: EaStyle.Colors.themeForegroundHovered
                        opacity: 0.2
                        z: -1
                        
                        // Visual selection indicator bar
                        Rectangle {
                            anchors.left: parent.left
                            anchors.verticalCenter: parent.verticalCenter
                            width: 3
                            height: parent.height * 0.8
                            color: EaStyle.Colors.themeAccent
                        }
                    }
                }

                EaComponents.TableViewTextInput {
                    horizontalAlignment: Text.AlignLeft
                    id: labelLabel
                    width: EaStyle.Sizes.fontPixelSize * 11
                    text: index > -1 ? Globals.BackendWrapper.analysisExperimentsAvailable[index] : ""
                    onEditingFinished: Globals.BackendWrapper.analysisSetExperimentNameAtIndex(index, text)

                    // The experiment's line colour on the chart, while the chart draws it
                    color: Globals.BackendWrapper.analysisExperimentColors[index] || EaStyle.Colors.themeForeground
                    font.bold: true
                }

                Gui.ExperimentModelComboBox {
                    id: modelAccess
                    row: index
                    width: EaStyle.Sizes.fontPixelSize * 9.5
                }

                EaComponents.TableViewLabel {
                    id: colorLabel
                    backgroundColor: Globals.BackendWrapper.modelColorsForExperiment[index] ?? 'transparent'
                }

                Gui.ExperimentShownCheckBox {
                    id: shownColumn
                    visible: showColumnVisible
                    row: index
                    rowSelected: isSelected
                }

                EaComponents.TableViewButton {
                    id: deleteRowColumn
                    fontIcon: "minus-circle"
                    ToolTip.text: qsTr("Remove this dataset")
                    onClicked: Globals.BackendWrapper.analysisRemoveExperiment(index)
                }
                mouseArea.onPressed: (mouse) => {
                    // The row's MouseArea lies over the cells and passes the press on
                    // to them; a press on the Show box only toggles that box.
                    if (shownColumn.takesPress(mouseArea, mouse)) {
                        return
                    }
                    // Handle multi-selection with Ctrl key
                    if (mouse.modifiers & Qt.ControlModifier) {
                        // Multi-selection mode: toggle selection of this experiment
                        toggleExperimentSelection(index)
                    } else {
                        // Single selection mode: select only this experiment
                        selectSingleExperiment(index)
                    }
                }

            }
            // onCurrentIndexChanged: {
            //     Globals.BackendWrapper.analysisSetExperimentsCurrentIndex(model.index)
            // }

            }
        }
    }
    
    function toggleExperimentSelection(experimentIndex) {
        var currentSelection = Array.from(selectedExperimentIndices)
        var indexPos = currentSelection.indexOf(experimentIndex)

        if (indexPos !== -1) {
            currentSelection.splice(indexPos, 1)
        } else {
            currentSelection.push(experimentIndex)
        }
        // Ctrl+click on the last selected experiment leaves it selected
        if (currentSelection.length > 0) {
            selectExperiments(currentSelection)
        }
    }

    function selectSingleExperiment(experimentIndex) {
        selectExperiments([experimentIndex])
    }

    function selectAllExperiments() {
        var allIndices = []
        for (var i = 0; i < Globals.BackendWrapper.analysisExperimentsAvailable.length; i++) {
            allIndices.push(i)
        }
        selectExperiments(allIndices)
    }

    function selectExperiments(indices) {
        Globals.BackendWrapper.analysisSetSelectedExperimentIndices(indices)
        // The first selected experiment is the current one. A changed selection has set it
        // already (and refreshed the charts); this covers a selection that did not change.
        Globals.BackendWrapper.analysisSetExperimentsCurrentIndex(indices[0])
    }

    // Re-sends the selection, so the charts redraw (e.g. for the staggered view)
    function updateBackendWithSelectedExperiments() {
        if (selectedExperimentIndices.length > 0) {
            selectExperiments(Array.from(selectedExperimentIndices))
        }
    }

    // Opening the page keeps the backend's selection: all experiments unless the user chose
    Component.onCompleted: Qt.callLater(layoutColumns)
}
