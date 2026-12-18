// SPDX-FileCopyrightText: 2025 EasyReflectometry contributors <support@easyreflectometry.org>
// SPDX-License-Identifier: BSD-3-Clause
// © 2021-2025 Contributors to the EasyReflectometry project <https://github.com/easyScience/EasyReflectometryApp>

function Controller() {
}

// ---------------------------------------------------------------------------
// Installing over an existing installation (issue #358)
//
// QtIFW refuses a target folder that already holds a MaintenanceTool ("The
// directory you selected already exists and contains an installation") and has
// no setting to allow it. Instead, while such a folder is chosen, the page's
// message text says so and offers two links: remove the earlier version with
// its own MaintenanceTool ("purge" uninstalls all components and deletes the
// folder) and install into the same folder, or install into a versioned folder.
//
// No message box is used here (issue reflectometry-lib#481): on macOS QtIFW
// shows script message boxes as window-modal sheets, and the one opened from
// the page callback (inside the Next click that changes the page) took no
// mouse clicks, only Return, which chose "Yes" and removed the earlier version.
// ---------------------------------------------------------------------------

// Must match MaintenanceToolName in config.xml (tools/Scripts/MakeInstaller.py).
var MAINTENANCE_TOOL_NAME = "MaintenanceTool"

// Link targets in the page's message text.
var LINK_REPLACE = "replace"
var LINK_SEPARATE = "separate"

// Qt::LinksAccessibleByMouse | Qt::LinksAccessibleByKeyboard
var LINKS_ACCESSIBLE_BY_MOUSE_AND_KEYBOARD = 4 | 8

// State is kept here, not on the Controller: QtIFW calls the page callbacks as
// plain functions (`method.call(arguments)`), so `this` is not the Controller.
var targetDirPageConnected = false
// The page's own message ("Please specify the directory ..."), restored when
// the folder holds no installation.
var defaultTargetDirMessage = ""

// The maintenance tool of an installation in `dir`, where QtIFW looks for it.
function maintenanceToolPath(dir) {
  var os = installer.value("os")
  if (os === "mac") {
    return dir + "/" + MAINTENANCE_TOOL_NAME + ".app/Contents/MacOS/" + MAINTENANCE_TOOL_NAME
  }
  if (os === "win") {
    return dir + "/" + MAINTENANCE_TOOL_NAME + ".exe"
  }
  return dir + "/" + MAINTENANCE_TOOL_NAME
}

function containsInstallation(dir) {
  return dir !== "" && installer.fileExists(maintenanceToolPath(dir))
}

// A folder next to `dir` that does not exist yet, named after this version.
function versionedTargetDir(dir) {
  var version = installer.value("ProductVersion")
  var base = version ? dir + "-" + version : dir + "-new"
  var candidate = base
  var counter = 2
  while (installer.fileExists(candidate)) {
    candidate = base + "-" + counter
    counter += 1
  }
  return candidate
}

// How long to wait for the earlier version's files to disappear after purge.
var REMOVAL_TIMEOUT_SECONDS = 30

// Blocks for about one second (the script engine has no timers).
function waitOneSecond() {
  if (installer.value("os") === "win") {
    installer.execute("ping", ["-n", "2", "127.0.0.1"])
  } else {
    installer.execute("sleep", ["1"])
  }
}

var PURGE_ARGUMENTS = ["purge", "--confirm-command", "--accept-messages"]

// Outcomes of removeInstallation().
var REMOVAL_DONE = "done"
var REMOVAL_FAILED = "failed"
var REMOVAL_CANCELLED = "cancelled"

// Windows' ERROR_CANCELLED: the user declined the elevation (UAC) prompt.
var WIN_ERROR_CANCELLED = 1223

