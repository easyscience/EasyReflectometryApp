pragma Singleton

import QtQuick

QtObject {

    property double sampleMinX: -1.
    property double sampleMaxX: 1.
    property double sampleMinY: -10.
    property double sampleMaxY: 10.
    property double sldMinX: -2.
    property double sldMaxX: 2.
    property double sldMinY: -20.
    property double sldMaxY: 20.
    property double experimentMinX: -3.
    property double experimentMaxX: 3.
    property double experimentMinY: -30.
    property double experimentMaxY: 30.
    property double analysisMinX: -4.
    property double analysisMaxX: 4.
    property double analysisMinY: -40.
    property double analysisMaxY: 40.

    property double residualMinX: 0.01
    property double residualMaxX: 0.30
    property double residualMinY: -0.1
    property double residualMaxY: 0.1

    property int modelCount: 1

    function sampleRangeForModels(models) { return [sampleMinX, sampleMaxX, sampleMinY, sampleMaxY] }
    function sldRangeForModels(models) { return [sldMinX, sldMaxX, sldMinY, sldMaxY, true] }

    // Polarized experiment (spin channel) support
    property bool currentExperimentIsPolarized: false
    property var experimentChannelList: []
    signal channelSelectionChanged()
    signal experimentChannelsChanged()
    function setChannelVisible(channel, visible) {
        console.debug(`setChannelVisible ${channel} ${visible}`)
    }
    function getExperimentChannels(index) {
        return []
    }
    function getExperimentChannelDataPoints(index, channel) {
        return []
    }

    // Magnetic depth profiles (no magnetic model in the mock)
    property bool anyModelHasMagnetism: false
    property var visibleSldCurves: ['spin_up', 'spin_down']
    property double sldThetaMinY: 0
    property double sldThetaMaxY: 360
    signal magneticProfileChanged()
    function modelHasMagnetism(index) {
        return false
    }
    function getMagneticSldDataPointsForModel(index, curve) {
        return []
    }
    function getMagneticSldSegmentsForModel(index, curve) {
        return []
    }
    function getMagneticSldSegment(index, curve, segment) {
        return []
    }
    function sldCurveVisible(curve) {
        return visibleSldCurves.indexOf(curve) !== -1
    }
    function setSldCurveVisible(curve, visible) {
        console.debug(`setSldCurveVisible ${curve} ${visible}`)
    }

    // Spin asymmetry (no polarized experiment in the mock)
    property bool spinAsymmetryAvailable: false
    property bool spinAsymmetryCalculatedAvailable: false
    property int spinAsymmetryMaskedPoints: 0
    property int spinAsymmetryOutOfOverlapPoints: 0
    property double spinAsymmetryMinX: 0
    property double spinAsymmetryMaxX: 1
    property double spinAsymmetryMinY: -1
    property double spinAsymmetryMaxY: 1
    signal spinAsymmetryChanged()
    function getSpinAsymmetryPoints(index) {
        return []
    }
    function getSpinAsymmetryCalculatedPoints(index) {
        return []
    }

    // Plot mode properties
    property bool plotRQ4: false
    property bool yAxisLog: true
    readonly property string yMainAxisTitle: {
        const quantity = plotRQ4 ? 'R(q)×q<sup>4</sup>' : 'R(q)'
        return yAxisLog ? 'log<sub>10</sub>(' + quantity + ')' : quantity
    }
    property bool xAxisLog: false
    property string xAxisType: 'linear'
    property bool sldXDataReversed: false
    property bool scaleShown: false
    property bool bkgShown: false

    // Posterior predictive (Bayesian) overlay data
    readonly property var posteriorPredictiveQ: []
    readonly property var posteriorPredictiveMedian: []
    readonly property var posteriorPredictiveLower: []
    readonly property var posteriorPredictiveUpper: []
    signal posteriorPredictiveDataChanged()

    // Phase 2: SLD posterior predictive (Bayesian) overlay
    readonly property var posteriorPredictiveSldZ: []
    readonly property var posteriorPredictiveSldMedian: []
    readonly property var posteriorPredictiveSldLower: []
    readonly property var posteriorPredictiveSldUpper: []
    signal posteriorPredictiveSldDataChanged()

    // Signals for plot mode changes
    signal plotModeChanged()
    signal axisTypeChanged()
    signal sldAxisReversedChanged()
    signal referenceLineVisibilityChanged()
    signal samplePageDataChanged()
    signal samplePageResetAxes()
    signal fitPreviewChanged()

    function setQtChartsSerieRef(value1, value2, value3) {
        console.debug(`setQtChartsSerieRef ${value1}, ${value2}, ${value3}`)
    }

    function drawCalculatedOnSampleChart(){
        console.debug(`drawCalculatedOnSampleChart`)
    }

    function drawCalculatedOnSldChart(){
        console.debug(`drawCalculatedOnSldChart`)
    }

    function getSampleDataPointsForModel(index) {
        console.debug(`getSampleDataPointsForModel ${index}`)
        return []
    }

    function getSldDataPointsForModel(index) {
        console.debug(`getSldDataPointsForModel ${index}`)
        return []
    }

    function volumeFractionProfile(page, modelIndex, zMin, zMax) {
        return {components: [], x_range: [sldMinX, sldMaxX], y_range: [-0.02, 1.05], notice: '', error: '', note: ''}
    }
    function fillVolumeFractionSeries(line, area, modelIndex, key, zMin, zMax) {}

    function getModelColor(index) {
        console.debug(`getModelColor ${index}`)
        return '#0000FF'
    }

    // Plot mode toggle functions
    function togglePlotRQ4() {
        plotRQ4 = !plotRQ4
        // A log-axis view, as in the Python backend
        yAxisLog = yAxisLog || plotRQ4
        plotModeChanged()
    }

    function toggleYAxisLog() {
        yAxisLog = !yAxisLog
        plotRQ4 = plotRQ4 && yAxisLog
        plotModeChanged()
    }

    function toggleXAxisType() {
        xAxisLog = !xAxisLog
        xAxisType = xAxisLog ? 'log' : 'linear'
        axisTypeChanged()
    }

    function reverseSldXData() {
        sldXDataReversed = !sldXDataReversed
        sldAxisReversedChanged()
    }

    function flipScaleShown() {
        scaleShown = !scaleShown
        referenceLineVisibilityChanged()
    }

    function flipBkgShown() {
        bkgShown = !bkgShown
        referenceLineVisibilityChanged()
    }

    // Reference line data accessors (mock implementation)
    function getBackgroundData() {
        if (!bkgShown) return []
        // Return mock horizontal line at background level
        return [
            { 'x': 0.01, 'y': -7.0 },
            { 'x': 0.30, 'y': -7.0 }
        ]
    }

    function getScaleData() {
        if (!scaleShown) return []
        // Return mock horizontal line at scale level (log10(1.0) = 0)
        return [
            { 'x': 0.01, 'y': 0.0 },
            { 'x': 0.30, 'y': 0.0 }
        ]
    }

    // Analysis-specific reference line data accessors (use sample/calculated x-range)
    function getBackgroundDataForAnalysis() {
        if (!bkgShown) return []
        // Return mock horizontal line at background level using sample x-range
        return [
            { 'x': sampleMinX, 'y': -7.0 },
            { 'x': sampleMaxX, 'y': -7.0 }
        ]
    }

    function getScaleDataForAnalysis() {
        if (!scaleShown) return []
        // Return mock horizontal line at scale level using sample x-range
        return [
            { 'x': sampleMinX, 'y': 0.0 },
            { 'x': sampleMaxX, 'y': 0.0 }
        ]
    }

    function getResidualDataPoints(index) {
        console.debug(`getResidualDataPoints ${index}`)
        return [
            { 'x': 0.01, 'y':  0.002 },
            { 'x': 0.15, 'y': -0.001 },
            { 'x': 0.30, 'y':  0.003 }
        ]
    }

}
