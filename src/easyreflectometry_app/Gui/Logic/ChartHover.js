// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>
//
// Coordinates tooltip shared by the reflectivity charts. Series-level `hovered`
// signals only fire when the cursor is exactly over a (tiny) marker, and on a line
// they give the cursor's spot, not a data point. So the views track the cursor over
// the whole chart and snap to the nearest visible point within `radius` pixels.

// First index whose x >= value, assuming x is ascending.
function _lowerBound(serie, value) {
    var lo = 0
    var hi = serie.count
    while (lo < hi) {
        var mid = (lo + hi) >> 1
        if (serie.at(mid).x < value) lo = mid + 1
        else hi = mid
    }
    return lo
}

// The point of `candidates` ([{serie, ...}]) nearest to `mousePos`, as
// {point, pos, candidate}, or null when none is within `radius` px of it.
function nearest(chart, candidates, mousePos, radius) {
    var area = chart.plotArea
    if (mousePos.x < area.x || mousePos.x > area.x + area.width ||
        mousePos.y < area.y || mousePos.y > area.y + area.height)
        return null
    var best = null
    var bestD2 = radius * radius
    for (var c = 0; c < candidates.length; c++) {
        var serie = candidates[c].serie
        if (!serie || !serie.visible || serie.count === 0)
            continue
        var first = 0
        var last = serie.count - 1
        // Scan only the x-window around the cursor when q is ascending (it normally is)
        if (serie.at(0).x <= serie.at(last).x) {
            var xLo = chart.mapToValue(Qt.point(mousePos.x - radius, mousePos.y), serie).x
            var xHi = chart.mapToValue(Qt.point(mousePos.x + radius, mousePos.y), serie).x
            first = Math.max(0, _lowerBound(serie, xLo) - 1)
            last = Math.min(serie.count - 1, _lowerBound(serie, xHi))
        }
        for (var i = first; i <= last; i++) {
            var p = serie.at(i)
            var pos = chart.mapToPosition(p, serie)
            var d2 = (pos.x - mousePos.x) * (pos.x - mousePos.x) + (pos.y - mousePos.y) * (pos.y - mousePos.y)
            if (d2 <= bestD2) {
                bestD2 = d2
                best = { point: p, pos: pos, candidate: candidates[c] }
            }
        }
    }
    return best
}

// Tooltip text for a reflectivity point. `label` says what it is (measured or
// calculated, and of which experiment). The chart's y is log10 of R, or R·q⁴, on a
// log axis, and possibly staggered: `shift` undoes the stagger, then the value is
// given as R (or R·q⁴) itself.
function reflectivityText(label, point, shift, yLog, rq4) {
    var y = point.y + (shift || 0)
    var value = yLog ? Math.pow(10, y) : y
    var name = rq4 ? "R·q⁴ (Å⁻⁴)" : "R"
    return `<p align="left"><b>${label}</b><br/>q: ${point.x.toFixed(4)} Å⁻¹<br/>${name}: ${value.toExponential(3)}</p>`
}

// Show `tooltip` beside the point at `pos`, further away than the hover radius, so it
// never sits under the cursor (which would steal the hover and make it flicker).
// Flips sides near the plot edges.
function show(tooltip, chart, text, pos, radius, fontPixelSize) {
    tooltip.text = text
    tooltip.parent = chart
    var gap = radius + 0.5 * fontPixelSize
    var area = chart.plotArea
    var tx = pos.x + gap
    var ty = pos.y - gap - tooltip.implicitHeight
    if (tx + tooltip.implicitWidth > area.x + area.width)
        tx = pos.x - gap - tooltip.implicitWidth
    if (ty < area.y)
        ty = pos.y + gap
    tooltip.x = tx
    tooltip.y = ty
    tooltip.visible = true
}
