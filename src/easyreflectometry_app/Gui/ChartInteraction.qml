// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>

import QtQuick
import QtQuick.Controls
import QtCharts

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements


// The tool buttons (legend, hover tooltip, pan, box zoom, reset) of a depth
// profile chart, and its mouse handling: drag to zoom or pan, right-click to
// reset. Place it inside the ChartView; the chart must have `allowZoom`,
// `allowHover` and `resetAxes()`.
Item {
    id: root

    required property ChartView chart
    // State of the legend button; the chart owns it and is told of clicks.
    property bool showLegend: false
    signal legendToggled(bool checked)

    anchors.fill: parent
    z: 1

    // Tool buttons
    Row {
        x: root.chart.plotArea.x + root.chart.plotArea.width - width
        y: root.chart.plotArea.y - height - EaStyle.Sizes.fontPixelSize
        z: 1

        spacing: 0.25 * EaStyle.Sizes.fontPixelSize

        EaElements.TabButton {
            checked: root.showLegend
            autoExclusive: false
            height: EaStyle.Sizes.toolButtonHeight
            width: EaStyle.Sizes.toolButtonHeight
            borderColor: EaStyle.Colors.chartAxis
            fontIcon: "align-left"
            ToolTip.text: root.showLegend ?
                              qsTr("Hide legend") :
                              qsTr("Show legend")
            onClicked: root.legendToggled(checked)
        }

        EaElements.TabButton {
            checked: root.chart.allowHover
            autoExclusive: false
            height: EaStyle.Sizes.toolButtonHeight
            width: EaStyle.Sizes.toolButtonHeight
            borderColor: EaStyle.Colors.chartAxis
            fontIcon: "comment-alt"
            ToolTip.text: qsTr("Show coordinates tooltip on hover")
            onClicked: root.chart.allowHover = checked
        }

        Item { height: 1; width: 0.5 * EaStyle.Sizes.fontPixelSize }  // spacer

        EaElements.TabButton {
            checked: !root.chart.allowZoom
            autoExclusive: false
            height: EaStyle.Sizes.toolButtonHeight
            width: EaStyle.Sizes.toolButtonHeight
            borderColor: EaStyle.Colors.chartAxis
            fontIcon: "arrows-alt"
            ToolTip.text: qsTr("Enable pan")
            onClicked: root.chart.allowZoom = !checked
        }

        EaElements.TabButton {
            checked: root.chart.allowZoom
            autoExclusive: false
            height: EaStyle.Sizes.toolButtonHeight
            width: EaStyle.Sizes.toolButtonHeight
            borderColor: EaStyle.Colors.chartAxis
            fontIcon: "expand"
            ToolTip.text: qsTr("Enable box zoom")
            onClicked: root.chart.allowZoom = checked
        }

        EaElements.TabButton {
            checkable: false
            height: EaStyle.Sizes.toolButtonHeight
            width: EaStyle.Sizes.toolButtonHeight
            borderColor: EaStyle.Colors.chartAxis
            fontIcon: "home"
            ToolTip.text: qsTr("Reset axes")
            onClicked: root.chart.resetAxes()
        }
    }

    // Zoom rectangle
    Rectangle {
        id: recZoom

        property int xScaleZoom: 0
        property int yScaleZoom: 0

        visible: false
        transform: Scale {
            origin.x: 0
            origin.y: 0
            xScale: recZoom.xScaleZoom
            yScale: recZoom.yScaleZoom
        }
        border.color: EaStyle.Colors.appBorder
        border.width: 1
        opacity: 0.9
        color: "transparent"

        Rectangle {
            anchors.fill: parent
            opacity: 0.5
            color: recZoom.border.color
        }
    }

    // Zoom with left mouse button
    MouseArea {
        id: zoomMouseArea

        enabled: root.chart.allowZoom
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton
        onPressed: {
            recZoom.x = mouseX
            recZoom.y = mouseY
            recZoom.visible = true
        }
        onMouseXChanged: {
            if (mouseX > recZoom.x) {
                recZoom.xScaleZoom = 1
                recZoom.width = Math.min(mouseX, root.chart.width) - recZoom.x
            } else {
                recZoom.xScaleZoom = -1
                recZoom.width = recZoom.x - Math.max(mouseX, 0)
            }
        }
        onMouseYChanged: {
            if (mouseY > recZoom.y) {
                recZoom.yScaleZoom = 1
                recZoom.height = Math.min(mouseY, root.chart.height) - recZoom.y
            } else {
                recZoom.yScaleZoom = -1
                recZoom.height = recZoom.y - Math.max(mouseY, 0)
            }
        }
        onReleased: {
            const x = Math.min(recZoom.x, mouseX) - root.chart.anchors.leftMargin
            const y = Math.min(recZoom.y, mouseY) - root.chart.anchors.topMargin
            const width = recZoom.width
            const height = recZoom.height
            root.chart.zoomIn(Qt.rect(x, y, width, height))
            recZoom.visible = false
        }
    }

    // Pan with left mouse button
    MouseArea {
        property real pressedX
        property real pressedY
        property int threshold: 1

        enabled: !zoomMouseArea.enabled
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton
        onPressed: {
            pressedX = mouseX
            pressedY = mouseY
        }
        onMouseXChanged: Qt.callLater(update)
        onMouseYChanged: Qt.callLater(update)

        function update() {
            const dx = mouseX - pressedX
            const dy = mouseY - pressedY
            pressedX = mouseX
            pressedY = mouseY

            if (dx > threshold)
                root.chart.scrollLeft(dx)
            else if (dx < -threshold)
                root.chart.scrollRight(-dx)
            if (dy > threshold)
                root.chart.scrollUp(dy)
            else if (dy < -threshold)
                root.chart.scrollDown(-dy)
        }
    }

    // Reset axes with right mouse button
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        onClicked: root.chart.resetAxes()
    }
}
