"""Builds the user documentation into docs/site and checks it, as the documentation workflow does.

    pip install -e ".[docs]"
    python tools/build_docs.py

1. `mkdocs build --strict`: a warning, such as a broken link or #anchor, fails the build.
2. Writes docs/site/.nojekyll. Without it, GitHub Pages drops the folders whose name starts
   with '_', such as tutorials/_images with all the screenshots.
3. Checks that every "Read more" link of the app's tutorials (src/easyreflectometry_app/
   Tutorials/*.json) exists on the built site: the page, and an element with the #anchor id.
   Released apps open these links, so they must keep working.

To preview the site while editing, run `mkdocs serve -f docs/mkdocs.yml` instead.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MKDOCS_CONFIG = ROOT / 'docs' / 'mkdocs.yml'
SITE_DIR = ROOT / 'docs' / 'site'
TUTORIALS_DIR = ROOT / 'src' / 'easyreflectometry_app' / 'Tutorials'


def broken_read_more_links(site_dir: Path = SITE_DIR, tutorials_dir: Path = TUTORIALS_DIR) -> list[str]:
    """The `more` links of the tutorials that the built site does not serve."""
    broken = []
    for path in sorted(tutorials_dir.glob('*.json')):
        tutorial = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(tutorial, dict):  # index.json, the list of tutorial ids
            continue
        for step in tutorial['steps']:
            page, _, anchor = step['more'].partition('#')
            html = site_dir / page
            if not html.is_file() or (anchor and not re.search(f'id="{re.escape(anchor)}"', html.read_text(encoding='utf-8'))):
                broken.append(f'{path.name}, step "{step["id"]}": {step["more"]}')
    return broken


def main() -> int:
    build = subprocess.run([sys.executable, '-m', 'mkdocs', 'build', '--strict', '-f', str(MKDOCS_CONFIG)])  # noqa: S603
    if build.returncode:
        return build.returncode
    (SITE_DIR / '.nojekyll').touch()
    broken = broken_read_more_links()
    if broken:
        print('Read more links that the site does not serve:', *broken, sep='\n  ', file=sys.stderr)
        return 1
    print(f'Documentation built in {SITE_DIR}; all Read more links resolve.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
