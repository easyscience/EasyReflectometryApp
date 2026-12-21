// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtCharts

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Globals as EaGlobals
import EasyApplication.Gui.Elements as EaElements
import EasyApplication.Gui.Charts as EaCharts

import Gui as Gui
import Gui.Globals as Globals

import "../../../Logic/ChannelCurves.js" as ChannelCurves
import "../../../Logic/ShownModels.js" as ShownModels


Rectangle {
    id: container

    color: EaStyle.Colors.chartBackground

    // Track model count changes to refresh charts
    property int modelCount: Globals.BackendWrapper.sampleModels.length

    // Models drawn in both charts: those selected in the Models selector and not hidden there
    readonly property var shownModels: Globals.BackendWrapper.sampleDrawnModelIndices
    onShownModelsChanged: {
        ShownModels.apply(shownModels, sampleSeries, channelSeries)
        // Fit the axes to the models now shown (the SLD chart fits its own)
        Qt.callLater(sampleChartView.resetAxes)
    }

    // [minX, maxX, minY, maxY] of the shown models' reflectivity curves. The backend announces
    // new ranges with a signal, which bumps rangeRevision; reading it re-evaluates this binding.
    property int rangeRevision: 0
    readonly property var shownRange: {
        rangeRevision
        return Globals.BackendWrapper.plottingSampleRangeForModels(shownModels)
    }

    Connections {
        target: Globals.BackendWrapper.activeBackend?.plotting ?? null
        enabled: target !== null
        ignoreUnknownSignals: true  // the mock backend has no range signals
        function onSampleChartRangesChanged() { container.rangeRevision++ }
    }

    // Store dynamically created series
    property var sampleSeries: []

    // Model spin cross-sections: one entry per drawn curve. Empty unless a model
    // is magnetic and the user picked a cross-section, so an ordinary project
    // draws exactly the curves it always did.
    property var channelSeries: []

    // A cross-section switched on or off can move the y range (a spin-flip one
    // may lie decades below the model curve): fit the axes to it, once the
    // series are rebuilt (onMagneticProfileChanged).
    readonly property var shownModelChannels: Globals.BackendWrapper.plottingShownModelChannels
    onShownModelChannelsChanged: sampleCombinedResetAxesTimer.start()

    SplitView {
        anchors.fill: parent
        orientation: Qt.Vertical

        // Sample Chart (2/3 height)
        Rectangle {
            id: sampleContainer
            SplitView.fillHeight: true
            SplitView.preferredHeight: parent.height * 0.67
            SplitView.minimumHeight: 100
            color: EaStyle.Colors.chartBackground

            ChartView {
                id: sampleChartView

                anchors.fill: parent
                anchors.topMargin: EaStyle.Sizes.toolButtonHeight - EaStyle.Sizes.fontPixelSize - 1
                anchors.margins: -12

                antialiasing: true
                legend.visible: false
                backgroundRoundness: 0
                backgroundColor: EaStyle.Colors.chartBackground
                plotAreaColor: EaStyle.Colors.chartPlotAreaBackground

                property bool allowZoom: true
                property bool allowHover: true

                property double xRange: container.shownRange[1] - container.shownRange[0]

                // Logarithmic axis control
                property bool useLogQAxis: Globals.Variables.logarithmicQAxis

                ValueAxis {
                    id: sampleAxisX
                    visible: !sampleChartView.useLogQAxis
                    titleText: "q (Å⁻¹)"
                    // min/max set imperatively to avoid binding reset during zoom
                    property double minAfterReset: container.shownRange[0] - sampleChartView.xRange * 0.01
                    property double maxAfterReset: container.shownRange[1] + sampleChartView.xRange * 0.01
                    lineVisible: false  // PlotFrame draws the border
                    color: EaStyle.Colors.chartAxis
                    gridLineColor: EaStyle.Colors.chartGridLine
                    minorGridLineColor: EaStyle.Colors.chartMinorGridLine
                    labelsColor: EaStyle.Colors.chartLabels
                    titleBrush: EaStyle.Colors.chartLabels
                    Component.onCompleted: {
                        min = minAfterReset
                        max = maxAfterReset
                    }
                }

                // Border on all four sides of the plot area
                Gui.PlotFrame { chart: sampleChartView }

                // The log R axis labelled in R itself (10⁻¹, 10⁻², ...), not its log10
                Gui.LogRAxis {
                    source: sampleAxisY
                    xAxis: sampleAxisX
                    active: Globals.BackendWrapper.plottingYAxisLog
                    title: Globals.BackendWrapper.plottingYAxisTitle
                }

                Gui.LogQAxis {
                    id: sampleAxisXLog
                    visible: sampleChartView.useLogQAxis
                    titleText: "q (Å⁻¹)"
                    // min/max set for log scale - ensure positive values
                    property double minAfterReset: Math.max(container.shownRange[0], 1e-6)
                    property double maxAfterReset: container.shownRange[1] * 1.1
                    color: EaStyle.Colors.chartAxis
                    gridLineColor: EaStyle.Colors.chartGridLine
                    minorGridLineColor: EaStyle.Colors.chartMinorGridLine
                    labelsColor: EaStyle.Colors.chartLabels
                    titleBrush: EaStyle.Colors.chartLabels
                    Component.onCompleted: {
                        min = minAfterReset
                        max = maxAfterReset
                    }
                }

                property double yRange: container.shownRange[3] - container.shownRange[2]

                ValueAxis {
                    id: sampleAxisY
                    titleText: Globals.BackendWrapper.plottingYAxisTitle
                    // min/max set imperatively to avoid binding reset during zoom
                    property double minAfterReset: container.shownRange[2] - sampleChartView.yRange * 0.01
                    property double maxAfterReset: container.shownRange[3] + sampleChartView.yRange * 0.01
                    lineVisible: false  // PlotFrame draws the border
                    color: EaStyle.Colors.chartAxis
                    gridLineColor: EaStyle.Colors.chartGridLine
                    minorGridLineColor: EaStyle.Colors.chartMinorGridLine
                    labelsColor: EaStyle.Colors.chartLabels
                    titleBrush: EaStyle.Colors.chartLabels
                    Component.onCompleted: {
                        min = minAfterReset
                        max = maxAfterReset
                    }
                }

                function resetAxes() {
                    if (useLogQAxis) {
                        sampleAxisXLog.min = sampleAxisXLog.minAfterReset
                        sampleAxisXLog.max = sampleAxisXLog.maxAfterReset
                    } else {
                        sampleAxisX.min = sampleAxisX.minAfterReset
                        sampleAxisX.max = sampleAxisX.maxAfterReset
                    }
                    sampleAxisY.min = sampleAxisY.minAfterReset
                    sampleAxisY.max = sampleAxisY.maxAfterReset
                }

                // Handle logarithmic axis changes
                onUseLogQAxisChanged: {
                    Qt.callLater(container.recreateAllSeries)
                    Qt.callLater(resetAxes)
                }

                // Tool buttons
                Row {
                    id: sampleToolButtons
                    z: 1  // Keep buttons above MouseAreas

                    x: sampleChartView.plotArea.x + sampleChartView.plotArea.width - width
                    y: sampleChartView.plotArea.y - height - EaStyle.Sizes.fontPixelSize

                    spacing: 0.25 * EaStyle.Sizes.fontPixelSize

                    EaElements.TabButton {
                        checked: Globals.Variables.showLegendOnSamplePage
                        autoExclusive: false
                        height: EaStyle.Sizes.toolButtonHeight
                        width: EaStyle.Sizes.toolButtonHeight
                        borderColor: EaStyle.Colors.chartAxis
                        fontIcon: "align-left"
                        ToolTip.text: Globals.Variables.showLegendOnSamplePage ?
                                          qsTr("Hide legend") :
                                          qsTr("Show legend")
                        onClicked: Globals.Variables.showLegendOnSamplePage = checked
                    }

                    EaElements.TabButton {
                        checked: sampleChartView.allowHover
                        autoExclusive: false
                        height: EaStyle.Sizes.toolButtonHeight
                        width: EaStyle.Sizes.toolButtonHeight
                        borderColor: EaStyle.Colors.chartAxis
                        fontIcon: "comment-alt"
                        ToolTip.text: qsTr("Show coordinates tooltip on hover")
                        onClicked: sampleChartView.allowHover = checked
                    }

                    Item { height: 1; width: 0.5 * EaStyle.Sizes.fontPixelSize }  // spacer

                    EaElements.TabButton {
                        checked: !sampleChartView.allowZoom
                        autoExclusive: false
                        height: EaStyle.Sizes.toolButtonHeight
                        width: EaStyle.Sizes.toolButtonHeight
                        borderColor: EaStyle.Colors.chartAxis
                        fontIcon: "arrows-alt"
                        ToolTip.text: qsTr("Enable pan")
                        onClicked: {
                            sampleChartView.allowZoom = !checked
                            sldChart.chartView.allowZoom = !checked
                            volumeFractionChart.chartView.allowZoom = !checked
                        }
                    }

                    EaElements.TabButton {
                        checked: sampleChartView.allowZoom
                        autoExclusive: false
                        height: EaStyle.Sizes.toolButtonHeight
                        width: EaStyle.Sizes.toolButtonHeight
                        borderColor: EaStyle.Colors.chartAxis
                        fontIcon: "expand"
                        ToolTip.text: qsTr("Enable box zoom")
                        onClicked: {
                            sampleChartView.allowZoom = checked
                            sldChart.chartView.allowZoom = checked
                            volumeFractionChart.chartView.allowZoom = checked
                        }
                    }

                    EaElements.TabButton {
                        checkable: false
                        height: EaStyle.Sizes.toolButtonHeight
                        width: EaStyle.Sizes.toolButtonHeight
                        borderColor: EaStyle.Colors.chartAxis
                        fontIcon: "home"
                        ToolTip.text: qsTr("Reset axes")
                        onClicked: {
                            sampleChartView.resetAxes()
                            sldChart.chartView.resetAxes()
                            volumeFractionChart.chartView.resetAxes()
                        }
                    }
                }

                // Legend showing all models
                Rectangle {
                    visible: Globals.Variables.showLegendOnSamplePage

                    x: sampleChartView.plotArea.x + sampleChartView.plotArea.width - width - EaStyle.Sizes.fontPixelSize
                    y: sampleChartView.plotArea.y + EaStyle.Sizes.fontPixelSize
                    width: childrenRect.width
                    height: childrenRect.height

                    color: EaStyle.Colors.mainContentBackgroundHalfTransparent
                    border.color: EaStyle.Colors.chartGridLine

                    Column {
                        leftPadding: EaStyle.Sizes.fontPixelSize
                        rightPadding: EaStyle.Sizes.fontPixelSize
                        topPadding: EaStyle.Sizes.fontPixelSize * 0.5
                        bottomPadding: EaStyle.Sizes.fontPixelSize * 0.5

                        Repeater {
                            model: container.modelCount
                            EaElements.Label {
                                // The Column leaves hidden rows out; a height of 0 on top made a
                                // binding loop once models could be hidden from the legend.
                                visible: ShownModels.includes(container.shownModels, index)
                                text: '━  ' + Globals.BackendWrapper.sampleModels[index].label
                                color: Globals.BackendWrapper.sampleModels[index].color
                            }
                        }

                        // One row per drawn cross-section; absent for a
                        // non-magnetic project, where this Repeater is empty.
                        Repeater {
                            model: container.channelSeries.length
                            EaElements.Label {
                                readonly property var entry: container.channelSeries[index]
                                visible: ShownModels.includes(container.shownModels, entry.modelIndex)
                                text: entry.glyph + '  ' + entry.label
                                color: entry.series.color
                            }
                        }
                    }
                }

                EaElements.ToolTip {
                    id: sampleDataToolTip

                    arrowLength: 0
                    textFormat: Text.RichText
                }

                // Zoom rectangle
                Rectangle {
                    id: sampleRecZoom

                    property int xScaleZoom: 0
                    property int yScaleZoom: 0

                    visible: false
                    transform: Scale {
                        origin.x: 0
                        origin.y: 0
                        xScale: sampleRecZoom.xScaleZoom
                        yScale: sampleRecZoom.yScaleZoom
                    }
                    border.color: EaStyle.Colors.appBorder
                    border.width: 1
                    opacity: 0.9
                    color: "transparent"

                    Rectangle {
                        anchors.fill: parent
                        opacity: 0.5
                        color: sampleRecZoom.border.color
                    }
                }

                // Zoom with left mouse button
                MouseArea {
                    id: sampleZoomMouseArea

                    enabled: sampleChartView.allowZoom
                    anchors.fill: sampleChartView
                    acceptedButtons: Qt.LeftButton
                    onPressed: {
                        sampleRecZoom.x = mouseX
                        sampleRecZoom.y = mouseY
                        sampleRecZoom.visible = true
                    }
                    onMouseXChanged: {
                        if (mouseX > sampleRecZoom.x) {
                            sampleRecZoom.xScaleZoom = 1
                            sampleRecZoom.width = Math.min(mouseX, sampleChartView.width) - sampleRecZoom.x
                        } else {
                            sampleRecZoom.xScaleZoom = -1
                            sampleRecZoom.width = sampleRecZoom.x - Math.max(mouseX, 0)
                        }
                    }
                    onMouseYChanged: {
                        if (mouseY > sampleRecZoom.y) {
                            sampleRecZoom.yScaleZoom = 1
                            sampleRecZoom.height = Math.min(mouseY, sampleChartView.height) - sampleRecZoom.y
                        } else {
                            sampleRecZoom.yScaleZoom = -1
                            sampleRecZoom.height = sampleRecZoom.y - Math.max(mouseY, 0)
                        }
                    }
                    onReleased: {
                        const x = Math.min(sampleRecZoom.x, mouseX) - sampleChartView.anchors.leftMargin
                        const y = Math.min(sampleRecZoom.y, mouseY) - sampleChartView.anchors.topMargin
                        const width = sampleRecZoom.width
                        const height = sampleRecZoom.height
                        sampleChartView.zoomIn(Qt.rect(x, y, width, height))
                        sampleRecZoom.visible = false
                    }
                }

                // Pan with left mouse button
                MouseArea {
                    property real pressedX
                    property real pressedY
                    property int threshold: 1

                    enabled: !sampleZoomMouseArea.enabled
                    anchors.fill: sampleChartView
                    acceptedButtons: Qt.LeftButton
                    onPressed: {
                        pressedX = mouseX
                        pressedY = mouseY
                    }
                    onMouseXChanged: Qt.callLater(update)
                    onMouseYChanged: Qt.callLater(update)

                    function update() {
                        const dx = mouseX - pressedX
                        const dy = mouseY - pressedY
                        pressedX = mouseX
                        pressedY = mouseY

                        if (dx > threshold)
                            sampleChartView.scrollLeft(dx)
                        else if (dx < -threshold)
                            sampleChartView.scrollRight(-dx)
                        if (dy > threshold)
                            sampleChartView.scrollUp(dy)
                        else if (dy < -threshold)
                            sampleChartView.scrollDown(-dy)
                    }
                }

                // Reset axes with right mouse button
                MouseArea {
                    anchors.fill: sampleChartView
                    acceptedButtons: Qt.RightButton
                    onClicked: sampleChartView.resetAxes()
                }

                Component.onCompleted: {
                    Globals.References.pages.sample.mainContent.sampleView = sampleChartView
                }
            }
        }

        // Depth profiles (1/3 height): SLD | Volume fraction
        ColumnLayout {
            SplitView.fillHeight: true
            SplitView.preferredHeight: parent.height * 0.33
            SplitView.minimumHeight: 80
            spacing: 0

            EaElements.TabBar {
                id: lowerTabBar
                objectName: 'sample.plotTabBar'
                Layout.fillWidth: true
                Layout.preferredHeight: EaStyle.Sizes.toolButtonHeight

                background: Rectangle { color: EaStyle.Colors.chartBackground }

                EaElements.TabButton {
                    text: qsTr("SLD")
                    font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.9
                    implicitHeight: EaStyle.Sizes.toolButtonHeight
                    width: lowerTabBar.width / 2
                }
                EaElements.TabButton {
                    // ⚠: the profile is not physically admissible (see the notice in the chart)
                    text: qsTr("Volume fraction") + (volumeFractionChart.notice !== '' ? ' ⚠' : '')
                    font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.9
                    implicitHeight: EaStyle.Sizes.toolButtonHeight
                    width: lowerTabBar.width / 2
                }
            }

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: lowerTabBar.currentIndex

                Gui.SldChart {
                    id: sldChart
                    objectName: 'sample.sldChart'

                    showLegend: Globals.Variables.showLegendOnSamplePage
                    reverseZAxis: Globals.Variables.reverseSldZAxis
                    shownModels: container.shownModels
                    onShowLegendChanged: Globals.Variables.showLegendOnSamplePage = showLegend

                    Component.onCompleted: {
                        Globals.References.pages.sample.mainContent.sldView = sldChart.chartView
                    }
                }

                // The current model only, also when every model is drawn
                Gui.VolumeFractionChart {
                    id: volumeFractionChart
                    objectName: 'sample.volumeFractionChart'
                    page: 'sample'
                    modelIndex: Globals.BackendWrapper.sampleCurrentModelIndex
                    zWindow: sldChart.zWindow
                    reverseZAxis: Globals.Variables.reverseSldZAxis
                    active: lowerTabBar.currentIndex === 1
                }
            }
        }
    }

    // Create series dynamically when model count changes
    onModelCountChanged: {
        Qt.callLater(recreateAllSeries)
    }

    // Refresh all chart series when model data changes
    Connections {
        target: Globals.BackendWrapper
        function onSamplePageDataChanged() {
            refreshAllCharts()
        }
        // A cross-section was switched on/off, or a layer became (non-)magnetic:
        // the set of series changes, so they are rebuilt rather than just refilled.
        function onMagneticProfileChanged() {
            Qt.callLater(recreateAllSeries)
        }
        function onSamplePageResetAxes() {
            sampleCombinedResetAxesTimer.start()
            sldCombinedResetAxesTimer.start()
        }
        function onPlotModeChanged() {
            refreshAllCharts()
            // Delay resetAxes to allow axis range properties to update first
            sampleCombinedResetAxesTimer.start()
        }
        function onChartAxesResetRequested() {
            // Reset axes when model is loaded (e.g., from ORSO file)
            sampleCombinedResetAxesTimer.start()
        }
    }

    Timer {
        id: sampleCombinedResetAxesTimer
        interval: 75
        repeat: false
        onTriggered: {
            sampleChartView.resetAxes()
            sldChart.chartView.resetAxes()
        }
    }

    Timer {
        id: sldCombinedResetAxesTimer
        interval: 75
        repeat: false
        onTriggered: sldChart.chartView.resetAxes()
    }

    Component.onCompleted: {
        Qt.callLater(recreateAllSeries)
    }

    // Recreate all series for all models
    function recreateAllSeries() {
        // Remove old sample series
        for (let i = 0; i < sampleSeries.length; i++) {
            if (sampleSeries[i]) {
                sampleChartView.removeSeries(sampleSeries[i])
            }
        }
        sampleSeries = []
        ChannelCurves.remove(sampleChartView, channelSeries)
        channelSeries = []

        // Determine which x-axis to use for sample chart based on log setting
        const sampleXAxisToUse = sampleChartView.useLogQAxis ? sampleAxisXLog : sampleAxisX

        // Build into a local array and assign once: mutating an array held by a
        // `property var` does not notify its bindings, so a push()ed legend row
        // would never appear.
        let newChannelSeries = []

        // Create new series for each model
        const models = Globals.BackendWrapper.sampleModels
        for (let k = 0; k < models.length; k++) {
            // Create sample series
            const sampleLine = sampleChartView.createSeries(ChartView.SeriesTypeLine, models[k].label, sampleXAxisToUse, sampleAxisY)
            sampleLine.color = models[k].color
            sampleLine.width = 2
            sampleLine.useOpenGL = EaGlobals.Vars.useOpenGL
            // Connect hovered signal for tooltip
            sampleLine.hovered.connect((point, state) => showMainTooltip(sampleChartView, sampleDataToolTip, point, state))
            sampleSeries.push(sampleLine)

            newChannelSeries = newChannelSeries.concat(
                ChannelCurves.create(sampleChartView, ChartView, Globals.BackendWrapper, k, models[k],
                                     sampleXAxisToUse, sampleAxisY, EaGlobals.Vars.useOpenGL,
                                     (point, state) => showMainTooltip(sampleChartView, sampleDataToolTip,
                                                                       point, state)))
        }

        channelSeries = newChannelSeries
        ShownModels.apply(shownModels, sampleSeries, channelSeries)

        // Populate data
        refreshAllCharts()
    }

    // Refresh data in all series
    function refreshAllCharts() {
        const models = Globals.BackendWrapper.sampleModels

        // Refresh sample series
        for (let i = 0; i < sampleSeries.length && i < models.length; i++) {
            const series = sampleSeries[i]
            if (!series) {
                continue
            }
            // The backend fills the series in one call; the append() loop is
            // the fallback for a backend without the fill API (mock).
            if (Globals.BackendWrapper.plottingFillSampleSeriesForModel(series, i)) {
                continue
            }
            series.clear()
            const points = Globals.BackendWrapper.plottingGetSampleDataPointsForModel(i)
            for (let p = 0; p < points.length; p++) {
                series.append(points[p].x, points[p].y)
            }
        }

        ChannelCurves.refresh(Globals.BackendWrapper, channelSeries)
    }

    // Logic
    function showMainTooltip(chart, tooltip, point, state) {
        if (!chart.allowHover) {
            return
        }
        const pos = chart.mapToPosition(Qt.point(point.x, point.y))
        tooltip.x = pos.x
        tooltip.y = pos.y
        tooltip.text = `<p align="left">x: ${point.x.toFixed(3)}<br\>y: ${point.y.toFixed(3)}</p>`
        tooltip.parent = chart
        tooltip.visible = state
    }
}
