// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>

import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements

import Gui.Globals as Globals

// The toggles of the depth-profile charts (SLD and volume fraction), shared
// by the Sample and Analysis pages.
Column {
    spacing: EaStyle.Sizes.fontPixelSize * 0.5

    EaElements.CheckBox {
        topPadding: 0
        checked: Globals.Variables.reverseSldZAxis
        text: qsTr("Reverse depth (z) axis")
        onToggled: Globals.Variables.reverseSldZAxis = checked
    }

    EaElements.CheckBox {
        topPadding: 0
        checked: Globals.Variables.volumeFractionFill
        text: qsTr("Fill Volume Fraction areas")
        onToggled: Globals.Variables.volumeFractionFill = checked
    }
}
