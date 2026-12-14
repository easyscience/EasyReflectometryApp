"""The version is set in one place, pyproject.toml; everything else reads it from there."""

import re
import sys
from pathlib import Path

import pytest
import toml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))

import bump_version  # noqa: E402

PYPROJECT = toml.load(ROOT / 'pyproject.toml')
VERSION = PYPROJECT['project']['version']

# Files that may name the current version: where it is set, and the release notes.
SETS_THE_VERSION = {'pyproject.toml', 'CHANGELOG.md'}
SCANNED = ['*.md', 'src/**/*.py', 'src/**/*.qml', 'src/**/*.json', 'docs/docs/**/*.md', 'docs/mkdocs.yml', '.github/**/*.yml']


def test_the_changelogs_latest_release_is_the_one_in_pyproject():
    # The Home page shows the release date from pyproject.toml; it once kept the previous one's.
    changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
    latest = re.search(r'^# Version (\S+) \((.+)\)', changelog, re.MULTILINE)
    assert latest.groups() == (VERSION, PYPROJECT['release']['release_date'])


def test_the_package_version_is_read_from_pyproject():
    from easyreflectometry_app.__version__ import __version__

    assert __version__ == VERSION


def test_no_other_file_names_the_version():
    # A copy is one more file to edit for a release, and the one forgotten shows an old version.
    # The documentation writes {{ app_version }} (docs/hooks/app_version.py).
    copies = sorted(
        str(path.relative_to(ROOT))
        for pattern in SCANNED
        for path in ROOT.glob(pattern)
        if path.is_file()
        and path.name not in SETS_THE_VERSION
        and re.search(rf'(?<![\d.]){re.escape(VERSION)}(?![\d])', path.read_text(encoding='utf-8', errors='ignore'))
    )
    assert copies == []


def test_bump_sets_the_version_and_dates_the_unreleased_notes(tmp_path):
    (tmp_path / 'pyproject.toml').write_bytes(
        b"[project]\r\nname = 'app'\r\nversion = '1.8.0'\r\n\r\n[release]\r\nrelease_date = '10 Dec 2026'\r\n\r\n"
        b"[tool.x]\r\nversion = '4.7.0'\r\n"
    )
    (tmp_path / 'CHANGELOG.md').write_bytes(b'# Unreleased\r\n\r\n- New.\r\n\r\n# Version 1.8.0 (10 Dec 2026)\r\n')

    bump_version.bump(tmp_path, '1.9.0', '12 Dec 2026')

    assert (tmp_path / 'pyproject.toml').read_bytes() == (
        b"[project]\r\nname = 'app'\r\nversion = '1.9.0'\r\n\r\n[release]\r\nrelease_date = '12 Dec 2026'\r\n\r\n"
        b"[tool.x]\r\nversion = '4.7.0'\r\n"
    )
    assert (tmp_path / 'CHANGELOG.md').read_bytes() == (
        b'# Version 1.9.0 (12 Dec 2026)\r\n\r\n- New.\r\n\r\n# Version 1.8.0 (10 Dec 2026)\r\n'
    )


def test_bump_refuses_without_release_notes_or_with_a_bad_version(tmp_path):
    (tmp_path / 'pyproject.toml').write_text("[project]\nversion = '1.8.0'\n[release]\nrelease_date = 'x'\n")
    (tmp_path / 'CHANGELOG.md').write_text('# Version 1.8.0 (10 Dec 2026)\n')

    with pytest.raises(ValueError, match='Unreleased'):
        bump_version.bump(tmp_path, '1.9.0', '12 Dec 2026')
    with pytest.raises(ValueError, match='not a version'):
        bump_version.bump(tmp_path, 'v1.9', '12 Dec 2026')
    assert "version = '1.8.0'" in (tmp_path / 'pyproject.toml').read_text()


def test_release_dates_are_written_as_in_the_changelog():
    import datetime

    assert bump_version.release_date(datetime.date(2026, 12, 2)) == '2 Dec 2026'
