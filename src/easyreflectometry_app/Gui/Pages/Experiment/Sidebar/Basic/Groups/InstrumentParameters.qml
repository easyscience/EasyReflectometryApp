import QtQuick 2.14
import QtQuick.Controls 2.14

import EasyApplication.Gui.Style as EaStyle
import EasyApplication.Gui.Elements as EaElements
import EasyApplication.Gui.Components as EaComponents
import EasyApplication.Gui.Logic as EaLogic

import Gui.Globals as Globals

EaElements.GroupBox {
    objectName: 'experiment.instrumentalParameters'  // a tutorial target
    title: qsTr("Instrumental parameters")
    visible: Globals.BackendWrapper.experimentExperimentalData
    collapsed: false

    // 4 significant digits, small values as an exponent: a background of 4e-7 is
    // "4e-7", not "0.00" (nor a "0.0000004" too wide for the field).
    function format(value) {
        const rounded = Number(EaLogic.Utils.toMaxPrecision(value, 4))
        return rounded !== 0 && Math.abs(rounded) < 1e-3 ? rounded.toExponential() : String(rounded)
    }

    // Called on Enter and on focus loss: only an edited value is sent, so clicking
    // into a field and out again cannot replace the value with its rounded display.
    // Text that is not a number is dropped, and the field shows the value again.
    function submit(field, setter, shown, asText) {
        const text = field.text.trim()
        if (text !== shown() && text !== '' && !isNaN(Number(text)))
            setter(asText ? text : Number(text))
        field.text = Qt.binding(shown)
    }

    // Width of one label or field: six of them share a row.
    readonly property real cellWidth: (EaStyle.Sizes.sideBarContentWidth - 5 * EaStyle.Sizes.fontPixelSize) / 6
    readonly property string resolutionKind: Globals.BackendWrapper.experimentResolutionKind

    Column {
        spacing: EaStyle.Sizes.fontPixelSize * 0.5

        Row {
            spacing: EaStyle.Sizes.fontPixelSize

            EaComponents.TableViewLabel{
                text: qsTr("Scaling:")
                horizontalAlignment: Text.AlignRight
                width: cellWidth
            }
            EaElements.Parameter {
                id: scalingField
                width: cellWidth
                text: format(Globals.BackendWrapper.experimentScaling)
                onEditingFinished: submit(scalingField, Globals.BackendWrapper.experimentSetScaling,
                                          () => format(Globals.BackendWrapper.experimentScaling))
                enabled: Globals.BackendWrapper.experimentExperimentalData
            }

            EaComponents.TableViewLabel{
                text: qsTr("Background:")
                horizontalAlignment: Text.AlignRight
                width: cellWidth
            }
            EaElements.Parameter {
                id: backgroundField
                width: cellWidth
                text: format(Globals.BackendWrapper.experimentBackground)
                onEditingFinished: submit(backgroundField, Globals.BackendWrapper.experimentSetBackground,
                                          () => format(Globals.BackendWrapper.experimentBackground))
                enabled: Globals.BackendWrapper.experimentExperimentalData
            }
        }

        Row {
            spacing: EaStyle.Sizes.fontPixelSize

            EaComponents.TableViewLabel{
                text: qsTr("Resolution:")
                horizontalAlignment: Text.AlignRight
                width: cellWidth
            }
            // The model's constant dq/q, or the resolution measured with the data. Anything
            // else (a resolution of the data's own from an older project, polarized channels
            // that differ) is shown as text until one of the two is picked.
            EaElements.ComboBox {
                id: resolutionKindCombo
                objectName: 'experiment.resolutionKind'  // a tutorial target
                width: 2 * cellWidth + EaStyle.Sizes.fontPixelSize
                enabled: Globals.BackendWrapper.experimentExperimentalData
                model: [qsTr("Constant dq/q"), qsTr("From data")]
                currentIndex: resolutionKind === 'constant' ? 0 : resolutionKind === 'data' ? 1 : -1
                displayText: currentIndex === -1 ? Globals.BackendWrapper.experimentResolutionDescription : currentText
                // onActivated fires on a user choice only, so a refresh or a change of the
                // selected experiment never changes the project.
                onActivated: (index) => Globals.BackendWrapper.experimentSetResolutionFromData(index === 1)
                delegate: EaElements.MenuItem {
                    width: parent !== null ? parent.width : 0
                    height: EaStyle.Sizes.comboBoxHeight
                    font.family: resolutionKindCombo.font.family
                    text: modelData
                    highlighted: resolutionKindCombo.highlightedIndex === index
                    hoverEnabled: resolutionKindCombo.hoverEnabled
                    // Only data with a resolution column (in every channel) have one to use.
                    enabled: index === 0 || Globals.BackendWrapper.experimentResolutionFromDataAvailable
                }
                ToolTip.delay: Globals.Variables.toolTipDelay
                ToolTip.visible: hovered
                ToolTip.text: Globals.BackendWrapper.experimentResolutionFromDataAvailable ?
                                  qsTr("Constant dq/q: the model's resolution, a percentage of q (FWHM) that can be fitted.\n" +
                                       "From data: the resolution column of the data file, fixed.") :
                                  qsTr("Constant dq/q: the model's resolution, a percentage of q (FWHM) that can be fitted.\n" +
                                       "The data have no resolution column to use.")
            }
            EaElements.Parameter {
                id: resolutionField
                objectName: 'experiment.resolution'  // a tutorial target
                visible: resolutionKind === 'constant'
                width: cellWidth
                units: "%"
                text: format(Number(Globals.BackendWrapper.experimentResolution))
                enabled: Globals.BackendWrapper.experimentExperimentalData
                onEditingFinished: submit(resolutionField, Globals.BackendWrapper.experimentSetResolution,
                                          () => format(Number(Globals.BackendWrapper.experimentResolution)), true)
                ToolTip.delay: Globals.Variables.toolTipDelay
                ToolTip.visible: hovered
                ToolTip.text: qsTr("Constant dq/q in % of q (FWHM), shared by the experiments using this model.\n" +
                                   "Fit it in the parameter table of the Analysis page.")
            }
        }
    }
}
