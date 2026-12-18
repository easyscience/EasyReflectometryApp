// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>

import QtQuick

import EasyApplication.Gui.Style as EaStyle

// A layer seen from above, along the surface normal, with its in-plane moment.
Rectangle {
    id: root

    property real phi: 0
    property bool hasMoment: true
    property bool selected: false

    width: 20
    height: width
    radius: width / 2
    color: "transparent"
    border.color: selected ? EaStyle.Colors.themeAccent : EaStyle.Colors.themeForegroundMinor
    border.width: selected ? 3 : 1

    // Clear of the selected outline
    MagnetizationArrow {
        anchors.centerIn: parent
        width: 14
        phi: root.phi
        hasMoment: root.hasMoment
        color: EaStyle.Colors.themeForeground
        outlineColor: "transparent"
    }
}
