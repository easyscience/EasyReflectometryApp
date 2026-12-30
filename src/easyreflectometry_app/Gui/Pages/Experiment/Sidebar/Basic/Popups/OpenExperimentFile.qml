import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs

import EasyApplication.Gui.Globals as EaGlobals
import EasyApplication.Gui.Components as EaComponents

import Gui.Globals as Globals


FileDialog{

    id: openExperimentFileDialog

    // Every selected file becomes an experiment of the current model
    title: qsTr("Import data for model '%1'").arg(Globals.BackendWrapper.sampleCurrentModelName)
    fileMode: FileDialog.OpenFiles
    nameFilters: [ 'Experiment files (*.dat *.txt *.ort)']

    onAccepted: {
        Globals.BackendWrapper.experimentLoad(selectedFiles)
    }

    Component.onCompleted: {
        Globals.References.pages.experiment.sidebar.basic.popups.loadExperimentFileDialog = openExperimentFileDialog
    }
}
