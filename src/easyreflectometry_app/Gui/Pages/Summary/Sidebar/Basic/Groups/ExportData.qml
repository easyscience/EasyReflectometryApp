// SPDX-FileCopyrightText: 2026 EasyApp contributors
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyApp project <https://github.com/easyscience/EasyApp>

import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements
import EasyApplication.Gui.Logic as EaLogic

import Gui.Globals as Globals


// The measured data with the model curves, and the SLD profiles, as text files:
// one file per experiment (per spin channel when polarized) and one per model.
Column {
    spacing: EaStyle.Sizes.fontPixelSize

    // Name prefix + format selector
    Row {
        spacing: EaStyle.Sizes.fontPixelSize

        EaElements.TextField {
            id: dataNameField
            width: saveDataButton.width - dataFormatField.width - parent.spacing
            topInset: dataNameLabel.height
            topPadding: topInset + padding
            horizontalAlignment: TextInput.AlignLeft
            placeholderText: qsTr('Enter file name prefix here')
            ToolTip.text: qsTr('Files are named <prefix>_<experiment>.<ext>, <prefix>_<model>_sld.<ext> and <prefix>_<model>_volume_fraction.<ext>')
            ToolTip.visible: hovered
            ToolTip.delay: Globals.Variables.toolTipDelay
            Component.onCompleted: text = Globals.BackendWrapper.summaryDataFileName
            onEditingFinished: Globals.BackendWrapper.summarySetDataFileName(text)
            EaElements.Label {
                id: dataNameLabel
                text: qsTr('Name prefix')
            }
        }

        EaElements.ComboBox {
            id: dataFormatField
            topInset: dataFormatLabel.height
            topPadding: topInset + padding
            width: EaStyle.Sizes.fontPixelSize * 10
            model: Globals.BackendWrapper.summaryDataExportFormats
            ToolTip.text: currentValue === 'CSV'
                ? qsTr('Comma-separated columns with a header row')
                : qsTr('Space-separated columns, with a header of # lines')
            ToolTip.visible: hovered
            ToolTip.delay: Globals.Variables.toolTipDelay
            EaElements.Label {
                id: dataFormatLabel
                text: qsTr('Format')
            }
        }
    }

    // Folder field
    EaElements.TextField {
        id: dataLocationField
        width: saveDataButton.width
        topInset: dataLocationLabel.height
        topPadding: topInset + padding
        rightPadding: dataChooseButton.width
        horizontalAlignment: TextInput.AlignLeft
        text: Globals.BackendWrapper.summaryDataFolderPath
        EaElements.Label {
            id: dataLocationLabel
            text: qsTr('Folder')
        }

        EaElements.ToolButton {
            id: dataChooseButton
            anchors.right: parent.right
            topPadding: parent.topPadding
            showBackground: false
            fontIcon: 'folder-open'
            ToolTip.text: qsTr('Choose the folder for the data files')
            onClicked: dataFolderDialog.open()
        }
    }

    EaElements.SideBarButton {
        id: saveDataButton
        wide: true
        fontIcon: 'download'
        text: qsTr('Save data, model curves and depth profiles')
        onClicked: Globals.BackendWrapper.summarySaveData(dataLocationField.text, dataFormatField.currentValue)
    }

    Connections {
        target: Globals.BackendWrapper
        function onSummaryDataExportingFinished(success, folder, message) {
            dataSavedDialog.success = success
            dataSavedDialog.filePath = folder
            dataSavedDialog.successText = qsTr('Saved in "<a href="%1">%1</a>": %2').arg(folder).arg(message)
            dataSavedDialog.failureText = qsTr('Failed to save the data in "%1": %2').arg(folder).arg(message)
            dataSavedDialog.open()
        }
    }

    FolderDialog {
        id: dataFolderDialog
        title: qsTr('Choose the folder for the data files')
        currentFolder: Globals.BackendWrapper.summaryDataFolderUrl
        onAccepted: dataLocationField.text = EaLogic.Utils.urlToLocalFile(selectedFolder)
    }

    SaveConfirmationDialog {
        id: dataSavedDialog
    }
}
