import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements
import EasyApplication.Gui.Components as EaComponents

import Gui as Gui
import Gui.Globals as Globals

EaElements.GroupBox {
    title: selectedModelIndices.length <= 1
           ? qsTr("Models selector")
           : qsTr("Models selector (%1 selected)").arg(selectedModelIndices.length)
    collapsible: true
    collapsed: true
    ToolTip.text: qsTr("Section to select and define multiple models or contrasts")

    // The models drawn on the charts; the current (edited) model is always one of them
    readonly property var selectedModelIndices: Globals.BackendWrapper.sampleSelectedModelIndices
    // The Show column, while several models are selected; it takes its width from Label
    readonly property bool showColumnVisible: selectedModelIndices.length > 1

    // EasyApp's TableView sizes the flexible Label column once, counting the Show
    // column even while it is hidden, and copies the header widths to the rows'
    // cells once, replacing their own width bindings. Redo both when the Show
    // column comes or goes (as the Experiment page's Data Explorer does).
    onShowColumnVisibleChanged: Qt.callLater(layoutColumns)

    Connections {
        target: modelView
        function onHeaderLabelItemsChanged() { Qt.callLater(layoutColumns) }
        function onCountChanged() { Qt.callLater(layoutColumns) }
    }

    function layoutColumns() {
        if (!modelView.headerItem) {
            return
        }
        const labels = modelView.headerLabelItems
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
        const labelWidth = modelView.width - fixedWidth
                           - EaStyle.Sizes.tableColumnSpacing * (columnCount - 1)
                           - EaStyle.Sizes.borderThickness * 2
        for (const label of labels) {
            if (label.flexibleWidth) {
                label.width = labelWidth
            }
        }
        modelView.setAllColumnsWidthAndAlignment()
    }

    EaElements.GroupColumn {

        // Multi-selection controls
        Row {
            spacing: EaStyle.Sizes.fontPixelSize * 0.5
            visible: Globals.BackendWrapper.sampleModels.length > 1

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
                ToolTip.text: qsTr("Select all models: draw every model on the charts")
                onClicked: Globals.BackendWrapper.sampleSelectAllModels()
                enabled: selectedModelIndices.length < Globals.BackendWrapper.sampleModels.length
            }

            EaElements.TabButton {
                height: EaStyle.Sizes.fontPixelSize * 1.5
                width: height * 2
                borderColor: EaStyle.Colors.chartAxis
                fontIcon: "times"
                ToolTip.text: qsTr("Clear selection: draw only the current model")
                onClicked: Globals.BackendWrapper.sampleSelectModel(Globals.BackendWrapper.sampleCurrentModelIndex)
                enabled: selectedModelIndices.length > 1
            }
        }

        // Table
        EaComponents.TableView {
            id: modelView
            objectName: 'sample.models'  // a tutorial target
            tallRows: false
            defaultInfoText: qsTr("No Models Present")
            model: Globals.BackendWrapper.sampleModels.length

            // Headers
            header: EaComponents.TableViewHeader {

                // Placeholder for row color
                EaComponents.TableViewLabel {
                    width: EaStyle.Sizes.fontPixelSize * 2.5
                }

                EaComponents.TableViewLabel {
                    flexibleWidth: true
                    horizontalAlignment: Text.AlignLeft
                    text: qsTr('Label')
                }

                EaComponents.TableViewLabel {
                    objectName: 'showHeaderLabel'  // the header's ids are out of reach here
                    visible: showColumnVisible
                    text: qsTr("Show")
                    width: EaStyle.Sizes.tableRowHeight
                }

                // Placeholder for row delete button
                EaComponents.TableViewLabel {
                    width: EaStyle.Sizes.tableRowHeight
                }
            }

            // Rows
            delegate: EaComponents.TableViewDelegate {
                id: modelRow

                readonly property bool isSelected: selectedModelIndices.indexOf(index) !== -1
                readonly property bool isCurrent: Globals.BackendWrapper.sampleCurrentModelIndex === index

                EaComponents.TableViewLabel {
                    backgroundColor: Globals.BackendWrapper.sampleModels[index].color
                    ToolTip.text: modelRow.isCurrent ? qsTr("The model shown in the Model editor") : ""

                    // Selection overlay; the bar marks the current (edited) model
                    Rectangle {
                        visible: modelRow.isSelected
                        anchors.fill: parent
                        color: EaStyle.Colors.themeForegroundHovered
                        opacity: 0.2
                    }
                    Rectangle {
                        visible: modelRow.isCurrent
                        anchors.left: parent.left
                        anchors.verticalCenter: parent.verticalCenter
                        width: 3
                        height: parent.height * 0.8
                        color: EaStyle.Colors.themeAccent
                    }
                }

                EaComponents.TableViewTextInput {
                    horizontalAlignment: Text.AlignLeft
                    text: Globals.BackendWrapper.sampleModels[index].label
                    font.bold: modelRow.isCurrent
                    // Commit while typing so "Model editor: <name>" follows the edit
                    // instead of waiting for Enter or focus loss (#407).
                    onTextEdited: Globals.BackendWrapper.sampleSetModelNameAtIndex(index, text)
                    onEditingFinished: Globals.BackendWrapper.sampleSetModelNameAtIndex(index, text)
                }

                Gui.ModelShownCheckBox {
                    id: shownColumn
                    visible: showColumnVisible
                    row: index
                    rowSelected: modelRow.isSelected
                }

                EaComponents.TableViewButton {
                    fontIcon: "minus-circle"
                    enabled: (modelView.model > 1) ? true : false//When item is selected
                    ToolTip.text: qsTr("Remove this model")
                    onClicked: {
                        const experiments = Globals.BackendWrapper.sampleExperimentsUsingModel(index)
                        if (experiments.length === 0) {
                            Globals.BackendWrapper.sampleRemoveModel(index, -1)
                        } else {
                            removeModelDialog.ask(index, experiments)
                        }
                    }
                }

                // A click picks the model to edit and draws only it; Ctrl+Click adds it to
                // the models drawn, or takes it out, without changing the edited model.
                mouseArea.onPressed: (mouse) => {
                    // A press on the Show box only toggles that box.
                    if (shownColumn.takesPress(mouseArea, mouse)) {
                        return
                    }
                    if (mouse.modifiers & Qt.ControlModifier) {
                        Globals.BackendWrapper.sampleToggleModelSelected(index)
                    } else {
                        Globals.BackendWrapper.sampleSelectModel(index)
                    }
                }
            }
        }

        // Control buttons below table
        Row {
            spacing: EaStyle.Sizes.fontPixelSize

            EaElements.SideBarButton {
                enabled: true
                width: (EaStyle.Sizes.sideBarContentWidth - (2 * (EaStyle.Sizes.tableRowHeight + EaStyle.Sizes.fontPixelSize)) - EaStyle.Sizes.fontPixelSize) / 2
                fontIcon: "plus-circle"
                text: qsTr("Add model")
                onClicked: Globals.BackendWrapper.sampleAddNewModel()
            }

            EaElements.SideBarButton {
                enabled: Globals.BackendWrapper.sampleCurrentModelIndex > -1
                width: (EaStyle.Sizes.sideBarContentWidth - (2 * (EaStyle.Sizes.tableRowHeight + EaStyle.Sizes.fontPixelSize)) - EaStyle.Sizes.fontPixelSize) / 2
                fontIcon: "clone"
                text: qsTr("Duplicate model")
                onClicked: Globals.BackendWrapper.sampleDuplicateSelectedModel()
            }

            EaElements.SideBarButton {
                enabled: Globals.BackendWrapper.sampleCurrentModelIndex > 0
                width: EaStyle.Sizes.tableRowHeight
                fontIcon: "arrow-up"
                ToolTip.text: qsTr("Move model up")
                onClicked: Globals.BackendWrapper.sampleMoveSelectedModelUp()
            }

            EaElements.SideBarButton {
                enabled: Globals.BackendWrapper.sampleCurrentModelIndex + 1 < Globals.BackendWrapper.sampleModels.length
                width: EaStyle.Sizes.tableRowHeight
                fontIcon: "arrow-down"
                ToolTip.text: qsTr("Move model down")
                onClicked: Globals.BackendWrapper.sampleMoveSelectedModelDown()
            }
        }

        // A contrast: a new model sharing the selected model's structure
        EaElements.SideBarButton {
            wide: true
            enabled: Globals.BackendWrapper.sampleCurrentModelIndex > -1
            fontIcon: "layer-group"
            objectName: 'sample.addContrast'  // a tutorial target
            text: qsTr("Add contrast of the selected model…")
            ToolTip.text: qsTr("A new model with the same structure, e.g. the sample measured in another solvent")
            onClicked: addContrastDialog.ask(Globals.BackendWrapper.sampleCurrentModelIndex)
        }

        EaElements.Label {
            id: contrastError
            visible: text !== ''
            width: EaStyle.Sizes.sideBarContentWidth
            wrapMode: Text.WordWrap
            color: EaStyle.Colors.red
        }
    }

    Component.onCompleted: Qt.callLater(layoutColumns)

    EaElements.Dialog {
        id: addContrastDialog
        objectName: 'sample.addContrastDialog'

        property int referenceIndex: -1
        property var candidates: []

        function ask(index) {
            referenceIndex = index
            // Emptied first, so the rows are made again with every choice at `keep`: otherwise
            // they keep the replacements picked the last time the dialog was open.
            candidates = []
            candidates = Globals.BackendWrapper.sampleContrastCandidates(index)
            contrastName.text = (Globals.BackendWrapper.sampleModels[index]?.label ?? '') + qsTr(' contrast')
            contrastError.text = ''
            scaleChoice.currentIndex = 0
            open()
        }

        title: qsTr("Add contrast")
        modal: true
        standardButtons: Dialog.Ok | Dialog.Cancel
        onAccepted: {
            const choices = []
            for (let i = 0; i < candidateRows.count; i++) {
                const choice = candidateRows.itemAt(i).choice()
                if (choice !== null) {
                    choices.push(choice)
                }
            }
            const result = Globals.BackendWrapper.sampleAddContrast(referenceIndex, contrastName.text, choices,
                                                                    scaleChoice.currentIndex === 0)
            contrastError.text = result.success ? '' : result.message
        }

        // Two columns, label and input: the name row, every candidate row and the text above
        // share them, so the dialog is as wide as one row.
        readonly property real columnWidth: EaStyle.Sizes.fontPixelSize * 12
        readonly property real columnSpacing: EaStyle.Sizes.fontPixelSize * 0.5

        Column {
            spacing: EaStyle.Sizes.fontPixelSize * 0.5

            EaElements.Label {
                width: 2 * addContrastDialog.columnWidth + addContrastDialog.columnSpacing
                wrapMode: Text.WordWrap
                text: qsTr("The new model shares the structure of '%1': editing a shared layer edits both. "
                           + "Choose what this contrast changes. Its scale follows the reference's scale "
                           + "unless you give it its own; background and resolution are its own.")
                      .arg(Globals.BackendWrapper.sampleModels[addContrastDialog.referenceIndex]?.label ?? '')
            }

            Row {
                spacing: addContrastDialog.columnSpacing
                EaElements.Label {
                    width: addContrastDialog.columnWidth
                    anchors.verticalCenter: parent.verticalCenter
                    text: qsTr("Name")
                }
                EaElements.TextField {
                    id: contrastName
                    width: addContrastDialog.columnWidth
                    horizontalAlignment: TextInput.AlignLeft
                }
            }

            Repeater {
                id: candidateRows
                model: addContrastDialog.candidates

                Row {
                    spacing: addContrastDialog.columnSpacing

                    // The choice for this row, or null to keep it as in the reference
                    function choice() {
                        if (modelData.kind === 'material') {
                            return replacement.currentIndex > 0 ? { candidate: index, material: replacement.currentIndex - 1 } : null
                        }
                        return formula.text !== modelData.formula ? { candidate: index, formula: formula.text } : null
                    }

                    EaElements.Label {
                        width: addContrastDialog.columnWidth
                        elide: Text.ElideRight
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.label
                    }
                    EaElements.ComboBox {
                        id: replacement
                        visible: modelData.kind === 'material'
                        width: addContrastDialog.columnWidth
                        model: [qsTr("keep")].concat(Globals.BackendWrapper.sampleMaterialNames)
                    }
                    EaElements.TextField {
                        id: formula
                        visible: modelData.kind === 'formula'
                        width: addContrastDialog.columnWidth
                        horizontalAlignment: TextInput.AlignLeft
                        text: modelData.formula ?? ''
                        ToolTip.text: qsTr("Chemical formula, e.g. with D for deuterium")
                    }
                }
            }

            Row {
                spacing: addContrastDialog.columnSpacing
                EaElements.Label {
                    width: addContrastDialog.columnWidth
                    anchors.verticalCenter: parent.verticalCenter
                    text: qsTr("Scale")
                }
                EaElements.ComboBox {
                    id: scaleChoice
                    objectName: 'sample.addContrastScale'
                    width: addContrastDialog.columnWidth
                    model: [qsTr("follow reference"), qsTr("own")]
                }
            }
        }
    }

    // Removing a model that experiments use: remove them too, or move them to another model.
    EaElements.Dialog {
        id: removeModelDialog

        property int modelIndex: -1
        property var experiments: []
        // Every model but the one being removed, as {index, label}
        readonly property var otherModels: Globals.BackendWrapper.sampleModels
                                           .map((model, index) => ({ index: index, label: model.label }))
                                           .filter(model => model.index !== modelIndex)

        function ask(index, boundExperiments) {
            modelIndex = index
            experiments = boundExperiments
            removeExperimentsButton.checked = true
            open()
        }

        title: qsTr("Remove model")
        modal: true
        standardButtons: Dialog.Ok | Dialog.Cancel
        onAccepted: {
            Globals.BackendWrapper.sampleRemoveModel(modelIndex, rebindButton.checked ? otherModels[targetModel.currentIndex].index : -1)
        }

        ButtonGroup { id: experimentsChoice }

        Column {
            spacing: EaStyle.Sizes.fontPixelSize * 0.5

            EaElements.Label {
                width: EaStyle.Sizes.sideBarContentWidth
                wrapMode: Text.WordWrap
                text: qsTr("These experiments use '%1': %2")
                      .arg(Globals.BackendWrapper.sampleModels[removeModelDialog.modelIndex]?.label ?? '')
                      .arg(removeModelDialog.experiments.join(', '))
            }

            EaElements.RadioButton {
                id: removeExperimentsButton
                ButtonGroup.group: experimentsChoice
                text: qsTr("Remove them as well")
            }

            Row {
                spacing: EaStyle.Sizes.fontPixelSize * 0.5

                EaElements.RadioButton {
                    id: rebindButton
                    ButtonGroup.group: experimentsChoice
                    text: qsTr("Fit them with")
                    enabled: removeModelDialog.otherModels.length > 0
                }

                EaElements.ComboBox {
                    id: targetModel
                    enabled: rebindButton.checked
                    model: removeModelDialog.otherModels.map(model => model.label)
                }
            }
        }
    }
}
