import QtQuick
import QtQuick.Controls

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

    // Track selection state locally and keep backend in sync
    property var selectedExperimentIndices: []
    property bool wasMultiSelected: false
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

    Column {
        spacing: EaStyle.Sizes.fontPixelSize * 0.5

        // Multi-selection controls (mirrors ExperimentalDataExplorer)
        Row {
            spacing: EaStyle.Sizes.fontPixelSize * 0.5
            visible: Globals.BackendWrapper.analysisExperimentsAvailable.length > 1

            EaElements.Label {
                text: qsTr("Ctrl+Click for multi-select")
                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.75
                color: EaStyle.Colors.themeForegroundMinor
                anchors.verticalCenter: parent.verticalCenter
            }

            EaElements.TabButton {
                height: EaStyle.Sizes.fontPixelSize * 1.5
                width: height * 2
                borderColor: EaStyle.Colors.chartAxis
                fontIcon: "check-double"
                ToolTip.text: qsTr("Select all experiments")
                enabled: selectedExperimentIndices.length < Globals.BackendWrapper.analysisExperimentsAvailable.length
                onClicked: selectAllExperiments()
            }

            EaElements.TabButton {
                height: EaStyle.Sizes.fontPixelSize * 1.5
                width: height * 2
                borderColor: EaStyle.Colors.chartAxis
                fontIcon: "times"
                ToolTip.text: qsTr("Clear selection")
                enabled: selectedExperimentIndices.length > 1
                onClicked: {
                    clearAllSelections()
                    if (Globals.BackendWrapper.analysisExperimentsAvailable.length > 0) {
                        selectSingleExperiment(0)
                    }
                }
            }

            EaElements.Label {
                visible: selectedExperimentIndices.length > 1 &&
                         selectedExperimentIndices.length < Globals.BackendWrapper.analysisExperimentsAvailable.length
                text: qsTr("Selected: %1").arg(selectedExperimentIndices.map(i => i + 1).join(", "))
                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.7
                color: EaStyle.Colors.themeAccent
                anchors.verticalCenter: parent.verticalCenter
            }

            EaElements.Label {
                visible: selectedExperimentIndices.length > 1 &&
                         selectedExperimentIndices.length === Globals.BackendWrapper.analysisExperimentsAvailable.length
                text: qsTr("All experiments selected")
                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.7
                color: EaStyle.Colors.themeForegroundHovered
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        // Staggered view, shared with the Experiment page
        Row {
            spacing: EaStyle.Sizes.fontPixelSize * 0.5
            visible: selectedExperimentIndices.length > 1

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

        Row {
            spacing: EaStyle.Sizes.fontPixelSize

            EaComponents.TableView {
                id: dataTable
                defaultInfoText: qsTr("No Experiments Loaded")
                model: Globals.BackendWrapper.analysisExperimentsAvailable.length

                onModelChanged: {
                    if (model === 0) {
                        clearAllSelections()
                    } else {
                        var validSelection = []
                        for (var i = 0; i < selectedExperimentIndices.length; i++) {
                            if (selectedExperimentIndices[i] < model) {
                                validSelection.push(selectedExperimentIndices[i])
                            }
                        }
                        if (validSelection.length !== selectedExperimentIndices.length) {
                            selectedExperimentIndices = validSelection
                            if (validSelection.length === 0 && model > 0) {
                                selectSingleExperiment(0)
                            } else {
                                updateBackendWithSelectedExperiments()
                            }
                        }
                    }
                }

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

                    EaComponents.TableViewLabel {
                        id: colorLab
                        text: "Color"
                        width: EaStyle.Sizes.fontPixelSize * 2.5
                    }

                    EaComponents.TableViewLabel {
                        text: qsTr("Fit")
                        width: EaStyle.Sizes.tableRowHeight
                    }

                    EaComponents.TableViewLabel {
                        objectName: 'showHeaderLabel'  // the header's ids are out of reach here
                        visible: showColumnVisible
                        text: qsTr("Show")
                        width: EaStyle.Sizes.tableRowHeight
                    }
                }

                delegate: EaComponents.TableViewDelegate {
                    property bool isSelected: selectedExperimentIndices.indexOf(index) !== -1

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

                        // Selection overlay on the No. cell, as in the Experiment page's table
                        // (anchoring to parent.parent, the row, is not allowed: it is not a parent
                        // or sibling, so the overlay never showed and Qt warned instead)
                        Rectangle {
                            visible: isSelected
                            anchors.fill: parent
                            color: EaStyle.Colors.themeForegroundHovered
                            opacity: 0.2
                            z: -1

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

                        // Match experiment line color on the chart
                        color: Globals.Variables.experimentColor(index)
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

                    EaComponents.TableViewCheckBox {
                        id: fitCheckBox
                        width: EaStyle.Sizes.tableRowHeight
                        checked: Globals.BackendWrapper.analysisExperimentsIncludedInFit[index] ?? true
                        ToolTip.text: qsTr("Include this experiment in the next fit")
                        onToggled: Globals.BackendWrapper.analysisSetExperimentIncludedInFit(index, checked)
                    }

                    Gui.ExperimentShownCheckBox {
                        id: shownCheckBox
                        visible: showColumnVisible
                        row: index
                        rowSelected: isSelected
                    }

                    mouseArea.onPressed: (mouse) => {
                        // The row's MouseArea lies over the cells and passes the press on
                        // to them; a press on the Fit or Show box only toggles that box.
                        if (shownCheckBox.takesPress(mouseArea, mouse)
                                || fitCheckBox.contains(mouseArea.mapToItem(fitCheckBox, mouse.x, mouse.y))) {
                            return
                        }
                        if (mouse.modifiers & Qt.ControlModifier) {
                            toggleExperimentSelection(index)
                        } else {
                            selectSingleExperiment(index)
                        }
                    }
                }
            }
        }
    }

    function toggleExperimentSelection(experimentIndex) {
        var currentSelection = selectedExperimentIndices.slice()
        var indexPos = currentSelection.indexOf(experimentIndex)

        if (indexPos !== -1) {
            currentSelection.splice(indexPos, 1)
        } else {
            currentSelection.push(experimentIndex)
        }

        if (currentSelection.length > 1) {
            wasMultiSelected = true
        }

        selectedExperimentIndices = currentSelection
        updateBackendWithSelectedExperiments()
    }

    function selectSingleExperiment(experimentIndex) {
        selectedExperimentIndices = [experimentIndex]
        updateBackendWithSelectedExperiments()
    }

    function selectAllExperiments() {
        var allIndices = []
        for (var i = 0; i < Globals.BackendWrapper.analysisExperimentsAvailable.length; i++) {
            allIndices.push(i)
        }
        wasMultiSelected = true
        selectedExperimentIndices = allIndices
        updateBackendWithSelectedExperiments()
    }

    function clearAllSelections() {
        wasMultiSelected = false
        selectedExperimentIndices = []
        // Don't send empty array to backend - let subsequent selection handle it
    }

    function updateBackendWithSelectedExperiments() {
        if (selectedExperimentIndices.length === 0) {
            return
        }

        // console.log(`📊 Updating backend with selection: [${selectedExperimentIndices.join(', ')}]`)
        Globals.BackendWrapper.analysisSetSelectedExperimentIndices(selectedExperimentIndices)

        var primaryIndex = selectedExperimentIndices[0]

        if (selectedExperimentIndices.length === 1) {
            if (wasMultiSelected) {
                var tempIndex = (primaryIndex === 0) ? 1 : 0
                if (tempIndex < Globals.BackendWrapper.analysisExperimentsAvailable.length) {
                    Globals.BackendWrapper.analysisSetExperimentsCurrentIndex(tempIndex)
                }
                wasMultiSelected = false
            }
            Globals.BackendWrapper.analysisSetExperimentsCurrentIndex(primaryIndex)
        } else {
            wasMultiSelected = true
            Globals.BackendWrapper.analysisSetExperimentsCurrentIndex(primaryIndex)
        }

        // Follow the experiment's model; one without a model leaves the current model alone.
        var modelIndexFromExperiment = Globals.BackendWrapper.analysisModelForExperiment
        if (modelIndexFromExperiment >= 0) {
            Globals.BackendWrapper.sampleSetCurrentModelIndex(modelIndexFromExperiment)
        }
    }

    Component.onCompleted: {
        if (Globals.BackendWrapper.analysisExperimentsAvailable.length > 0) {
            selectSingleExperiment(0)
        }
        Qt.callLater(layoutColumns)
    }
}
