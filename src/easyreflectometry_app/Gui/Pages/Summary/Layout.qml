// SPDX-FileCopyrightText: 2026 EasyApp contributors
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyApp project <https://github.com/easyscience/EasyApp>

import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Globals as EaGlobals
import EasyApplication.Gui.Elements as EaElements
import EasyApplication.Gui.Components as EaComponents

import Gui.Globals as Globals


EaComponents.ContentPage {

    defaultInfo: Globals.BackendWrapper.summaryCreated ?
                     '' :
                     qsTr('No Summary Generated')

    mainView: EaComponents.MainContent {
        tabs: [
            EaElements.TabButton { text: qsTr('Summary') }
        ]

        items: [
            Loader { source: 'MainContent/Summary.qml' }
        ]
    }

    sideBar: EaComponents.SideBar {
        tabs: [
            // Named for the tutorials: `<page>.<sidebar-tab>Tab`
            EaElements.TabButton { objectName: 'summary.basicTab'; text: qsTr('Basic controls') }
//            EaElements.TabButton { text: qsTr('Extra controls') }
        ]

        items: [
            Loader { source: 'Sidebar/Basic/Layout.qml' }
//            Loader { source: 'Sidebar/Extra/Layout.qml' }
        ]

        continueButton.visible: false
    }

    Component.onCompleted: console.debug(`Summary page loaded ::: ${this}`)
    Component.onDestruction: console.debug(`Summary page destroyed ::: ${this}`)

}
