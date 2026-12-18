"""Check GitHub Releases for a newer version of the app (Preferences > Updates).

EasyApplication's own updater asks the Qt Installer Framework MaintenanceTool, which needs an
online repository. The app ships an offline installer as a GitHub release instead, so that
updater never had anything to find, and its QML stand-in (`EasyApplication.Logic.Maintenance
.Updater`) does nothing at all. This one asks GitHub for the latest published release (drafts
and prereleases, such as the per-branch builds, are not "latest") and, when it is newer, shows
what changed since the running version, from the CHANGELOG.md of that release.

The installed app then downloads that release's installer for this computer and starts it when
the app quits (logic/update_installer.py). Run from source or from the Python package, or with
no installer for this computer in the release, it offers the release's page instead.
"""

import json
import os
import re
import shutil
import sys
import threading
import time
import urllib.request
from datetime import datetime
from typing import Callable

from EasyApplication.Logic.Logging import console
from packaging.version import InvalidVersion
from packaging.version import Version
from PySide6.QtCore import Property
from PySide6.QtCore import QCoreApplication
from PySide6.QtCore import QObject
from PySide6.QtCore import QUrl
from PySide6.QtCore import Signal
from PySide6.QtCore import Slot
from PySide6.QtGui import QDesktopServices

from .logic import update_installer
from .logic.update_installer import ssl_context

LATEST_RELEASE_URL = 'https://api.github.com/repos/easyscience/EasyReflectometryApp/releases/latest'
RELEASES_PAGE_URL = 'https://github.com/easyscience/EasyReflectometryApp/releases'
CHANGELOG_URL = 'https://raw.githubusercontent.com/easyscience/EasyReflectometryApp/{tag}/CHANGELOG.md'
TIMEOUT_S = 10
# Set to 1 to download and start the installer from a run from source too, to try the update
# without building one. The installer installs the app next to the checkout; it does not
# update the checkout.
INSTALL_FROM_SOURCE_ENV = 'EASYREFLECTOMETRY_UPDATE_FROM_SOURCE'


def _get(url: str, current_version: str, accept: str) -> str:
    # Only ever the https URLs above.
    headers = {'Accept': accept, 'User-Agent': f'EasyReflectometryApp/{current_version}'}
    request = urllib.request.Request(url, headers=headers)  # noqa: S310
    with urllib.request.urlopen(request, timeout=TIMEOUT_S, context=ssl_context()) as response:  # noqa: S310
        return response.read().decode('utf-8')


def fetch_latest_release(current_version: str) -> dict:
    """The GitHub API's description of the latest published release. Raises on any failure."""
    return json.loads(_get(LATEST_RELEASE_URL, current_version, 'application/vnd.github+json'))


def fetch_changelog(tag: str, current_version: str) -> str:
    """CHANGELOG.md as it is in the release `tag`. Raises on any failure."""
    return _get(CHANGELOG_URL.format(tag=tag), current_version, 'text/plain')


_VERSION_HEADING = re.compile(r'^# Version\s+v?([^\s(]+)')


def changelog_since(changelog: str, current_version: str, latest_version: str) -> str:
    """The sections '# Version X (date)' of `changelog` with current < X <= latest, newest first
    as in the file, their headings made smaller for the dialog. Any other top-level section
    ('# Unreleased') is left out.
    """
    current, latest = Version(current_version), Version(latest_version)
    kept = []
    keep = False
    for line in changelog.splitlines():
        if line.startswith('# '):
            match = _VERSION_HEADING.match(line)
            try:
                keep = bool(match) and current < Version(match.group(1)) <= latest
            except InvalidVersion:
                keep = False
            if keep:
                kept.append('### ' + line[2:])
            continue
        if keep:
            kept.append(line)
    return '\n'.join(kept).strip()


def _release_date(published_at: str) -> str:
    """'2026-12-02T10:00:00Z' -> '2 Dec 2026', the format of pyproject's release_date."""
    try:
        date = datetime.strptime(published_at[:10], '%Y-%m-%d')
    except (TypeError, ValueError):
        return ''
    return f'{date.day} {date:%b %Y}'


def compare_release(release: dict, current_version: str) -> dict:
    """What a release from `fetch_latest_release` means for the running version.

    Returns `{'newer': bool, 'tag', 'version', 'date', 'url', 'asset'}`, `asset` being the
    installer archive for this computer (see `update_installer.pick_asset`) or None. Raises
    ValueError when the release has no version to compare.
    """
    tag = str(release.get('tag_name') or '')
    try:
        latest = Version(tag.lstrip('vV'))
        current = Version(current_version)
    except InvalidVersion as error:
        raise ValueError(f"Cannot compare release '{tag}' with version '{current_version}'") from error
    return {
        'newer': latest > current,
        'tag': tag,
        'version': str(latest),
        'date': _release_date(release.get('published_at') or ''),
        'url': release.get('html_url') or RELEASES_PAGE_URL,
        'asset': update_installer.pick_asset(release.get('assets') or []),
    }


