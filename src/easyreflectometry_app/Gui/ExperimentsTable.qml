import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements
import EasyApplication.Gui.Components as EaComponents

import Gui as Gui
import Gui.Globals as Globals

// The Data Explorer of the Experiment and Analysis pages: the experiments, the controls
// to select and filter them, and the actions on several of them at once.
//
// Its rows come from the backend's experiments model, filtered by name. A row's place in
// a filtered table is not the experiment's index: the row's `row` role is, and that is
// what the selection and every backend call take.
Column {
    id: root

    // The Analysis page has a Fit box per row, the Experiment page a Delete button
    property bool fitColumn: false
    property alias maxRowCountShow: dataTable.maxRowCountShow
    // The page's own controls (its staggered view), between the selection controls and the table
    default property alias pageControls: pageControlsColumn.data

    // Asks the page to select the experiments at `indices`, the first one the current one.
    // The pages differ in what else follows a selection.
    signal selectionRequested(var indices)

    readonly property var tableModel: Globals.BackendWrapper.analysisExperimentsTableModel
    // The backend's selection, shared by both pages
    readonly property var selectedExperimentIndices: Globals.BackendWrapper.analysisSelectedExperimentIndices
    readonly property int experimentCount: Globals.BackendWrapper.analysisExperimentsAvailable.length
    // The Show column, while several experiments are selected; it takes its width from Name
    readonly property bool showColumnVisible: selectedExperimentIndices.length > 1
    // The experiment clicked last, where a Shift+Click range starts
    property int rangeAnchor: -1

    spacing: EaStyle.Sizes.fontPixelSize * 0.5

    // EasyApp's TableView sizes the flexible Name column once, counting hidden columns
    // too, and copies the header widths to the rows' cells once, replacing their own
    // width bindings. Redo both when the Show column comes or goes, or the rows' cells
    // drift right of their headers.
    onShowColumnVisibleChanged: Qt.callLater(layoutColumns)
    Component.onCompleted: Qt.callLater(layoutColumns)

    Connections {
        target: dataTable
        function onHeaderLabelItemsChanged() { Qt.callLater(root.layoutColumns) }
        function onCountChanged() { Qt.callLater(root.layoutColumns) }
    }

    function layoutColumns() {
        if (!dataTable.headerItem) {
            return
        }
        const labels = Array.from(dataTable.headerLabelItems).filter(label => label.visible)
        let fixedWidth = 0
        for (const label of labels) {
            if (!label.flexibleWidth) {
                fixedWidth += label.width
            }
        }
        const nameWidth = dataTable.width - fixedWidth
                          - EaStyle.Sizes.tableColumnSpacing * (labels.length - 1)
                          - EaStyle.Sizes.borderThickness * 2
        for (const label of labels) {
            if (label.flexibleWidth) {
                label.width = nameWidth
            }
        }
        dataTable.setAllColumnsWidthAndAlignment()
    }

    // The experiments the table lists (those the filter lets through), in its order
    function listedExperiments() {
        const experiments = []
        for (let tableRow = 0; tableRow < dataTable.count; tableRow++) {
            // A plain list model (the mock backend) has no filter: its rows are the experiments
            experiments.push(tableModel.mapToSource ? tableModel.mapToSource(tableModel.index(tableRow, 0)).row
                                                    : tableRow)
        }
        return experiments
    }

    function rowClicked(experiment, modifiers) {
        const listed = listedExperiments()
        const anchorPlace = listed.indexOf(rangeAnchor)
        if ((modifiers & Qt.ShiftModifier) && anchorPlace !== -1) {
            // From the experiment clicked last to this one, as listed. The anchor stays,
            // so a second Shift+Click changes the range's other end.
            const place = listed.indexOf(experiment)
            selectionRequested(listed.slice(Math.min(anchorPlace, place), Math.max(anchorPlace, place) + 1))
            return
        }
        rangeAnchor = experiment
        if (!(modifiers & Qt.ControlModifier)) {
            selectionRequested([experiment])
            return
        }
        const selection = Array.from(selectedExperimentIndices)
        const place = selection.indexOf(experiment)
        if (place !== -1) {
            selection.splice(place, 1)
        } else {
            selection.push(experiment)
        }
        // Ctrl+Click on the last selected experiment leaves it selected
        if (selection.length > 0) {
            selectionRequested(selection)
        }
    }

    // Selection controls
    Row {
        spacing: EaStyle.Sizes.fontPixelSize * 0.5
        visible: root.experimentCount > 1

        EaElements.Label {
            text: qsTr("Ctrl+Click, Shift+Click for multi-select")
            font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.75
            color: EaStyle.Colors.themeForegroundMinor
            anchors.verticalCenter: parent.verticalCenter
        }

        EaElements.TabButton {
            height: EaStyle.Sizes.fontPixelSize * 1.5
            width: height * 2
            borderColor: EaStyle.Colors.chartAxis
            fontIcon: "check-double"
            ToolTip.text: qsTr("Select all listed experiments")
            onClicked: root.selectionRequested(root.listedExperiments())
        }

        EaElements.TabButton {
            height: EaStyle.Sizes.fontPixelSize * 1.5
            width: height * 2
            borderColor: EaStyle.Colors.chartAxis
            fontIcon: "times"
            ToolTip.text: qsTr("Clear selection")
            enabled: root.selectedExperimentIndices.length > 1
            // Back to the current experiment alone
            onClicked: root.selectionRequested([root.selectedExperimentIndices[0]])
        }

        // The charts draw a limited number of experiments, the fit uses the ticked ones
        EaElements.Label {
            visible: root.selectedExperimentIndices.length > 1
            text: qsTr("%1 plotted · %2 selected · %3 in fit")
                  .arg(Globals.BackendWrapper.analysisDrawnExperimentIndices.length)
                  .arg(root.selectedExperimentIndices.length)
                  .arg(Globals.BackendWrapper.analysisExperimentsIncludedInFit.filter(Boolean).length)
            font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.7
            color: EaStyle.Colors.themeAccent
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    // Filter by name, once the experiments no longer fit on a screen. One filter for
    // both pages: they show the same rows.
    EaElements.TextField {
        id: filterField
        visible: root.experimentCount > 10 || text !== ""
        width: EaStyle.Sizes.sideBarContentWidth
        placeholderText: qsTr("Filter experiments by name")
        text: Globals.Variables.experimentsFilter
        onTextEdited: {
            Globals.Variables.experimentsFilter = text
            // Typing replaces the binding; restore it so the field follows the other page's.
            text = Qt.binding(() => Globals.Variables.experimentsFilter)
        }
        onTextChanged: filterTimer.restart()

        Timer {
            id: filterTimer
            interval: 200  // not on every key
            onTriggered: if (root.tableModel.setFilterFixedString) root.tableModel.setFilterFixedString(filterField.text)
        }
    }

    // Actions on all the selected experiments. Each says how many it changes: a filter
    // can hide some of them.
    Row {
        spacing: EaStyle.Sizes.fontPixelSize * 0.5
        visible: root.selectedExperimentIndices.length > 1

        readonly property int count: root.selectedExperimentIndices.length

        EaElements.SideBarButton {
            visible: root.fitColumn
            fontIcon: "check"
            text: qsTr("Include %1 in fit").arg(parent.count)
            onClicked: Globals.BackendWrapper.analysisSetExperimentsIncludedInFit(root.selectedExperimentIndices, true)
        }

        EaElements.SideBarButton {
            visible: root.fitColumn
            fontIcon: "times"
            text: qsTr("Exclude %1").arg(parent.count)
            onClicked: Globals.BackendWrapper.analysisSetExperimentsIncludedInFit(root.selectedExperimentIndices, false)
        }

        EaElements.ComboBox {
            width: EaStyle.Sizes.fontPixelSize * 11
            anchors.verticalCenter: parent.verticalCenter
            model: Globals.BackendWrapper.sampleModelNames
            // An action, not a state: it always reads as what choosing an entry does
            displayText: qsTr("Set model for %1").arg(parent.count)
            onActivated: (modelIndex) => Globals.BackendWrapper.analysisSetModelOnExperiments(root.selectedExperimentIndices, modelIndex)
        }

        EaElements.SideBarButton {
            visible: !root.fitColumn
            fontIcon: "minus-circle"
            text: qsTr("Delete %1…").arg(parent.count)
            onClicked: deleteDialog.open()
        }
    }

    Column {
        id: pageControlsColumn
        visible: visibleChildren.length > 0
        spacing: root.spacing
    }

    EaComponents.TableView {
        id: dataTable
        defaultInfoText: root.experimentCount ? qsTr("No experiment matches the filter") : qsTr("No Experiments Loaded")
        model: root.tableModel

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
                text: qsTr("Model")
            }

            EaComponents.TableViewLabel {
                text: qsTr("Color")
                width: EaStyle.Sizes.fontPixelSize * 2.5
            }

            EaComponents.TableViewLabel {
                visible: root.fitColumn
                text: qsTr("Fit")
                width: EaStyle.Sizes.tableRowHeight
            }

            EaComponents.TableViewLabel {
                visible: root.showColumnVisible
                text: qsTr("Show")
                width: EaStyle.Sizes.tableRowHeight
            }

            EaComponents.TableViewLabel {
                visible: !root.fitColumn
                text: qsTr("Del.")
                width: EaStyle.Sizes.tableRowHeight
            }
        }

        // One cell per header label, in the same order: the table sizes them by position
        delegate: EaComponents.TableViewDelegate {
            id: rowDelegate
            // For the model combo box, where `model` is the list of its own entries
            readonly property var experimentRow: model

            EaComponents.TableViewLabel {
                width: EaStyle.Sizes.fontPixelSize * 3.5
                // '⇅N' badge marks polarized experiments and their measured channel count
                text: (model.row + 1) + (model.channelCount ? ' ⇅' + model.channelCount : '')
                ToolTip.text: model.channelCount
                              ? qsTr("Polarized experiment: %1 spin channel(s)").arg(model.channelCount)
                              : ""

                // Selection overlay on the No. cell (anchoring to the row is not allowed:
                // it is not a parent or sibling)
                Rectangle {
                    visible: model.selected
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
                width: EaStyle.Sizes.fontPixelSize * 11
                text: model.name
                onEditingFinished: Globals.BackendWrapper.analysisSetExperimentNameAtIndex(model.row, text)

                // The experiment's line colour on the chart, while the chart draws it
                color: model.color || EaStyle.Colors.themeForeground
                font.bold: true
            }

            Gui.ExperimentModelComboBox {
                experiment: rowDelegate.experimentRow.row
                modelIndex: rowDelegate.experimentRow.modelIndex
                width: EaStyle.Sizes.fontPixelSize * 9.5
            }

            EaComponents.TableViewLabel {
                backgroundColor: model.modelColor
            }

            EaComponents.TableViewCheckBox {
                id: fitCheckBox
                visible: root.fitColumn
                width: EaStyle.Sizes.tableRowHeight
                checked: model.includedInFit
                ToolTip.text: qsTr("Include this experiment in the next fit")
                onToggled: {
                    Globals.BackendWrapper.analysisSetExperimentIncludedInFit(model.row, checked)
                    // Toggling replaces the binding; restore it so the box follows the backend.
                    checked = Qt.binding(() => model.includedInFit)
                }
            }

            Gui.ExperimentShownCheckBox {
                id: shownCheckBox
                visible: root.showColumnVisible
                experiment: model.row
                shown: model.shown
                rowSelected: model.selected
            }

            EaComponents.TableViewButton {
                visible: !root.fitColumn
                fontIcon: "minus-circle"
                ToolTip.text: qsTr("Remove this dataset")
                onClicked: Globals.BackendWrapper.analysisRemoveExperiments([model.row])
            }

            mouseArea.onPressed: (mouse) => {
                // The row's MouseArea lies over the cells and passes the press on to
                // them; a press on the Fit or Show box only toggles that box.
                if (shownCheckBox.takesPress(mouseArea, mouse)
                        || (fitCheckBox.visible && fitCheckBox.contains(mouseArea.mapToItem(fitCheckBox, mouse.x, mouse.y)))) {
                    return
                }
                root.rowClicked(model.row, mouse.modifiers)
            }
        }
    }

    EaElements.Dialog {
        id: deleteDialog

        // The selection as it is when the dialog opens: these are what OK deletes
        property var targets: []
        readonly property var names: Globals.BackendWrapper.analysisExperimentsAvailable

        title: qsTr("Delete %1 experiments?").arg(targets.length)
        standardButtons: Dialog.Ok | Dialog.Cancel
        onAboutToShow: targets = Array.from(root.selectedExperimentIndices).sort((a, b) => a - b)
        onAccepted: Globals.BackendWrapper.analysisRemoveExperiments(targets)

        EaElements.Label {
            text: deleteDialog.targets.slice(0, 5).map(index => '• ' + deleteDialog.names[index]).join('\n')
                  + (deleteDialog.targets.length > 5 ? '\n' + qsTr("… and %1 more").arg(deleteDialog.targets.length - 5) : '')
        }
    }
}
