import time

import pytest
from PySide6.QtCore import QCoreApplication

from easyreflectometry_app.Backends.Py import updater as updater_module
from easyreflectometry_app.Backends.Py.updater import Updater
from easyreflectometry_app.Backends.Py.updater import changelog_since
from easyreflectometry_app.Backends.Py.updater import compare_release

RELEASE = {
    'tag_name': 'v1.9.0',
    'published_at': '2026-12-02T10:11:12Z',
    'body': '## New\n- Batch fitting',
    'html_url': 'https://github.com/easyscience/EasyReflectometryApp/releases/tag/v1.9.0',
}

CHANGELOG = """# Unreleased

- Not released yet.

# Version 1.9.0 (2 Dec 2026)

- Batch fitting.

# Version 1.8.1 (20 Nov 2026)

- A fix.

# Version 1.8.0 (10 Nov 2026)

- Already installed.
"""
NOTES_SINCE_180 = """### Version 1.9.0 (2 Dec 2026)

- Batch fitting.

### Version 1.8.1 (20 Nov 2026)

- A fix."""


def _notes(tag, version):
    return CHANGELOG


def test_compare_release_finds_a_newer_version():
    outcome = compare_release(RELEASE, '1.8.0')

    assert outcome == {
        'newer': True,
        'tag': 'v1.9.0',
        'version': '1.9.0',
        'date': '2 Dec 2026',
        'url': RELEASE['html_url'],
        'asset': None,  # RELEASE has no assets
    }


@pytest.mark.parametrize('current', ['1.9.0', '1.10.0', '2.0.0'])
def test_compare_release_same_or_older_is_not_newer(current):
    assert compare_release(RELEASE, current)['newer'] is False


def test_compare_release_orders_versions_numerically():
    # A string comparison would put 1.10.0 before 1.9.0.
    assert compare_release({**RELEASE, 'tag_name': 'v1.10.0'}, '1.9.0')['newer'] is True


def test_compare_release_without_a_version_raises():
    with pytest.raises(ValueError):
        compare_release({**RELEASE, 'tag_name': 'batch_fit'}, '1.8.0')


def test_compare_release_falls_back_to_the_releases_page():
    outcome = compare_release({'tag_name': 'v1.9.0'}, '1.8.0')

    assert outcome['url'] == updater_module.RELEASES_PAGE_URL
    assert outcome['date'] == ''


def test_changelog_since_keeps_the_versions_after_the_running_one():
    assert changelog_since(CHANGELOG, '1.8.0', '1.9.0') == NOTES_SINCE_180


def test_changelog_since_stops_at_the_latest_release():
    # 'Unreleased' and anything newer than the release are not part of it.
    notes = changelog_since(CHANGELOG, '1.8.0', '1.8.1')

    assert notes == '### Version 1.8.1 (20 Nov 2026)\n\n- A fix.'


def test_changelog_since_without_matching_sections_is_empty():
    assert changelog_since(CHANGELOG, '1.9.0', '1.9.0') == ''
    assert changelog_since('no headings here', '1.0.0', '2.0.0') == ''


def _run_check(updater, timeout_s=5.0):
    """checkUpdate() and wait for its queued result."""
    updater.checkUpdate()
    deadline = time.monotonic() + timeout_s
    while updater.checking and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.001)
    assert not updater.checking


def _record(updater):
    emitted = []
    updater.updateFound.connect(lambda: emitted.append('found'))
    updater.updateNotFound.connect(lambda: emitted.append('not found'))
    updater.updateFailed.connect(lambda: emitted.append('failed'))
    return emitted


@pytest.mark.parametrize('silent', [True, False])
def test_a_newer_release_is_reported_even_when_silent(qcore_application, silent):
    updater = Updater('1.8.0', fetch=lambda version: RELEASE, fetch_notes=_notes)
    updater.silentCheck = silent
    emitted = _record(updater)

    _run_check(updater)

    assert emitted == ['found']
    assert updater.webVersion == '1.9.0'
    assert updater.webDate == '2 Dec 2026'
    assert updater.releaseUrl == RELEASE['html_url']
    assert updater.releaseNotes == NOTES_SINCE_180
    assert updater.errorMessage == ''


