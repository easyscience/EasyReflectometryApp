"""Set the app's version for a release: the one command a version bump needs.

    python tools/bump_version.py 1.9.0                    # released today
    python tools/bump_version.py 1.9.0 --date "12 Dec 2026"

The version and release date are set in pyproject.toml, which everything else reads: the app
(Home page, splash screen, summary report, `easyreflectometry_app.__version__`), the installer
scripts in tools/Scripts, and the documentation (`{{ app_version }}`, see docs/hooks/app_version.py).
The CHANGELOG's `# Unreleased` heading becomes `# Version 1.9.0 (12 Dec 2026)`.

tests/unit/test_version.py checks that the two agree and that no other file names the version.
"""

import argparse
import datetime
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_PATTERN = re.compile(r'^\d+\.\d+\.\d+$')
UNRELEASED_HEADING = re.compile(r'^# Unreleased[ \t]*(?=\r?$)', re.MULTILINE)  # CRLF files too


def release_date(day: datetime.date) -> str:
    """`day` as the CHANGELOG and the Home page write it: 12 Dec 2026."""
    return f'{day.day} {day:%b %Y}'


def _replace_once(text: str, pattern: str, replacement: str, what: str) -> str:
    new_text, count = re.subn(pattern, replacement, text, count=1, flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f'pyproject.toml: no {what} to set')
    return new_text


def bump(root: Path, version: str, date: str) -> None:
    """Set `version` and `date` in root/pyproject.toml and date the CHANGELOG's unreleased notes."""
    if not VERSION_PATTERN.match(version):
        raise ValueError(f'{version!r} is not a version like 1.9.0')
    pyproject_path = root / 'pyproject.toml'
    changelog_path = root / 'CHANGELOG.md'
    # Bytes in, bytes out: the files keep their line endings.
    pyproject = pyproject_path.read_bytes().decode('utf-8')
    changelog = changelog_path.read_bytes().decode('utf-8')

    if not UNRELEASED_HEADING.search(changelog):
        raise ValueError('CHANGELOG.md has no "# Unreleased" heading: write the release notes under one first')
    # The first `version =` of the file is [project]'s; the later ones are tool versions.
    pyproject = _replace_once(pyproject, r"(?<=^version = ')[^']*(?=')", version, '[project] version')
    pyproject = _replace_once(pyproject, r"(?<=^release_date = ')[^']*(?=')", date, '[release] release_date')
    changelog = UNRELEASED_HEADING.sub(f'# Version {version} ({date})', changelog, count=1)

    pyproject_path.write_bytes(pyproject.encode('utf-8'))
    changelog_path.write_bytes(changelog.encode('utf-8'))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('version', help='the new version, e.g. 1.9.0')
    parser.add_argument('--date', help='the release date, e.g. "12 Dec 2026" (default: today)')
    arguments = parser.parse_args(argv)
    date = arguments.date or release_date(datetime.date.today())
    try:
        bump(ROOT, arguments.version, date)
    except ValueError as error:
        print(f'error: {error}', file=sys.stderr)
        return 1
    print(f'Version {arguments.version} ({date}) set in pyproject.toml and CHANGELOG.md')
    return 0


if __name__ == '__main__':
    sys.exit(main())
