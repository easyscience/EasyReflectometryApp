import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Elements as EaElements
import EasyApplication.Gui.Components as EaComponents

import Gui.Globals as Globals


EaComponents.ContentPage {

    defaultInfo: Globals.BackendWrapper.projectCreated || Globals.BackendWrapper.projectIsExample ?
                     '' :
                     qsTr('No project defined\n')

    mainView: EaComponents.MainContent {
        tabs: [
            EaElements.TabButton { text: qsTr('Description') }
        ]

        items: [
            Loader { source: 'MainContent/Description.qml' }
        ]
    }

    sideBar: EaComponents.SideBar {
        // Opening or creating a project replaces the models a running fit writes to.
        enabled: !Globals.BackendWrapper.analysisFittingRunning

        tabs: [
            // Named for the tutorials: `<page>.<sidebar-tab>Tab`
            EaElements.TabButton { objectName: 'project.basicTab'; text: qsTr('Basic controls') },
            EaElements.TabButton { objectName: 'project.advancedTab'; text: qsTr('Advanced controls') }
        ]

        items: [
            Loader { source: 'Sidebar/Basic/Layout.qml' },
            Loader { source: 'Sidebar/Advanced/Layout.qml' }
        ]

        continueButton.text: qsTr('Continue')
        continueButton.objectName: 'project.continue'  // a tutorial target

        continueButton.onClicked: {            
            console.debug(`Clicking '${continueButton.text}' button ::: ${this}`)
            Globals.References.resetActive = true
            Globals.References.applicationWindow.appBarCentralTabs.sampleButton.enabled = true
            Globals.References.applicationWindow.appBarCentralTabs.sampleButton.toggle()
        }
    }

    Component.onCompleted: console.debug(`Project page loaded ::: ${this}`)
    Component.onDestruction: console.debug(`Project page destroyed ::: ${this}`)

}
