"""The app's version, read from pyproject.toml: the one place it is set (see tools/bump_version.py)."""

from importlib import metadata
from pathlib import Path

import toml


def _version() -> str:
    # pyproject.toml is in the repository root from a source checkout (above src/) and in the
    # bundle root in the installer; an installed wheel has the package metadata instead.
    for folder in Path(__file__).parents:
        if (folder / 'pyproject.toml').is_file():
            return toml.load(folder / 'pyproject.toml')['project']['version']
    return metadata.version('easyreflectometry_app')


__version__ = _version()
