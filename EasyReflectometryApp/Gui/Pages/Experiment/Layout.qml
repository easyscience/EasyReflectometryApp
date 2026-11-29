 import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Globals as EaGlobals
import EasyApplication.Gui.Elements as EaElements
import EasyApplication.Gui.Components as EaComponents

import Gui.Globals as Globals


EaComponents.ContentPage {

    mainView: EaComponents.MainContent {
        items: [
            Loader {
                // Reflectivity chart, plus a spin-asymmetry tab when the current
                // experiment has both non-spin-flip channels. Without one the
                // page is the single chart it has always been.
                source: `MainContent/ExperimentTabs.qml`
                onStatusChanged: if (status === Loader.Ready) console.debug(`${source} loaded`)
            }
        ]
   }

    sideBar: EaComponents.SideBar {
        tabs: [
            // Named for the tutorials: `<page>.<sidebar-tab>Tab`
            EaElements.TabButton { objectName: 'experiment.basicTab'; text: qsTr('Basic controls') },
            EaElements.TabButton { objectName: 'experiment.advancedTab'; text: qsTr('Advanced controls') }
        ]

        items: [
            Loader { source: 'Sidebar/Basic/Layout.qml' },
            Loader { source: 'Sidebar/Advanced/Layout.qml' }
        ]

        continueButton.text: qsTr('Continue')
        continueButton.objectName: 'experiment.continue'  // a tutorial target
        continueButton.onClicked: {
            console.debug(`Clicking '${continueButton.text}' button ::: ${this}`)
            Globals.References.applicationWindow.appBarCentralTabs.analysisButton.enabled = true
            Globals.References.applicationWindow.appBarCentralTabs.analysisButton.toggle()
        }
    }

    Component.onCompleted: console.debug(`Experiment page loaded ::: ${this}`)
    Component.onDestruction: console.debug(`Experiment page destroyed ::: ${this}`)

}
