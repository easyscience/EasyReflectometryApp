// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>

import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements

import Gui as Gui
import Gui.Globals as Globals

EaElements.GroupBox {
    objectName: 'experiment.plotControl'  // a tutorial target
    title: qsTr("Plot control")
    collapsed: true

    Column {
        spacing: EaStyle.Sizes.fontPixelSize * 0.5

        Gui.PlotControlCommon {}

        EaElements.Label {
            text: qsTr("Marker style")
        }

        EaElements.ComboBox {
            model: ListModel {
                ListElement { text: qsTr("Dots"); value: 0 }
                ListElement { text: qsTr("Circles"); value: 1 }
                ListElement { text: qsTr("Line"); value: 2 }
            }
            currentIndex: {
                var val = Globals.Variables.experimentMarkerStyle
                for (var i = 0; i < model.count; ++i) {
                    if (model.get(i).value === val) {
                        return i
                    }
                }
                return 0  // default to dots
            }
            onCurrentIndexChanged: {
                if (currentIndex >= 0 && currentIndex < model.count) {
                    Globals.Variables.experimentMarkerStyle = model.get(currentIndex).value
                }
            }
            textRole: "text"
            valueRole: "value"
        }

        EaElements.Label {
            text: qsTr("Marker size")
        }

        // Factor on the default marker size (line width for the line style),
        // held as a percentage because the spin box is integer-valued.
        EaElements.SpinBox {
            from: 50
            to: 400
            stepSize: 25
            editable: false
            value: Math.round(Globals.Variables.experimentMarkerSize * 100)
            textFromValue: (value, locale) => '×' + Number(value / 100).toLocaleString(locale, 'f', 2)
            ToolTip.text: qsTr("Scale the measured-data markers (or line width) relative to the default")
            ToolTip.delay: Globals.Variables.toolTipDelay
            ToolTip.visible: hovered
            // Not onValueModified: the EasyApp +/- buttons call increase()/decrease(),
            // which do not emit it.
            onValueChanged: Globals.Variables.experimentMarkerSize = value / 100
        }
    }
}

