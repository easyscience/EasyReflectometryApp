// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>

import QtQuick
import QtQuick.Controls
import QtCharts

import EasyApplication.Gui.Logic as EaLogic
import EasyApplication.Gui.Globals as EaGlobals
import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements
import EasyApplication.Gui.Components as EaComponents

import Gui.Globals as Globals

EaElements.GroupBox {
    //title: qsTr("Parameters")
    collapsible: false
    last: true
    readonly property var backend: Globals.BackendWrapper
    // The row the slider and the Detach controls act on (undefined when there is none).
    readonly property var currentParameter: backend.analysisEnabledParameters[backend.analysisCurrentParameterIndex]
    // Stands in for a section's header row, and while the table's two lists refresh one after the other.
    readonly property var emptyParam: ({ 'name': '', 'value': 0, 'min': 0, 'max': 0, 'fit': false, 'independent': false, 'kind': 'none' })

    Column {
        id: fittables
        property int selectedParamIndex: Globals.BackendWrapper.analysisCurrentParameterIndex
        property real fitColumnWidth: EaStyle.Sizes.fontPixelSize * 3.0
        property alias parameterSlider: slider
        onSelectedParamIndexChanged: {
            updateSliderLimits()
            updateSliderValue()
        }

        property string selectedColor: EaStyle.Colors.themeForegroundHovered

        spacing: EaStyle.Sizes.fontPixelSize

        // Filter parameters widget
        Row {
            spacing: EaStyle.Sizes.fontPixelSize * 0.5

            // Filter criteria
            EaElements.TextField {
                id: filterCriteriaField

                width: (EaStyle.Sizes.sideBarContentWidth - EaStyle.Sizes.fontPixelSize) / 3

                placeholderText: qsTr("Filter criteria")
                text: Globals.BackendWrapper.analysisNameFilterCriteria

                onTextChanged: {
                    Globals.BackendWrapper.analysisSetNameFilterCriteria(text)
                    const matchingIndex = nameFilterSelector.indexOfValue(text)
                    if (matchingIndex !== nameFilterSelector.currentIndex) {
                        nameFilterSelector.currentIndex = matchingIndex
                    }
                }
            }
            // Filter criteria

            // Filter by name
            EaElements.ComboBox {
                id: nameFilterSelector

                topInset: 0
                bottomInset: 0

                width: (EaStyle.Sizes.sideBarContentWidth - EaStyle.Sizes.fontPixelSize) / 3

                valueRole: "value"
                textRole: "text"

                displayText: {
                    if (currentIndex === -1) {
                        return qsTr('Filter by name')
                    }
                    const entry = model && model[currentIndex]
                    if (!entry || !entry.text) {
                        return qsTr('Filter by name')
                    }
                    return entry.text.replace('&nbsp;◦ ', '')
                }

                model: [
                    { value: "", text: `All names (${Globals.BackendWrapper.analysisModelParametersCount + Globals.BackendWrapper.analysisExperimentParametersCount})` },
                    { value: "model", text: `<font color='${EaStyle.Colors.themeForegroundMinor}' face='${EaStyle.Fonts.iconsFamily}'>layer-group </font>Model (${Globals.BackendWrapper.analysisModelParametersCount})` },
                    { value: "experiment", text: `<font color='${EaStyle.Colors.themeForegroundMinor}' face='${EaStyle.Fonts.iconsFamily}'>microscope </font>Experiment (${Globals.BackendWrapper.analysisExperimentParametersCount})` },
                    { value: "background", text: `<font color='${EaStyle.Colors.themeForegroundMinor}' face='${EaStyle.Fonts.iconsFamily}'>wave-square </font>Background` }
                ]

                onActivated: filterCriteriaField.text = currentValue

                delegate: EaElements.MenuItem {
                    width: nameFilterSelector.width
                    height: EaStyle.Sizes.comboBoxHeight
                    textFormat: Text.RichText
                    elide: Text.ElideMiddle
                    text: {
                        const entry = nameFilterSelector.model && nameFilterSelector.model[index]
                        return entry && entry.text ? entry.text : ''
                    }
                    highlighted: nameFilterSelector.highlightedIndex === index
                    hoverEnabled: nameFilterSelector.hoverEnabled
                }

                Component.onCompleted: {
                    const selected = Globals.BackendWrapper.analysisNameFilterCriteria
                    const index = indexOfValue(selected)
                    currentIndex = index >= 0 ? index : 0
                }

                Connections {
                    target: Globals.BackendWrapper

                    function onAnalysisNameFilterCriteriaChanged() {
                        const selected = Globals.BackendWrapper.analysisNameFilterCriteria
                        const index = nameFilterSelector.indexOfValue(selected)
                        const targetIndex = index >= 0 ? index : -1
                        if (nameFilterSelector.currentIndex !== targetIndex) {
                            nameFilterSelector.currentIndex = targetIndex
                        }
                    }
                }
            }
            // Filter by name

            // Filter by variability
            EaElements.ComboBox {
                id: variabilityFilterSelector

                topInset: 0
                bottomInset: 0

                width: (EaStyle.Sizes.sideBarContentWidth - EaStyle.Sizes.fontPixelSize) / 3

                displayText: {
                    if (currentIndex === -1) {
                        return qsTr('Filter by variability')
                    }
                    const entry = model && model[currentIndex]
                    if (!entry || !entry.text) {
                        return qsTr('Filter by variability')
                    }
                    return entry.text
                }

                valueRole: "value"
                textRole: "text"

                // 'active' (the default) hides the greyed rows: constrained, derived and
                // inactive parameters, which can be neither edited nor fitted. Only 'all'
                // shows them; free and fixed are subsets of the active rows.
                model: [
                    { value: 'active', text: `Active parameters (${Globals.BackendWrapper.analysisActiveParametersCount})` },
                    { value: 'all', text: `All parameters (${Globals.BackendWrapper.analysisAllParametersCount})` },
                    { value: 'free', text: `Free parameters (${Globals.BackendWrapper.analysisFreeParametersCount})` },
                    { value: 'fixed', text: `Fixed parameters (${Globals.BackendWrapper.analysisFixedParametersCount})` }
                ]

                onActivated: {
                    Globals.BackendWrapper.analysisSetVariabilityFilterCriteria(currentValue)
                }

                delegate: EaElements.MenuItem {
                    width: variabilityFilterSelector.width
                    height: EaStyle.Sizes.comboBoxHeight
                    textFormat: Text.RichText
                    elide: Text.ElideMiddle
                    text: {
                        const entry = variabilityFilterSelector.model && variabilityFilterSelector.model[index]
                        return entry && entry.text ? entry.text : ''
                    }
                    highlighted: variabilityFilterSelector.highlightedIndex === index
                    hoverEnabled: variabilityFilterSelector.hoverEnabled
                }

                Component.onCompleted: {
                    const selected = Globals.BackendWrapper.analysisVariabilityFilterCriteria
                    const index = indexOfValue(selected)
                    currentIndex = index >= 0 ? index : 0
                }

                Connections {
                    target: Globals.BackendWrapper

                    function onAnalysisVariabilityFilterCriteriaChanged() {
                        const selected = Globals.BackendWrapper.analysisVariabilityFilterCriteria
                        const index = variabilityFilterSelector.indexOfValue(selected)
                        const targetIndex = index >= 0 ? index : 0
                        if (variabilityFilterSelector.currentIndex !== targetIndex) {
                            variabilityFilterSelector.currentIndex = targetIndex
                        }
                    }
                }
            }
            // Filter by variability

        }
        // Filter parameters widget

        // Table view settings
        Row {
            spacing: EaStyle.Sizes.fontPixelSize * 0.5

            // Group by
            EaElements.ComboBox {
                id: groupBySelector
                objectName: 'analysis.parameterGroupBy'

                topInset: 0
                bottomInset: 0

                width: (EaStyle.Sizes.sideBarContentWidth - EaStyle.Sizes.fontPixelSize) / 3

                readonly property var values: ['type', 'model', 'none']

                // Plain texts: EaElements.ComboBox does not read a textRole from a list of objects
                model: [qsTr('Group by type'), qsTr('Group by model'), qsTr('No grouping')]

                onActivated: (index) => Globals.BackendWrapper.analysisSetParameterGroupBy(values[index])

                Component.onCompleted: currentIndex = values.indexOf(Globals.BackendWrapper.analysisParameterGroupBy)

                Connections {
                    target: Globals.BackendWrapper

                    function onAnalysisParameterGroupByChanged() {
                        groupBySelector.currentIndex = groupBySelector.values.indexOf(Globals.BackendWrapper.analysisParameterGroupBy)
                        // The current row may be another parameter at the same index
                        updateSliderLimits()
                        updateSliderValue()
                    }
                }
            }
            // Group by

            EaElements.CheckBox {
                objectName: 'analysis.compactRows'
                anchors.verticalCenter: groupBySelector.verticalCenter
                text: qsTr('Compact rows')
                checked: Globals.Variables.compactParameterTable
                onToggled: Globals.Variables.compactParameterTable = checked
            }
        }
        // Table view settings

        // Table
        EaComponents.TableView {
            id: tableView
            objectName: 'analysis.parameterTable'  // a tutorial target
            defaultInfoText: qsTr("No parameters found")

            tableRowHeight: Globals.Variables.compactParameterTable
                            ? Math.round(EaStyle.Sizes.fontPixelSize * 2.0)
                            : EaStyle.Sizes.tableRowHeight
            // As many rows as fit in the height of 8 normal ones, plus what a taller window adds
            maxRowCountShow: Math.trunc((8 * EaStyle.Sizes.tableRowHeight
                                         + applicationWindow.height - EaStyle.Sizes.appWindowMinimumHeight)
                                        / tableRowHeight)

            // Table model
            // We only use the length of the model object defined in backend logic and
            // directly access that model in every row using the TableView index property.
            model: Globals.BackendWrapper.analysisParameterTableRows.length
            // Table model

            // Collapse or expand a section. Deferred, as it rebuilds the row being pressed;
            // the new row count resets the view, so the scroll position is put back.
            function toggleSection(key) {
                Qt.callLater(() => {
                    const position = contentY
                    Globals.BackendWrapper.analysisToggleParameterSection(key)
                    contentY = Math.max(originY, Math.min(position, originY + contentHeight - height))
                })
            }

            Component.onCompleted: {
                Globals.BackendWrapper.analysisSetCurrentParameterIndex(0)// fittables.selectedParamIndex = 0
                updateSliderLimits()
                updateSliderValue()
            }

            // Header row
            header: EaComponents.TableViewHeader {
                EaComponents.TableViewLabel {
                    width: EaStyle.Sizes.fontPixelSize * 2.5
                    text: qsTr("No.")
                }

                EaComponents.TableViewLabel {
                    flexibleWidth: true
                    horizontalAlignment: Text.AlignLeft
                    color: EaStyle.Colors.themeForegroundMinor
                    text: qsTr("Name")
                }

                EaComponents.TableViewLabel {
                    id: valueLabel
                    width: EaStyle.Sizes.fontPixelSize * 4.5
                    horizontalAlignment: Text.AlignRight
                    color: EaStyle.Colors.themeForegroundMinor
                    text: qsTr("Value")
                }

                EaComponents.TableViewLabel {
                    width: EaStyle.Sizes.fontPixelSize * 4.0
                    horizontalAlignment: Text.AlignLeft
                    //text: qsTr("units")
                }

                EaComponents.TableViewLabel {
                    width: valueLabel.width
                    horizontalAlignment: Text.AlignRight
                    color: EaStyle.Colors.themeForegroundMinor
                    text: qsTr("Error")
                }

                EaComponents.TableViewLabel {
                    width: valueLabel.width
                    horizontalAlignment: Text.AlignRight
                    color: EaStyle.Colors.themeForegroundMinor
                    text: qsTr("Min")
                }

                EaComponents.TableViewLabel {
                    width: valueLabel.width
                    horizontalAlignment: Text.AlignRight
                    color: EaStyle.Colors.themeForegroundMinor
                    text: qsTr("Max")
                }

                EaComponents.TableViewLabel {
                    width: fittables.fitColumnWidth
                    color: EaStyle.Colors.themeForegroundMinor
                    text: qsTr("Fit")
                }
            }
            // Header row

            // Table content row
            delegate: EaComponents.TableViewDelegate {
                id: parameterRow
                // Read through the id: TableViewParameter has its own `parameter`,
                // `value`, `fit`, ... properties that would shadow bare names.
                readonly property var entry: Globals.BackendWrapper.analysisParameterTableRows[index] ?? ({ 'rowType': 'parameter', 'parameterIndex': -1 })
                readonly property bool isSection: entry.rowType === 'section'
                // The row's place in analysisEnabledParameters, which `index` is not: it counts headers too.
                readonly property int paramIndex: isSection ? -1 : entry.parameterIndex
                readonly property var param: Globals.BackendWrapper.analysisEnabledParameters[paramIndex] ?? emptyParam
                // Derived (computed, read-only) parameters carry an ƒ badge. Inactive
                // rows are a decoupled density material's unused knobs.
                readonly property bool derived: param.kind === 'derived'
                readonly property bool inactive: param.kind === 'inactive'
                readonly property bool editable: isEditable(param)

                enabled: !Globals.BackendWrapper.analysisFittingRunning

                mouseArea.onPressed: {
                    if (isSection) {
                        tableView.toggleSection(entry.key)
                    } else if (Globals.BackendWrapper.analysisCurrentParameterIndex !== paramIndex) {
                        Globals.BackendWrapper.analysisSetCurrentParameterIndex(paramIndex)
                        updateSliderLimits()
                        updateSliderValue()
                    }
                }

                // Section header
                Rectangle {
                    parent: parameterRow  // out of the cells' Row: the table's column sizing skips it
                    anchors.fill: parent
                    visible: parameterRow.isSection
                    color: EaStyle.Colors.contentBackground

                    EaElements.Label {
                        objectName: 'analysis.parameterSection'
                        anchors.verticalCenter: parent.verticalCenter
                        leftPadding: EaStyle.Sizes.fontPixelSize * 0.5
                        font.bold: true
                        text: !parameterRow.isSection ? ''
                              : (parameterRow.entry.collapsed ? '▸ ' : '▾ ') + parameterRow.entry.title
                                + (parameterRow.entry.freeCount > 0
                                   ? qsTr(' (%1, %2 free)').arg(parameterRow.entry.count).arg(parameterRow.entry.freeCount)
                                   : qsTr(' (%1)').arg(parameterRow.entry.count))
                    }
                }
                // Section header

                EaComponents.TableViewLabel {
                    visible: !parameterRow.isSection
                    text: parameterRow.paramIndex + 1
                    color: EaStyle.Colors.themeForegroundMinor
                }

                EaComponents.TableViewLabel {
                    visible: !parameterRow.isSection
                    width: EaStyle.Sizes.fontPixelSize * 5
                    // ⇄: one parameter of several models (contrasts sharing a layer or material)
                    readonly property var sharedBy: parameterRow.param.sharedBy ?? []
                    readonly property int followedBy: parameterRow.param.followedBy ?? 0
                    readonly property string fullName: (parameterRow.derived ? 'ƒ ' : '') + (sharedBy.length > 1 ? '⇄ ' : '') + parameterRow.param.name
                    // A per-model layer parameter's name starts with its model's name; the
                    // column has no room for both, so the cell leaves it to the tooltip.
                    readonly property string modelPrefix: parameterRow.param.modelPrefix ?? ''
                    text: modelPrefix === '' ? fullName : fullName.slice(modelPrefix.length + 1)
                    textFormat: Text.PlainText
                    color: parameterRow.editable ? EaStyle.Colors.themeForeground : EaStyle.Colors.themeForegroundDisabled
                    // The tooltip gives the full name, with the model the cell leaves out
                    // or the part an elided name loses. Derived and inactive rows also say
                    // what they are computed from, constrained rows their constraint
                    // (e.g. 'M2 scale = M1 scale'), and shared or followed rows the
                    // other models involved.
                    readonly property string constraint: {
                        const dependency = parameterRow.param.dependency || ''
                        if ((parameterRow.param.independent ?? true) || dependency === '')
                            return ''
                        // A pin reads '= 1.5' already
                        return parameterRow.param.name + (dependency.startsWith('=') ? ' ' : ' = ') + dependency
                    }
                    ToolTip.text: parameterRow.derived
                                  ? qsTr("%1 — derived, read-only: %2")
                                        .arg(fullName)
                                        .arg(parameterRow.param.dependency || '')
                                  : parameterRow.inactive
                                  ? qsTr("%1 — %2")
                                        .arg(fullName)
                                        .arg(parameterRow.param.dependency || '')
                                  : fullName
                                    + (constraint !== '' ? qsTr("\nConstrained, read-only: %1").arg(constraint) : '')
                                    + (sharedBy.length > 1 ? qsTr("\nShared by %1: any change applies to each.").arg(sharedBy.join(', ')) : '')
                                    + (followedBy > 0 ? qsTr("\n%1 parameter(s) in other models are tied to this one and change with it.").arg(followedBy) : '')
                    // The embedded TableViewLabel tooltip appears only while the name
                    // is elided. When it is not, show this one if it says more than
                    // the name: never both at once.
                    ToolTip.visible: hovered && !truncated && ToolTip.text !== text
                    ToolTip.delay: Globals.Variables.toolTipDelay
                }

                EaComponents.TableViewParameter {
                    id: valueColumn
                    visible: !parameterRow.isSection
                    enabled: parameterRow.editable
                    selected: parameterRow.paramIndex === Globals.BackendWrapper.analysisCurrentParameterIndex
                    text: EaLogic.Utils.toMaxPrecision(parameterRow.param.value, 3)
                    onEditingFinished: {
                        focus = false
                        console.debug("*** Editing (manual) 'value' field of fittable on Analysis page ***")
                        Globals.BackendWrapper.analysisSetCurrentParameterValue(text)
                        updateSliderValue()
                        updateSliderLimits()
                    }
                }

                EaComponents.TableViewLabel {
                    visible: !parameterRow.isSection
                    text: {
                        const unit = parameterRow.param.units
                        if (unit !== undefined && unit !== 'dimensionless') {
                            if (unit.endsWith('Å^2')) {
                                '10⁻⁶Å⁻²'
                            } else {
                                unit
                            }
                        } else {
                            ""
                        }
                    }
                    color: EaStyle.Colors.themeForegroundMinor
                }

                EaComponents.TableViewLabel {
                    visible: !parameterRow.isSection
                    // A constrained (dependent) parameter derives its value from another
                    // parameter, so it has no error of its own to report; an inactive
                    // knob's error is stale (the parameter no longer enters the fit).
                    text: parameterRow.editable ? formatError(parameterRow.param.error) : ''
                    color: EaStyle.Colors.themeForegroundDisabled
                }

                // A derived row is computed from other parameters and never fitted:
                // the core recomputes its bounds by interval arithmetic over the
                // operands, so they are an envelope, not limits anyone set or that
                // anything enforces. Showing them next to editable bounds only
                // invites reading them as physical limits, so leave the cells empty.
                // Locked rows: derived (computed bounds) and inactive (a decoupled
                // density material's unused knobs — bounds are real but unused).
                EaComponents.TableViewParameter {
                    visible: !parameterRow.isSection
                    enabled: !parameterRow.derived && parameterRow.editable
                    text: parameterRow.derived ? '' :
                          EaLogic.Utils.toDefaultPrecision(parameterRow.param.min).replace('Infinity', 'inf')
                    readonly property string warning: parameterRow.derived ? '' : boundWarning(parameterRow.param, 'min')
                    warned: warning !== ''
                    ToolTip.text: warning
                    ToolTip.visible: hovered && warned
                    ToolTip.delay: Globals.Variables.toolTipDelay
                    onEditingFinished: {
                        focus = false
                        console.debug("*** Editing 'min' field of fittable on Analysis page ***")
                        const value = (text === '' ? '-inf' : text)
                        Globals.BackendWrapper.analysisSetCurrentParameterMin(value)
                        }
                }

                EaComponents.TableViewParameter {
                    visible: !parameterRow.isSection
                    enabled: !parameterRow.derived && parameterRow.editable
                    text: parameterRow.derived ? '' :
                          EaLogic.Utils.toDefaultPrecision(parameterRow.param.max).replace('Infinity', 'inf')
                    readonly property string warning: parameterRow.derived ? '' : boundWarning(parameterRow.param, 'max')
                    warned: warning !== ''
                    ToolTip.text: warning
                    ToolTip.visible: hovered && warned
                    ToolTip.delay: Globals.Variables.toolTipDelay
                    onEditingFinished: {
                        focus = false
                        console.debug("*** Editing 'max' field of fittable on Analysis page ***")
                        const value = (text === '' ? 'inf' : text)
                        Globals.BackendWrapper.analysisSetCurrentParameterMax(value)
                       }
                }

                EaComponents.TableViewCheckBox {
                    id: fitColumn
                    visible: !parameterRow.isSection
                    // The kind check matters here: an inactive density knob IS
                    // independent, but fitting it would silently do nothing (it no
                    // longer affects the reflectivity while SLD is fitted directly).
                    enabled: Globals.BackendWrapper.analysisExperimentsAvailable.length &&
                             parameterRow.editable
                    checked: parameterRow.param.fit
                    onToggled: {
                        console.debug("*** Editing 'fit' field of fittable on Analysis page ***")
                        // Ensure this row is selected before toggling the fit value
                        if (Globals.BackendWrapper.analysisCurrentParameterIndex !== parameterRow.paramIndex) {
                            Globals.BackendWrapper.analysisSetCurrentParameterIndex(parameterRow.paramIndex)
                        }
                        Globals.BackendWrapper.analysisSetCurrentParameterFit(checked)
                    }
                }
            }
            // Table content row
        }
        // Table

        Item {
            id: fitAllContainer
            visible: Globals.BackendWrapper.analysisEnabledParameters.length
            width: tableView.width
            height: tableView.tableRowHeight

            EaComponents.TableViewLabel {
                anchors.verticalCenter: parent.verticalCenter
                anchors.left: parent.left
                anchors.right: fitAllCheckBox.left
                anchors.rightMargin: EaStyle.Sizes.fontPixelSize * 0.5
                text: qsTr("Select All")
                horizontalAlignment: Text.AlignRight
                elide: Text.ElideNone
            }

            EaComponents.TableViewCheckBox {
                id: fitAllCheckBox
                anchors.verticalCenter: parent.verticalCenter
                anchors.left: parent.left
                anchors.leftMargin: Math.max(tableView.width - fittables.fitColumnWidth, 0)
                enabled: Globals.BackendWrapper.analysisExperimentsAvailable.length &&
                         Globals.BackendWrapper.analysisEnabledParameters.length
                checked: allFittablesSelected()
                onToggled: {
                    setAllFittablesFit(checked)
                }
            }
        }

        // Parameter change slider
        Row {
            visible: Globals.BackendWrapper.analysisEnabledParameters.length

            spacing: EaStyle.Sizes.fontPixelSize

            EaElements.TextField {
                readOnly: true
                width: EaStyle.Sizes.fontPixelSize * 6
                text: EaLogic.Utils.toDefaultPrecision(slider.from)
            }

            EaElements.Slider {
                id: slider

                enabled: !Globals.BackendWrapper.analysisFittingRunning && isEditable(currentParameter)
                width: tableView.width - EaStyle.Sizes.fontPixelSize * 14

                stepSize: (to - from) / 20
                snapMode: Slider.SnapAlways

                toolTipText: {
                    return EaLogic.Utils.toDefaultPrecision(value)
                }
//                onMoved: {
//                        console.debug("*** Editing (slider) 'value' field of fittable on Analysis page ***")
//                        Globals.BackendWrapper.analysisSetCurrentParameterValue(value)
//                }
                onPressedChanged: {
                    if (!pressed) {
                        console.debug("*** Editing (slider) 'value' field of fittable on Analysis page ***")
                        Globals.BackendWrapper.analysisSetCurrentParameterValue(value)
                        updateSliderLimits()
                    }
                }
            }

            EaElements.TextField {
                readOnly: true
                width: EaStyle.Sizes.fontPixelSize * 6
                text: {
                    return EaLogic.Utils.toDefaultPrecision(slider.to)
                }
            }
        }

        // A parameter several models share (one object): give one of them its own copy.
        Row {
            id: detachRow
            objectName: 'analysis.detach'  // a tutorial target
            readonly property var current: currentParameter
            readonly property var sharedBy: current?.sharedBy ?? []
            visible: current?.detachable ?? false
            spacing: EaStyle.Sizes.fontPixelSize * 0.5

            // As wide as the table, the label wrapping in what the choice and button leave
            EaElements.Label {
                anchors.verticalCenter: parent.verticalCenter
                width: tableView.width - detachModel.width - detachButton.width - 2 * detachRow.spacing
                wrapMode: Text.WordWrap
                text: qsTr("Shared by %1. Detach in").arg(detachRow.sharedBy.join(', '))
            }
            EaElements.ComboBox {
                id: detachModel
                anchors.verticalCenter: parent.verticalCenter
                width: EaStyle.Sizes.fontPixelSize * 8
                model: detachRow.sharedBy
            }
            // A boxed button like the sidebar's others: EaElements.Button is flat text.
            EaElements.SideBarButton {
                id: detachButton
                anchors.verticalCenter: parent.verticalCenter
                width: EaStyle.Sizes.fontPixelSize * 7
                height: detachModel.height
                fontIcon: 'unlink'
                text: qsTr("Detach")
                ToolTip.text: qsTr("That model gets its own copy of the layers, still tied to the others except this parameter")
                onClicked: {
                    const result = Globals.BackendWrapper.sampleDetachParameter(
                        detachRow.current.unique_name, detachRow.current.sharedByIndices[detachModel.currentIndex])
                    detachMessage.text = result.success ? '' : result.message
                }
            }
        }

        EaElements.Label {
            id: detachMessage
            visible: text !== ''
            width: tableView.width
            wrapMode: Text.WordWrap
            color: EaStyle.Colors.red
        }
    }

    // Logic

    // Dependent (constrained) rows take their value from another parameter, and
    // inactive rows (a decoupled density material's unused knobs) are
    // independent but never enter the fit: neither can be edited or fitted.
    function isEditable(parameter) {
        return parameter !== undefined && parameter.kind !== 'inactive' && (parameter.independent ?? true)
    }

    function updateSliderValue() {
        if (currentParameter === undefined) {
            return
        }
        fittables.parameterSlider.value = EaLogic.Utils.toDefaultPrecision(currentParameter.value)
    }

    function updateSliderLimits() {
        const parameter = currentParameter
        if (parameter === undefined) {
            return
        }
        var from = parameter.value * 0.9
        var to = parameter.value * 1.1
        if (from === 0 && to === 0) {
            to = 0.1
        }
        if (parameter.max < to) {
            to = parameter.max
        }
        if (parameter.min > from) {
            from = parameter.min
        }
        fittables.parameterSlider.from = EaLogic.Utils.toDefaultPrecision(from)
        fittables.parameterSlider.to = EaLogic.Utils.toDefaultPrecision(to)
    }

    // Why a min ('min') or max ('max') cell is red, '' when it is not: a bound
    // outside the physical range (kept, and used by the fit), or a missing bound
    // of a fitted parameter while the minimizer needs finite ones.
    function boundWarning(parameter, bound) {
        if (parameter[bound + 'Unphysical']) {
            const low = parameter.physicalRange[0]
            const high = parameter.physicalRange[1]
            const format = value => EaLogic.Utils.toDefaultPrecision(value)
            const reason = !isFinite(high) ? qsTr("Below the physical minimum of %1.").arg(format(low))
                         : !isFinite(low) ? qsTr("Above the physical maximum of %1.").arg(format(high))
                         : qsTr("Outside the physical range %1 to %2.").arg(format(low)).arg(format(high))
            return reason + ' ' + qsTr("Kept for the fit.")
        }
        if (Globals.BackendWrapper.analysisMinimizerRequiresFiniteBounds && parameter.fit && !isFinite(parameter[bound])) {
            return qsTr("The selected minimizer needs a finite %1 for every fitted parameter.").arg(bound)
        }
        return ''
    }

    function formatError(value) {
        // A Python None (the minimizer completed but produced no error bars, e.g.
        // lmfit's gradient-free powell/cobyla) crosses the PySide6 QVariant
        // boundary as undefined, not null — check both.
        if (value === undefined || value === null) return 'n/a'
        if (value === 0 || isNaN(value)) return ''
        var s = Number(value.toPrecision(2)).toString()
        if (s.length <= 6) return s
        return value.toExponential(1)
    }

    function allFittablesSelected() {
        const params = backend.analysisEnabledParameters
        if (!params || !params.length) {
            return false
        }
        for (let i = 0; i < params.length; i++) {
            const parameter = params[i]
            if (!isEditable(parameter)) {
                continue
            }
            if (!parameter.fit) {
                return false
            }
        }
        return true
    }

    // By alias, not by making each row current: rows in collapsed sections cannot be current,
    // and under the 'fixed' filter a ticked row leaves the list, shifting the indices.
    function setAllFittablesFit(enable) {
        const targetFit = !!enable
        const rows = backend.analysisEnabledParameters.filter(row => isEditable(row) && !!row.fit !== targetFit)
        for (const row of rows) {
            backend.analysisSetParameterFit(row.alias, targetFit)
        }
        if (rows.length) {
            updateSliderLimits()
            updateSliderValue()
        }
    }
}