def test_notes_are_read_from_the_changelog_of_the_release(qcore_application):
    asked = []
    updater = Updater('1.8.0', fetch=lambda version: RELEASE, fetch_notes=lambda tag, version: asked.append(tag) or CHANGELOG)

    _run_check(updater)

    assert asked == ['v1.9.0']


def test_unreadable_notes_still_report_the_update(qcore_application):
    def fail(tag, version):
        raise OSError('not found')

    updater = Updater('1.8.0', fetch=lambda version: RELEASE, fetch_notes=fail)
    emitted = _record(updater)

    _run_check(updater)

    assert emitted == ['found']
    assert updater.webVersion == '1.9.0'
    assert updater.releaseNotes == ''


def test_notes_are_not_read_when_up_to_date(qcore_application):
    asked = []
    updater = Updater('1.9.0', fetch=lambda version: RELEASE, fetch_notes=lambda tag, version: asked.append(tag) or CHANGELOG)

    _run_check(updater)

    assert asked == []


@pytest.mark.parametrize(('silent', 'expected'), [(True, []), (False, ['not found'])])
def test_up_to_date_is_reported_only_when_asked(qcore_application, silent, expected):
    updater = Updater('1.9.0', fetch=lambda version: RELEASE)
    updater.silentCheck = silent
    emitted = _record(updater)

    _run_check(updater)

    assert emitted == expected


@pytest.mark.parametrize(('silent', 'expected'), [(True, []), (False, ['failed'])])
def test_a_failed_check_is_reported_only_when_asked(qcore_application, silent, expected):
    def fail(version):
        raise OSError('no network')

    updater = Updater('1.8.0', fetch=fail)
    updater.silentCheck = silent
    emitted = _record(updater)

    _run_check(updater)

    assert emitted == expected
    assert updater.errorMessage == 'no network'


def test_the_fetch_is_given_the_running_version(qcore_application):
    asked = []
    updater = Updater('1.8.0', fetch=lambda version: asked.append(version) or RELEASE)

    _run_check(updater)

    assert asked == ['1.8.0']


def test_only_the_frozen_app_checks_at_start_up(qcore_application, monkeypatch):
    updater = Updater('1.8.0')

    monkeypatch.delattr(updater_module.sys, 'frozen', raising=False)
    assert updater.checkOnStartAllowed is False

    monkeypatch.setattr(updater_module.sys, 'frozen', True, raising=False)
    assert updater.checkOnStartAllowed is True


# Download and install (the installed app)

ASSET = {
    'name': 'EasyReflectometryApp_v1.9.0_windows-2022.zip',
    'url': 'https://example.invalid/a.zip',
    'size': 300,
    'sha256': '',
}


def _wait(predicate, timeout_s=5.0):
    deadline = time.monotonic() + timeout_s
    while not predicate() and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.001)
    assert predicate()


@pytest.fixture
def installable(qcore_application, monkeypatch, tmp_path):
    """An installed-app updater that has found 1.9.0, with the download and the launch faked."""
    monkeypatch.setattr(updater_module, '_frozen', lambda: True)
    monkeypatch.setattr(updater_module.update_installer, 'download_dir', lambda: tmp_path / 'updates')
    monkeypatch.setattr(
        updater_module, 'compare_release', lambda release, current: {**compare_release(release, current), 'asset': ASSET}
    )
    calls = {'launched': []}

    def download(asset, destination, user_agent, progress, cancelled):
        progress(150, 300)
        progress(300, 300)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b'zip')
        return destination

    def unpack(archive, destination):
        destination.mkdir(parents=True)
        (destination / 'setup.exe').write_bytes(b'exe')
        return destination / 'setup.exe'

    monkeypatch.setattr(updater_module.update_installer, 'download', download)
    monkeypatch.setattr(updater_module.update_installer, 'unpack_installer', unpack)
    monkeypatch.setattr(updater_module.update_installer, 'launch_installer', lambda path: calls['launched'].append(path))
    updater = Updater('1.8.0', fetch=lambda version: RELEASE, fetch_notes=_notes)
    _run_check(updater)
    return updater, calls, tmp_path


def test_without_an_installer_for_this_computer_the_update_is_the_release_page(qcore_application, monkeypatch):
    monkeypatch.setattr(updater_module, '_frozen', lambda: True)
    updater = Updater('1.8.0', fetch=lambda version: RELEASE, fetch_notes=_notes)  # no assets

    _run_check(updater)

    assert updater.canInstall is False


