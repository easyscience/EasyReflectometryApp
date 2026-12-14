pragma Singleton

import QtQuick

QtObject {

    property bool created: false

    // Placeholders: the Python backend reads the version from pyproject.toml
    readonly property var version: {
        'number': '0.0.0',
        'date': '1 Jan 2000',
    }

    readonly property var urls: {
        'homepage': 'https://easyreflectometry.org',
        'issues': 'https://github.com/EasyScience/EasyReflectometryApp/issues',
        'license': 'https://github.com/EasyScience/EasyReflectometryApp/blob/master/LICENSE.md',
        'documentation': 'https://easyscience.github.io/EasyReflectometryApp/',
        'dependencies': 'https://github.com/EasyScience/EasyReflectometryApp/blob/master/DEPENDENCIES.md',
    }
}