// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>

import QtQuick
import QtQuick.Controls
import QtCharts

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Globals as EaGlobals
import EasyApplication.Gui.Elements as EaElements
import EasyApplication.Gui.Charts as EaCharts

import Gui as Gui
import Gui.Globals as Globals
import "../../../Logic/MeasuredScatter.js" as MeasuredScatter


Rectangle {
    id: container

    color: EaStyle.Colors.chartBackground
    EaCharts.QtCharts1dMeasVsCalc {
        id: chartView

        property alias measured: chartView.calcSerie
        property alias errorUpper: chartView.measSerie
        property alias errorLower: chartView.bkgSerie

        property color currentExperimentColor: Globals.Variables.experimentColor(
            Globals.BackendWrapper.analysisExperimentsCurrentIndex
        )

        calcSerie.color: currentExperimentColor
        // The error bounds share the colour of the points they belong to
        measSerie.color: currentExperimentColor
        bkgSerie.color: measSerie.color
        measSerie.width: 1
        bkgSerie.width: 1

        // Keep scatter series color in sync with selected experiment
        onCurrentExperimentColorChanged: {
            MeasuredScatter.setColor(measuredScatterSerie, currentExperimentColor)
            if (logModeSeries) {
                MeasuredScatter.setColor(logModeSeries.measuredSerie, currentExperimentColor)
                logModeSeries.errorUpperSerie.color = currentExperimentColor
                logModeSeries.errorLowerSerie.color = currentExperimentColor
            }
        }

        anchors.topMargin: EaStyle.Sizes.toolButtonHeight - EaStyle.Sizes.fontPixelSize - 1

        useOpenGL: EaGlobals.Vars.useOpenGL
        
        // Disable built-in Qt Charts legend - we use our custom legend instead
        legend.visible: false

        // Background reference line series
        LineSeries {
            id: backgroundRefLine
            axisX: chartView.axisX
            axisY: chartView.axisY
            useOpenGL: chartView.useOpenGL
            color: "#888888"
            width: 1
            style: Qt.DashLine
            visible: Globals.BackendWrapper.plottingBkgShown
        }

        // Scale reference line series
        LineSeries {
            id: scaleRefLine
            axisX: chartView.axisX
            axisY: chartView.axisY
            useOpenGL: chartView.useOpenGL
            color: "#666666"
            width: 1
            style: Qt.DotLine
            visible: Globals.BackendWrapper.plottingScaleShown
        }

        function updateReferenceLines() {
            Globals.BackendWrapper.updateRefLines(backgroundRefLine, scaleRefLine, false)
        }

        // Update reference lines when visibility changes
        Connections {
            target: Globals.BackendWrapper.activeBackend?.plotting ?? null
            enabled: target !== null
            function onReferenceLineVisibilityChanged() {
                chartView.updateReferenceLines()
            }
        }

        // Recreate series when marker style or size changes
        Connections {
            target: Globals.Variables
            function onExperimentMarkerStyleChanged() {
                chartView.recreateSeriesForCurrentMode()
            }
            function onExperimentMarkerSizeChanged() {
                chartView.recreateSeriesForCurrentMode()
            }
        }

        // Redraw the series this view creates and fills itself (multi-experiment and polarized
        // modes) from the backend's current data and plot transform.
        function refillOwnSeries() {
            if (isMultiExperimentMode) {
                updateMultiExperimentSeries()
            } else if (isPolarizedMode) {
                updateChannelSeries()
            }
        }

        function recreateSeriesForCurrentMode() {
            if (isMultiExperimentMode) {
                // Multi-experiment mode: recreate all multi-experiment series
                updateMultiExperimentSeries()
            } else if (isPolarizedMode) {
                // Polarized experiment: recreate per-channel series
                updateChannelSeries()
            } else if (useLogQAxis) {
                // Single experiment, log mode: recreate log mode series
                recreateForLogMode()
            } else {
                // Single experiment, linear mode: recreate scatter series
                if (measuredScatterSerie) {
                    chartView.removeSeries(measuredScatterSerie)
                    measuredScatterSerie = null
                }
                measuredScatterSerie = MeasuredScatter.create(chartView, ChartView, ScatterSeries,
                                                              "measured_scatter",
                                                              chartView.axisX, chartView.axisY,
                                                              currentExperimentColor, Globals.Variables.experimentMarkerStyle,
                                                          Globals.Variables.experimentMarkerSize)
                if (measuredScatterSerie) {
                    measuredScatterSerie.visible = true
                    Globals.BackendWrapper.plottingSetQtChartsSerieRef('experimentPage', 'measuredSerie', measuredScatterSerie)
                    Globals.BackendWrapper.plottingRefreshExperiment()
                }
            }
        }

        // Scatter series for measured data (single experiment, linear mode)
        property var measuredScatterSerie: null

        // Multi-experiment support
        property var multiExperimentSeries: []
        property bool isMultiExperimentMode: {
            try {
                return Globals.BackendWrapper.plottingIsMultiExperimentMode || false
            } catch (e) {
                return false
            }
        }

        // Polarized experiment (spin channel) support: one series set per
        // visible channel of the current experiment.
        property var channelSeries: []
        property bool isPolarizedMode: {
            try {
                return (Globals.BackendWrapper.plottingCurrentExperimentIsPolarized && !isMultiExperimentMode) || false
            } catch (e) {
                return false
            }
        }

        onIsPolarizedModeChanged: updateChannelSeries()

        Connections {
            target: Globals.BackendWrapper.activeBackend?.plotting ?? null
            enabled: target !== null
            function onChannelSelectionChanged() {
                if (chartView.isPolarizedMode) {
                    chartView.updateChannelSeries()
                } else if (chartView.isMultiExperimentMode) {
                    // Multi-experiment mode draws one series per visible channel
                    // of each polarized experiment; rebuild them too.
                    chartView.updateMultiExperimentSeries()
                }
            }

            // The current experiment (or its channel list) changed. The
            // per-channel series are QML-owned, so a backend refresh does not
            // touch them: switching between two polarized experiments would
            // otherwise keep the previous one's points on screen.
            function onExperimentChannelsChanged() {
                if (chartView.isPolarizedMode) {
                    chartView.updateChannelSeries()
                } else if (chartView.isMultiExperimentMode) {
                    chartView.updateMultiExperimentSeries()
                } else {
                    chartView.clearChannelSeries()
                }
            }
        }

        Connections {
            target: Globals.BackendWrapper.activeBackend?.experiment ?? null
            enabled: target !== null
            function onExperimentChanged() {
                if (chartView.isPolarizedMode) {
                    chartView.updateChannelSeries()
                }
            }
        }

        function clearChannelSeries() {
            for (var i = 0; i < channelSeries.length; i++) {
                var seriesSet = channelSeries[i]
                if (seriesSet.measuredSerie) {
                    chartView.removeSeries(seriesSet.measuredSerie)
                }
                if (seriesSet.errorUpperSerie) {
                    chartView.removeSeries(seriesSet.errorUpperSerie)
                }
                if (seriesSet.errorLowerSerie) {
                    chartView.removeSeries(seriesSet.errorLowerSerie)
                }
            }
            channelSeries = []
        }

        function updateChannelSeries() {
            clearChannelSeries()

            if (!isPolarizedMode) {
                // Back to the regular display (single or multi experiment).
                updateMultiExperimentSeries()
                return
            }

            // Hide the default single-experiment series.
            removeLogModeSeries()
            measured.visible = false
            if (measuredScatterSerie) measuredScatterSerie.visible = false
            errorUpper.visible = false
            errorLower.visible = false

            var expIndex = Globals.BackendWrapper.analysisExperimentsCurrentIndex
            var channels = Globals.BackendWrapper.plottingGetExperimentChannels(expIndex)
            for (var i = 0; i < channels.length; i++) {
                if (channels[i].visible) {
                    createChannelSeries(expIndex, channels[i])
                }
            }
        }

        function createChannelSeries(expIndex, channelRow) {
            var xAxis = currentXAxis()
            var name = `${channelRow.label} ${channelRow.channel}`

            var measuredSerie = MeasuredScatter.create(chartView, ChartView, ScatterSeries,
                                                       `${name} - Data`,
                                                       xAxis, chartView.axisY,
                                                       channelRow.color, Globals.Variables.experimentMarkerStyle,
                                                          Globals.Variables.experimentMarkerSize)

            var errorBounds = MeasuredScatter.createErrorBounds(chartView, ChartView, name,
                                                                xAxis, chartView.axisY, channelRow.color)

            var seriesSet = {
                measuredSerie: measuredSerie,
                errorUpperSerie: errorBounds.upper,
                errorLowerSerie: errorBounds.lower,
                channel: channelRow.channel,
                color: channelRow.color
            }
            channelSeries.push(seriesSet)

            var dataPoints = Globals.BackendWrapper.plottingGetExperimentChannelDataPoints(expIndex, channelRow.channel)
            for (var j = 0; j < dataPoints.length; j++) {
                var point = dataPoints[j]
                seriesSet.measuredSerie.append(point.x, point.y)
                seriesSet.errorUpperSerie.append(point.x, point.errorUpper)
                seriesSet.errorLowerSerie.append(point.x, point.errorLower)
            }
        }
        property bool useStaggeredPlotting: {
            try {
                return Globals.Variables.useStaggeredPlotting || false
            } catch (e) {
                return false
            }
        }
        property double staggeringFactor: {
            try {
                return Globals.Variables.staggeringFactor !== undefined ? Globals.Variables.staggeringFactor : 0.5
            } catch (e) {
                return 0.5
            }
        }

        // Watch for changes in multi-experiment mode
        // onIsMultiExperimentModeChanged: {
        //     // Don't update here - wait for experimentDataChanged signal
        //     // which fires after backend has prepared the data
        //     console.log(`Multi-experiment mode changed to: ${isMultiExperimentMode}`)
        // }

        // Watch for changes in staggered plotting mode
        onUseStaggeredPlottingChanged: {
            // console.log(`ExperimentView detected staggered mode change: ${useStaggeredPlotting}`)
            // console.log(`Multi-experiment mode: ${isMultiExperimentMode}, Series count: ${multiExperimentSeries.length}`)
            if (isMultiExperimentMode && multiExperimentSeries.length > 1) {
                // console.log(`Refreshing ${multiExperimentSeries.length} series with staggered mode: ${useStaggeredPlotting}`)
                // Re-populate all series with new staggering setting
                for (var i = 0; i < multiExperimentSeries.length; i++) {
                    populateExperimentSeries(multiExperimentSeries[i])
                }
                // Adjust Y-axis to fit all staggered experiments
                adjustAxisForStaggering()
            } else {
                console.log(`   Skipping refresh - not in multi-experiment mode or insufficient series`)
            }
        }

        // Watch for changes in staggering factor
        onStaggeringFactorChanged: {
            // console.log(`ExperimentView detected staggering factor change: ${staggeringFactor.toFixed(2)}`)
            if (useStaggeredPlotting && isMultiExperimentMode && multiExperimentSeries.length > 1) {
                // console.log(`Refreshing ${multiExperimentSeries.length} series with new factor`)
                // Re-populate all series with new staggering factor
                for (var i = 0; i < multiExperimentSeries.length; i++) {
                    populateExperimentSeries(multiExperimentSeries[i])
                }
                // Adjust Y-axis to fit all staggered experiments
                adjustAxisForStaggering()
            }
        }

        // Additional watcher directly on Globals.Variables.staggeringFactor
        Connections {
            target: Globals.Variables
            function onStaggeringFactorChanged() {
                // console.log(`Direct watcher: Globals.Variables.staggeringFactor changed to ${Globals.Variables.staggeringFactor}`)
                if (chartView.useStaggeredPlotting && chartView.isMultiExperimentMode && chartView.multiExperimentSeries.length > 1) {
                    // console.log(`Forcing refresh of ${chartView.multiExperimentSeries.length} series`)
                    for (var i = 0; i < chartView.multiExperimentSeries.length; i++) {
                        chartView.populateExperimentSeries(chartView.multiExperimentSeries[i])
                    }
                    chartView.adjustAxisForStaggering()
                }
            }
        }

        function adjustAxisForStaggering() {
            if (!useStaggeredPlotting || !isMultiExperimentMode || multiExperimentSeries.length <= 1) {
                return
            }

            var allMinY = 1e10
            var allMaxY = -1e10

            // Find the bounds of all staggered series
            for (var exp = 0; exp < multiExperimentSeries.length; exp++) {
                var series = multiExperimentSeries[exp].measuredSerie
                for (var i = 0; i < series.count; i++) {
                    var point = series.at(i)
                    allMinY = Math.min(allMinY, point.y)
                    allMaxY = Math.max(allMaxY, point.y)
                }
            }

            // Add 10% padding and apply to Y-axis
            var padding = (allMaxY - allMinY) * 0.1
            chartView.axisY.min = allMinY - padding
            chartView.axisY.max = allMaxY + padding

            // console.log(`📏 Adjusted Y-axis for staggering: [${allMinY.toExponential(2)}, ${allMaxY.toExponential(2)}] with padding`)
        }

        // Watch for changes in multi-experiment selection
        Connections {
            target: Globals.BackendWrapper.activeBackend ?? null
            enabled: target !== null
            function onMultiExperimentSelectionChanged() {
                // Update series when selection changes
                // The function will handle showing/hiding appropriate series
                console.log("Multi-experiment selection changed - updating series")
                chartView.updateMultiExperimentSeries()
            }
        }

        // Watch for plot mode changes (R(q)×q⁴, linear/log R axis)
        Connections {
            target: Globals.BackendWrapper
            function onPlotModeChanged() {
                console.debug("ExperimentView: Plot mode changed, refreshing chart")
                // Refills the single-experiment series, which the backend holds.
                Globals.BackendWrapper.plottingRefreshExperiment()
                // The per-experiment and per-channel series are this view's own: the backend
                // only clears its series in those modes, so they are refilled here, or they
                // keep the previous transform's values under the new axis range (#393).
                chartView.refillOwnSeries()
                // Scale and background lines are drawn in the same transform.
                chartView.updateReferenceLines()
                // Delay resetAxes to allow axis range properties to update first
                experimentResetAxesTimer.start()
            }
            function onChartAxesResetRequested() {
                // Reset axes when model is loaded (e.g., from ORSO file)
                experimentResetAxesTimer.start()
            }
        }

        Timer {
            id: experimentResetAxesTimer
            interval: 75
            repeat: false
            onTriggered: chartView.resetAxes()
        }

        // The axes are bound to the data range only until the first reset (Home, a plot mode
        // or log q change) assigns them, and the log q axis is never bound at all. So when the
        // data range moves, e.g. another project or experiment is loaded, the axes are fitted
        // to it here; otherwise they keep showing the previous data's range (and the user's
        // zoom survives refreshes that leave the data where it was).
        property string fittedDataExtent: ""

        function dataExtent() {
            var xAxis = currentXAxis()
            return [useLogQAxis, xAxis.minAfterReset, xAxis.maxAfterReset,
                    chartView.axisY.minAfterReset, chartView.axisY.maxAfterReset].join()
        }

        function fitAxesIfDataMoved() {
            if (dataExtent() !== fittedDataExtent) {
                resetAxes()
            }
        }

        Connections {
            target: Globals.BackendWrapper.activeBackend?.plotting ?? null
            enabled: target !== null
            ignoreUnknownSignals: true  // the mock backend has no range signals
            function onExperimentChartRangesChanged() {
                experimentFitAxesTimer.start()
            }
        }

        Timer {
            id: experimentFitAxesTimer
            interval: 75
            repeat: false
            onTriggered: chartView.fitAxesIfDataMoved()
        }
        
        property double xRange: Globals.BackendWrapper.plottingExperimentMaxX - Globals.BackendWrapper.plottingExperimentMinX
        axisX.title: "q (Å⁻¹)"
        axisX.min: Globals.BackendWrapper.plottingExperimentMinX - xRange * 0.01
        axisX.max: Globals.BackendWrapper.plottingExperimentMaxX + xRange * 0.01
        axisX.minAfterReset: Globals.BackendWrapper.plottingExperimentMinX - xRange * 0.01
        axisX.maxAfterReset: Globals.BackendWrapper.plottingExperimentMaxX + xRange * 0.01

        // Logarithmic axis control
        property bool useLogQAxis: Globals.Variables.logarithmicQAxis
        axisX.visible: !useLogQAxis

        // Border on all four sides of the plot area
        Gui.PlotFrame { chart: chartView }

        Gui.LogQAxis {
            id: axisXLog
            visible: chartView.useLogQAxis
            titleText: "q (Å⁻¹)"
            property double minAfterReset: Math.max(Globals.BackendWrapper.plottingExperimentMinX, 1e-6)
            property double maxAfterReset: Globals.BackendWrapper.plottingExperimentMaxX * 1.1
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

        // Dynamic series for log mode (single experiment)
        property var logModeSeries: null

        function currentXAxis() {
            return useLogQAxis ? axisXLog : chartView.axisX
        }

        onUseLogQAxisChanged: {
            recreateForLogMode()
        }

        function recreateForLogMode() {
            // Rebuilt, not reused: a marker style change comes through here too.
            removeLogModeSeries()

            if (isMultiExperimentMode) {
                // Multi-experiment mode: recreate all multi-experiment series with the correct axis
                updateMultiExperimentSeries()
            } else if (isPolarizedMode) {
                // Polarized experiment: recreate per-channel series on the correct axis
                updateChannelSeries()
            } else {
                showSingleExperimentSeries()
            }

            // Update reference lines on correct axis
            chartView.updateReferenceLines()
            Qt.callLater(resetAxes)
        }

        function registerSingleExperimentSeries(measuredSerie, upperSerie, lowerSerie) {
            Globals.BackendWrapper.plottingSetQtChartsSerieRef('experimentPage', 'measuredSerie', measuredSerie)
            Globals.BackendWrapper.plottingSetQtChartsSerieRef('experimentPage', 'errorUpperSerie', upperSerie)
            Globals.BackendWrapper.plottingSetQtChartsSerieRef('experimentPage', 'errorLowerSerie', lowerSerie)
        }

        // The log-q series exist only while they are shown. Removing them points the backend
        // back at the linear series, so it never fills a deleted one.
        function removeLogModeSeries() {
            if (!logModeSeries) {
                return
            }
            chartView.removeSeries(logModeSeries.measuredSerie)
            chartView.removeSeries(logModeSeries.errorUpperSerie)
            chartView.removeSeries(logModeSeries.errorLowerSerie)
            logModeSeries = null
            registerSingleExperimentSeries(measuredScatterSerie, errorUpper, errorLower)
        }

        function createLogModeSeries() {
            var newErrorUpper = chartView.createSeries(ChartView.SeriesTypeLine, "errorUpper_log", axisXLog, chartView.axisY)
            newErrorUpper.color = errorUpper.color
            newErrorUpper.width = errorUpper.width
            newErrorUpper.useOpenGL = chartView.useOpenGL

            var newErrorLower = chartView.createSeries(ChartView.SeriesTypeLine, "errorLower_log", axisXLog, chartView.axisY)
            newErrorLower.color = errorLower.color
            newErrorLower.width = errorLower.width
            newErrorLower.useOpenGL = chartView.useOpenGL

            return {
                measuredSerie: MeasuredScatter.create(chartView, ChartView, ScatterSeries,
                                                      "measured_log", axisXLog, chartView.axisY,
                                                      chartView.currentExperimentColor, Globals.Variables.experimentMarkerStyle,
                                                      Globals.Variables.experimentMarkerSize),
                errorUpperSerie: newErrorUpper,
                errorLowerSerie: newErrorLower
            }
        }

        // One experiment, filled by the backend: on a log q axis into the log-mode series,
        // otherwise into the linear ones. Exactly one of the two sets is on screen, so the
        // points of a previous project or experiment cannot stay next to the current ones.
        function showSingleExperimentSeries() {
            measured.visible = false
            if (useLogQAxis) {
                if (measuredScatterSerie) measuredScatterSerie.visible = false
                errorUpper.visible = false
                errorLower.visible = false
                if (!logModeSeries) {
                    logModeSeries = createLogModeSeries()
                }
                registerSingleExperimentSeries(logModeSeries.measuredSerie,
                                               logModeSeries.errorUpperSerie,
                                               logModeSeries.errorLowerSerie)
            } else {
                removeLogModeSeries()
                if (!measuredScatterSerie) {
                    console.warn("ExperimentView.showSingleExperimentSeries: measuredScatterSerie is null - no measured points will render")
                } else {
                    measuredScatterSerie.visible = true
                    MeasuredScatter.setColor(measuredScatterSerie, currentExperimentColor)
                }
                errorUpper.visible = true
                errorLower.visible = true
                registerSingleExperimentSeries(measuredScatterSerie, errorUpper, errorLower)
            }
            Globals.BackendWrapper.plottingRefreshExperiment()
        }

        function resetAxes() {
            if (useLogQAxis) {
                if (axisXLog) {
                    axisXLog.min = axisXLog.minAfterReset
                    axisXLog.max = axisXLog.maxAfterReset
                }
            } else {
                if (chartView.axisX) {
                    chartView.axisX.min = chartView.axisX.minAfterReset
                    chartView.axisX.max = chartView.axisX.maxAfterReset
                }
            }
            if (chartView.axisY) {
                chartView.axisY.min = chartView.axisY.minAfterReset
                chartView.axisY.max = chartView.axisY.maxAfterReset
            }
            // Staggered curves are shifted beyond the data's own range; fit the axis to them.
            adjustAxisForStaggering()
            fittedDataExtent = dataExtent()
        }

        property double yRange: Globals.BackendWrapper.plottingExperimentMaxY - Globals.BackendWrapper.plottingExperimentMinY
        axisY.title: Globals.BackendWrapper.plottingYAxisTitle
        axisY.min: Globals.BackendWrapper.plottingExperimentMinY - yRange * 0.01
        axisY.max: Globals.BackendWrapper.plottingExperimentMaxY + yRange * 0.01
        axisY.minAfterReset: Globals.BackendWrapper.plottingExperimentMinY - yRange * 0.01
        axisY.maxAfterReset: Globals.BackendWrapper.plottingExperimentMaxY + yRange * 0.01

        // Coordinates tooltip. Series-level `hovered` signals only fire when the
        // cursor is exactly over a (tiny) marker, so instead track the cursor
        // over the whole chart and snap to the nearest visible data point
        // within `hoverRadius` pixels.
        property real hoverRadius: EaStyle.Sizes.fontPixelSize

        HoverHandler {
            id: coordHoverHandler
            enabled: chartView.allowHover
            onPointChanged: chartView.updateHoverTooltip(point.position)
            onHoveredChanged: if (!hovered) dataToolTip.visible = false
            onEnabledChanged: if (!enabled) dataToolTip.visible = false
        }

        // Series currently showing measured data (calcSerie is kept hidden).
        function activeMeasuredSeries() {
            var list = []
            if (isMultiExperimentMode && multiExperimentSeries.length > 0) {
                for (var i = 0; i < multiExperimentSeries.length; i++)
                    list.push(multiExperimentSeries[i].measuredSerie)
            } else if (isPolarizedMode) {
                for (var j = 0; j < channelSeries.length; j++)
                    list.push(channelSeries[j].measuredSerie)
            } else if (useLogQAxis && logModeSeries) {
                list.push(logModeSeries.measuredSerie)
            } else if (measuredScatterSerie) {
                list.push(measuredScatterSerie)
            }
            return list.filter(s => s && s.visible && s.count > 0)
        }

        // First index whose x >= value, assuming x is ascending.
        function lowerBound(serie, value) {
            var lo = 0
            var hi = serie.count
            while (lo < hi) {
                var mid = (lo + hi) >> 1
                if (serie.at(mid).x < value) lo = mid + 1
                else hi = mid
            }
            return lo
        }

        function updateHoverTooltip(mousePos) {
            var area = plotArea
            var inPlot = mousePos.x >= area.x && mousePos.x <= area.x + area.width &&
                         mousePos.y >= area.y && mousePos.y <= area.y + area.height
            if (!allowHover || !inPlot) {
                dataToolTip.visible = false
                return
            }
            var r2 = hoverRadius * hoverRadius
            var best = null
            var bestSerie = null
            var bestPos = null
            var bestD2 = r2
            var series = activeMeasuredSeries()
            for (var s = 0; s < series.length; s++) {
                var serie = series[s]
                var first = 0
                var last = serie.count - 1
                // Restrict the scan to the x-window around the cursor when
                // the data is sorted (it normally is, q ascending).
                if (serie.at(0).x <= serie.at(last).x) {
                    var xLo = mapToValue(Qt.point(mousePos.x - hoverRadius, mousePos.y), serie).x
                    var xHi = mapToValue(Qt.point(mousePos.x + hoverRadius, mousePos.y), serie).x
                    first = Math.max(0, lowerBound(serie, xLo) - 1)
                    last = Math.min(serie.count - 1, lowerBound(serie, xHi))
                }
                for (var i = first; i <= last; i++) {
                    var p = serie.at(i)
                    var pos = mapToPosition(p, serie)
                    var dx = pos.x - mousePos.x
                    var dy = pos.y - mousePos.y
                    var d2 = dx * dx + dy * dy
                    if (d2 <= bestD2) {
                        bestD2 = d2
                        best = p
                        bestSerie = serie
                        bestPos = pos
                    }
                }
            }
            if (!best) {
                dataToolTip.visible = false
                return
            }
            showMainTooltip(chartView, best, true, bestSerie, bestPos)
        }

        // Multi-experiment series management
        function updateMultiExperimentSeries() {
            // console.log("Updating multi-experiment series...")
            // console.log(`   isMultiExperimentMode: ${isMultiExperimentMode}`)

            // Clear existing multi-experiment series
            clearMultiExperimentSeries()

            if (!isMultiExperimentMode) {
                if (isPolarizedMode) {
                    // Polarized experiment: one series set per visible spin channel.
                    updateChannelSeries()
                    return
                }
                clearChannelSeries()
                showSingleExperimentSeries()
                return
            }

            // Get experiment data list; polarized experiments are expanded
            // into one entry per visible spin channel.
            var experimentDataList = Globals.BackendWrapper.plottingIndividualExperimentChannelDataList
            // If no data available yet, keep default series visible as fallback
            if (experimentDataList.length === 0) {
                console.log("No experiment data available - keeping default series visible")
                showSingleExperimentSeries()
                return
            }

            // Hide default and per-channel series in multi-experiment mode
            // (only after we have data)
            clearChannelSeries()
            removeLogModeSeries()
            measured.visible = false
            if (measuredScatterSerie) measuredScatterSerie.visible = false
            errorUpper.visible = false
            errorLower.visible = false

            // Create series for each experiment; a polarized experiment
            // contributes one entry per visible spin channel.
            for (var i = 0; i < experimentDataList.length; i++) {
                var expData = experimentDataList[i]
                if (expData.hasData) {
                    createExperimentSeries(expData.index, expData.name, expData.color, expData.channel ?? "")
                }
            }
        }

        function clearMultiExperimentSeries() {
            // Remove all dynamically created series
            for (var i = 0; i < multiExperimentSeries.length; i++) {
                var seriesSet = multiExperimentSeries[i]
                if (seriesSet.measuredSerie) {
                    chartView.removeSeries(seriesSet.measuredSerie)
                }
                if (seriesSet.errorUpperSerie) {
                    chartView.removeSeries(seriesSet.errorUpperSerie)
                }
                if (seriesSet.errorLowerSerie) {
                    chartView.removeSeries(seriesSet.errorLowerSerie)
                }
            }
            multiExperimentSeries = []
        }

        function createExperimentSeries(expIndex, expName, color, channel) {
            // console.log(` Creating series for experiment ${expIndex}: ${expName} (${color})`)

            var xAxis = currentXAxis()

            // Create measured data series (scatter points)
            var measuredSerie = MeasuredScatter.create(chartView, ChartView, ScatterSeries,
                                                       `${expName} - Data`,
                                                       xAxis, chartView.axisY,
                                                       color, Globals.Variables.experimentMarkerStyle,
                                                          Globals.Variables.experimentMarkerSize)

            var errorBounds = MeasuredScatter.createErrorBounds(chartView, ChartView, expName,
                                                                xAxis, chartView.axisY, color)

            // Store references
            var seriesSet = {
                measuredSerie: measuredSerie,
                errorUpperSerie: errorBounds.upper,
                errorLowerSerie: errorBounds.lower,
                expIndex: expIndex,
                expName: expName,
                color: color,
                channel: channel ?? ""
            }
            multiExperimentSeries.push(seriesSet)

            // Populate with data
            populateExperimentSeries(seriesSet)
        }

        function populateExperimentSeries(seriesSet) {
            // Get data points from backend: the requested spin channel for a
            // polarized experiment, the plain experiment data otherwise.
            var dataPoints = seriesSet.channel
                ? Globals.BackendWrapper.plottingGetExperimentChannelDataPoints(seriesSet.expIndex, seriesSet.channel)
                : Globals.BackendWrapper.plottingGetExperimentDataPoints(seriesSet.expIndex)

            // Clear existing points
            seriesSet.measuredSerie.clear()
            seriesSet.errorUpperSerie.clear()
            seriesSet.errorLowerSerie.clear()

            // Calculate staggering offset if enabled
            var yOffset = 0
            if (useStaggeredPlotting && isMultiExperimentMode && multiExperimentSeries.length > 1) {
                // Offset by the series' own position, not by the experiment
                // index: the spin channels of one polarized experiment share an
                // index and would otherwise be stacked on top of each other.
                var seriesPosition = multiExperimentSeries.indexOf(seriesSet)
                var experimentIndex = seriesPosition >= 0 ? seriesPosition : seriesSet.expIndex
                var totalExperiments = multiExperimentSeries.length

                // Find the individual experiment's data range
                var expMinY = 1e10
                var expMaxY = -1e10

                for (var j = 0; j < dataPoints.length; j++) {
                    expMinY = Math.min(expMinY, dataPoints[j].y)
                    expMaxY = Math.max(expMaxY, dataPoints[j].y)
                }

                var expDataRange = expMaxY - expMinY

                // Use staggering factor to control offset
                // Factor ranges from 0 (no staggering) to 5.0 (maximum staggering)
                // Each experiment gets offset proportional to the staggering factor
                var offsetStep = expDataRange * 0.5 * staggeringFactor
                yOffset = experimentIndex * offsetStep

                // Ensure we don't exceed reasonable bounds - limit total staggering to 2x original range
                var maxTotalOffset = expDataRange * 5
                var currentTotalOffset = (totalExperiments - 1) * offsetStep

                if (currentTotalOffset > maxTotalOffset) {
                    // Rescale all offsets proportionally to fit within bounds
                    var scaleFactor = maxTotalOffset / currentTotalOffset
                    yOffset = experimentIndex * offsetStep * scaleFactor
                }

            }

            // Add data points with potential offset
            for (var i = 0; i < dataPoints.length; i++) {
                var point = dataPoints[i]
                seriesSet.measuredSerie.append(point.x, point.y + yOffset)
                seriesSet.errorUpperSerie.append(point.x, point.errorUpper + yOffset)
                seriesSet.errorLowerSerie.append(point.x, point.errorLower + yOffset)
            }
        }

        // Tool buttons
        Row {
            id: toolButtons

            x: chartView.plotArea.x + chartView.plotArea.width - width
            y: chartView.plotArea.y - height - EaStyle.Sizes.fontPixelSize

            spacing: 0.25 * EaStyle.Sizes.fontPixelSize

            EaElements.TabButton {
                checked: Globals.Variables.showLegendOnExperimentPage
                autoExclusive: false
                height: EaStyle.Sizes.toolButtonHeight
                width: EaStyle.Sizes.toolButtonHeight
                borderColor: EaStyle.Colors.chartAxis
                fontIcon: "align-left"
                ToolTip.text: Globals.Variables.showLegendOnExperimentPage ?
                                  qsTr("Hide legend") :
                                  qsTr("Show legend")
                onClicked: Globals.Variables.showLegendOnExperimentPage = checked
            }

            EaElements.TabButton {
                checked: chartView.allowHover
                autoExclusive: false
                height: EaStyle.Sizes.toolButtonHeight
                width: EaStyle.Sizes.toolButtonHeight
                borderColor: EaStyle.Colors.chartAxis
                fontIcon: "comment-alt"
                ToolTip.text: qsTr("Show coordinates tooltip on hover")
                onClicked: chartView.allowHover = !chartView.allowHover
            }

            Item { height: 1; width: 0.5 * EaStyle.Sizes.fontPixelSize }  // spacer

            EaElements.TabButton {
                checked: !chartView.allowZoom
                autoExclusive: false
                height: EaStyle.Sizes.toolButtonHeight
                width: EaStyle.Sizes.toolButtonHeight
                borderColor: EaStyle.Colors.chartAxis
                fontIcon: "arrows-alt"
                ToolTip.text: qsTr("Enable pan")
                onClicked: chartView.allowZoom = !chartView.allowZoom
            }

            EaElements.TabButton {
                checked: chartView.allowZoom
                autoExclusive: false
                height: EaStyle.Sizes.toolButtonHeight
                width: EaStyle.Sizes.toolButtonHeight
                borderColor: EaStyle.Colors.chartAxis
                fontIcon: "expand"
                ToolTip.text: qsTr("Enable box zoom")
                onClicked: chartView.allowZoom = !chartView.allowZoom
            }

            EaElements.TabButton {
                checkable: false
                height: EaStyle.Sizes.toolButtonHeight
                width: EaStyle.Sizes.toolButtonHeight
                borderColor: EaStyle.Colors.chartAxis
                fontIcon: "home"
                ToolTip.text: qsTr("Reset axes")
                onClicked: chartView.resetAxes()
            }

        }
        // Tool buttons

        // Legend
        Rectangle {
            visible: Globals.Variables.showLegendOnExperimentPage

            x: chartView.plotArea.x + chartView.plotArea.width - width - EaStyle.Sizes.fontPixelSize
            y: chartView.plotArea.y + EaStyle.Sizes.fontPixelSize
            width: childrenRect.width
            height: childrenRect.height

            color: EaStyle.Colors.mainContentBackgroundHalfTransparent
            border.color: EaStyle.Colors.chartGridLine

            Column {
                leftPadding: EaStyle.Sizes.fontPixelSize
                rightPadding: EaStyle.Sizes.fontPixelSize
                topPadding: EaStyle.Sizes.fontPixelSize * 0.5
                bottomPadding: EaStyle.Sizes.fontPixelSize * 0.5

                // Single experiment legend
                EaElements.Label {
                    visible: !chartView.isMultiExperimentMode && !chartView.isPolarizedMode
                    text: Globals.Variables.markerStyleSymbol(Globals.Variables.experimentMarkerStyle) + '  I (Measured)'
                    color: chartView.calcSerie.color
                }
                EaElements.Label {
                    visible: !chartView.isMultiExperimentMode && !chartView.isPolarizedMode
                    text: Globals.Variables.lineStyleSymbol(chartView.measSerie.style) + ' Error'
                    color: chartView.measSerie.color
                }

                // Polarized experiment legend: one entry per visible spin channel
                Column {
                    visible: chartView.isPolarizedMode
                    spacing: EaStyle.Sizes.fontPixelSize * 0.2

                    EaElements.Label {
                        text: qsTr("Spin channels:")
                        font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.9
                        font.bold: true
                        color: EaStyle.Colors.themeForeground
                    }

                    Repeater {
                        model: chartView.isPolarizedMode ? Globals.BackendWrapper.plottingExperimentChannelList : []
                        delegate: Row {
                            visible: modelData.visible
                            spacing: EaStyle.Sizes.fontPixelSize * 0.3

                            Rectangle {
                                width: EaStyle.Sizes.fontPixelSize * 0.8
                                height: 3
                                color: modelData.color || "#1f77b4"
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            EaElements.Label {
                                text: `${modelData.label} ${modelData.channel}`
                                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.8
                                color: EaStyle.Colors.themeForeground
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }
                    }
                }

                // Multi-experiment legend
                Column {
                    visible: chartView.isMultiExperimentMode
                    spacing: EaStyle.Sizes.fontPixelSize * 0.2

                    EaElements.Label {
                        text: qsTr("Multi-experiment view:")
                        font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.9
                        font.bold: true
                        color: EaStyle.Colors.themeForeground
                    }

                    Repeater {
                        model: chartView.isMultiExperimentMode ? Globals.BackendWrapper.plottingIndividualExperimentChannelDataList : []
                        delegate: Row {
                            spacing: EaStyle.Sizes.fontPixelSize * 0.3

                            Rectangle {
                                width: EaStyle.Sizes.fontPixelSize * 0.8
                                height: 3
                                color: modelData.color || "#1f77b4"
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            EaElements.Label {
                                text: modelData.name || `Exp ${index + 1}`
                                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.8
                                color: EaStyle.Colors.themeForeground
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }
                    }

                    Rectangle {
                        width: parent.width - 2 * EaStyle.Sizes.fontPixelSize
                        height: 1
                        color: EaStyle.Colors.chartGridLine
                    }

                    EaElements.Label {
                        text: qsTr("- - - Error bounds")
                        font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.7
                        color: EaStyle.Colors.themeForegroundMinor
                    }
                }
            }
        }
        // Legend

        EaElements.ToolTip {
            id: dataToolTip

            arrowLength: 0
            textFormat: Text.RichText
            enterAnimationDuration: 150
            exitAnimationDuration: 150
        }

        // Data is set in python backend (plotting_1d.py)
        Component.onCompleted: {
            // Create scatter series for measured data (single experiment, linear mode)
            measuredScatterSerie = MeasuredScatter.create(chartView, ChartView, ScatterSeries,
                                                          "measured_scatter",
                                                          chartView.axisX, chartView.axisY,
                                                          currentExperimentColor, Globals.Variables.experimentMarkerStyle,
                                                          Globals.Variables.experimentMarkerSize)
            if (!measuredScatterSerie) {
                console.warn("ExperimentView: failed to create measuredScatterSerie - measured data will not render")
            }
            measured.visible = false

            Globals.References.pages.experiment.mainContent.experimentView = chartView

            Globals.BackendWrapper.plottingSetQtChartsSerieRef('experimentPage',
                                                               'errorUpperSerie',
                                                               errorUpper)
            Globals.BackendWrapper.plottingSetQtChartsSerieRef('experimentPage',
                                                               'errorLowerSerie',
                                                               errorLower)
            Globals.BackendWrapper.plottingSetQtChartsSerieRef('experimentPage',
                                                               'measuredSerie',
                                                               measuredScatterSerie)

            // Initialize multi-experiment support
            // console.log("ExperimentView initialized - checking multi-experiment mode...")
            updateMultiExperimentSeries()

            // Initialize reference lines
            chartView.updateReferenceLines()
        }

        // Update series when chart becomes visible
        onVisibleChanged: {
            if (visible && isMultiExperimentMode) {
                updateMultiExperimentSeries()
            }
            if (visible) {
                chartView.updateReferenceLines()
            }
        }
    }

    // Logic

    function showMainTooltip(chart, point, state, serie, pos) {
        if (!chartView.allowHover) {
            return
        }
        dataToolTip.text = `<p align="left">x: ${point.x.toFixed(3)}<br\>y: ${point.y.toFixed(3)}</p>`
        dataToolTip.parent = chart
        // Put the tooltip above-right of the point, further away than the
        // hover radius, so it never sits under the cursor (which would steal
        // the hover and make it flicker). Flip sides near the plot edges.
        const gap = chart.hoverRadius + 0.5 * EaStyle.Sizes.fontPixelSize
        const area = chart.plotArea
        let tx = pos.x + gap
        let ty = pos.y - gap - dataToolTip.implicitHeight
        if (tx + dataToolTip.implicitWidth > area.x + area.width)
            tx = pos.x - gap - dataToolTip.implicitWidth
        if (ty < area.y)
            ty = pos.y + gap
        dataToolTip.x = tx
        dataToolTip.y = ty
        dataToolTip.visible = state
    }
}
