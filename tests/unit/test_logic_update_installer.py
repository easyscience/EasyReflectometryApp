import hashlib
import os
import stat
import sys
import zipfile
from pathlib import Path

import pytest

from easyreflectometry_app.Backends.Py.logic import update_installer
from easyreflectometry_app.Backends.Py.logic.update_installer import DownloadCancelled
from easyreflectometry_app.Backends.Py.logic.update_installer import installer_environment
from easyreflectometry_app.Backends.Py.logic.update_installer import pick_asset
from easyreflectometry_app.Backends.Py.logic.update_installer import unpack_installer

BASE = 'https://github.com/easyscience/EasyReflectometryApp/releases/download/v1.9.0/'
NAMES = [
    'EasyReflectometryApp_v1.9.0_macos-15-AppleSilicon.zip',
    'EasyReflectometryApp_v1.9.0_ubuntu-22.04.zip',
    'EasyReflectometryApp_v1.9.0_ubuntu-24.04.zip',
    'EasyReflectometryApp_v1.9.0_windows-2022.zip',
]
ASSETS = [
    {'name': name, 'browser_download_url': BASE + name, 'size': 100 + i, 'digest': f'sha256:{i:064x}'}
    for i, name in enumerate(NAMES)
]
UBUNTU_24 = {'ID': 'ubuntu', 'VERSION_ID': '24.04'}


def _picked(**kwargs):
    asset = pick_asset(ASSETS, **kwargs)
    return asset and asset['name']


def test_pick_asset_windows():
    assert _picked(system='win32', machine='AMD64') == NAMES[3]


def test_pick_asset_macos_by_processor():
    assert _picked(system='darwin', machine='arm64') == NAMES[0]
    # No Intel build in this release
    assert _picked(system='darwin', machine='x86_64') is None


@pytest.mark.parametrize(
    ('os_release', 'expected'),
    [
        (UBUNTU_24, NAMES[2]),
        ({'ID': 'ubuntu', 'VERSION_ID': '22.04'}, NAMES[1]),
        ({'ID': 'ubuntu', 'VERSION_ID': '25.10'}, NAMES[2]),  # newest that is not newer
        ({'ID': 'ubuntu', 'VERSION_ID': '20.04'}, NAMES[1]),  # older than every build: the oldest
        ({'ID': 'fedora', 'VERSION_ID': '41'}, NAMES[1]),  # another distribution: the oldest
        ({}, NAMES[1]),
    ],
)
def test_pick_asset_linux_by_release(os_release, expected):
    assert _picked(system='linux', machine='x86_64', os_release=os_release) == expected


def test_pick_asset_linux_on_arm_has_no_build():
    assert _picked(system='linux', machine='aarch64', os_release=UBUNTU_24) is None


def test_pick_asset_describes_the_download():
    asset = pick_asset(ASSETS, system='win32', machine='AMD64')

    assert asset == {'name': NAMES[3], 'url': BASE + NAMES[3], 'size': 103, 'sha256': f'{3:064x}'}


def test_pick_asset_ignores_other_files_and_branch_builds():
    assets = [
        {'name': 'CHANGELOG.md', 'browser_download_url': BASE + 'CHANGELOG.md'},
        {'name': 'EasyReflectometryApp_v1.9.0_windows-2022_batch_fit.zip', 'browser_download_url': BASE + 'x'},
    ]
    assert pick_asset(assets, system='win32', machine='AMD64') is None


def test_linux_os_release_reads_the_file(tmp_path):
    path = tmp_path / 'os-release'
    path.write_text('NAME="Ubuntu"\nID=ubuntu\nVERSION_ID="24.04"\n', encoding='utf-8')

    assert update_installer.linux_os_release(str(path))['VERSION_ID'] == '24.04'
    assert update_installer.linux_os_release(str(tmp_path / 'missing')) == {}


# download: from a file:// URL, which urllib serves with a Content-Length


def _file_asset(tmp_path, content=b'x' * 3_000_000, **changes):
    source = tmp_path / 'source.zip'
    source.write_bytes(content)
    asset = {'name': 'a.zip', 'url': source.as_uri(), 'size': len(content), 'sha256': hashlib.sha256(content).hexdigest()}
    return {**asset, **changes}


def test_download_writes_the_checked_file(tmp_path):
    asset = _file_asset(tmp_path)
    reports = []

    path = update_installer.download(
        asset, tmp_path / 'out' / 'a.zip', 'test', lambda r, t: reports.append((r, t)), lambda: False
    )

    assert path.read_bytes() == (tmp_path / 'source.zip').read_bytes()
    assert reports[-1] == (asset['size'], asset['size'])
    assert len(reports) == 3  # one per MB chunk
    assert not (tmp_path / 'out' / 'a.zip.part').exists()


def test_download_rejects_a_wrong_checksum(tmp_path):
    asset = _file_asset(tmp_path, sha256='0' * 64)

    with pytest.raises(ValueError, match='checksum'):
        update_installer.download(asset, tmp_path / 'out' / 'a.zip', 'test', lambda r, t: None, lambda: False)
    assert list((tmp_path / 'out').iterdir()) == []


def test_download_rejects_a_short_file(tmp_path):
    asset = _file_asset(tmp_path)
    asset['size'] += 1

    with pytest.raises(ValueError, match='Incomplete'):
        update_installer.download(asset, tmp_path / 'out' / 'a.zip', 'test', lambda r, t: None, lambda: False)


