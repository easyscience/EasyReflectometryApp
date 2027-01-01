// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements

import Gui.Globals as Globals


Rectangle {
    id: container

    readonly property var diagnostics: Globals.BackendWrapper.bayesianDiagnostics
    readonly property bool available: Globals.BackendWrapper.bayesianResultAvailable
    readonly property real fieldWidth: EaStyle.Sizes.fontPixelSize * 9
    readonly property real smallFont: EaStyle.Sizes.fontPixelSize * 0.9
    readonly property string blocker: Globals.BackendWrapper.bayesianExtendBlocker
    readonly property bool running: Globals.BackendWrapper.analysisFittingRunning

    // The statistics of a parameter, in table order; a missing value is null.
    readonly property var columns: [
        { label: qsTr("R̂"), text: p => container.number(p.rhat, 3) },
        { label: qsTr("ESS bulk (est.)"), text: p => container.number(p.ess_bulk, 0) },
        { label: qsTr("ESS tail (est.)"), text: p => container.number(p.ess_tail, 0) },
        { label: qsTr("MCSE"), text: p => (p.mcse_mean ?? null) === null ? '–' : p.mcse_mean.toPrecision(2) },
        { label: qsTr("τ (generations)"), text: p => container.number(p.tau, 1) },
        { label: qsTr("Geweke z"), text: p => container.number(p.geweke_z, 2) },
    ]

    function number(value, decimals) {
        return (value ?? null) === null ? '–' : value.toFixed(decimals)
    }

    function statusColor(status) {
        switch (status) {
        case 'ok':   return EaStyle.Colors.green
        case 'warn': return EaStyle.Colors.orange
        case 'fail': return EaStyle.Colors.red
        }
        return EaStyle.Colors.themeForegroundMinor
    }

    color: EaStyle.Colors.chartBackground

    Flickable {
        anchors.fill: parent
        anchors.margins: EaStyle.Sizes.fontPixelSize
        contentHeight: diagColumn.implicitHeight + EaStyle.Sizes.fontPixelSize * 2
        clip: true

        ColumnLayout {
            id: diagColumn
            width: parent.width
            spacing: EaStyle.Sizes.fontPixelSize

            EaElements.Label {
                Layout.fillWidth: true
                text: qsTr("MCMC Convergence Diagnostics")
                font.bold: true
                visible: Globals.BackendWrapper.bayesianResultAvailable
            }

            // Placeholder: no results available
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !Globals.BackendWrapper.bayesianResultAvailable

                EaElements.Label {
                    anchors.centerIn: parent
                    text: qsTr("No Bayesian results available.")
                    color: EaStyle.Colors.themeForegroundMinor
                }
            }

            // The sections are short and all wanted at once: none of them collapses.
            EaElements.GroupBox {
                collapsible: false
                title: qsTr("Sampling Configuration")
                visible: container.available
                Layout.fillWidth: true

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    Repeater {
                        model: [
                            { label: qsTr("Status"), key: "status" },
                            { label: qsTr("Seed"), key: "seed" },
                            { label: qsTr("Requested samples"), key: "samples" },
                            { label: qsTr("Burn-in steps"), key: "burnIn" },
                            { label: qsTr("Thinning"), key: "thin" },
                            // A factor: BUMPS runs population x parameters chains (the next row).
                            { label: qsTr("Population (per parameter)"), key: "population" },
                            { label: qsTr("Chains"), key: "chains" },
                            { label: qsTr("Outlier chains left out"), key: "droppedChains" },
                            { label: qsTr("Stored generations"), key: "storedGenerations" },
                            { label: qsTr("Discarded generations"), key: "discarded" },
                            { label: qsTr("Retained draws"), key: "nDraws" },
                            { label: qsTr("Parameters"), key: "nParams" },
                            { label: qsTr("Acceptance rate"), key: "acceptanceRate" },
                        ]

                        delegate: RowLayout {
                            Layout.fillWidth: true
                            EaElements.Label {
                                text: modelData.label
                                Layout.fillWidth: true
                                font.pixelSize: container.smallFont
                            }
                            EaElements.Label {
                                text: container.diagnostics?.run?.[modelData.key] ?? '—'
                                font.bold: true
                                font.pixelSize: container.smallFont
                            }
                        }
                    }

                    Repeater {
                        model: container.diagnostics?.extensions ?? []
                        delegate: EaElements.Label {
                            text: qsTr("Extension %1: %2").arg(index + 1).arg(modelData)
                            font.pixelSize: container.smallFont
                        }
                    }

                    Repeater {
                        model: container.diagnostics?.messages ?? []
                        delegate: EaElements.Label {
                            Layout.fillWidth: true
                            text: modelData
                            wrapMode: Text.WordWrap
                            color: EaStyle.Colors.themeForegroundMinor
                            font.pixelSize: container.smallFont
                        }
                    }
                }
            }

            EaElements.GroupBox {
                collapsible: false
                title: qsTr("Convergence")
                visible: container.available
                Layout.fillWidth: true

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    RowLayout {
                        Layout.fillWidth: true
                        EaElements.Label {
                            text: qsTr("Parameter")
                            Layout.fillWidth: true
                            color: EaStyle.Colors.themeForegroundMinor
                            font.pixelSize: container.smallFont
                        }
                        Repeater {
                            model: [...container.columns.map(column => column.label), qsTr("Status")]
                            delegate: EaElements.Label {
                                text: modelData
                                Layout.preferredWidth: EaStyle.Sizes.fontPixelSize * 8
                                horizontalAlignment: Text.AlignRight
                                color: EaStyle.Colors.themeForegroundMinor
                                font.pixelSize: container.smallFont
                            }
                        }
                    }

                    Repeater {
                        model: container.diagnostics?.parameters ?? []
                        delegate: RowLayout {
                            id: parameterRow
                            required property var modelData
                            Layout.fillWidth: true
                            EaElements.Label {
                                text: parameterRow.modelData.name
                                Layout.fillWidth: true
                                elide: Text.ElideMiddle
                                font.pixelSize: container.smallFont
                            }
                            Repeater {
                                model: container.columns
                                delegate: EaElements.Label {
                                    required property var modelData
                                    text: modelData.text(parameterRow.modelData)
                                    Layout.preferredWidth: EaStyle.Sizes.fontPixelSize * 8
                                    horizontalAlignment: Text.AlignRight
                                    font.pixelSize: container.smallFont
                                }
                            }
                            EaElements.Label {
                                text: parameterRow.modelData.status
                                Layout.preferredWidth: EaStyle.Sizes.fontPixelSize * 8
                                horizontalAlignment: Text.AlignRight
                                font.bold: true
                                font.pixelSize: container.smallFont
                                color: container.statusColor(parameterRow.modelData.status)
                            }
                        }
                    }

                    EaElements.Label {
                        readonly property var limits: container.diagnostics?.thresholds
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        color: EaStyle.Colors.themeForegroundMinor
                        font.pixelSize: container.smallFont
                        text: limits
                              ? qsTr("ok: R̂ ≤ %1, both ESS ≥ %2 and |Geweke z| ≤ %3. fail: R̂ > %4 or an ESS < %5. unknown: fewer than %6 draws per chain. With thinning, τ is an upper estimate.")
                                    .arg(limits.rhat_ok).arg(limits.ess_ok).arg(limits.geweke_warn)
                                    .arg(limits.rhat_fail).arg(limits.ess_fail).arg(limits.min_draws_per_chain)
                              : ''
                    }
                }
            }

            EaElements.GroupBox {
                collapsible: false
                title: qsTr("Posterior view")
                visible: container.available
                Layout.fillWidth: true

                ColumnLayout {
                    id: viewControls
                    Layout.fillWidth: true

                    readonly property var view: Globals.BackendWrapper.bayesianPosteriorView
                    onViewChanged: showView()
                    Component.onCompleted: showView()

                    // The fields show what is in use; typing in them changes nothing until Apply.
                    function showView() {
                        discardField.text = view.discardIsAutomatic ?? true ? '' : String(view.discard)
                        thinField.text = String(view.thin ?? 1)
                        outlierBox.currentIndex = Math.max(outlierBox.model.indexOf(view.outliers), 0)
                        rejection.text = ''
                    }

                    GridLayout {
                        columns: 2
                        columnSpacing: EaStyle.Sizes.fontPixelSize

                        EaElements.Label { text: qsTr("Discard first stored generations") }
                        EaElements.TextField {
                            id: discardField
                            Layout.preferredWidth: container.fieldWidth
                            enabled: !container.running
                            placeholderText: qsTr("auto")
                            ToolTip.visible: hovered
                            ToolTip.delay: Globals.Variables.toolTipDelay
                            ToolTip.text: qsTr("0 to %1. Counts stored generations, not the generation numbers of the trace plot, which include the burn-in and the thinning.")
                                          .arg((viewControls.view.storedGenerations ?? 1) - 1)
                        }
                        EaElements.Label { text: qsTr("Extra thinning") }
                        EaElements.TextField {
                            id: thinField
                            Layout.preferredWidth: container.fieldWidth
                            enabled: !container.running
                        }
                        EaElements.Label { text: qsTr("Outlier test") }
                        EaElements.ComboBox {
                            id: outlierBox
                            Layout.preferredWidth: container.fieldWidth
                            enabled: !container.running
                            model: Globals.BackendWrapper.bayesianOutlierTests
                        }
                    }

                    EaElements.SideBarButton {
                        fontIcon: "check"
                        text: qsTr("Apply")
                        enabled: container.blocker === '' && !container.running
                        ToolTip.visible: hovered && container.blocker !== ''
                        ToolTip.text: container.blocker
                        onClicked: Globals.BackendWrapper.applyPosteriorView(discardField.text, Number(thinField.text), outlierBox.currentText)
                    }

                    EaElements.Label {
                        id: rejection
                        Layout.fillWidth: true
                        visible: text !== ''
                        wrapMode: Text.WordWrap
                        color: EaStyle.Colors.red

                        Connections {
                            target: Globals.BackendWrapper.activeBackend?.analysis ?? null
                            function onPosteriorViewRejected(message) { rejection.text = message }
                        }
                    }

                    RowLayout {
                        EaElements.Label { text: qsTr("Credible level (%)") }
                        EaElements.TextField {
                            Layout.preferredWidth: container.fieldWidth
                            enabled: !container.running
                            text: String(Globals.BackendWrapper.bayesianCredibleLevel)
                            onEditingFinished: {
                                Globals.BackendWrapper.setBayesianCredibleLevel(Number(text))
                                text = Qt.binding(() => String(Globals.BackendWrapper.bayesianCredibleLevel))
                            }
                        }
                    }

                    EaElements.Label {
                        Layout.fillWidth: true
                        visible: container.blocker !== ''
                        wrapMode: Text.WordWrap
                        color: EaStyle.Colors.themeForegroundMinor
                        text: container.blocker
                    }
                }
            }

            EaElements.GroupBox {
                collapsible: false
                title: qsTr("Continue sampling")
                visible: container.available
                Layout.fillWidth: true

                RowLayout {
                    EaElements.Label { text: qsTr("Additional samples") }
                    EaElements.TextField {
                        id: additionalField
                        Layout.preferredWidth: container.fieldWidth
                        enabled: !container.running
                        text: String(Globals.BackendWrapper.bayesianSamples)
                    }
                    EaElements.SideBarButton {
                        fontIcon: "play"
                        text: qsTr("Continue")
                        enabled: container.blocker === '' && !container.running
                        ToolTip.visible: hovered && container.blocker !== ''
                        ToolTip.text: container.blocker
                        onClicked: Globals.BackendWrapper.continueSampling(Number(additionalField.text))
                    }
                }
            }
        }
    }
}
