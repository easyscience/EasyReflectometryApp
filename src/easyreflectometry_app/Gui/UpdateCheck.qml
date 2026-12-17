import QtQuick
import QtQuick.Controls

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Globals as EaGlobals
import EasyApplication.Gui.Elements as EaElements

import Gui as Gui
import Gui.Globals as Globals


// Preferences > Updates and the Home page's "Check for updates" (reflectometry-lib#489).
// EasyApplication's window creates its own updater, a QML stand-in that does nothing, and
// publishes it as EaGlobals.Vars.updater, which the Preferences dialog's "Check now" calls. This
// puts the backend's updater (GitHub Releases) there instead, and shows its results:
// EasyApplication's own dialogs are bound to the stand-in.
//
// The installed app downloads the new installer and starts it when it quits ("Close and
// Install" closes the window, through the unsaved-changes question). Elsewhere, or without an
// installer for this computer, the update is the release's page.
Item {
    id: updateCheck

    readonly property var updater: Globals.BackendWrapper.updater
    readonly property string downloadState: updater?.downloadState ?? ''

    // After every Component.onCompleted of the window, that of the stand-in's included.
    Component.onCompleted: Qt.callLater(() => { EaGlobals.Vars.updater = updateCheck.updater })

    function megabytes(bytes) {
        return Math.round(bytes / 1e6)
    }

    // "Check on application start" (the Preferences dialog restores it from the settings
    // before this fires). EasyApplication's own start-up timer calls the stand-in.
    Timer {
        interval: 2000
        repeat: false
        running: !Globals.BackendWrapper.testMode &&
                 EaGlobals.Vars.checkUpdateOnAppStart &&
                 (updateCheck.updater?.checkOnStartAllowed ?? false)
        onTriggered: {
            updateCheck.updater.silentCheck = true
            updateCheck.updater.checkUpdate()
        }
    }

    Connections {
        target: updateCheck.updater
        ignoreUnknownSignals: true
        function onUpdateFound() { updateFoundDialog.open() }
        function onUpdateNotFound() { updateNotFoundDialog.open() }
        function onUpdateFailed() { updateFailedDialog.open() }
        // A download goes on with the dialog closed ("Hide"): it comes back when there is
        // something to decide.
        function onDownloadChanged() {
            if (updateCheck.downloadState === 'ready' || updateCheck.downloadState === 'failed') {
                updateFoundDialog.open()
            }
        }
    }

    EaElements.Dialog {
        id: updateFoundDialog

        readonly property int textWidth: EaStyle.Sizes.fontPixelSize * 40

        title: updateCheck.downloadState === 'ready' ? qsTr('Ready to Install') : qsTr('Update Available')
        closePolicy: Popup.CloseOnEscape

        Column {
            spacing: EaStyle.Sizes.fontPixelSize

            EaElements.Label {
                textFormat: Text.RichText
                text: qsTr('Current version: %1 (%2)<br>Available version: %3 (%4)')
                      .arg(Globals.BackendWrapper.homeVersionNumber)
                      .arg(Globals.BackendWrapper.homeVersionDate)
                      .arg(updateCheck.updater?.webVersion ?? '')
                      .arg(updateCheck.updater?.webDate ?? '')
            }

            Column {
                visible: (updateCheck.updater?.releaseNotes ?? '') !== ''

                EaElements.Label {
                    text: qsTr("What's new:")
                }

                ScrollView {
                    width: updateFoundDialog.textWidth
                    height: EaStyle.Sizes.fontPixelSize * 20
                    clip: true

                    EaElements.TextArea {
                        wrapMode: TextEdit.Wrap
                        readOnly: true
                        backgroundOpacity: 0.5
                        textFormat: Text.MarkdownText
                        text: updateCheck.updater?.releaseNotes ?? ''
                    }
                }
            }

            // What happens next, by the state of the download
            EaElements.Label {
                width: updateFoundDialog.textWidth
                wrapMode: Text.WordWrap
                text: {
                    if (!(updateCheck.updater?.canInstall ?? false)) {
                        return qsTr('Download the installer for your system from the release page, then run it.')
                    }
                    switch (updateCheck.downloadState) {
                    case 'downloading':
                        return qsTr('Downloading the installer: %1 of %2 MB.')
                               .arg(updateCheck.megabytes(updateCheck.updater.downloadedBytes))
                               .arg(updateCheck.megabytes(updateCheck.updater.downloadTotalBytes))
                    case 'ready':
                        return qsTr('The installer has been downloaded. EasyReflectometry closes and the installer starts: '
                                    + 'on its Installation Folder page, choose "Remove the earlier version" to replace this one.')
                    case 'failed':
                        return qsTr('The installer could not be downloaded: %1').arg(updateCheck.updater.downloadError)
                    default:
                        return qsTr('The installer (%1 MB) is downloaded, then started when EasyReflectometry closes.')
                               .arg(updateCheck.megabytes(updateCheck.updater.downloadTotalBytes))
                    }
                }
            }

            Gui.FitProgressBar {
                visible: updateCheck.downloadState === 'downloading'
                width: updateFoundDialog.textWidth
                progress: ({
                    phase: '',
                    fraction: (updateCheck.updater?.downloadTotalBytes ?? 0) > 0
                              ? updateCheck.updater.downloadedBytes / updateCheck.updater.downloadTotalBytes
                              : -1
                })
            }
        }

        // Two buttons whose meaning follows the stage: a DialogButtonBox makes room for its
        // hidden buttons too, which would leave the dialog wider than its content.
        readonly property string stage: !(updateCheck.updater?.canInstall ?? false)
                                        ? 'page'
                                        : (updateCheck.downloadState || 'offer')

        function secondaryAction() {
            switch (stage) {
            case 'failed':
                updateCheck.updater.openReleasePage()
                close()
                break
            default:  // Close, Not Now, Hide (the download goes on), Later
                close()
            }
        }

        function primaryAction() {
            switch (stage) {
            case 'page':
                updateCheck.updater.openReleasePage()
                close()
                break
            case 'offer':
            case 'failed':
                updateCheck.updater.downloadUpdate()
                break
            case 'downloading':
                updateCheck.updater.cancelDownload()
                break
            case 'ready':
                close()
                updateCheck.updater.installOnQuit(true)
                // Through onClosing: unsaved work is asked about first, and keeping the app
                // open there cancels the install (ApplicationWindow.qml).
                updateCheck.Window.window.close()
                break
            }
        }

        footer: EaElements.DialogButtonBox {
            EaElements.Button {
                text: ({
                    page: qsTr('Close'),
                    offer: qsTr('Not Now'),
                    downloading: qsTr('Hide'),
                    ready: qsTr('Later'),
                    failed: qsTr('Open Release Page'),
                })[updateFoundDialog.stage] ?? qsTr('Close')
                onClicked: updateFoundDialog.secondaryAction()
            }
            EaElements.Button {
                text: ({
                    page: qsTr('Open Release Page'),
                    offer: qsTr('Download and Install'),
                    downloading: qsTr('Cancel Download'),
                    ready: qsTr('Close and Install'),
                    failed: qsTr('Try Again'),
                })[updateFoundDialog.stage] ?? ''
                onClicked: updateFoundDialog.primaryAction()
            }
        }
    }

    EaElements.Dialog {
        id: updateNotFoundDialog

        title: qsTr('No Updates')
        standardButtons: Dialog.Ok
        closePolicy: Popup.CloseOnEscape

        EaElements.Label {
            textFormat: Text.RichText
            text: qsTr('You are up to date.<br><br>EasyReflectometry version %1 (%2)<br>is the newest version available.')
                  .arg(Globals.BackendWrapper.homeVersionNumber)
                  .arg(Globals.BackendWrapper.homeVersionDate)
        }
    }

    EaElements.Dialog {
        id: updateFailedDialog

        title: qsTr('Update Error')
        standardButtons: Dialog.Ok
        closePolicy: Popup.CloseOnEscape

        Column {
            spacing: EaStyle.Sizes.fontPixelSize

            EaElements.Label {
                width: EaStyle.Sizes.fontPixelSize * 26
                wrapMode: Text.WordWrap
                text: qsTr('There was an error checking for updates. Please check the internet connection and try again later.')
            }

            EaElements.Label {
                visible: text !== ''
                width: EaStyle.Sizes.fontPixelSize * 26
                wrapMode: Text.WordWrap
                color: EaStyle.Colors.themeForegroundMinor
                text: updateCheck.updater?.errorMessage ?? ''
            }
        }
    }
}