class Updater(QObject):
    """Same signals, slots and properties as EasyApplication's updater, so that the Preferences
    dialog drives it through `EaGlobals.Vars.updater`, plus the download's."""

    updateFound = Signal()
    updateNotFound = Signal()
    updateFailed = Signal()

    checkingChanged = Signal()
    silentCheckChanged = Signal()
    resultChanged = Signal()
    downloadChanged = Signal()
    downloadProgressChanged = Signal()
    installOnQuitChanged = Signal()

    # From the worker threads to this object's thread (queued).
    _checked = Signal(object)
    _downloadProgressed = Signal(float, float)
    _downloaded = Signal(object)

    # downloadState
    IDLE, DOWNLOADING, READY, FAILED = '', 'downloading', 'ready', 'failed'

    def __init__(
        self,
        current_version: str,
        fetch: Callable[[str], dict] = fetch_latest_release,
        fetch_notes: Callable[[str, str], str] = fetch_changelog,
        parent=None,
    ):
        super().__init__(parent)
        self._current_version = current_version
        self._fetch = fetch
        self._fetch_notes = fetch_notes
        self._checking = False
        self._silent_check = True
        self._error_message = ''
        self._web_version = ''
        self._web_date = ''
        self._release_notes = ''
        self._release_url = RELEASES_PAGE_URL
        self._asset = None
        self._download_state = Updater.IDLE
        self._download_error = ''
        self._downloaded_bytes = 0.0
        self._download_total_bytes = 0.0
        self._cancel_download = threading.Event()
        self._installer = None
        self._install_on_quit = False
        self._checked.connect(self._on_checked)
        self._downloadProgressed.connect(self._on_download_progressed)
        self._downloaded.connect(self._on_downloaded)
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._on_about_to_quit)

    # Slots

    @Slot()
    def checkUpdate(self) -> None:
        # A check already under way reports to whoever asked last: "Check now" during the
        # silent check at start-up makes it report "up to date" and errors too.
        if self._checking:
            return
        # The update is already being downloaded, or waits to be installed: show it again.
        if self._download_state in (Updater.DOWNLOADING, Updater.READY):
            self.updateFound.emit()
            return
        console.debug(f'Checking for a version newer than {self._current_version}')
        self._checking = True
        self.checkingChanged.emit()
        threading.Thread(target=self._run_check, name='UpdateCheck', daemon=True).start()

    @Slot()
    def installUpdate(self) -> None:
        """EasyApplication's name for it: download the installer, or open the release's page."""
        if self.canInstall:
            self.downloadUpdate()
        else:
            self.openReleasePage()

    @Slot()
    def openReleasePage(self) -> None:
        QDesktopServices.openUrl(QUrl(self._release_url))

    @Slot()
    def downloadUpdate(self) -> None:
        if not self.canInstall or self._download_state in (Updater.DOWNLOADING, Updater.READY):
            return
        console.debug(f'Downloading {self._asset["name"]}')
        self._cancel_download.clear()
        self._set_download_state(Updater.DOWNLOADING, error='')
        self._downloaded_bytes = 0.0
        self._download_total_bytes = float(self._asset['size'])
        self.downloadProgressChanged.emit()
        threading.Thread(target=self._run_download, args=(dict(self._asset),), name='UpdateDownload', daemon=True).start()

    @Slot()
    def cancelDownload(self) -> None:
        if self._download_state == Updater.DOWNLOADING:
            self._cancel_download.set()

    @Slot(bool)
    def installOnQuit(self, install: bool) -> None:
        """Start the downloaded installer when the app quits (the window closes it next), or no
        longer: the user kept the app open at the unsaved-changes question."""
        install = bool(install) and self._download_state == Updater.READY
        if self._install_on_quit != install:
            self._install_on_quit = install
            self.installOnQuitChanged.emit()

    # Properties

    @Property(bool, notify=checkingChanged)
    def checking(self) -> bool:
        return self._checking

    def _get_silent_check(self) -> bool:
        return self._silent_check

    def _set_silent_check(self, silent: bool) -> None:
        if self._silent_check == silent:
            return
        self._silent_check = silent
        self.silentCheckChanged.emit()

    silentCheck = Property(bool, _get_silent_check, _set_silent_check, notify=silentCheckChanged)

    @Property(bool, constant=True)
    def checkOnStartAllowed(self) -> bool:
        # Only the installed (frozen) app checks by itself at start-up. A run from source, the
        # test suite and the documentation's screenshot runs among them, checks on request only.
        return _frozen()

    @Property(bool, notify=resultChanged)
    def canInstall(self) -> bool:
        """The installed app, and the release has an installer for this computer. Otherwise the
        update is the release's page (or pip, for the Python package)."""
        return (_frozen() or os.environ.get(INSTALL_FROM_SOURCE_ENV) == '1') and self._asset is not None

    @Property(str, notify=resultChanged)
    def errorMessage(self) -> str:
        return self._error_message

    @Property(str, notify=resultChanged)
    def webVersion(self) -> str:
        return self._web_version

    @Property(str, notify=resultChanged)
    def webDate(self) -> str:
        return self._web_date

    @Property(str, notify=resultChanged)
    def releaseNotes(self) -> str:
        return self._release_notes

    @Property(str, notify=resultChanged)
    def releaseUrl(self) -> str:
        return self._release_url

    @Property(str, notify=downloadChanged)
    def downloadState(self) -> str:
        """'' (nothing downloaded), 'downloading', 'ready' (to install) or 'failed'."""
        return self._download_state

    @Property(str, notify=downloadChanged)
    def downloadError(self) -> str:
        return self._download_error

    # float: the archives are hundreds of MB, and int is 32-bit in QML.
    @Property(float, notify=downloadProgressChanged)
    def downloadedBytes(self) -> float:
        return self._downloaded_bytes

    @Property(float, notify=downloadProgressChanged)
    def downloadTotalBytes(self) -> float:
        return self._download_total_bytes

    @Property(bool, notify=installOnQuitChanged)
    def installOnQuitRequested(self) -> bool:
        return self._install_on_quit

    # Private: the check

    def _run_check(self) -> None:
        try:
            outcome = compare_release(self._fetch(self._current_version), self._current_version)
        except Exception as error:  # network, HTTP (rate limit, no release), JSON or version
            self._checked.emit({'error': str(error) or type(error).__name__})
            return
        outcome['notes'] = ''
        if outcome['newer']:
            # Without the notes the update is still worth reporting: the dialog then leaves
            # them out, and the release page has the changelog too.
            try:
                changelog = self._fetch_notes(outcome['tag'], self._current_version)
                outcome['notes'] = changelog_since(changelog, self._current_version, outcome['version'])
            except Exception as error:
                console.debug(f'Release notes for {outcome["tag"]} not read: {error}')
        self._checked.emit(outcome)

    def _on_checked(self, outcome: dict) -> None:
        self._checking = False
        self.checkingChanged.emit()

        if 'error' in outcome:
            console.debug(f'Update check failed: {outcome["error"]}')
            self._error_message = outcome['error']
            self.resultChanged.emit()
            if not self._silent_check:
                self.updateFailed.emit()
            return

        self._error_message = ''
        self._web_version = outcome['version']
        self._web_date = outcome['date']
        self._release_notes = outcome['notes']
        self._release_url = outcome['url']
        self._asset = outcome['asset'] if outcome['newer'] else None
        if self._download_state == Updater.FAILED:
            self._set_download_state(Updater.IDLE, error='')
        self.resultChanged.emit()

        if outcome['newer']:
            console.debug(f'Update check found version {self._web_version}')
            self.updateFound.emit()
        else:
            console.debug(f'Update check: {self._current_version} is up to date')
            if not self._silent_check:
                self.updateNotFound.emit()

    # Private: the download

    def _run_download(self, asset: dict) -> None:
        folder = update_installer.download_dir()
        # Earlier downloads, an installed version's among them, are not needed any more.
        shutil.rmtree(folder, ignore_errors=True)
        last_report = 0.0

        def progress(received: int, total: int) -> None:
            nonlocal last_report
            now = time.monotonic()
            if now - last_report >= 0.1 or received == total:
                last_report = now
                self._downloadProgressed.emit(float(received), float(total))

        try:
            archive = update_installer.download(
                asset,
                folder / asset['name'],
                user_agent=f'EasyReflectometryApp/{self._current_version}',
                progress=progress,
                cancelled=self._cancel_download.is_set,
            )
            installer = update_installer.unpack_installer(archive, folder / 'installer')
            archive.unlink(missing_ok=True)
        except update_installer.DownloadCancelled:
            shutil.rmtree(folder, ignore_errors=True)
            self._downloaded.emit({'cancelled': True})
            return
        except Exception as error:
            shutil.rmtree(folder, ignore_errors=True)
            self._downloaded.emit({'error': str(error) or type(error).__name__})
            return
        self._downloaded.emit({'installer': installer})

    def _on_download_progressed(self, received: float, total: float) -> None:
        self._downloaded_bytes = received
        self._download_total_bytes = total
        self.downloadProgressChanged.emit()

    def _on_downloaded(self, outcome: dict) -> None:
        if 'installer' in outcome:
            console.debug(f'Installer ready: {outcome["installer"]}')
            self._installer = outcome['installer']
            self._set_download_state(Updater.READY, error='')
        elif outcome.get('cancelled'):
            console.debug('Download cancelled')
            self._set_download_state(Updater.IDLE, error='')
        else:
            console.debug(f'Download failed: {outcome["error"]}')
            self._set_download_state(Updater.FAILED, error=outcome['error'])

    def _set_download_state(self, state: str, error: str) -> None:
        self._download_state = state
        self._download_error = error
        self.downloadChanged.emit()

    def _on_about_to_quit(self) -> None:
        if not (self._install_on_quit and self._download_state == Updater.READY and self._installer):
            return
        console.debug(f'Starting the installer {self._installer}')
        try:
            update_installer.launch_installer(self._installer)
        except Exception as error:  # the app is quitting: nothing left to tell the user
            console.debug(f'The installer did not start: {error}')


def _frozen() -> bool:
    return bool(getattr(sys, 'frozen', False))
