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
import "../../../Logic/MeasuredScatter.js" as MeasuredScatter
import "../../../Logic/PosteriorBand.js" as PosteriorBand
import "../../../Logic/ChartHover.js" as ChartHover


Rectangle {
    id: container

    color: EaStyle.Colors.chartBackground

    SplitView {
        anchors.fill: parent
        orientation: Qt.Vertical

        // Analysis Chart (2/3 height)
        Rectangle {
            id: analysisContainer
            SplitView.fillHeight: true
            SplitView.preferredHeight: parent.height * 0.67
            SplitView.minimumHeight: 100
            color: EaStyle.Colors.chartBackground

            EaCharts.QtCharts1dMeasVsCalc {
                id: analysisChartView
                objectName: 'analysis.reflectivityChart'  // a tutorial target

                property alias calculated: analysisChartView.calcSerie
                property alias measured: analysisChartView.measSerie
                bkgSerie.color: measSerie.color
                measSerie.color: Globals.Variables.experimentColor(
                    Globals.BackendWrapper.analysisExperimentsCurrentIndex
                )
                measSerie.width: 2
                measSerie.opacity: 0.95
                measSerie.style: Qt.DotLine
                bkgSerie.width: 1
                bkgSerie.style: Qt.DotLine

                // Scatter series for measured data (single experiment, linear mode)
                property var measuredScatterSerie: null

                // Track current experiment color for scatter series
                property color currentExperimentColor: Globals.Variables.experimentColor(
                    Globals.BackendWrapper.analysisExperimentsCurrentIndex
                )
                onCurrentExperimentColorChanged: MeasuredScatter.setColor(measuredScatterSerie, currentExperimentColor)

                anchors.fill: parent
                anchors.topMargin: EaStyle.Sizes.toolButtonHeight - EaStyle.Sizes.fontPixelSize - 1

                useOpenGL: EaGlobals.Vars.useOpenGL
                
                // Disable built-in Qt Charts legend - we use our custom legend instead
                legend.visible: false

                // Multi-experiment support
                property var multiExperimentSeries: []
                property bool isMultiExperimentMode: {
                    try {
                        return Globals.BackendWrapper.plottingIsMultiExperimentMode || false
                    } catch (e) {
                        return false
                    }
                }

                // A polarized experiment has measured data and a calculated curve per
                // spin channel, which the single measured/calculated pair cannot show,
                // so it uses the same dynamic per-series path as a multi-experiment
                // selection — even when only one experiment is selected.
                property bool usesChannelSeries: Globals.BackendWrapper.plottingAnalysisUsesChannelSeries
                readonly property bool useDynamicSeries: isMultiExperimentMode || usesChannelSeries

                // Rows to draw: one per visible channel when any selected experiment is
                // polarized, otherwise one per experiment.
                readonly property var seriesDataList: {
                    try {
                        return usesChannelSeries
                            ? Globals.BackendWrapper.plottingIndividualExperimentChannelDataList
                            : Globals.BackendWrapper.plottingIndividualExperimentDataList
                    } catch (e) {
                        console.warn("CombinedView.seriesDataList failed:", e)
                        return []
                    }
                }

                // Watch for changes in multi-experiment mode / channel-series property
                onUseDynamicSeriesChanged: {
                    updateMultiExperimentSeries()
                }

                // Experiments drawn, in order; their position sets the staggered offset. A function, so it is current wherever it is called.
                function shownExperiments() {
                    const shown = []
                    for (const row of seriesDataList) {
                        if (row.hasData && shown.indexOf(row.index) === -1) {
                            shown.push(row.index)
                        }
                    }
                    return shown
                }
                // Decades between consecutive experiments in the staggered view (0: not staggered,
                // also in the R·q⁴ view, whose curves are compared on one scale, and on a linear
                // axis, which has no decades). Only the
                // reflectivity is shifted; residuals are computed from the measured data.
                readonly property double staggerDecades: Globals.Variables.staggerAnalysis && isMultiExperimentMode
                                                         && !Globals.BackendWrapper.plottingPlotRQ4
                                                         && Globals.BackendWrapper.plottingYAxisLog
                                                         ? Globals.Variables.analysisStaggerDecades : 0
                property double staggerSpan: 0
                onStaggerDecadesChanged: if (useDynamicSeries) updateMultiExperimentSeries()

                // Watch for changes in multi-experiment selection
                Connections {
                    target: Globals.BackendWrapper.activeBackend ?? null
                    enabled: target !== null
                    function onMultiExperimentSelectionChanged() {
                        analysisChartView.updateMultiExperimentSeries()
                        // The axes span the drawn experiments (plottingAnalysisMinX & co.)
                        combinedAnalysisResetAxesTimer.start()
                    }
                }

                // Toggling a spin channel changes which series must exist.
                Connections {
                    target: Globals.BackendWrapper.activeBackend?.plotting ?? null
                    enabled: target !== null
                    function onChannelSelectionChanged() {
                        if (analysisChartView.useDynamicSeries) {
                            analysisChartView.updateMultiExperimentSeries()
                            combinedAnalysisResetAxesTimer.start()
                        }
                    }
                    function onExperimentChannelsChanged() {
                        analysisChartView.updateMultiExperimentSeries()
                    }
                    // A fit preview: the single-experiment curves are refilled by the
                    // backend itself; the per-experiment series are drawn here, at once.
                    function onFitPreviewChanged() {
                        if (analysisChartView.useDynamicSeries) {
                            analysisChartView.updateMultiExperimentSeries()
                        }
                    }
                }

                // Watch for plot mode changes (R(q)×q⁴, linear/log R axis)
                Connections {
                    target: Globals.BackendWrapper
                    function onPlotModeChanged() {
                        console.debug("CombinedView Analysis: Plot mode changed, refreshing chart")
                        // Refills the single-experiment series, which the backend holds.
                        Globals.BackendWrapper.plottingRefreshAnalysis()
                        // The per-experiment and per-channel series are this view's own: the
                        // backend only clears its series in those modes, so they are refilled
                        // here, or they keep the previous transform's values under the new
                        // axis range (#393).
                        if (analysisChartView.useDynamicSeries) {
                            analysisChartView.updateMultiExperimentSeries()
                        }
                        // Scale and background lines are drawn in the same transform.
                        analysisChartView.updateReferenceLines()
                        // Delay resetAxes to allow axis range properties to update first
                        combinedAnalysisResetAxesTimer.start()
                    }
                    function onChartAxesResetRequested() {
                        // Reset axes when model is loaded (e.g., from ORSO file)
                        combinedAnalysisResetAxesTimer.start()
                    }
                    function onSamplePageResetAxes() {
                        combinedAnalysisResetAxesTimer.start()
                    }
                }

                Timer {
                    id: combinedAnalysisResetAxesTimer
                    interval: 75
                    repeat: false
                    onTriggered: {
                        analysisChartView.resetAxes()
                        lowerPanel.resetAllAxes()
                    }
                }

                // Recreate series when marker style or size changes
                Connections {
                    target: Globals.Variables
                    function onExperimentMarkerStyleChanged() {
                        analysisChartView.recreateSeriesForCurrentMode()
                    }
                    function onExperimentMarkerSizeChanged() {
                        analysisChartView.recreateSeriesForCurrentMode()
                    }
                }

                // Background reference line series
                LineSeries {
                    id: backgroundRefLine
                    axisX: analysisChartView.axisX
                    axisY: analysisChartView.axisY
                    useOpenGL: analysisChartView.useOpenGL
                    color: "#888888"
                    width: 1
                    style: Qt.DashLine
                    visible: Globals.BackendWrapper.plottingBkgShown
                }

                // Scale reference line series
                LineSeries {
                    id: scaleRefLine
                    axisX: analysisChartView.axisX
                    axisY: analysisChartView.axisY
                    useOpenGL: analysisChartView.useOpenGL
                    color: "#666666"
                    width: 1
                    style: Qt.DotLine
                    visible: Globals.BackendWrapper.plottingScaleShown
                }

                // Update reference lines when visibility changes
                Connections {
                    target: Globals.BackendWrapper.activeBackend?.plotting ?? null
                    enabled: target !== null
                    function onReferenceLineVisibilityChanged() {
                        analysisChartView.updateReferenceLines()
                    }
                }

                // Error bounds (±1σ) of the single experiment's measured points, in their colour.
                // They follow the x axis, so the linear and the log view share them; the
                // dynamic series draw their own.
                LineSeries {
                    id: errorUpperSerie
                    axisX: analysisChartView.currentXAxis()
                    axisY: analysisChartView.axisY
                    useOpenGL: analysisChartView.useOpenGL
                    color: analysisChartView.currentExperimentColor
                    width: 1
                    style: Qt.DashLine
                    visible: !analysisChartView.useDynamicSeries
                }

                LineSeries {
                    id: errorLowerSerie
                    axisX: errorUpperSerie.axisX
                    axisY: errorUpperSerie.axisY
                    useOpenGL: errorUpperSerie.useOpenGL
                    color: errorUpperSerie.color
                    width: errorUpperSerie.width
                    style: errorUpperSerie.style
                    visible: errorUpperSerie.visible
                }

                // Credible band of the single experiment (Bayesian); the dynamic series have their own
                LineSeries {
                    id: ppMedianSerie
                    name: qsTr("Posterior median")
                    axisX: analysisChartView.currentXAxis()
                    axisY: analysisChartView.axisY
                    color: "#E67E22"
                    width: 5
                    visible: !analysisChartView.useDynamicSeries
                }

                AreaSeries {
                    id: ppBandSerie
                    name: analysisChartView.bandLabel
                    axisX: analysisChartView.currentXAxis()
                    axisY: analysisChartView.axisY
                    color: Qt.rgba(0.902, 0.494, 0.133, 0.25)  // orange with alpha
                    borderColor: "transparent"  // a width of 0 still draws a one-pixel outline
                    upperSeries: LineSeries {
                        axisX: analysisChartView.currentXAxis()
                        axisY: analysisChartView.axisY
                        visible: ppBandSerie.visible
                    }
                    lowerSeries: LineSeries {
                        axisX: analysisChartView.currentXAxis()
                        axisY: analysisChartView.axisY
                        visible: ppBandSerie.visible
                    }
                    visible: !analysisChartView.useDynamicSeries
                }

                readonly property string bandLabel: qsTr("%1% credible interval").arg(Globals.BackendWrapper.bayesianCredibleLevel)
                // Whether any experiment drawn has a band, for the legend
                property bool bandDrawn: false

                Connections {
                    target: Globals.BackendWrapper
                    function onPosteriorBandsChanged() {
                        analysisChartView.refreshPosteriorBands()
                    }
                }

                function refreshPosteriorBands() {
                    // The series that are not in use are emptied: they would keep an earlier band.
                    const single = useDynamicSeries ? ({})
                                 : Globals.BackendWrapper.plottingGetPosteriorBand(Globals.BackendWrapper.analysisExperimentsCurrentIndex, '')
                    let drawn = PosteriorBand.fill(ppBandSerie, ppMedianSerie, single, 0)
                    for (let i = 0; i < multiExperimentSeries.length; i++) {
                        const seriesSet = multiExperimentSeries[i]
                        const band = Globals.BackendWrapper.plottingGetPosteriorBand(seriesSet.expIndex, seriesSet.channel)
                        const filled = PosteriorBand.fill(seriesSet.bandSerie, seriesSet.medianSerie, band, seriesSet.offset)
                        seriesSet.bandSerie.visible = filled
                        seriesSet.medianSerie.visible = filled
                        drawn = drawn || filled
                    }
                    bandDrawn = drawn
                }

                function updateReferenceLines() {
                    Globals.BackendWrapper.updateRefLines(backgroundRefLine, scaleRefLine, true)
                }

                // Multi-experiment series management
                function updateMultiExperimentSeries() {
                    // Clear existing multi-experiment series
                    clearMultiExperimentSeries()

                    // Get the rows to draw (one per experiment, or per spin channel)
                    var experimentDataList = seriesDataList

                    // A single experiment, or no data yet: the default series
                    if (!useDynamicSeries || experimentDataList.length === 0) {
                        showSingleExperimentSeries()
                        return
                    }

                    // Hide default series in multi-experiment mode (only after we have data)
                    measured.visible = false
                    if (measuredScatterSerie) measuredScatterSerie.visible = false
                    calculated.visible = false
                    removeLogModeSeries()

                    // Create series for each shown experiment
                    const shown = shownExperiments()
                    staggerSpan = staggerDecades * Math.max(0, shown.length - 1)
                    for (var i = 0; i < experimentDataList.length; i++) {
                        var expData = experimentDataList[i]
                        if (shown.indexOf(expData.index) !== -1) {
                            createExperimentSeries(expData.index, expData.name, expData.color, expData.channel || "", shown)
                        }
                    }
                    refreshPosteriorBands()
                }

                function clearMultiExperimentSeries() {
                    // Remove all dynamically created series
                    for (var i = 0; i < multiExperimentSeries.length; i++) {
                        var seriesSet = multiExperimentSeries[i]
                        if (seriesSet.measuredSerie) {
                            analysisChartView.removeSeries(seriesSet.measuredSerie)
                        }
                        if (seriesSet.errorUpperSerie) {
                            analysisChartView.removeSeries(seriesSet.errorUpperSerie)
                        }
                        if (seriesSet.errorLowerSerie) {
                            analysisChartView.removeSeries(seriesSet.errorLowerSerie)
                        }
                        if (seriesSet.calculatedSerie) {
                            analysisChartView.removeSeries(seriesSet.calculatedSerie)
                        }
                        analysisChartView.removeSeries(seriesSet.bandSerie)
                        analysisChartView.removeSeries(seriesSet.medianSerie)
                    }
                    multiExperimentSeries = []
                }

                function createExperimentSeries(expIndex, expName, color, channel, shown) {
                    var xAxis = currentXAxis()

                    // Look up the model color for this experiment. A per-channel series
                    // keeps its own channel shade instead: one model colour for four
                    // overlapping cross-sections would make them indistinguishable.
                    var modelColors = Globals.BackendWrapper.modelColorsForExperiment
                    var modelColor = channel
                                     ? color
                                     : ((modelColors && expIndex >= 0 && expIndex < modelColors.length)
                                        ? modelColors[expIndex]
                                        : color)

                    // Behind the data: the band and its median, empty without a Bayesian result
                    var bandSerie = PosteriorBand.createArea(analysisChartView, ChartView, `${expName} - ${bandLabel}`,
                                                             xAxis, analysisChartView.axisY, modelColor, 0.25)
                    var medianSerie = PosteriorBand.createMedian(analysisChartView, ChartView, `${expName} - Posterior median`,
                                                                 xAxis, analysisChartView.axisY, modelColor)

                    // Create measured data series (scatter points)
                    var measuredSerie = MeasuredScatter.create(analysisChartView, ChartView, ScatterSeries,
                                                               `${expName} - Measured`,
                                                               xAxis, analysisChartView.axisY,
                                                               color, Globals.Variables.experimentMarkerStyle,
                                                                  Globals.Variables.experimentMarkerSize)
                    var errorBounds = MeasuredScatter.createErrorBounds(analysisChartView, ChartView, `${expName} - Measured`,
                                                                        xAxis, analysisChartView.axisY, color)

                    // Create calculated data series using the model's own color
                    var calculatedSerie = analysisChartView.createSeries(ChartView.SeriesTypeLine,
                                                            `${expName} - Calculated`,
                                                            xAxis, analysisChartView.axisY)
                    calculatedSerie.color = modelColor
                    calculatedSerie.width = 2
                    calculatedSerie.capStyle = Qt.RoundCap
                    calculatedSerie.useOpenGL = analysisChartView.useOpenGL

                    // Store references
                    var seriesSet = {
                        measuredSerie: measuredSerie,
                        errorUpperSerie: errorBounds.upper,
                        errorLowerSerie: errorBounds.lower,
                        calculatedSerie: calculatedSerie,
                        bandSerie: bandSerie,
                        medianSerie: medianSerie,
                        expIndex: expIndex,
                        expName: expName,
                        color: color,
                        channel: channel || "",
                        // The channels of one experiment share its offset
                        offset: shown.indexOf(expIndex) * staggerDecades
                    }
                    multiExperimentSeries.push(seriesSet)

                    // Populate with data
                    populateExperimentSeries(seriesSet)
                }

                function populateExperimentSeries(seriesSet) {
                    // Get data points from backend (includes both measured and calculated);
                    // for a polarized experiment both belong to seriesSet.channel.
                    var dataPoints = Globals.BackendWrapper.plottingGetAnalysisDataPoints(seriesSet.expIndex, seriesSet.channel)

                    // Clear existing points
                    seriesSet.measuredSerie.clear()
                    seriesSet.errorUpperSerie.clear()
                    seriesSet.errorLowerSerie.clear()
                    seriesSet.calculatedSerie.clear()

                    // Add data points
                    for (var i = 0; i < dataPoints.length; i++) {
                        var point = dataPoints[i]
                        seriesSet.measuredSerie.append(point.x, point.measured - seriesSet.offset)
                        seriesSet.errorUpperSerie.append(point.x, point.errorUpper - seriesSet.offset)
                        seriesSet.errorLowerSerie.append(point.x, point.errorLower - seriesSet.offset)
                        // A channel the model cannot calculate (spin-flip on a
                        // non-magnetic model) has no curve; measured points still show.
                        if (point.hasCalculated !== false) {
                            seriesSet.calculatedSerie.append(point.x, point.calculated - seriesSet.offset)
                        }
                    }
                }
                
                property double xRange: isNaN(Globals.BackendWrapper.plottingAnalysisMaxX) || isNaN(Globals.BackendWrapper.plottingAnalysisMinX) ? 1.0 : Globals.BackendWrapper.plottingAnalysisMaxX - Globals.BackendWrapper.plottingAnalysisMinX
                axisX.title: "q (Å⁻¹)"
                axisX.min: isNaN(Globals.BackendWrapper.plottingAnalysisMinX) ? 0.0 : Globals.BackendWrapper.plottingAnalysisMinX - xRange * 0.01
                axisX.max: isNaN(Globals.BackendWrapper.plottingAnalysisMaxX) ? 1.0 : Globals.BackendWrapper.plottingAnalysisMaxX + xRange * 0.01
                axisX.minAfterReset: isNaN(Globals.BackendWrapper.plottingAnalysisMinX) ? 0.0 : Globals.BackendWrapper.plottingAnalysisMinX - xRange * 0.01
                axisX.maxAfterReset: isNaN(Globals.BackendWrapper.plottingAnalysisMaxX) ? 1.0 : Globals.BackendWrapper.plottingAnalysisMaxX + xRange * 0.01

                // Logarithmic axis control
                property bool useLogQAxis: Globals.Variables.logarithmicQAxis
                axisX.visible: !useLogQAxis

                // Border on all four sides of the plot area
                Gui.PlotFrame { chart: analysisChartView }

                // The log R axis labelled in R itself (10⁻¹, 10⁻², ...), not its log10
                Gui.LogRAxis {
                    source: analysisChartView.axisY
                    xAxis: analysisChartView.axisX
                    active: Globals.BackendWrapper.plottingYAxisLog
                    title: Globals.BackendWrapper.plottingYAxisTitle
                }

                Gui.LogQAxis {
                    id: analysisAxisXLog
                    visible: analysisChartView.useLogQAxis
                    titleText: "q (Å⁻¹)"
                    property double minAfterReset: Math.max(Globals.BackendWrapper.plottingAnalysisMinX, 1e-6)
                    property double maxAfterReset: Globals.BackendWrapper.plottingAnalysisMaxX * 1.1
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

                // QtCharts deletes an axis as soon as a series moves off it and no other series
                // uses it. The posterior overlay series rebind between the two x axes on every
                // log toggle, so switching back to linear would delete the log axis, and every
                // later log plot would fall back to the hidden linear axis (no log scale, no
                // q axis). This empty series keeps the log axis in use.
                LineSeries {
                    axisX: analysisAxisXLog
                    axisY: analysisChartView.axisY
                    visible: false
                }

                // Dynamic series for log mode (single experiment)
                property var logModeSeries: null

                function currentXAxis() {
                    return useLogQAxis ? analysisAxisXLog : analysisChartView.axisX
                }

                onUseLogQAxisChanged: {
                    recreateForLogMode()
                }

                function recreateForLogMode() {
                    removeLogModeSeries()
                    if (useDynamicSeries) {
                        updateMultiExperimentSeries()
                    } else {
                        showSingleExperimentSeries()
                    }
                    updateReferenceLines()
                    Qt.callLater(resetAxes)
                }

                function removeLogModeSeries() {
                    if (logModeSeries) {
                        analysisChartView.removeSeries(logModeSeries.measuredSerie)
                        analysisChartView.removeSeries(logModeSeries.calculatedSerie)
                        logModeSeries = null
                    }
                }

                // Shows the single experiment's series of the current q axis and has the backend
                // fill them. The log q axis draws its own copies: the series on the hidden linear
                // axis must stay hidden there, or the data show twice (reflectometry-lib#485).
                function showSingleExperimentSeries() {
                    measured.visible = false
                    calculated.visible = !useLogQAxis
                    if (!measuredScatterSerie) {
                        console.warn("CombinedView.showSingleExperimentSeries: measuredScatterSerie is null - no measured points will render")
                    } else {
                        measuredScatterSerie.visible = !useLogQAxis
                        MeasuredScatter.setColor(measuredScatterSerie, currentExperimentColor)
                    }
                    if (useLogQAxis && !logModeSeries) {
                        var newCalculated = analysisChartView.createSeries(ChartView.SeriesTypeLine, "calculated_log", analysisAxisXLog, analysisChartView.axisY)
                        newCalculated.color = calculated.color
                        newCalculated.width = calculated.width
                        newCalculated.useOpenGL = analysisChartView.useOpenGL
                        logModeSeries = {
                            measuredSerie: MeasuredScatter.create(analysisChartView, ChartView, ScatterSeries,
                                                                  "measured_log", analysisAxisXLog, analysisChartView.axisY,
                                                                  measured.color, Globals.Variables.experimentMarkerStyle,
                                                                  Globals.Variables.experimentMarkerSize),
                            calculatedSerie: newCalculated
                        }
                    }
                    Globals.BackendWrapper.plottingSetQtChartsSerieRef('analysisPage', 'measuredSerie',
                                                                       useLogQAxis ? logModeSeries.measuredSerie : measuredScatterSerie)
                    Globals.BackendWrapper.plottingSetQtChartsSerieRef('analysisPage', 'calculatedSerie',
                                                                       useLogQAxis ? logModeSeries.calculatedSerie : calculated)
                    Globals.BackendWrapper.plottingRefreshAnalysis()
                    refreshPosteriorBands()
                }

                function resetAxes() {
                    if (useLogQAxis) {
                        if (analysisAxisXLog) {
                            analysisAxisXLog.min = analysisAxisXLog.minAfterReset
                            analysisAxisXLog.max = analysisAxisXLog.maxAfterReset
                        }
                    } else {
                        if (analysisChartView.axisX) {
                            analysisChartView.axisX.min = analysisChartView.axisX.minAfterReset
                            analysisChartView.axisX.max = analysisChartView.axisX.maxAfterReset
                        }
                    }
                    if (analysisChartView.axisY) {
                        analysisChartView.axisY.min = analysisChartView.axisY.minAfterReset
                        analysisChartView.axisY.max = analysisChartView.axisY.maxAfterReset
                    }
                }

                property double yRange: isNaN(Globals.BackendWrapper.plottingAnalysisMaxY) || isNaN(Globals.BackendWrapper.plottingAnalysisMinY) ? 10.0 : Globals.BackendWrapper.plottingAnalysisMaxY - Globals.BackendWrapper.plottingAnalysisMinY
                axisY.title: Globals.BackendWrapper.plottingYAxisTitle
                axisY.min: isNaN(Globals.BackendWrapper.plottingAnalysisMinY) ? -10.0 : Globals.BackendWrapper.plottingAnalysisMinY - staggerSpan - yRange * 0.01
                axisY.max: isNaN(Globals.BackendWrapper.plottingAnalysisMaxY) ? 0.0 : Globals.BackendWrapper.plottingAnalysisMaxY + yRange * 0.01
                axisY.minAfterReset: isNaN(Globals.BackendWrapper.plottingAnalysisMinY) ? -10.0 : Globals.BackendWrapper.plottingAnalysisMinY - staggerSpan - yRange * 0.01
                axisY.maxAfterReset: isNaN(Globals.BackendWrapper.plottingAnalysisMaxY) ? 0.0 : Globals.BackendWrapper.plottingAnalysisMaxY + yRange * 0.01

                // Coordinates tooltip: snaps to the nearest visible measured or calculated
                // point and says which it is (see ChartHover.js)
                property real hoverRadius: EaStyle.Sizes.fontPixelSize

                HoverHandler {
                    enabled: analysisChartView.allowHover
                    onPointChanged: analysisChartView.updateHoverTooltip(point.position)
                    onHoveredChanged: if (!hovered) analysisDataToolTip.visible = false
                    onEnabledChanged: if (!enabled) analysisDataToolTip.visible = false
                }

                // Every series that may show data; hidden ones are skipped. Measured last,
                // so it wins a tie with the calculated curve.
                function hoverCandidates() {
                    var list = [{ serie: calculated, label: "Calculated" },
                                { serie: measuredScatterSerie, label: "Measured" }]
                    if (logModeSeries)
                        list.push({ serie: logModeSeries.calculatedSerie, label: "Calculated" },
                                  { serie: logModeSeries.measuredSerie, label: "Measured" })
                    for (var i = 0; i < multiExperimentSeries.length; i++) {
                        var s = multiExperimentSeries[i]
                        list.push({ serie: s.calculatedSerie, shift: s.offset, label: `${s.expName} - Calculated` },
                                  { serie: s.measuredSerie, shift: s.offset, label: `${s.expName} - Measured` })
                    }
                    return list
                }

                function updateHoverTooltip(mousePos) {
                    var hit = allowHover ? ChartHover.nearest(analysisChartView, hoverCandidates(), mousePos, hoverRadius) : null
                    if (!hit) {
                        analysisDataToolTip.visible = false
                        return
                    }
                    ChartHover.show(analysisDataToolTip, analysisChartView,
                                    ChartHover.reflectivityText(hit.candidate.label, hit.point, hit.candidate.shift,
                                                                Globals.BackendWrapper.plottingYAxisLog,
                                                                Globals.BackendWrapper.plottingPlotRQ4),
                                    hit.pos, hoverRadius, EaStyle.Sizes.fontPixelSize)
                }

                calcSerie.color: {
                    const colors = Globals.BackendWrapper.modelColorsForExperiment
                    const idx = Globals.BackendWrapper.analysisExperimentsCurrentIndex

                    if (colors && idx >= 0 && idx < colors.length) {
                        return colors[idx]
                    }

                    return "#ff0000"
                }

                // Tool buttons
                Row {
                    id: analysisToolButtons

                    x: analysisChartView.plotArea.x + analysisChartView.plotArea.width - width
                    y: analysisChartView.plotArea.y - height - EaStyle.Sizes.fontPixelSize

                    spacing: 0.25 * EaStyle.Sizes.fontPixelSize

                    EaElements.TabButton {
                        checked: Globals.Variables.showLegendOnAnalysisPage
                        autoExclusive: false
                        height: EaStyle.Sizes.toolButtonHeight
                        width: EaStyle.Sizes.toolButtonHeight
                        borderColor: EaStyle.Colors.chartAxis
                        fontIcon: "align-left"
                        ToolTip.text: Globals.Variables.showLegendOnAnalysisPage ?
                                          qsTr("Hide legend") :
                                          qsTr("Show legend")
                        onClicked: Globals.Variables.showLegendOnAnalysisPage = checked
                    }

                    EaElements.TabButton {
                        checked: analysisChartView.allowHover
                        autoExclusive: false
                        height: EaStyle.Sizes.toolButtonHeight
                        width: EaStyle.Sizes.toolButtonHeight
                        borderColor: EaStyle.Colors.chartAxis
                        fontIcon: "comment-alt"
                        ToolTip.text: qsTr("Show coordinates tooltip on hover")
                        onClicked: analysisChartView.allowHover = !analysisChartView.allowHover
                    }

                    Item { height: 1; width: 0.5 * EaStyle.Sizes.fontPixelSize }  // spacer

                    EaElements.TabButton {
                        checked: !analysisChartView.allowZoom
                        autoExclusive: false
                        height: EaStyle.Sizes.toolButtonHeight
                        width: EaStyle.Sizes.toolButtonHeight
                        borderColor: EaStyle.Colors.chartAxis
                        fontIcon: "arrows-alt"
                        ToolTip.text: qsTr("Enable pan")
                        onClicked: {
                            analysisChartView.allowZoom = !analysisChartView.allowZoom
                            lowerPanel.setAllowZoom(analysisChartView.allowZoom)
                        }
                    }

                    EaElements.TabButton {
                        checked: analysisChartView.allowZoom
                        autoExclusive: false
                        height: EaStyle.Sizes.toolButtonHeight
                        width: EaStyle.Sizes.toolButtonHeight
                        borderColor: EaStyle.Colors.chartAxis
                        fontIcon: "expand"
                        ToolTip.text: qsTr("Enable box zoom")
                        onClicked: {
                            analysisChartView.allowZoom = !analysisChartView.allowZoom
                            lowerPanel.setAllowZoom(analysisChartView.allowZoom)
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
                            analysisChartView.resetAxes()
                            lowerPanel.resetAllAxes()
                        }
                    }
                }

                // Legend
                Rectangle {
                    visible: Globals.Variables.showLegendOnAnalysisPage

                    x: analysisChartView.plotArea.x + analysisChartView.plotArea.width - width - EaStyle.Sizes.fontPixelSize
                    y: analysisChartView.plotArea.y + EaStyle.Sizes.fontPixelSize
                    width: childrenRect.width
                    height: childrenRect.height

                    color: EaStyle.Colors.mainContentBackgroundHalfTransparent
                    border.color: EaStyle.Colors.chartGridLine

                    Column {
                        leftPadding: EaStyle.Sizes.fontPixelSize
                        rightPadding: EaStyle.Sizes.fontPixelSize
                        topPadding: EaStyle.Sizes.fontPixelSize * 0.5
                        bottomPadding: EaStyle.Sizes.fontPixelSize * 0.5
                        spacing: EaStyle.Sizes.fontPixelSize * 0.25

                        // Single experiment legend
                        EaElements.Label {
                            visible: !analysisChartView.useDynamicSeries
                            text: Globals.Variables.markerStyleSymbol(Globals.Variables.experimentMarkerStyle) + '  I (Measured)'
                            color: analysisChartView.measSerie.color
                        }
                        EaElements.Label {
                            visible: !analysisChartView.useDynamicSeries
                            text: Globals.Variables.lineStyleSymbol(errorUpperSerie.style) + ' Error'
                            color: errorUpperSerie.color
                        }
                        EaElements.Label {
                            visible: !analysisChartView.useDynamicSeries
                            text: Globals.Variables.lineStyleSymbol(analysisChartView.calcSerie.style) + ' (Calculated)'
                            color: analysisChartView.calcSerie.color
                        }

                        // Bayesian legend; with several experiments each band has its own colour
                        Row {
                            visible: analysisChartView.bandDrawn
                            spacing: EaStyle.Sizes.fontPixelSize * 0.3
                            Rectangle {
                                width: EaStyle.Sizes.fontPixelSize * 1.2
                                height: 2
                                color: analysisChartView.useDynamicSeries ? EaStyle.Colors.themeForegroundMinor : ppMedianSerie.color
                                anchors.verticalCenter: parent.verticalCenter
                            }
                            EaElements.Label {
                                text: qsTr("Posterior median")
                                color: EaStyle.Colors.themeForegroundMinor
                            }
                        }
                        Row {
                            visible: analysisChartView.bandDrawn
                            spacing: EaStyle.Sizes.fontPixelSize * 0.3
                            Rectangle {
                                width: EaStyle.Sizes.fontPixelSize * 1.2
                                height: EaStyle.Sizes.fontPixelSize * 0.6
                                color: analysisChartView.useDynamicSeries ? EaStyle.Colors.themeForegroundMinor : ppMedianSerie.color
                                opacity: 0.25
                                anchors.verticalCenter: parent.verticalCenter
                            }
                            EaElements.Label {
                                text: analysisChartView.bandLabel
                                color: EaStyle.Colors.themeForegroundMinor
                            }
                        }

                        // Multi-experiment / channel legend
                        Column {
                            visible: analysisChartView.useDynamicSeries
                            spacing: EaStyle.Sizes.fontPixelSize * 0.2

                            EaElements.Label {
                                text: qsTr("Multi-experiment view:")
                                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.9
                                font.bold: true
                                color: EaStyle.Colors.themeForeground
                            }

                            Repeater {
                                model: analysisChartView.useDynamicSeries ? analysisChartView.seriesDataList : []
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
                                text: Globals.Variables.markerStyleSymbol(Globals.Variables.experimentMarkerStyle) + ' ' + qsTr("Measured")
                                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.7
                                color: EaStyle.Colors.themeForegroundMinor
                            }
                            EaElements.Label {
                                text: Globals.Variables.lineStyleSymbol(errorUpperSerie.style) + ' ' + qsTr("Error bounds")
                                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.7
                                color: EaStyle.Colors.themeForegroundMinor
                            }
                            EaElements.Label {
                                text: Globals.Variables.lineStyleSymbol(analysisChartView.calcSerie.style) + ' ' + qsTr("Calculated")
                                font.pixelSize: EaStyle.Sizes.fontPixelSize * 0.7
                                color: EaStyle.Colors.themeForegroundMinor
                            }
                        }
                    }
                }

                EaElements.ToolTip {
                    id: analysisDataToolTip

                    arrowLength: 0
                    textFormat: Text.RichText
                }

                // Data is set in python backend (plotting_1d.py)
                Component.onCompleted: {
                    // Create scatter series for measured data (single experiment, linear mode)
                    measuredScatterSerie = MeasuredScatter.create(analysisChartView, ChartView, ScatterSeries,
                                                                  "measured_scatter",
                                                                  analysisChartView.axisX, analysisChartView.axisY,
                                                                  measured.color, Globals.Variables.experimentMarkerStyle,
                                                                  Globals.Variables.experimentMarkerSize)
                    if (!measuredScatterSerie) {
                        console.warn("CombinedView: failed to create measuredScatterSerie - measured data will not render")
                    }
                    measured.visible = false

                    Globals.References.pages.analysis.mainContent.analysisView = analysisChartView

                    Globals.BackendWrapper.plottingSetQtChartsSerieRef('analysisPage',
                                                                       'measuredSerie',
                                                                       measuredScatterSerie)
                    Globals.BackendWrapper.plottingSetQtChartsSerieRef('analysisPage',
                                                                       'calculatedSerie',
                                                                       calculated)
                    Globals.BackendWrapper.plottingSetQtChartsSerieRef('analysisPage', 'errorUpperSerie', errorUpperSerie)
                    Globals.BackendWrapper.plottingSetQtChartsSerieRef('analysisPage', 'errorLowerSerie', errorLowerSerie)
                    Globals.BackendWrapper.plottingRefreshAnalysis()

                    // Initialize multi-experiment support
                    updateMultiExperimentSeries()
                    
                    // Initialize reference lines
                    updateReferenceLines()
                }

                function recreateSeriesForCurrentMode() {
                    if (useDynamicSeries) {
                        // Multi-experiment / channel-series mode: recreate all dynamic series
                        updateMultiExperimentSeries()
                    } else if (useLogQAxis) {
                        // Single experiment, log mode: recreate log mode series
                        recreateForLogMode()
                    } else {
                        // Single experiment, linear mode: recreate scatter series
                        if (measuredScatterSerie) {
                            analysisChartView.removeSeries(measuredScatterSerie)
                            measuredScatterSerie = null
                        }
                        measuredScatterSerie = MeasuredScatter.create(analysisChartView, ChartView, ScatterSeries,
                                                                      "measured_scatter",
                                                                      analysisChartView.axisX, analysisChartView.axisY,
                                                                      measured.color, Globals.Variables.experimentMarkerStyle,
                                                                  Globals.Variables.experimentMarkerSize)
                        if (measuredScatterSerie) {
                            measuredScatterSerie.visible = true
                            Globals.BackendWrapper.plottingSetQtChartsSerieRef('analysisPage', 'measuredSerie', measuredScatterSerie)
                            Globals.BackendWrapper.plottingRefreshAnalysis()
                        }
                    }
                }
            }
        }

        // Lower panel: SLD tab + Residuals tab
        SldView {
            id: lowerPanel

            SplitView.fillHeight: true
            SplitView.preferredHeight: parent.height * 0.33
            SplitView.minimumHeight: 80
        }
    }
}
