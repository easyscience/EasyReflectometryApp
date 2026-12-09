"""Writes the app's interactive tutorials from the documentation.

    python tools/make_tutorials.py

Reads the tutorial blocks of every page in the `nav` of docs/mkdocs.yml, in that order, and writes
src/easyreflectometry_app/Tutorials/index.json (the tutorial ids in display order) and one
<id>.json per tutorial, and copies the data files they load from examples/datasets to
src/easyreflectometry_app/Tutorials/data. The output is committed; tests/integration/test_tutorials.py fails when it is
out of date with the Markdown.
"""

import json
import shutil
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from tutorial_steps import parse_page  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MKDOCS_CONFIG = ROOT / 'docs' / 'mkdocs.yml'
DOCS_DIR = ROOT / 'docs' / 'docs'
DATASETS_DIR = ROOT / 'examples' / 'datasets'
OUTPUT_DIR = ROOT / 'src' / 'easyreflectometry_app' / 'Tutorials'
DATA_DIR = OUTPUT_DIR / 'data'
FORMAT = 1


class _AnyTagLoader(yaml.SafeLoader):
    """A safe loader that also reads MkDocs tags (!ENV, !!python/name:...), as None."""


_AnyTagLoader.add_multi_constructor('', lambda loader, tag, node: None)


def documentation_pages(config: Path = MKDOCS_CONFIG) -> list[str]:
    """The pages of the site's `nav`, depth first, without the '.md' suffix."""

    def pages(entries: list) -> list[str]:
        found = []
        for entry in entries:
            # An entry is 'page.md', {title: 'page.md'} or {title: [entries]}
            value = next(iter(entry.values())) if isinstance(entry, dict) else entry
            if isinstance(value, list):
                found += pages(value)
            elif value.endswith('.md'):
                found.append(value[: -len('.md')])
        return found

    with config.open(encoding='utf-8') as file:
        return pages(yaml.load(file, Loader=_AnyTagLoader)['nav'])  # noqa: S506 (a SafeLoader)


def build(docs_dir: Path = DOCS_DIR) -> dict[str, object]:
    """File name -> content of every file the generator writes."""
    files = {}
    ids = []
    for doc_name in documentation_pages():
        source = docs_dir / f'{doc_name}.md'
        tutorial = parse_page(source.read_text(encoding='utf-8'), doc_name, source=str(source))
        if tutorial is None:
            continue
        if tutorial['id'] in ids:
            raise ValueError(f'{source}: tutorial id "{tutorial["id"]}" is used twice')
        ids.append(tutorial['id'])
        missing = [name for name in tutorial['data'] if not (DATASETS_DIR / name).is_file()]
        if missing:
            raise ValueError(f'{source}: data files not in {DATASETS_DIR}: {", ".join(missing)}')
        files[f'{tutorial["id"]}.json'] = {'format': FORMAT, 'doc': doc_name, **tutorial}
    files['index.json'] = ids
    return files


def data_files(files: dict[str, object]) -> dict[str, str]:
    """The data files the tutorials load: the name they are shipped under (a step loads
    `{data}/<name>`) -> their path in examples/datasets, which may be in a subfolder."""
    shipped = {}
    for path in (path for content in files.values() if isinstance(content, dict) for path in content['data']):
        name = Path(path).name
        if shipped.setdefault(name, path) != path:
            raise ValueError(f'two data files are both shipped as {name}: {shipped[name]} and {path}')
    return shipped


def serialize(content: object) -> str:
    return json.dumps(content, indent=2, ensure_ascii=False) + '\n'


def main() -> None:
    files = build()
    OUTPUT_DIR.mkdir(exist_ok=True)
    for stale in set(path.name for path in OUTPUT_DIR.glob('*.json')) - set(files):
        (OUTPUT_DIR / stale).unlink()
    for name, content in files.items():
        (OUTPUT_DIR / name).write_text(serialize(content), encoding='utf-8')
        print(f'Wrote {OUTPUT_DIR / name}')
    needed = data_files(files)
    DATA_DIR.mkdir(exist_ok=True)
    for stale in set(path.name for path in DATA_DIR.iterdir()) - set(needed):
        (DATA_DIR / stale).unlink()
    for name, source in sorted(needed.items()):
        shutil.copyfile(DATASETS_DIR / source, DATA_DIR / name)
        print(f'Copied {DATA_DIR / name}')


if __name__ == '__main__':
    main()