def test_run_from_source_the_update_is_the_release_page(qcore_application, monkeypatch):
    monkeypatch.setattr(updater_module, '_frozen', lambda: False)
    monkeypatch.delenv(updater_module.INSTALL_FROM_SOURCE_ENV, raising=False)
    monkeypatch.setattr(
        updater_module, 'compare_release', lambda release, current: {**compare_release(release, current), 'asset': ASSET}
    )
    updater = Updater('1.8.0', fetch=lambda version: RELEASE, fetch_notes=_notes)

    _run_check(updater)

    assert updater.canInstall is False


def test_run_from_source_can_install_when_asked(qcore_application, monkeypatch):
    monkeypatch.setattr(updater_module, '_frozen', lambda: False)
    monkeypatch.setenv(updater_module.INSTALL_FROM_SOURCE_ENV, '1')
    monkeypatch.setattr(
        updater_module, 'compare_release', lambda release, current: {**compare_release(release, current), 'asset': ASSET}
    )
    updater = Updater('1.8.0', fetch=lambda version: RELEASE, fetch_notes=_notes)

    _run_check(updater)

    assert updater.canInstall is True
    assert updater.checkOnStartAllowed is False  # still checks on request only


def test_download_makes_the_installer_ready(installable):
    updater, calls, tmp_path = installable
    assert updater.canInstall is True

    updater.downloadUpdate()
    assert updater.downloadState == 'downloading'
    _wait(lambda: updater.downloadState == 'ready')

    assert updater.downloadedBytes == 300
    assert updater.downloadTotalBytes == 300
    assert not (tmp_path / 'updates' / ASSET['name']).exists()  # the archive, once unpacked
    assert calls['launched'] == []  # not before the app quits


def test_the_installer_starts_on_quit_only_when_asked(installable):
    updater, calls, tmp_path = installable
    updater.downloadUpdate()
    _wait(lambda: updater.downloadState == 'ready')

    updater._on_about_to_quit()
    assert calls['launched'] == []

    updater.installOnQuit(True)
    updater.installOnQuit(False)  # kept open at the unsaved-changes question
    updater._on_about_to_quit()
    assert calls['launched'] == []

    updater.installOnQuit(True)
    assert updater.installOnQuitRequested is True
    updater._on_about_to_quit()
    assert calls['launched'] == [tmp_path / 'updates' / 'installer' / 'setup.exe']


def test_install_on_quit_needs_a_downloaded_installer(installable):
    updater, calls, _ = installable

    updater.installOnQuit(True)

    assert updater.installOnQuitRequested is False


def test_a_failed_download_can_be_tried_again(installable, monkeypatch):
    updater, calls, tmp_path = installable

    def fail(asset, destination, user_agent, progress, cancelled):
        raise ValueError('The downloaded file does not match its checksum')

    original = updater_module.update_installer.download
    monkeypatch.setattr(updater_module.update_installer, 'download', fail)
    updater.downloadUpdate()
    _wait(lambda: updater.downloadState == 'failed')
    assert updater.downloadError == 'The downloaded file does not match its checksum'

    monkeypatch.setattr(updater_module.update_installer, 'download', original)
    updater.downloadUpdate()
    _wait(lambda: updater.downloadState == 'ready')


def test_a_cancelled_download_goes_back_to_the_offer(installable, monkeypatch):
    updater, calls, tmp_path = installable

    def wait_for_cancel(asset, destination, user_agent, progress, cancelled):
        deadline = time.monotonic() + 5
        while not cancelled() and time.monotonic() < deadline:
            time.sleep(0.001)
        raise updater_module.update_installer.DownloadCancelled()

    monkeypatch.setattr(updater_module.update_installer, 'download', wait_for_cancel)
    updater.downloadUpdate()
    updater.cancelDownload()
    _wait(lambda: updater.downloadState == '')

    assert updater.downloadError == ''


def test_checking_again_during_a_download_shows_it(installable):
    updater, calls, _ = installable
    asked = []
    updater._fetch = lambda version: asked.append(version) or RELEASE
    emitted = _record(updater)
    updater.downloadUpdate()
    _wait(lambda: updater.downloadState == 'ready')

    updater.checkUpdate()

    assert emitted == ['found']
    assert asked == []  # no new check
