from pathlib import Path

import toml
from PySide6.QtCore import Property
from PySide6.QtCore import QObject

# The repository root from a source checkout (above src/), the bundle root in the installer
PATH_PYPROJECT = next(folder / 'pyproject.toml' for folder in Path(__file__).parents if (folder / 'pyproject.toml').is_file())
PYPROJECT = toml.load(PATH_PYPROJECT)


class Home(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)

    @Property('QVariantMap', constant=True)
    def version(self) -> dict[str, str]:
        return {
            'number': PYPROJECT['project']['version'],
            'date': PYPROJECT['release']['release_date'],
        }

    @Property('QVariantMap', constant=True)
    def urls(self) -> dict[str, str]:
        return {
            'homepage': PYPROJECT['project']['urls']['homepage'],
            'issues': PYPROJECT['project']['urls']['issues'],
            'license': PYPROJECT['project']['urls']['license'],
            'documentation': PYPROJECT['project']['urls']['documentation'],
            'dependencies': PYPROJECT['project']['urls']['dependencies'],
        }
