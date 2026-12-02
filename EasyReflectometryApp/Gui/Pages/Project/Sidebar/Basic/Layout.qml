import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Elements as EaElements
import EasyApplication.Gui.Components as EaComponents

import Gui.Globals as Globals


EaComponents.SideBarColumn {

    EaElements.GroupBox {
        objectName: 'project.getStarted'  // a tutorial target
        title: qsTr('Get started')
        icon: 'rocket'
        collapsed: false

        Loader { source: 'Groups/GetStarted.qml' }
    }

    EaElements.GroupBox {
        objectName: 'project.examples'  // a tutorial target
        title: qsTr('Examples')
        icon: 'database'
        collapsed: false

        Loader { source: 'Groups/Examples.qml' }
    }

}