def test_download_without_a_checksum_checks_the_size_only(tmp_path):
    asset = _file_asset(tmp_path, sha256='')

    assert update_installer.download(asset, tmp_path / 'out' / 'a.zip', 'test', lambda r, t: None, lambda: False).exists()


def test_download_can_be_cancelled(tmp_path):
    asset = _file_asset(tmp_path)
    reports = []

    with pytest.raises(DownloadCancelled):
        update_installer.download(
            asset, tmp_path / 'out' / 'a.zip', 'test', lambda r, t: reports.append(r), lambda: len(reports) > 0
        )
    assert list((tmp_path / 'out').iterdir()) == []


# unpack_installer: archives laid out as tools/Scripts/Functions.zip makes them


def _zip(path, files):
    """files: {archive name: (content, unix mode)}"""
    with zipfile.ZipFile(path, 'w') as zf:
        for name, (content, mode) in files.items():
            info = zipfile.ZipInfo(name)
            info.external_attr = mode << 16
            zf.writestr(info, content)
    return path


def test_unpack_windows_installer(tmp_path):
    archive = _zip(tmp_path / 'a.zip', {'EasyReflectometryApp_v1.9.0_windows-2022.exe': (b'exe', 0o100644)})

    installer = unpack_installer(archive, tmp_path / 'installer', system='win32')

    assert installer == tmp_path / 'installer' / 'EasyReflectometryApp_v1.9.0_windows-2022.exe'
    assert installer.read_bytes() == b'exe'


@pytest.mark.skipif(sys.platform == 'win32', reason='no executable bit on Windows')
def test_unpack_linux_installer_is_executable(tmp_path):
    archive = _zip(tmp_path / 'a.zip', {'EasyReflectometryApp_v1.9.0_ubuntu-24.04': (b'elf', 0o100644)})

    installer = unpack_installer(archive, tmp_path / 'installer', system='linux')

    assert installer.name == 'EasyReflectometryApp_v1.9.0_ubuntu-24.04'
    assert installer.stat().st_mode & stat.S_IXUSR


def test_unpack_macos_installer_is_the_app_bundle(tmp_path):
    name = 'EasyReflectometryApp_v1.9.0_macos-15-AppleSilicon.app'
    archive = _zip(
        tmp_path / 'a.zip',
        {
            f'{name}/Contents/Info.plist': (b'plist', 0o100644),
            f'{name}/Contents/MacOS/EasyReflectometryApp_v1.9.0_macos-15-AppleSilicon': (b'macho', 0o100755),
        },
    )

    installer = unpack_installer(archive, tmp_path / 'installer', system='darwin')

    assert installer == tmp_path / 'installer' / name
    executable = installer / 'Contents' / 'MacOS' / 'EasyReflectometryApp_v1.9.0_macos-15-AppleSilicon'
    assert executable.read_bytes() == b'macho'
    if sys.platform != 'win32':
        assert executable.stat().st_mode & stat.S_IXUSR


def test_unpack_empties_the_folder_first(tmp_path):
    (tmp_path / 'installer').mkdir()
    (tmp_path / 'installer' / 'old.exe').write_bytes(b'old')
    archive = _zip(tmp_path / 'a.zip', {'new.exe': (b'new', 0o100644)})

    assert unpack_installer(archive, tmp_path / 'installer', system='win32').name == 'new.exe'
    assert not (tmp_path / 'installer' / 'old.exe').exists()


def test_unpack_refuses_paths_outside_the_folder(tmp_path):
    archive = _zip(tmp_path / 'a.zip', {'../evil.exe': (b'x', 0o100644)})

    with pytest.raises(ValueError, match='Unexpected path'):
        unpack_installer(archive, tmp_path / 'installer', system='win32')
    assert not (tmp_path / 'evil.exe').exists()


def test_unpack_without_an_installer_raises(tmp_path):
    archive = _zip(tmp_path / 'a.zip', {'README.md': (b'x', 0o100644)})

    with pytest.raises(ValueError, match='No installer'):
        unpack_installer(archive, tmp_path / 'installer', system='win32')


# installer_environment


def test_installer_environment_drops_what_the_frozen_app_set():
    bundle = str(Path('/opt/EasyReflectometryApp/_internal'))
    sep = os.pathsep
    environ = {
        'HOME': '/home/user',
        'PATH': f'{bundle}{sep}/usr/bin',
        'QT_PLUGIN_PATH': f'{bundle}/PySide6/plugins',
        'QML2_IMPORT_PATH': f'{bundle}/PySide6/qml',
        '_PYI_APPLICATION_HOME_DIR': bundle,
        '_MEIPASS2': bundle,
        'LD_LIBRARY_PATH': f'{bundle}{sep}/usr/local/lib',
        'LD_LIBRARY_PATH_ORIG': '/usr/local/lib',
        'DYLD_LIBRARY_PATH': bundle,
    }

    env = installer_environment(environ, bundle)

    assert env == {'HOME': '/home/user', 'PATH': '/usr/bin', 'LD_LIBRARY_PATH': '/usr/local/lib'}


def test_installer_environment_outside_a_bundle_keeps_the_paths():
    environ = {'PATH': '/usr/bin', 'LD_LIBRARY_PATH': '/usr/local/lib', 'QT_SCALE_FACTOR': '2'}

    assert installer_environment(environ, None) == {'PATH': '/usr/bin', 'LD_LIBRARY_PATH': '/usr/local/lib'}
