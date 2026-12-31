// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>
//
// The credible band of a Bayesian analysis as chart series, shared by the
// analysis, SLD and volume fraction charts. A band is {x, median, lower, upper},
// or {} when the backend has none.

// The shaded area between the limits; `ChartView` is the QML type, for its enum.
function createArea(chart, ChartView, name, xAxis, yAxis, color, alpha) {
    const area = chart.createSeries(ChartView.SeriesTypeArea, name, xAxis, yAxis)
    area.upperSeries = Qt.createQmlObject('import QtCharts; LineSeries {}', area)
    area.lowerSeries = Qt.createQmlObject('import QtCharts; LineSeries {}', area)
    area.borderColor = 'transparent'  // a width of 0 still draws a one-pixel outline
    const base = Qt.lighter(color, 1.0)  // a colour object, also from a string
    area.color = Qt.rgba(base.r, base.g, base.b, alpha)
    return area
}

function createMedian(chart, ChartView, name, xAxis, yAxis, color) {
    const line = chart.createSeries(ChartView.SeriesTypeLine, name, xAxis, yAxis)
    line.color = color
    line.width = 1.5
    line.style = Qt.DashLine
    return line
}

// Fill the series, moved down by `offset`; whether there was anything to draw.
function fill(area, median, band, offset) {
    const upper = area.upperSeries
    const lower = area.lowerSeries
    upper.clear()
    lower.clear()
    if (median) {
        median.clear()
    }
    const x = band.x ?? []
    for (let i = 0; i < x.length; i++) {
        upper.append(x[i], band.upper[i] - offset)
        lower.append(x[i], band.lower[i] - offset)
        if (median) {
            median.append(x[i], band.median[i] - offset)
        }
    }
    return x.length > 0
}
