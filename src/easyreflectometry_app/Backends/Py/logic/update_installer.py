"""Download a release's installer and start it: the "Download and Install" of the update dialog.

A release has one zip archive per build, named as tools/Scripts/Config.py names them:
`EasyReflectometryApp_v1.9.0_windows-2022.zip`, `..._ubuntu-22.04.zip`, `..._ubuntu-24.04.zip`,
`..._macos-15-AppleSilicon.zip` (`-Intel` for an Intel build). Each holds the offline QtIFW
installer: an `.exe`, a plain executable, or an `.app`. The installer is started when the app
quits; it finds the installed version and offers to replace it.

No Qt here, so that it runs in a worker thread and in tests.
"""

import hashlib
import os
import platform
import re
import shutil
import ssl
import stat
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable
from typing import Optional

CHUNK_BYTES = 1 << 20
TIMEOUT_S = 30

_ASSET_NAME = re.compile(r'_(?P<os>windows|macos|ubuntu)-(?P<os_version>[\d.]+)(?:-(?P<arch>Intel|AppleSilicon))?\.zip$')


class DownloadCancelled(Exception):
    pass


def ssl_context() -> ssl.SSLContext:
    # A frozen app on macOS or Linux may not find the system certificates where the Python it
    # was built with expects them; certifi's bundle travels with the app.
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _numeric(version: str) -> tuple:
    return tuple(int(part) for part in version.split('.') if part.isdigit())


def linux_os_release(path: str = '/etc/os-release') -> dict:
    """`ID` and `VERSION_ID` of the running Linux, as /etc/os-release has them ({} if unknown)."""
    values = {}
    try:
        for line in Path(path).read_text(encoding='utf-8').splitlines():
            key, _, value = line.partition('=')
            values[key.strip()] = value.strip().strip('"')
    except OSError:
        return {}
    return values


def pick_asset(
    assets: list,
    system: Optional[str] = None,
    machine: Optional[str] = None,
    os_release: Optional[dict] = None,
) -> Optional[dict]:
    """The archive of `assets` (a GitHub release's) for this computer, or None if it has none.

    Linux: the newest Ubuntu build that is not newer than the running Ubuntu (a build runs on
    later releases, not on earlier ones); on another distribution, or an older Ubuntu, the
    oldest build. Returns `{'name', 'url', 'size', 'sha256'}`; sha256 is '' when GitHub gave none.
    """
    system = system or sys.platform
    machine = (machine or platform.machine()).lower()
    candidates = []
    for asset in assets:
        name = str(asset.get('name') or '')
        match = _ASSET_NAME.search(name)
        if match and asset.get('browser_download_url'):
            candidates.append((match, asset))

    chosen = None
    if system == 'win32':
        # x64 builds only; Windows on ARM runs them emulated.
        chosen = next((asset for match, asset in candidates if match['os'] == 'windows'), None)
    elif system == 'darwin':
        arch = 'AppleSilicon' if machine in ('arm64', 'aarch64') else 'Intel'
        chosen = next((asset for match, asset in candidates if match['os'] == 'macos' and match['arch'] == arch), None)
    elif system.startswith('linux') and machine in ('x86_64', 'amd64'):
        builds = sorted(
            ((_numeric(match['os_version']), asset) for match, asset in candidates if match['os'] == 'ubuntu'),
            key=lambda build: build[0],
        )
        if builds:
            os_release = linux_os_release() if os_release is None else os_release
            running = _numeric(os_release.get('VERSION_ID', '')) if os_release.get('ID') == 'ubuntu' else ()
            fitting = [asset for version, asset in builds if running and version <= running]
            chosen = fitting[-1] if fitting else builds[0][1]
    if chosen is None:
        return None
    digest = str(chosen.get('digest') or '')
    return {
        'name': chosen['name'],
        'url': chosen['browser_download_url'],
        'size': int(chosen.get('size') or 0),
        'sha256': digest.removeprefix('sha256:') if digest.startswith('sha256:') else '',
    }


def download_dir() -> Path:
    """Where downloaded installers go: the user's cache folder, which they can always write."""
    if sys.platform == 'win32':
        base = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
    elif sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Caches'
    else:
        base = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache')
    return base / 'EasyReflectometryApp' / 'updates'


