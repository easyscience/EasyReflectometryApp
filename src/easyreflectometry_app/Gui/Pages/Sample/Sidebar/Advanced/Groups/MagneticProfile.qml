// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>

import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements

import Gui as Gui
import Gui.Globals as Globals

// Display controls for the magnetic curves, in the advanced controls with the
// other chart options. Absent entirely while no model is magnetic.
EaElements.GroupBox {
    title: qsTr("Magnetic profile")
    collapsible: true
    visible: Globals.BackendWrapper.plottingAnyModelHasMagnetism

    Column {
        spacing: EaStyle.Sizes.fontPixelSize * 0.5

        // The depth profiles on the SLD chart; shared with the Analysis page,
        // hence a component of its own.
        Gui.MagneticProfileControl {
            rhoMCheckBox.objectName: 'sample.showRhoM'  // a tutorial target
        }

        // The spin cross-sections on the reflectivity chart, any of the four
        // (issue #501). Sample page only, and not tied to the Experiment
        // page's channels: those pick measured data, these the model's curves,
        // which exist with or without data. The Analysis chart already draws
        // one calculated curve per measured spin channel.
        EaElements.Label {
            text: qsTr("Reflectivity cross-sections")
        }

        Row {
            spacing: EaStyle.Sizes.fontPixelSize

            Repeater {
                model: [
                    {channel: 'pp', label: '↑↑', name: qsTr("up-up")},
                    {channel: 'pm', label: '↑↓', name: qsTr("up-down")},
                    {channel: 'mp', label: '↓↑', name: qsTr("down-up")},
                    {channel: 'mm', label: '↓↓', name: qsTr("down-down")},
                ]

                delegate: EaElements.CheckBox {
                    topPadding: 0
                    text: `${modelData.label} ${modelData.channel}`
                    checked: Globals.BackendWrapper.plottingShownModelChannels.indexOf(modelData.channel) !== -1
                    ToolTip.text: qsTr("Show the model's %1 (%2) cross-section on the reflectivity chart")
                                  .arg('R' + modelData.label).arg(modelData.name)
                    onToggled: {
                        Globals.BackendWrapper.plottingSetModelChannelShown(modelData.channel, checked)
                        // Clicking replaced the binding with a plain value; follow the backend again.
                        checked = Qt.binding(() => Globals.BackendWrapper.plottingShownModelChannels
                                                    .indexOf(modelData.channel) !== -1)
                    }
                }
            }
        }

        // Says what the solid curve is, next to the dashed cross-sections.
        EaElements.Label {
            color: EaStyle.Colors.themeForegroundMinor
            wrapMode: Text.WordWrap
            width: EaStyle.Sizes.sideBarContentWidth
            text: qsTr("The solid model curve is the unpolarized reflectivity, ½(R↑↑ + R↑↓ + R↓↑ + R↓↓).")
        }
    }
}