// A PowerShell string literal of `text`.
function powerShellQuote(text) {
  return "'" + String(text).replace(/'/g, "''") + "'"
}

// Runs the maintenance tool's purge on Windows; returns its exit code.
//
// A maintenance tool run from the command line cannot ask for admin rights:
// when the installation folder is not writable, which is the case in the
// default C:\Program Files (x86), purge fails at once with "Cannot elevate
// access rights while running from command line" (issue reflectometry-lib#490).
// So the tool is started through PowerShell, elevated (UAC prompt) when this
// process cannot write to the folder. installer.gainAdminRights() is not used:
// when elevation is declined it throws a C++ exception into the script engine.
// If starting the tool fails, the exit code is the Windows error code, e.g.
// WIN_ERROR_CANCELLED.
function runPurgeOnWindows(tool, dir) {
  var command = [
    "$ErrorActionPreference = 'Stop'",
    "$psi = New-Object Diagnostics.ProcessStartInfo " + powerShellQuote(installer.toNativeSeparators(tool)),
    "$psi.Arguments = " + powerShellQuote(PURGE_ARGUMENTS.join(" ")),
    "$psi.UseShellExecute = $true",
    "$psi.WindowStyle = 'Hidden'",
    "$probe = Join-Path " + powerShellQuote(installer.toNativeSeparators(dir)) +
      " ('.write-test-' + [guid]::NewGuid().ToString('N'))",
    "try { [IO.File]::WriteAllText($probe, ''); Remove-Item -LiteralPath $probe -Force } catch { $psi.Verb = 'runas' }",
    "try { $p = [Diagnostics.Process]::Start($psi); $p.WaitForExit(); exit $p.ExitCode } catch { " +
      "$e = $_.Exception; while ($e -and -not ($e -is [ComponentModel.Win32Exception])) { $e = $e.InnerException }; " +
      "if ($e) { exit $e.NativeErrorCode } else { exit 1 } }"
  ].join("; ")
  var powershell = installer.environmentVariable("SystemRoot") + "\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"
  var result = installer.execute(powershell,
    ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command])
  return result.length > 1 ? Number(result[1]) : -1
}

// Runs the earlier version's own maintenance tool; REMOVAL_DONE if it is gone
// afterwards.
//
// On Windows a running program cannot delete itself, so purge leaves a
// detached script (uninstall.vbs) that deletes MaintenanceTool.exe once per
// second after the tool has exited, and then the installation folder. Right
// after purge returns, MaintenanceTool.exe still exists: wait for the folder
// to go, or the new installation could be written into a folder that the
// script then deletes, and QtIFW would still refuse it on Next.
function removeInstallation(dir) {
  var tool = maintenanceToolPath(dir)
  console.log("* removing the existing installation with: " + tool + " purge")
  var exitCode
  if (installer.value("os") === "win") {
    exitCode = runPurgeOnWindows(tool, dir)
  } else {
    var result = installer.execute(tool, PURGE_ARGUMENTS)
    exitCode = result.length > 1 ? Number(result[1]) : -1
  }
  console.log("* purge exit code: " + exitCode)
  if (exitCode === WIN_ERROR_CANCELLED && installer.value("os") === "win") {
    return REMOVAL_CANCELLED
  }
  // A failed purge (non-zero exit code) removes nothing: no need to wait.
  for (var waited = 0; exitCode === 0 && waited < REMOVAL_TIMEOUT_SECONDS; waited++) {
    if (!installer.fileExists(dir)) {
      break
    }
    // Elsewhere the folder may stay (with files the uninstaller did not own);
    // there, the maintenance tool is deleted before purge returns.
    if (installer.value("os") !== "win" && !containsInstallation(dir)) {
      break
    }
    waitOneSecond()
  }
  var removed = !containsInstallation(dir)
  console.log("* existing installation " + (removed ? "removed" : "still present") + " in " + dir)
  return removed ? REMOVAL_DONE : REMOVAL_FAILED
}

Controller.prototype.TargetDirectoryPageCallback = function () {
  if (!installer.isInstaller() || installer.isCommandLineInstance()) {
    return
  }
  var page = gui.currentPageWidget()
  if (page == null) {
    return
  }
  // The callback runs every time the page is entered (also after Back).
  if (!targetDirPageConnected) {
    defaultTargetDirMessage = String(page.MessageLabel.text)
    try {
      page.MessageLabel.textInteractionFlags = LINKS_ACCESSIBLE_BY_MOUSE_AND_KEYBOARD
    } catch (e) {
      console.log("* links in the folder page stay mouse-only: " + e)
    }
    page.TargetDirectoryLineEdit.textChanged.connect(onTargetDirChanged)
    page.MessageLabel.linkActivated.connect(onExistingInstallationLink)
    targetDirPageConnected = true
  }
  showTargetDirMessage("")
}

function targetDirPage() {
  return gui.pageWidgetByObjectName("TargetDirectoryPage")
}

function currentTargetDir() {
  var page = targetDirPage()
  if (page == null) {
    return ""
  }
  return installer.fromNativeSeparators(String(page.TargetDirectoryLineEdit.text).trim())
}

function setTargetDir(dir) {
  var page = targetDirPage()
  if (page != null) {
    page.TargetDirectoryLineEdit.setText(installer.toNativeSeparators(dir))
  }
}

function escapeHtml(text) {
  return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;")
}

function setTargetDirMessage(html) {
  var page = targetDirPage()
  if (page != null) {
    page.MessageLabel.setText(html)
  }
}

function onTargetDirChanged(text) {
  showTargetDirMessage("")
}

