// SPDX-FileCopyrightText: 2026 EasyApp contributors
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyApp project <https://github.com/easyscience/EasyApp>

import QtQuick

import EasyApplication.Gui.Elements as EaElements
import EasyApplication.Gui.Components as EaComponents

import Gui.Globals as Globals


EaComponents.SideBarColumn {

    EaElements.GroupBox {
        objectName: 'summary.export'  // a tutorial target
        enabled: Globals.BackendWrapper.summaryCreated
        title: qsTr('Export summary')
        icon: 'download'
        collapsed: false

        Loader { source: 'Groups/Export.qml' }
    }

    EaElements.GroupBox {
        enabled: Globals.BackendWrapper.summaryCreated
        title: qsTr('Export plots')
        icon: 'chart-line'
        collapsed: false

        Loader { source: 'Groups/ExportPlots.qml' }
    }

    EaElements.GroupBox {
        enabled: Globals.BackendWrapper.summaryCreated
        title: qsTr('Export data')
        icon: 'file-alt'
        collapsed: false

        Loader { source: 'Groups/ExportData.qml' }
    }

}
