"""MkDocs hook: writes the app's version wherever a page says `{{ app_version }}`.

The version is read from pyproject.toml, the one place it is set (see tools/bump_version.py),
so the download links and the tutorial name the current release without being edited.
"""

import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[2] / 'pyproject.toml'
PLACEHOLDER = '{{ app_version }}'


def app_version() -> str:
    with open(PYPROJECT, 'rb') as file:
        return tomllib.load(file)['project']['version']


def on_page_markdown(markdown, page, config, files):
    if PLACEHOLDER not in markdown:
        return markdown
    return markdown.replace(PLACEHOLDER, app_version())
