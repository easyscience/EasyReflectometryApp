pragma Singleton

import QtQuick

QtObject {
    readonly property var minimizersAvailable: ['minimizer_1', 'minimizer_2', 'minimizer_3']
    readonly property int minimizerCurrentIndex: 0

    readonly property var calculatorsAvailable: ['calculator_1', 'calculator_2', 'calculator_3']
    readonly property int calculatorCurrentIndex: 1

    readonly property var experimentsAvailable: ['experiment_1', 'experiment_2', 'experiment_3']
    readonly property int experimentCurrentIndex: 2
    // Polarization badge / channel count columns of the experiment lists
    readonly property var experimentsPolarized: [false, false, false]
    readonly property var experimentsChannelCount: [0, 0, 0]

    // Minimizer
    readonly property double minimizerTolerance: 1.0
    readonly property int minimizerMaxIterations: 2
    readonly property var fitObjectives: ['hybrid', 'mighell', 'legacy_mask']
    readonly property string fitObjective: 'hybrid'
    readonly property var minimizerOptions: []
    readonly property bool minimizerRequiresFiniteBounds: false
    readonly property int unboundedFreeParametersCount: 0

    // Fitting
    readonly property string fittingStatus: ''//undefined  //'Success'
    readonly property bool isFitFinished: true
    readonly property bool fittingRunning: false
    property bool showFitResultsDialog: false
    readonly property bool fitSuccess: true
    readonly property string fitErrorMessage: ''
    readonly property bool fitCancelled: false
    readonly property int fitNumRefinedParams: 3
    readonly property real fitChi2: 1.2345
    readonly property var fitProgress: ({ phase: '', kind: '', fraction: -1, count: 0, total: 0, unit: '', reducedChi2: 0.0, startedAtMs: 0 })
    property int fitPreviewInterval: 1
    function setFitPreviewInterval(value) { if (Number.isInteger(value) && value >= 0) fitPreviewInterval = value }
    function resetFitPreviewInterval() { fitPreviewInterval = 1 }
    readonly property bool fitCancelPending: false
    readonly property var fitCancelledAt: ({})
    function keepCancelledFit() { console.debug('keepCancelledFit') }
    function revertCancelledFit() { console.debug('revertCancelledFit') }
    readonly property var fitResults: ({ success: true, nvarys: 3, chi2: 1.2345 })

    // Bayesian sampling
    readonly property bool isBayesianSelected: false
    readonly property bool minimizerSupportsInequalities: true
    readonly property string inequalityConstraintsWarning: ''
    readonly property bool fitInfeasible: false
    readonly property int bayesianSamples: 10000
    readonly property int bayesianBurnIn: 2000
    readonly property int bayesianPopulation: 10
    readonly property int bayesianThinning: 1
    readonly property string bayesianInitializer: 'eps'
    readonly property var bayesianInitializerOptions: ['eps', 'cov', 'lhs', 'random']
    readonly property var bayesianSeed: null
    readonly property string bayesianChainsNote: ''
    readonly property real bayesianCredibleLevel: 95
    readonly property var bayesianPosteriorView: ({})
    readonly property var bayesianOutlierTests: ['iqr', 'grubbs', 'mahal', 'none']
    readonly property string bayesianExtendBlocker: 'No chain to extend.'
    readonly property bool bayesianLastRunStopped: false
    signal posteriorViewRejected(string message)
    readonly property var bayesianPosterior: null
    readonly property bool bayesianResultAvailable: false
    readonly property var bayesianMarginals: []

    // Phase 2: corner/trace/distribution plots (HTML), diagnostics, heatmap
    readonly property string bayesianCornerPlotUrl: ''
    readonly property string bayesianTracePlotUrl: ''
    readonly property string bayesianDistributionPlotUrl: ''
    readonly property var bayesianDiagnostics: ({})
    readonly property var bayesianParamNames: []
    readonly property var bayesianHeatmapData: null
    readonly property string bayesianHeatmapPlotUrl: ''
    function computeBayesianHeatmap(x, y) {
        console.debug(`computeBayesianHeatmap ${x}, ${y}`)
    }
    function saveBayesianPlot(sourceUrl, destinationUrl) {
        console.debug(`saveBayesianPlot ${sourceUrl} -> ${destinationUrl}`)
        return true
    }
    function bayesianPlotSuggestedFileUrl(sourceUrl) {
        console.debug(`bayesianPlotSuggestedFileUrl ${sourceUrl}`)
        return ''
    }

    // Fit failure signal (mirrors Python backend)
    signal fitFailed(string message)

    // Pre-fit check failure signal (mirrors Python backend)
    signal prefitCheckFailed(string title, string message)

    // Stop fit signal (mirrors Python backend)
    signal stopFit()

    // Parameters
    property int currentParameterIndex: 0
    readonly property int modelParametersCount: 10
    readonly property int experimentParametersCount: 20
    readonly property int freeParametersCount: 100
    readonly property int fixedParametersCount: 200
    readonly property int activeParametersCount: 300
    readonly property int allParametersCount: 320
    readonly property var enabledParameters: [
        {
            'name': 'name 1',
            'value': 1.0,
            'error': -1.23456,
            'max': 100.0,
            'min': -100.0,
            'units': 'u1',
            'fit': true,
            'from': -10.0,
            'to': 10.0,
        },
        {
            'name': 'name 2',
            'value': 2.0,
            'error': -2.34567,
            'max': 200.0,
            'min': -200.0,
            'units': 'u2',
            'fit': false,
            'from': -20.0,
            'to': 20.0,
        },
        {
            'name': 'name 3',
            'value': 3.0,
            'error': -3.45678,
            'max': 300.0,
            'min': -300.0,
            'units': 'u3',
            'fit': true,
            'from': -30.0,
            'to': 30.0,
        },
    ]
    readonly property string parameterGroupBy: 'none'
    readonly property var parameterTableRows: enabledParameters.map((row, i) => ({ 'rowType': 'parameter', 'parameterIndex': i }))
    function setParameterGroupBy(value) {
        console.debug(`setParameterGroupBy ${value}`)
    }
    function toggleParameterSection(key) {
        console.debug(`toggleParameterSection ${key}`)
    }
    function setAllParametersFit(value) {
        console.debug(`setAllParametersFit ${value}`)
    }
    function setCurrentParameterMin(value) {
        console.debug(`setCurrentParameterMin ${value}`)
    }
    function setCurrentParameterMax(value) {
        console.debug(`setCurrentParameterMax ${value}`)
    }
    function setCurrentParameterValue(value) {
        console.debug(`setCurrentParameterValue ${value}`)
    }
    function setCurrentParameterFit(value) {
        console.debug(`setCurrentParameterFit ${value}`)
    }

    // Setters
    function setCurrentParameterIndex(value) {
        currentParameterIndex = value
        console.debug(`setCurrentParameterIndex ${value}`)
    }
    function setCalculatorCurrentIndex(value) {
        console.debug(`setCalculatorCurrentIndex ${value}`)
    }
    function setExperimentCurrentIndex(value) {
        console.debug(`setExperimentCurrentIndex ${value}`)
    }
    function setMinimizerCurrentIndex(value) {
        console.debug(`setMinimizer ${value}`)
    }
    function setMinimizerTolerance(value) {
        console.debug(`setMinimizerTolerance ${value}`)
    }
    function resetMinimizerTolerance() {
        console.debug('resetMinimizerTolerance')
    }
    function resetMinimizerMaxIterations() {
        console.debug('resetMinimizerMaxIterations')
    }
    function setFitObjective(value) {
        console.debug(`setFitObjective ${value}`)
    }
    function setMinimizerOption(name, text) {
        console.debug(`setMinimizerOption ${name} ${text}`)
    }
    function showFreeParameters() {
        console.debug('showFreeParameters')
    }
    function setMinimizerMaxIterations(value) {
        console.debug(`setMinimizerMaxIterations ${value}`)
    }

    //Actions
    function fittingStartStop() {
        console.debug('fittingStartStop')
    }
    function setShowFitResultsDialog(value) {
        showFitResultsDialog = value
        console.debug(`setShowFitResultsDialog ${value}`)
    }
    function setBayesianSamples(value) {
        console.debug(`setBayesianSamples ${value}`)
    }
    function setBayesianBurnIn(value) {
        console.debug(`setBayesianBurnIn ${value}`)
    }
    function setBayesianPopulation(value) {
        console.debug(`setBayesianPopulation ${value}`)
    }
    function setBayesianThinning(value) {
        console.debug(`setBayesianThinning ${value}`)
    }
    function setBayesianInitializer(value) {
        console.debug(`setBayesianInitializer ${value}`)
    }
    function setBayesianSeed(text) {
        console.debug(`setBayesianSeed ${text}`)
    }
    function setBayesianCredibleLevel(percent) {
        console.debug(`setBayesianCredibleLevel ${percent}`)
    }
    function applyPosteriorView(discard, thin, outliers) {
        console.debug(`applyPosteriorView ${discard}, ${thin}, ${outliers}`)
    }
    function continueSampling(additional) {
        console.debug(`continueSampling ${additional}`)
    }
}
