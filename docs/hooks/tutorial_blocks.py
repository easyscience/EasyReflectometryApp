"""MkDocs hook: renders the interactive tutorial blocks on the website.

```{tutorial}``` becomes a tip that the page can be followed in the app, and each
```{tutorial-step}``` a numbered `tutorial-step` admonition (styled in extra.css) with its title
and body; the option lines are not shown.

The blocks are read with tools/tutorial_steps.py, the parser the app's generator uses, so the
website and the app read them the same way. A malformed block fails the build, with the file and
line in the message.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))

from tutorial_steps import TutorialFormatError  # noqa: E402
from tutorial_steps import parse_page  # noqa: E402
from tutorial_steps import read_blocks  # noqa: E402


def render(markdown: str, doc_name: str, source: str = '<text>') -> str:
    """The page with its tutorial blocks replaced by admonitions."""
    if parse_page(markdown, doc_name, source) is None:  # checks the blocks; None: no tutorial
        return markdown
    lines = markdown.splitlines()
    step = 0
    rendered = []
    previous_end = 0
    for block in read_blocks(markdown, source):
        if block['kind'] == 'tutorial':
            box = _admonition(
                'tip',
                'Follow this tutorial in the app',
                f'This tutorial, “{block["title"]}”, can be followed step by step in the app: '
                'Home › Tutorials. The steps below are the ones the app shows.',
            )
        else:
            step += 1
            box = _admonition('tutorial-step', f'Step {step}: {block["title"]}', block['body'])
        rendered += lines[previous_end : block['line'] - 1] + box
        previous_end = block['end']
    rendered += lines[previous_end:]
    return '\n'.join(rendered) + '\n'


def _admonition(kind: str, title: str, body: str) -> list[str]:
    return [f'!!! {kind} "{title}"', ''] + [f'    {line}' if line.strip() else '' for line in body.splitlines()]


def on_page_markdown(markdown, page, config, files):
    # Imported here, so that the tests can use render() without MkDocs installed
    from mkdocs.exceptions import PluginError

    try:
        return render(markdown, page.file.src_uri[: -len('.md')], page.file.abs_src_path)
    except TutorialFormatError as error:
        raise PluginError(str(error)) from None