def download(
    asset: dict,
    destination: Path,
    user_agent: str,
    progress: Callable[[int, int], None],
    cancelled: Callable[[], bool],
) -> Path:
    """Download `asset` (from `pick_asset`) to `destination` and check its size and sha256.

    Raises DownloadCancelled when `cancelled()` turns true, ValueError when the file is not the
    one GitHub described, OSError for network and disk errors. A partial file is removed.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + '.part')
    request = urllib.request.Request(asset['url'], headers={'User-Agent': user_agent})  # noqa: S310
    sha256 = hashlib.sha256()
    received = 0
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S, context=ssl_context()) as response:  # noqa: S310
            total = int(response.headers.get('Content-Length') or asset['size'] or 0)
            with partial.open('wb') as file:
                while True:
                    if cancelled():
                        raise DownloadCancelled()
                    chunk = response.read(CHUNK_BYTES)
                    if not chunk:
                        break
                    file.write(chunk)
                    sha256.update(chunk)
                    received += len(chunk)
                    progress(received, total)
        if asset['size'] and received != asset['size']:
            raise ValueError(f'Incomplete download: {received} of {asset["size"]} bytes')
        if asset['sha256'] and sha256.hexdigest() != asset['sha256'].lower():
            raise ValueError('The downloaded file does not match its checksum')
        partial.replace(destination)
    finally:
        partial.unlink(missing_ok=True)
    return destination


def unpack_installer(archive: Path, destination: Path, system: Optional[str] = None) -> Path:
    """Unpack the installer from `archive` into `destination` (emptied first) and return what
    to start: the `.exe`, the executable, or the `.app` bundle."""
    system = system or sys.platform
    shutil.rmtree(destination, ignore_errors=True)
    destination.mkdir(parents=True)
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            target = (destination / info.filename).resolve()
            if not target.is_relative_to(destination.resolve()):
                raise ValueError(f'Unexpected path in the archive: {info.filename}')
            zf.extract(info, destination)
            # zipfile drops the file modes, which the tools' zip keeps: restore the executable bit.
            mode = info.external_attr >> 16
            if system != 'win32' and mode and not info.is_dir():
                target.chmod(stat.S_IMODE(mode) | stat.S_IRUSR | stat.S_IWUSR)

    entries = [entry for entry in destination.iterdir() if not entry.name.startswith('.')]
    if system == 'darwin':
        app = next((entry for entry in entries if entry.suffix == '.app' and entry.is_dir()), None)
        if app is None:
            raise ValueError('No installer (.app) in the archive')
        for executable in (app / 'Contents' / 'MacOS').iterdir():
            executable.chmod(executable.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return app
    if system == 'win32':
        exe = next((entry for entry in entries if entry.suffix.lower() == '.exe' and entry.is_file()), None)
        if exe is None:
            raise ValueError('No installer (.exe) in the archive')
        return exe
    files = [entry for entry in entries if entry.is_file()]
    if len(files) != 1:
        raise ValueError('No installer in the archive')
    files[0].chmod(files[0].stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return files[0]


def installer_environment(environ: dict, bundle_dir: Optional[str]) -> dict:
    """`environ` without what the frozen app set for itself, for the installer, which has its
    own Qt: the Qt and QML search paths, PyInstaller's variables and, from the library paths, the
    app's own folder (PyInstaller keeps the user's LD_LIBRARY_PATH as LD_LIBRARY_PATH_ORIG)."""
    env = {key: value for key, value in environ.items() if not key.startswith(('QT_', 'QML', '_PYI', '_MEI'))}
    for name in ('LD_LIBRARY_PATH', 'DYLD_LIBRARY_PATH', 'DYLD_FRAMEWORK_PATH'):
        original = env.pop(f'{name}_ORIG', None)
        if original is not None:
            env[name] = original
        elif bundle_dir and name in env:
            kept = [part for part in env[name].split(os.pathsep) if part and not part.startswith(bundle_dir)]
            if kept:
                env[name] = os.pathsep.join(kept)
            else:
                del env[name]
    if bundle_dir and 'PATH' in env:
        env['PATH'] = os.pathsep.join(part for part in env['PATH'].split(os.pathsep) if not part.startswith(bundle_dir))
    return env


def launch_installer(installer: Path, system: Optional[str] = None) -> None:
    """Start the installer on its own, to outlive the app, which is quitting."""
    system = system or sys.platform
    env = installer_environment(dict(os.environ), getattr(sys, '_MEIPASS', None))
    if system == 'win32':
        # ShellExecute, not CreateProcess: the installer asks for elevation (UAC) to write to
        # Program Files, which CreateProcess refuses. It inherits this process's environment and
        # DLL directory, which PyInstaller pointed at the app's own folder.
        os.environ.clear()
        os.environ.update(env)
        if getattr(sys, 'frozen', False):
            import ctypes

            ctypes.windll.kernel32.SetDllDirectoryW(None)
        os.startfile(str(installer))  # noqa: S606
    elif system == 'darwin':
        subprocess.Popen(['open', '-n', str(installer)], env=env, start_new_session=True)  # noqa: S603,S607
    else:
        subprocess.Popen([str(installer)], cwd=str(installer.parent), env=env, start_new_session=True)  # noqa: S603
