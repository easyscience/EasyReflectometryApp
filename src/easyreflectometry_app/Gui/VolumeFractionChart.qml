// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>

import QtQuick
import QtQuick.Controls
import QtCharts

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements

import Gui.Globals as Globals
import "Logic/PosteriorBand.js" as PosteriorBand


// Volume fraction (occupancy) profile of one model: how much of the volume
// each component (material) fills at each depth. One line per component, in
// the colour the Structure view gives the material, filled down to φ = 0
// unless "Fill areas" is off; the fills overlap, they are not stacked.
// Evaluated on the z window of the SLD chart beside it, so both show the
// same depths. Values outside [0, 1] are drawn as calculated, with a notice.
Rectangle {
    id: root

    color: EaStyle.Colors.chartBackground

    // 'sample' or 'analysis': the backend keeps each page's last window for fits.
    property string page: ''
    // The model shown; -1 shows `noModelNote` instead.
    property int modelIndex: 0
    property string noModelNote: qsTr("No model is shown")
    // [min, max] of z: the SLD chart's (SldChart.zWindow). NaN: the default grid.
    property var zWindow: [NaN, NaN]
    property bool reverseZAxis: false
    // Whether the chart is on screen. A hidden one keeps `notice` current, so
    // its tab can show it, but fills its series only when shown.
    property bool active: true
    property bool showLegend: true

    readonly property alias chartView: chartView
    readonly property alias chartAxisX: zAxis
    // Why the profile is not physically admissible; '' when it is.
    readonly property string notice: info.notice

    // What the backend gave for the model and window (Plotting1d.volumeFractionProfile).
    property var info: ({components: [], x_range: [0, 1], y_range: [-0.02, 1.05], notice: '', error: '', note: ''})
    // One {component, line, area, band} per drawn component; `band` (the credible band of a
    // Bayesian analysis) is null on the Sample page.
    property var traces: []
    property string drawnSignature: ''
    property string drawnWindow: ''
    property string appliedRanges: ''
    property bool dirty: true

    readonly property bool fillAreas: Globals.Variables.volumeFractionFill
    onFillAreasChanged: applyStyle()

    readonly property string modelName: Globals.BackendWrapper.sampleModels[modelIndex]?.label ?? ''

    ChartView {
        id: chartView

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

        ValueAxis {
            id: zAxis
            titleText: "z (Å)"
            reverse: root.reverseZAxis
            lineVisible: false  // PlotFrame draws the border
            color: EaStyle.Colors.chartAxis
            gridLineColor: EaStyle.Colors.chartGridLine
            minorGridLineColor: EaStyle.Colors.chartMinorGridLine
            labelsColor: EaStyle.Colors.chartLabels
            titleBrush: EaStyle.Colors.chartLabels
        }

        ValueAxis {
            id: phiAxis
            titleText: qsTr("Volume fraction")
            // Ticks on round fractions (0, 0.5, 1), however far the range is widened
            tickType: ValueAxis.TicksDynamic
            tickAnchor: 0
            tickInterval: chartView.plotArea.height > 150 ? 0.25 : 0.5
            labelFormat: "%.2g"
            lineVisible: false  // PlotFrame draws the border
            color: EaStyle.Colors.chartAxis
            gridLineColor: EaStyle.Colors.chartGridLine
            minorGridLineColor: EaStyle.Colors.chartMinorGridLine
            labelsColor: EaStyle.Colors.chartLabels
            titleBrush: EaStyle.Colors.chartLabels
        }

        // Border on all four sides of the plot area
        PlotFrame { chart: chartView }

        function resetAxes() {
            zAxis.min = root.info.x_range[0]
            zAxis.max = root.info.x_range[1]
            phiAxis.min = root.info.y_range[0]
            phiAxis.max = root.info.y_range[1]
        }

        // φ = 0 and φ = 1 reference lines, under the traces (created later) and
        // spanning the visible z range at any zoom or pan. Not hover-connected.
        LineSeries {
            id: zeroLine
            axisX: zAxis
            axisY: phiAxis
            width: 1
            style: Qt.DashLine
            color: EaStyle.Colors.chartAxis
        }

        LineSeries {
            id: oneLine
            axisX: zAxis
            axisY: phiAxis
            width: 1
            style: Qt.DashLine
            color: EaStyle.Colors.chartAxis
        }

        Connections {
            target: zAxis
            function onMinChanged() { root.spanReferenceLines() }
            function onMaxChanged() { root.spanReferenceLines() }
        }

        // Tool buttons, and drag to zoom or pan, right-click to reset
        ChartInteraction {
            chart: chartView
            showLegend: root.showLegend
            onLegendToggled: checked => root.showLegend = checked
        }

        // The model shown, with the caveats of the profile on hover
        EaElements.Label {
            x: chartView.plotArea.x
            y: chartView.plotArea.y - EaStyle.Sizes.fontPixelSize - (EaStyle.Sizes.toolButtonHeight + height) / 2
            visible: root.modelIndex >= 0
            color: EaStyle.Colors.chartLabels
            text: qsTr("Model: %1").arg(root.modelName) + "  ⓘ"

            HoverHandler { id: headerHover }
            ToolTip.visible: headerHover.hovered
            ToolTip.delay: Globals.Variables.toolTipDelay
            ToolTip.text: qsTr("The share of the volume each material fills at each depth, averaged in the plane: "
                               + "a solvent fraction may describe patchy coverage rather than solvation, and for an "
                               + "area-per-molecule layer it acts as the coverage. Interfaces are smeared as on the "
                               + "SLD chart, which is a plotting convention, not the Névot–Croce factor of the fit.")
        }

        // One row per component
        Rectangle {
            visible: root.showLegend && root.info.components.length > 0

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

                Repeater {
                    model: root.info.components
                    EaElements.Label {
                        text: (modelData.dashed ? '┄  ' : '━  ') + modelData.label
                        color: root.traceColor(modelData)
                    }
                }
            }
        }

        EaElements.ToolTip {
            id: dataToolTip
            arrowLength: 0
            textFormat: Text.RichText
        }
    }

    // Why there is nothing, or something odd, to see
    Column {
        x: chartView.x + chartView.plotArea.x + EaStyle.Sizes.fontPixelSize
        y: chartView.y + chartView.plotArea.y + EaStyle.Sizes.fontPixelSize
        width: chartView.plotArea.width * 0.6
        spacing: EaStyle.Sizes.fontPixelSize * 0.2

        EaElements.Label {
            width: parent.width
            visible: text !== ''
            wrapMode: Text.WordWrap
            color: EaStyle.Colors.red
            text: root.info.notice
        }
        EaElements.Label {
            width: parent.width
            visible: root.info.error !== ''
            wrapMode: Text.WordWrap
            color: EaStyle.Colors.red
            text: qsTr("No volume fraction profile: %1").arg(root.info.error)
        }
        EaElements.Label {
            width: parent.width
            visible: text !== ''
            wrapMode: Text.WordWrap
            color: EaStyle.Colors.themeForegroundMinor
            text: root.modelIndex < 0 ? root.noModelNote : root.info.note
        }
    }

    Component.onCompleted: Qt.callLater(refresh)
    onModelIndexChanged: Qt.callLater(refresh)
    onActiveChanged: if (active && dirty) refresh()
    // Synchronous: in a fit preview the window changes while the fit waits,
    // and the model may only be read then. Bindings re-evaluate the window
    // several times per edit; only a new one is worth a refresh.
    onZWindowChanged: if (String(zWindow) !== drawnWindow) refresh()

    Connections {
        target: Globals.BackendWrapper
        function onSamplePageDataChanged() { Qt.callLater(root.refresh) }
        function onPosteriorBandsChanged() {
            if (root.active) {
                root.refresh()
            } else {
                root.dirty = true
            }
        }
    }

    Connections {
        target: Globals.BackendWrapper.activeBackend?.plotting ?? null
        enabled: target !== null
        ignoreUnknownSignals: true
        // While the fit waits: redraw now, not through Qt.callLater.
        function onFitPreviewChanged() { root.refresh() }
    }

    // Ask the backend for the profile (cheap when cached, so done even while
    // hidden: `notice` stays current), rebuild the series when the components
    // change, and fill them when the chart is shown.
    function refresh() {
        drawnWindow = String(zWindow)
        info = modelIndex < 0
                ? {components: [], x_range: [0, 1], y_range: [-0.02, 1.05], notice: '', error: '', note: ''}
                : Globals.BackendWrapper.plottingVolumeFractionProfile(page, modelIndex, zWindow[0], zWindow[1])
        if (signature(info.components) !== drawnSignature) {
            rebuild()
        }
        dirty = !active
        if (active) {
            for (let i = 0; i < traces.length; i++) {
                Globals.BackendWrapper.plottingFillVolumeFractionSeries(traces[i].line, traces[i].area, modelIndex,
                                                                        traces[i].component.key, zWindow[0], zWindow[1])
                if (traces[i].band) {
                    PosteriorBand.fill(traces[i].band, null,
                                       Globals.BackendWrapper.plottingGetPosteriorVolumeFractionBand(modelIndex, traces[i].component.key), 0)
                }
            }
        }
        // A zoom survives refreshes that keep the ranges (most edits); new ranges refit the axes.
        const ranges = JSON.stringify([info.x_range, info.y_range])
        if (ranges !== appliedRanges) {
            appliedRanges = ranges
            chartView.resetAxes()
        }
    }

    function signature(components) {
        return components.map(c => [c.key, c.label, c.color, c.dashed].join('|')).join(';')
    }

    function rebuild() {
        for (let i = 0; i < traces.length; i++) {
            chartView.removeSeries(traces[i].area)
            chartView.removeSeries(traces[i].line)
            if (traces[i].band) {
                chartView.removeSeries(traces[i].band)
            }
        }
        let created = []
        for (let c = 0; c < info.components.length; c++) {
            const component = info.components[c]
            // The fill, down to a two-point φ = 0 line the backend fills: without
            // a lower series an area is filled to the bottom of the plot.
            const area = chartView.createSeries(ChartView.SeriesTypeArea, component.label, zAxis, phiAxis)
            area.lowerSeries = Qt.createQmlObject('import QtCharts; LineSeries {}', area)
            area.borderWidth = 0
            const band = page === 'analysis'
                       ? PosteriorBand.createArea(chartView, ChartView, component.label + ' band', zAxis, phiAxis, traceColor(component), 0.35)
                       : null
            const line = chartView.createSeries(ChartView.SeriesTypeLine, component.label, zAxis, phiAxis)
            line.width = 2
            line.style = component.dashed ? Qt.DashLine : Qt.SolidLine
            line.hovered.connect((point, state) => showTooltip(component.label, point, state))
            created.push({component: component, line: line, area: area, band: band})
        }
        traces = created
        drawnSignature = signature(info.components)
        applyStyle()
    }

    function applyStyle() {
        for (let i = 0; i < traces.length; i++) {
            const color = traceColor(traces[i].component)
            traces[i].line.color = color
            traces[i].area.color = Qt.rgba(color.r, color.g, color.b, 0.3)
            traces[i].area.visible = fillAreas
        }
    }

    // The material's colour; darker for a second material of the same name.
    function traceColor(component) {
        return Qt.darker(component.color, component.dashed ? 1.3 : 1.0)
    }

    function spanReferenceLines() {
        zeroLine.clear()
        zeroLine.append(zAxis.min, 0)
        zeroLine.append(zAxis.max, 0)
        oneLine.clear()
        oneLine.append(zAxis.min, 1)
        oneLine.append(zAxis.max, 1)
    }

    function showTooltip(label, point, state) {
        if (!chartView.allowHover) {
            return
        }
        const pos = chartView.mapToPosition(Qt.point(point.x, point.y))
        dataToolTip.x = pos.x
        dataToolTip.y = pos.y
        dataToolTip.text = `<p align="left">${label}<br\>z: ${point.x.toFixed(2)} Å<br\>φ: ${point.y.toFixed(3)}</p>`
        dataToolTip.parent = chartView
        dataToolTip.visible = state
    }
}
