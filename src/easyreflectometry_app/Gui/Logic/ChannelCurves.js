// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>
//
// The model spin cross-sections drawn next to the model curve on the sample
// page reflectivity chart (CombinedView).

// How each cross-section is drawn. Same hue as the model: the colour still
// says "which model"; the shade and the line pattern say "which
// cross-section". Non-spin-flip dashed, spin-flip dotted. `glyph` is the
// pattern's legend sample.
function curveStyle(channel, modelColor) {
    switch (channel) {
    case 'pp':
        return {label: qsTr("R↑↑ (up-up)"), color: Qt.lighter(modelColor, 1.15), style: Qt.DashLine, glyph: '┄'}
    case 'pm':
        return {label: qsTr("R↑↓ (up-down)"), color: Qt.lighter(modelColor, 1.15), style: Qt.DotLine, glyph: '┈'}
    case 'mp':
        return {label: qsTr("R↓↑ (down-up)"), color: Qt.darker(modelColor, 1.2), style: Qt.DashDotLine, glyph: '╌'}
    case 'mm':
        return {label: qsTr("R↓↓ (down-down)"), color: Qt.darker(modelColor, 1.2), style: Qt.DashLine, glyph: '┄'}
    }
    return null
}

// Cross-section series of one model, as {series, modelIndex, channel, label,
// glyph} entries. Empty unless the model is magnetic and the user picked a
// cross-section, so an ordinary project draws exactly the curves it always did.
function create(chartView, chartViewType, backend, modelIndex, model, xAxis, yAxis, useOpenGL, hovered) {
    let created = []
    const channels = backend.plottingShownModelChannels
    if (!channels.length || !backend.plottingModelHasMagnetism(modelIndex)) {
        return created
    }
    let curves = []
    for (let c = 0; c < channels.length; c++) {
        const style = curveStyle(channels[c], model.color)
        if (style !== null) {
            style.channel = channels[c]
            curves.push(style)
        }
    }
    for (let i = 0; i < curves.length; i++) {
        const line = chartView.createSeries(chartViewType.SeriesTypeLine,
                                            model.label + ' ' + curves[i].channel, xAxis, yAxis)
        line.color = curves[i].color
        line.width = 1.5
        line.style = curves[i].style
        line.useOpenGL = useOpenGL
        line.hovered.connect(hovered)
        created.push({series: line, modelIndex: modelIndex, channel: curves[i].channel,
                      label: curves[i].label + ' ' + model.label, glyph: curves[i].glyph})
    }
    return created
}

function remove(chartView, entries) {
    for (let i = 0; i < entries.length; i++) {
        chartView.removeSeries(entries[i].series)
    }
}

function refresh(backend, entries) {
    for (let i = 0; i < entries.length; i++) {
        backend.plottingFillSampleChannelSeriesForModel(entries[i].series, entries[i].modelIndex,
                                                        entries[i].channel)
    }
}
