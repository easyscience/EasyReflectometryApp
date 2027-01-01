// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements

import Gui as Gui
import Gui.Globals as Globals


Item {
    id: root

    // Expose the SLD chartView so existing Globals.References remain valid
    readonly property alias sldChartView: sldChart.chartView

    // Spin asymmetry only exists for an experiment with both pp and mm; the
    // tab is absent otherwise, costing nothing for ordinary work.
    readonly property bool spinAsymmetryAvailable: Globals.BackendWrapper.plottingSpinAsymmetryAvailable

    // Tab order; the tutorials' `ui.plot_tab` fact names them
    readonly property var tabNames: ['sld', 'volume_fraction', 'residuals', 'spin_asymmetry']

    // Called by CombinedView to reset all lower tabs together
    function resetAllAxes() {
        sldChart.chartView.resetAxes()
        volumeFractionChart.chartView.resetAxes()
        residualsView.chartView.resetAxes()
        spinAsymmetryChart.chartView.resetAxes()
    }

    // Called by CombinedView to sync pan/zoom mode from the top toolbar
    function setAllowZoom(value) {
        sldChart.chartView.allowZoom = value
        volumeFractionChart.chartView.allowZoom = value
        residualsView.chartView.allowZoom = value
        spinAsymmetryChart.chartView.allowZoom = value
    }

    // Never leave the hidden tab selected when SA disappears (e.g. the user
    // switches to an unpolarized experiment).
    onSpinAsymmetryAvailableChanged: {
        if (!spinAsymmetryAvailable && tabBar.currentIndex === tabNames.indexOf('spin_asymmetry')) {
            tabBar.currentIndex = 0
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        EaElements.TabBar {
            id: tabBar
            objectName: 'analysis.plotTabBar'
            Layout.fillWidth: true
            Layout.preferredHeight: EaStyle.Sizes.toolButtonHeight

            background: Rectangle { color: EaStyle.Colors.chartBackground }

            // All visible tabs share the width equally, with or without the
            // spin asymmetry tab.
            readonly property int visibleTabCount: root.spinAsymmetryAvailable ? 4 : 3

            // The tutorials' `ui.plot_tab` fact
            onCurrentIndexChanged: Globals.BackendWrapper.tutorialReportUi('plot_tab', root.tabNames[currentIndex] ?? '')
            readonly property real tabWidth: (width - spacing * (visibleTabCount - 1)) / visibleTabCount

            EaElements.TabButton {
                text: qsTr("SLD")
                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.9
                implicitHeight: EaStyle.Sizes.toolButtonHeight
                width: tabBar.tabWidth
            }
            EaElements.TabButton {
                // ⚠: the profile is not physically admissible (see the notice in the chart)
                text: qsTr("Volume fraction") + (volumeFractionChart.notice !== '' ? ' ⚠' : '')
                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.9
                implicitHeight: EaStyle.Sizes.toolButtonHeight
                width: tabBar.tabWidth
            }
            EaElements.TabButton {
                objectName: 'analysis.residualsTab'  // a tutorial target
                text: qsTr("Residuals")
                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.9
                implicitHeight: EaStyle.Sizes.toolButtonHeight
                width: tabBar.tabWidth
            }
            EaElements.TabButton {
                objectName: 'analysis.spinAsymmetryTab'  // a tutorial target
                text: qsTr("Spin asymmetry")
                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.9
                implicitHeight: EaStyle.Sizes.toolButtonHeight
                visible: root.spinAsymmetryAvailable
                width: visible ? tabBar.tabWidth : 0
            }
        }

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: tabBar.currentIndex

            Gui.SldChart {
                id: sldChart
                objectName: 'analysis.sldChart'
                showPosteriorBand: true
                // The models of the experiments selected in the Data Explorer
                shownModels: {
                    const selected = Globals.BackendWrapper.analysisSelectedExperimentIndices
                    const modelIndices = Globals.BackendWrapper.analysisExperimentsModelIndices
                    // With several selected, an experiment hidden from the charts takes its model's
                    // profile with it (unless a shown experiment uses the same model).
                    const shown = Globals.BackendWrapper.analysisExperimentsShown
                    const drawn = selected.length > 1 ? selected.filter(index => shown[index] ?? true) : selected
                    return selected.length ? drawn.map(index => modelIndices[index]) : null
                }
                showLegend: Globals.Variables.showLegendOnAnalysisPage
                reverseZAxis: Globals.Variables.reverseSldZAxis
                onShowLegendChanged: Globals.Variables.showLegendOnAnalysisPage = showLegend
            }

            Gui.VolumeFractionChart {
                id: volumeFractionChart
                objectName: 'analysis.volumeFractionChart'
                page: 'analysis'
                modelIndex: Globals.BackendWrapper.analysisVolumeFractionModelIndex
                noModelNote: qsTr("No experiment is shown")
                zWindow: sldChart.zWindow
                reverseZAxis: Globals.Variables.reverseSldZAxis
                active: tabBar.currentIndex === root.tabNames.indexOf('volume_fraction')
            }

            ResidualsView {
                id: residualsView
                showLegend: Globals.Variables.showLegendOnAnalysisResidualsTab
                onShowLegendChanged: Globals.Variables.showLegendOnAnalysisResidualsTab = showLegend
            }

            Gui.SpinAsymmetryChart {
                id: spinAsymmetryChart
                // The Analysis page has a model, so it also draws the model SA.
                showCalculated: true
            }
        }
    }

    Component.onCompleted: {
        Globals.References.pages.analysis.mainContent.sldView = sldChart.chartView
    }
}

