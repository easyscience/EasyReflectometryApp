// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>

import QtQuick
import QtCharts

import EasyApplication.Gui.Style as EaStyle

// Reflectivity axis labelled in R itself on a log scale (reflectometry-lib#482).
//
// The charts draw log10(R) on a linear axis (`source`), so each decade is one unit and
// the labels read -1, -2, ... This hides that axis and shows a CategoryAxis over the
// same range instead, which labels the decades 10⁻¹, 10⁻², ... A CategoryAxis is linear
// too, so the data, the stagger, the error bounds and the reference lines stay as
// they are. Zoomed into less than about two decades, the axis labels 2× and 5× (or
// every multiple) of the decade, so it never goes blank. Unlabelled multiples of the
// decade get thin minor grid lines, drawn here: a CategoryAxis cannot leave a grid
// line unlabelled.
//
// Declare it as a child of the ChartView. Inactive (a linear R axis), it shows `source`.
Item {
    id: root

    property var chart: parent
    property var source             // the chart's linear y axis, in log10 units
    property var xAxis              // any x axis of the chart, for the series the axis needs
    property bool active: true
    property string title: ""

    anchors.fill: parent

    property var minorValues: []
    readonly property alias axis: axis

    Binding {
        target: root.source
        property: "visible"
        value: !root.active
        when: root.source !== undefined && root.source !== null
    }

    CategoryAxis {
        id: axis

        visible: root.active
        labelsPosition: CategoryAxis.AxisLabelsPositionOnValue
        lineVisible: false  // PlotFrame draws the border
        color: EaStyle.Colors.chartAxis
        gridLineColor: EaStyle.Colors.chartGridLine
        labelsColor: EaStyle.Colors.chartLabels
        labelsFont.family: EaStyle.Fonts.fontFamily
        labelsFont.pixelSize: EaStyle.Sizes.fontPixelSize
        titleFont.family: EaStyle.Fonts.fontFamily
        titleFont.pixelSize: EaStyle.Sizes.fontPixelSize
        titleText: `<font color='${labelsColor}'>${root.title}</font>`
    }

    // Follow the source axis: its range is set by bindings, zoom, pan and reset.
    Connections {
        target: root.source
        function onMinChanged() { root.follow() }
        function onMaxChanged() { root.follow() }
    }

    function follow() {
        axis.min = source.min
        axis.max = source.max
        Qt.callLater(relabel)
    }

    function relabel() {
        while (axis.count > 0)  // categoriesLabels is live: removing while iterating skips labels
            axis.remove(axis.categoriesLabels[0])
        const lo = axis.min
        const hi = axis.max
        if (!(hi > lo))
            return
        // Fewest labels that still give three in the window
        let labelled = [1]
        for (const multiples of [[1], [1, 2, 5], [1, 2, 3, 4, 5, 6, 7, 8, 9]]) {
            labelled = multiples
            if (values(lo, hi, multiples).length >= 3)
                break
        }
        const ticks = values(lo, hi, labelled)
        if (ticks.length > 0)
            axis.startValue = ticks[0].value - 1
        for (const tick of ticks)
            axis.append(tick.m === 1 ? `10<sup>${tick.n}</sup>` : `${tick.m}×10<sup>${tick.n}</sup>`, tick.value)
        // Minor grid lines on the other multiples, unless the decades are too crowded for them
        const minors = []
        if (hi - lo <= 12) {
            for (const tick of values(lo, hi, [2, 3, 4, 5, 6, 7, 8, 9]))
                if (labelled.indexOf(tick.m) === -1)
                    minors.push(tick.value)
        }
        minorValues = minors
    }

    // {m, n, value: log10(m × 10ⁿ)} for the multiples m of each decade n within [lo, hi], ascending.
    function values(lo, hi, multiples) {
        const list = []
        for (let n = Math.floor(lo); n <= Math.ceil(hi); n++) {
            for (const m of multiples) {
                const value = n + Math.log10(m)
                if (value >= lo && value <= hi)
                    list.push({ m: m, n: n, value: value })
            }
        }
        return list
    }

    Repeater {
        model: root.active ? root.minorValues : []
        delegate: Rectangle {
            readonly property rect area: root.chart.plotArea
            x: area.x
            y: area.y + area.height * (axis.max - modelData) / (axis.max - axis.min)
            width: area.width
            height: 1
            color: EaStyle.Colors.chartMinorGridLine
        }
    }

    // A chart shows only the axes its series use: this hidden series puts the axis on it.
    Component.onCompleted: {
        const serie = chart.createSeries(ChartView.SeriesTypeLine, "", xAxis, axis)
        serie.visible = false
        follow()
    }
}
