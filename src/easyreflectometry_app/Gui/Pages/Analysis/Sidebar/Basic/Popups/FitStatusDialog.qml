// SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2026 Contributors to the EasyReflectometry project <https://github.com/easyscience/EasyReflectometry>

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import EasyApplication.Gui.Globals as EaGlobals
import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements

import Gui.Globals as Globals


EaElements.Dialog {
    id: dialog

    visible: Globals.BackendWrapper.analysisShowFitResultsDialog
    // A cancelled run is not a failure: it says so, and its message is not shown as an error.
    readonly property bool cancelled: !Globals.BackendWrapper.analysisFitSuccess && Globals.BackendWrapper.analysisFitCancelled

    // A sampling that failed can leave the draws of an earlier one: it is the failure that is shown.
    readonly property bool showsPosterior: Globals.BackendWrapper.bayesianResultAvailable
                                           && Globals.BackendWrapper.analysisFitErrorMessage === ""

    title: showsPosterior
           ? qsTr("Bayesian Sampling Results")
           : (Globals.BackendWrapper.analysisFitSuccess ? qsTr("Refinement Results")
                                                        : (cancelled ? qsTr("Cancelled") : qsTr("Refinement Failed")))
    standardButtons: Dialog.Ok
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    onAccepted: {
        Globals.BackendWrapper.analysisSetShowFitResultsDialog(false)
    }

    onRejected: {
        Globals.BackendWrapper.analysisSetShowFitResultsDialog(false)
    }

    onClosed: {
        Globals.BackendWrapper.analysisSetShowFitResultsDialog(false)
    }

    Component.onCompleted: Globals.References.pages.analysis.sidebar.basic.popups.fitStatusDialogOkButton = okButtonRef()

    Column {
        spacing: EaStyle.Sizes.fontPixelSize * 0.5

        // Bayesian-specific content
        EaElements.Label {
            visible: dialog.showsPosterior
            text: Globals.BackendWrapper.bayesianLastRunStopped
                  ? "Sampling was stopped. The draws so far were kept."
                  : "Bayesian MCMC sampling completed successfully."
        }

        EaElements.Label {
            visible: dialog.showsPosterior
                           && Globals.BackendWrapper.bayesianPosterior !== null
            text: {
                if (!Globals.BackendWrapper.bayesianPosterior) return ''
                const pp = Globals.BackendWrapper.bayesianPosterior
                const params = pp.paramNames.map(function(n) { return '   • ' + n }).join('\n')
                return 'Posterior draws: ' + pp.nDraws + '\nParameters:\n' + params
            }
        }

        // Classical fit content (hidden when Bayesian result is shown)
        EaElements.Label {
            visible: !Globals.BackendWrapper.bayesianResultAvailable
            text: "Success: " + Globals.BackendWrapper.analysisFitSuccess
        }

        EaElements.Label {
            visible: !Globals.BackendWrapper.bayesianResultAvailable && Globals.BackendWrapper.analysisFitSuccess
            text: "Num. refined parameters: " + Globals.BackendWrapper.analysisFitNumRefinedParams
        }

        EaElements.Label {
            visible: !Globals.BackendWrapper.bayesianResultAvailable && Globals.BackendWrapper.analysisFitSuccess
            readonly property int datasets: (Globals.BackendWrapper.analysisFitResults.datasets ?? []).length
            // Pooled over the datasets in the fit, which may be fewer than those loaded
            text: "Reduced Chi2: " + Globals.BackendWrapper.analysisFitChi2.toFixed(4) +
                  (datasets > 1 ? qsTr(" (%1 datasets)").arg(datasets) : "")
        }

        // Over the measured points only, when the zero-variance handling makes it differ.
        EaElements.Label {
            readonly property var classical: Globals.BackendWrapper.analysisFitResults.classicalChi2
            visible: !Globals.BackendWrapper.bayesianResultAvailable && Globals.BackendWrapper.analysisFitSuccess &&
                     classical !== undefined && classical !== null &&
                     Math.abs(classical - Globals.BackendWrapper.analysisFitChi2) > 1e-6 * Math.abs(classical)
            text: "Classical reduced Chi2: " + Number(classical).toFixed(4)
        }

        // Per fitted dataset, when there are several: how much of the total chi2 each contributes.
        // Its chi2 per point is not a reduced chi2: the degrees of freedom belong to the joint fit.
        Grid {
            id: datasetTable
            readonly property var datasets: Globals.BackendWrapper.analysisFitResults.datasets ?? []
            visible: !Globals.BackendWrapper.bayesianResultAvailable && Globals.BackendWrapper.analysisFitSuccess && datasets.length > 1
            columns: 4
            columnSpacing: EaStyle.Sizes.fontPixelSize
            rowSpacing: EaStyle.Sizes.fontPixelSize * 0.25

            Repeater {
                model: [qsTr("Dataset"), qsTr("Points fitted"), qsTr("Chi2/point"), qsTr("Share")]
                EaElements.Label { text: modelData; font.bold: true }
            }
            Repeater {
                model: datasetTable.datasets.length * 4
                EaElements.Label {
                    readonly property var dataset: datasetTable.datasets[Math.floor(index / 4)]
                    text: {
                        const value = [dataset.name, dataset.points, dataset.chi2PerPoint, dataset.share][index % 4]
                        if (index % 4 === 2) return value === null ? '–' : Number(value).toFixed(3)
                        if (index % 4 === 3) return value === null ? '–' : (100 * value).toFixed(1) + ' %'
                        // The zero-variance handling can fit fewer points than were measured
                        if (index % 4 === 1 && dataset.measuredPoints !== value) return value + ' (' + dataset.measuredPoints + ' measured)'
                        return String(value)
                    }
                }
            }
        }

        EaElements.Label {
            visible: !Globals.BackendWrapper.bayesianResultAvailable && Globals.BackendWrapper.analysisFitResults.evaluations > 0
            text: "Function evaluations: " + Globals.BackendWrapper.analysisFitResults.evaluations
        }

        // The minimizer's own termination message, e.g. a budget that ran out.
        EaElements.Label {
            visible: !Globals.BackendWrapper.bayesianResultAvailable && (Globals.BackendWrapper.analysisFitResults.message ?? '') !== ''
            text: "Minimizer: " + Globals.BackendWrapper.analysisFitResults.message
            wrapMode: Text.WordWrap
            // As wide as the text, so a short message does not widen the dialog; a long one wraps.
            width: Math.min(implicitWidth, EaStyle.Sizes.sideBarContentWidth)
        }

        // Warnings raised while preparing the fit (masked points, a parameter on a bound, ...).
        EaElements.Label {
            visible: !Globals.BackendWrapper.bayesianResultAvailable && (Globals.BackendWrapper.analysisFitResults.notes ?? '') !== ''
            text: "Notes: " + Globals.BackendWrapper.analysisFitResults.notes
            wrapMode: Text.WordWrap
            width: Math.min(implicitWidth, EaStyle.Sizes.sideBarContentWidth)
        }

        EaElements.Label {
            visible: !Globals.BackendWrapper.analysisFitSuccess && Globals.BackendWrapper.analysisFitErrorMessage !== ""
            text: (dialog.cancelled ? "" : "Error: ") + Globals.BackendWrapper.analysisFitErrorMessage
            wrapMode: Text.WordWrap
            width: Math.min(implicitWidth, EaStyle.Sizes.sideBarContentWidth * 1.5)
            color: dialog.cancelled ? EaStyle.Colors.themeForeground : EaStyle.Colors.red
        }
    }

    // Logic

    function okButtonRef() {
        const buttons = dialog.footer.contentModel.children
        for (let i in buttons) {
            const button = buttons[i]
            if (button.text === 'OK') {
                return button
            }
        }
        return null
    }
}
