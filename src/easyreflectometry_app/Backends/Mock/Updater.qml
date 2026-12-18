pragma Singleton

import QtQuick

// Never finds anything: the mock backend has no network.
QtObject {

    signal updateFound
    signal updateNotFound
    signal updateFailed

    readonly property bool checking: false
    property bool silentCheck: true
    readonly property bool checkOnStartAllowed: false
    readonly property bool canInstall: false
    readonly property string errorMessage: ''
    readonly property string webVersion: ''
    readonly property string webDate: ''
    readonly property string releaseNotes: ''
    readonly property string releaseUrl: 'https://github.com/easyscience/EasyReflectometryApp/releases'
    readonly property string downloadState: ''
    readonly property string downloadError: ''
    readonly property real downloadedBytes: 0
    readonly property real downloadTotalBytes: 0
    readonly property bool installOnQuitRequested: false

    function checkUpdate() {
        if (!silentCheck) {
            updateNotFound()
        }
    }
    function installUpdate() {}
    function openReleasePage() {}
    function downloadUpdate() {}
    function cancelDownload() {}
    function installOnQuit(install) {}
}