// Shows the page's own message, or, when the folder holds an earlier version,
// what to do about it. `note` (HTML) reports the outcome of the last removal.
function showTargetDirMessage(note) {
  var dir = currentTargetDir()
  var noteHtml = note ? "<p>" + note + "</p>" : ""
  if (!containsInstallation(dir)) {
    setTargetDirMessage(noteHtml ? "<p>" + escapeHtml(defaultTargetDirMessage) + "</p>" + noteHtml : defaultTargetDirMessage)
    return
  }
  var productName = escapeHtml(installer.value("ProductName"))
  setTargetDirMessage(
    "<p><b>An earlier version of " + productName + " is installed in " +
      escapeHtml(installer.toNativeSeparators(dir)) + ".</b></p>" +
      noteHtml +
      "<p><a href=\"" + LINK_REPLACE + "\">Remove the earlier version</a> and install this version in its place, " +
      "or <a href=\"" + LINK_SEPARATE + "\">install into a separate folder</a> (" +
      escapeHtml(installer.toNativeSeparators(versionedTargetDir(dir))) + ") and keep the earlier version.</p>"
  )
}

function onExistingInstallationLink(link) {
  var dir = currentTargetDir()
  if (!containsInstallation(dir)) {
    showTargetDirMessage("")
    return
  }
  if (link === LINK_SEPARATE) {
    setTargetDir(versionedTargetDir(dir)) // textChanged updates the message
    return
  }
  if (link !== LINK_REPLACE) {
    return
  }
  var productName = escapeHtml(installer.value("ProductName"))
  setTargetDirMessage("<p><b>Removing the earlier version of " + productName + " from " +
    escapeHtml(installer.toNativeSeparators(dir)) + " ...</b></p>")
  try {
    targetDirPage().MessageLabel.repaint() // the removal blocks the event loop
  } catch (e) {
    // only the progress text is lost
  }
  var outcome = removeInstallation(dir)
  if (outcome === REMOVAL_DONE) {
    showTargetDirMessage("The earlier version was removed. This version will be installed in its place.")
  } else if (outcome === REMOVAL_CANCELLED) {
    showTargetDirMessage("<span style=\"color:red\">The earlier version was not removed:</span> removing it " +
      "from this folder needs administrator rights, which were not given. Try again and allow the change, " +
      "or install into a separate folder.")
  } else {
    showTargetDirMessage("<span style=\"color:red\">The earlier version could not be removed.</span> Close " +
      productName + " if it is running and try again, or remove it with the MaintenanceTool in its folder.")
  }
}

Controller.prototype.IntroductionPageCallback = function () {
  var page = gui.currentPageWidget()
  if (page != null) {
    if (installer.isInstaller()) {
      var msg = ""
      msg += "<p>Welcome to the EasyReflectometry Setup Wizard.</p>"
      msg += "<p>EasyReflectometry is a scientific software for modelling and analysis of reflectivity data.</p>"
      msg += "<p>For more details, please visit <a href=\"https://easyreflectometry.org\">https://easyreflectometry.org</a></p>"
      page.MessageLabel.setText(msg)
    }
    if (installer.isUninstaller()) {
      //gui.clickButton(buttons.NextButton)
    }
    if (installer.isUpdater()) {
      //gui.clickButton(buttons.NextButton)
    }
  }
}

Controller.prototype.LicenseAgreementPageCallback = function () {
  //console.log("* enter LicenseAgreementPage")
  //var page = gui.currentPageWidget()
  //if (page != null)
  //{
  //page.AcceptLicenseRadioButton.setChecked(true)
  //}
}

Controller.prototype.FinishedPageCallback = function () {
  //console.log("* buttons, buttons.CommitButton:", buttons, buttons.CommitButton)
  // Try to hide 'Restart' button on the 'Finished' page
  // 1: doesn't work - TypeError: Property 'hide' of object 2 is not a function
  // buttons.CommitButton.hide()
  // 2: doesn't work
  // buttons.CommitButton.enabled = false
  // 3: nothing works
  //buttons.FinishButton.enabled = false
  //buttons.FinishButton.visible = false
  //buttons.CommitButton.visible = false
  //buttons.CommitButton.setVisible(false) // Property 'setVisible' of object 2 is not a function
  // 4: doesn't work
  //buttons[8].enabled = false
  //buttons[8].visible = false
  //buttons[8].setVisible(false)
  //gui.setButtonText(buttons.CommitButton, tr("AAAA"))
  //buttons.RestartButton.visible = false
  //var page = gui.currentPageWidget()
  // 5: doesn't work - TypeError: Cannot call method 'hide' of undefined
  //var page = gui.currentPageWidget()
  //page.CommitButton.hide()
  // 6: doesn't work
  //var page = gui.pageWidgetByObjectName("FinishedPage")
  //var button = gui.findChild(page, "Restart")
  //button.hide()
  //var button2 = gui.findChild(page, "CommitButton")
  //button2.hide()
  // 7:
  //buttons.RestartButton.hide()
}
