import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements

import Gui as Gui
import Gui.Globals as Globals


// Schematic of the current model's layer stack: one colored box per layer,
// heights proportional to thickness (clamped), semi-infinite caps fixed.
// Magnetic layers get a top-view dial in a column beside the side-view stack.
// Data contract: MD/VISUAL_LAYERS_PLAN.md §3.2
Rectangle {
    id: root

    // Writable so a test harness can supply its own stack.
    property var boxes: Globals.BackendWrapper.sampleStructure

    readonly property real capPx: 28
    readonly property real minBoxPx: 22
    readonly property real maxBoxPx: 120
    readonly property bool anyBoxMagnetic: boxes.some(box => box.magnetic === true)
    readonly property real dialColumnPx: anyBoxMagnetic ? topViewCaption.implicitWidth + EaStyle.Sizes.fontPixelSize : 0
    // Boxes and dial column together are as wide as the stack alone without dials.
    readonly property real stackWidth: Math.max(0, Math.min(600, Math.max(Math.min(300, width - 4 * EaStyle.Sizes.fontPixelSize), 0.4 * width)) - dialColumnPx)
    // Sum of proportional (non-cap) thicknesses
    readonly property real totalT: boxes.reduce((sum, box) => sum + (isCap(box) ? 0 : box.thickness), 0)

    color: EaStyle.Colors.chartBackground

    function isCap(box) {
        return box.kind === 'superphase' || box.kind === 'subphase'
    }

    function pixelHeight(box) {
        if (isCap(box))
            return capPx
        if (totalT <= 0)
            return minBoxPx
        const available = flickable.height - 2 * capPx
        return Math.min(maxBoxPx, Math.max(minBoxPx, 0.8 * available * box.thickness / totalT))
    }

    function fillColor(c) {
        return Qt.alpha(Qt.color(String(c)), 0.35)
    }

    // Empty state
    EaElements.Label {
        anchors.centerIn: parent
        visible: root.boxes.length === 0
        text: qsTr('No layers defined')
        color: EaStyle.Colors.themeForegroundMinor
    }

    // Fixed above the scrolling stack: model name and H reference, then the view captions.
    Column {
        id: topRows
        anchors.top: parent.top
        anchors.topMargin: EaStyle.Sizes.fontPixelSize * 0.5
        width: parent.width

        Item {
            width: parent.width
            height: Math.max(header.visible ? header.implicitHeight : 0, legend.visible ? legend.implicitHeight : 0)
            visible: header.visible || legend.visible

            // Model name header (only useful when several models exist)
            EaElements.Label {
                id: header
                anchors.centerIn: parent
                visible: Globals.BackendWrapper.sampleModels.length > 1 && root.boxes.length > 0
                text: Globals.BackendWrapper.sampleModels[Globals.BackendWrapper.sampleCurrentModelIndex]?.label ?? ''
                color: EaStyle.Colors.themeForegroundMinor
            }

            Gui.GuideFieldLegend {
                id: legend
                anchors.right: parent.right
                anchors.rightMargin: EaStyle.Sizes.fontPixelSize
                anchors.verticalCenter: parent.verticalCenter
                visible: root.anyBoxMagnetic
            }
        }

        Item {
            width: parent.width
            height: topViewCaption.implicitHeight
            visible: root.anyBoxMagnetic

            EaElements.Label {
                x: flickable.x + stack.x + (root.stackWidth - width) / 2
                text: qsTr('Side view')
                color: EaStyle.Colors.themeForegroundMinor
            }
            EaElements.Label {
                id: topViewCaption
                x: flickable.x + stack.x + root.stackWidth + (root.dialColumnPx - width) / 2
                text: qsTr('Top view')
                color: EaStyle.Colors.themeForegroundMinor
            }
        }
    }

    Flickable {
        id: flickable
        anchors.top: parent.top
        anchors.bottom: footer.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: EaStyle.Sizes.fontPixelSize * 2
        anchors.topMargin: Math.max(anchors.margins, topRows.y + topRows.height + EaStyle.Sizes.fontPixelSize * 0.5)
        contentHeight: stack.height
        clip: true
        ScrollIndicator.vertical: ScrollIndicator {}

        Column {
            id: stack
            width: root.stackWidth
            x: (flickable.width - width - root.dialColumnPx) / 2

            Repeater {
                model: root.boxes

                Rectangle {
                    id: box

                    readonly property bool selected: modelData.assembly_index === Globals.BackendWrapper.sampleCurrentAssemblyIndex
                                                     && modelData.layer_index === Globals.BackendWrapper.sampleCurrentLayerIndex

                    width: stack.width
                    height: root.pixelHeight(modelData)
                    color: root.fillColor(modelData.color)
                    border.color: modelData.color
                    border.width: selected ? 3 : 1
                    gradient: modelData.kind === 'gradient' ? boxGradient : null

                    Gradient {
                        id: boxGradient
                        GradientStop { position: 0.0; color: root.fillColor(modelData.color) }
                        GradientStop { position: 1.0; color: root.fillColor(modelData.color_end || modelData.color) }
                    }

                    // Centred, and never reaching the thickness annotation
                    EaElements.Label {
                        anchors.centerIn: parent
                        visible: parent.height >= root.minBoxPx
                        text: `${index}  ${modelData.label}`
                        elide: Text.ElideRight
                        // Never negative: a narrow view's box can be narrower than the annotations
                        width: Math.max(0, Math.min(implicitWidth, thickness.visible ? box.width - 2 * (thickness.width + thickness.anchors.rightMargin)
                                                                                     : box.width - EaStyle.Sizes.fontPixelSize))
                    }

                    // Thickness annotation
                    EaElements.Label {
                        id: thickness
                        anchors.right: parent.right
                        anchors.rightMargin: EaStyle.Sizes.fontPixelSize * 0.5
                        anchors.verticalCenter: parent.verticalCenter
                        visible: !root.isCap(modelData) && parent.height >= root.minBoxPx && parent.width > 250
                        text: `${modelData.thickness.toFixed(1)} Å`
                        color: EaStyle.Colors.themeForegroundMinor
                    }

                    // The layer's in-plane moment, centred under the 'Top view' caption
                    Gui.MomentDial {
                        x: box.width + (root.dialColumnPx - width) / 2
                        anchors.verticalCenter: parent.verticalCenter
                        visible: modelData.magnetic === true
                        phi: modelData.phi ?? 0
                        hasMoment: modelData.has_moment === true
                        selected: box.selected
                    }

                    // Repetition badge for a collapsed repeat unit, right of the dial column
                    EaElements.Label {
                        anchors.left: parent.right
                        anchors.leftMargin: root.dialColumnPx + EaStyle.Sizes.fontPixelSize * 0.5
                        anchors.verticalCenter: parent.verticalCenter
                        visible: modelData.repetitions > 1
                        text: `× ${modelData.repetitions}`
                    }

                    // Covers the dial too, so it shares the box's tooltip and selection
                    MouseArea {
                        id: boxMouse
                        anchors.fill: parent
                        anchors.rightMargin: -root.dialColumnPx
                        hoverEnabled: true
                        onClicked: {
                            Globals.BackendWrapper.sampleSetCurrentAssemblyIndex(modelData.assembly_index)
                            Globals.BackendWrapper.sampleSetCurrentLayerIndex(modelData.layer_index)
                        }
                    }

                    ToolTip.delay: Globals.Variables.toolTipDelay
                    ToolTip.visible: boxMouse.containsMouse
                    ToolTip.text: {
                        let lines = [
                            `${modelData.label} (${modelData.material})`,
                            qsTr('SLD: %1 + %2i').arg(modelData.sld).arg(modelData.isld),
                            qsTr('Thickness: %1 Å').arg(modelData.thickness.toFixed(1)),
                            qsTr('Roughness: %1 Å').arg(modelData.roughness),
                            qsTr('Assembly: %1').arg(modelData.assembly)
                        ]
                        if (modelData.repetitions > 1)
                            lines.push(qsTr('Repeated × %1').arg(modelData.repetitions))
                        if (modelData.magnetic === true) {
                            // Lead with the arrow's own quantity, then the
                            // parameters the sidebar table edits.
                            lines.push(modelData.has_moment
                                       ? qsTr('Moment: %1° in the sample plane (θM %2°, ρM %3)')
                                         .arg(modelData.phi.toFixed(1))
                                         .arg(modelData.theta_m.toFixed(1))
                                         .arg(modelData.rho_m.toFixed(3))
                                       : qsTr('Magnetic, no moment (ρM %1)').arg(modelData.rho_m.toFixed(3)))
                            lines.push(qsTr('Along the field %1, across %2 (mostly spin flip)')
                                       .arg(modelData.m_par.toFixed(3))
                                       .arg(modelData.m_perp.toFixed(3)))
                            if (modelData.repetitions > 1)
                                lines.push(qsTr('The arrow is the repeat unit: every repeat shares these parameters.'))
                        }
                        return lines.join('\n')
                    }
                }
            }
        }
    }

    // Legend + total thickness
    Column {
        id: footer
        anchors.bottom: parent.bottom
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottomMargin: EaStyle.Sizes.fontPixelSize
        spacing: EaStyle.Sizes.fontPixelSize * 0.25
        visible: root.boxes.length > 0

        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: EaStyle.Sizes.fontPixelSize

            Repeater {
                model: Globals.BackendWrapper.sampleStructureLegend

                Row {
                    spacing: EaStyle.Sizes.fontPixelSize * 0.25

                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: EaStyle.Sizes.fontPixelSize
                        height: EaStyle.Sizes.fontPixelSize
                        color: root.fillColor(modelData.color)
                        border.color: modelData.color
                    }
                    EaElements.Label {
                        text: modelData.label
                    }
                }
            }
        }

        EaElements.Label {
            anchors.horizontalCenter: parent.horizontalCenter
            text: qsTr('Total thickness: %1 Å').arg(Globals.BackendWrapper.sampleStructureTotalThickness.toFixed(1))
            color: EaStyle.Colors.themeForegroundMinor
        }
    }
}
