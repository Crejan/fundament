#!/usr/bin/env python3
"""Build `fundament doc` trees with zensical, strict, and read the pages it wrote (`make
docs/build`, part of `make docs/check`).

    docs_build.py TREE...   each TREE a `fundament doc --out` directory

`zensical build --strict` aborts on its first class of fault: a warning, which is an anchor no
heading of the target carries or a link to no page. Then every built page's content is read for
an element Markdown never writes: a placeholder like `<name>` that HTML took for a tag and hid,
or a code span wrapped so that a line starts with a block tag (`<address>`), after which the
rest of the section renders as raw Markdown. Exit 1 with the page and the element, 2 when
zensical is not on PATH (the dev environment carries it: `make sync`).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

# What Python-Markdown and the extensions zensical enables write into a page's content.
MARKDOWN = frozenset("""a abbr article blockquote br code dd del details div dl dt em h1 h2 h3
h4 h5 h6 hr img input ins kbd label li mark ol p pre span strong sub summary sup table tbody td
th thead tr ul""".split())
CONTENT = '<article class="md-content__inner'


class Foreign(HTMLParser):
    """The elements of a page's article that Markdown does not write."""

    def __init__(self) -> None:
        super().__init__()
        self.inside = 0
        self.found: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "article":
            self.inside += 1
        elif self.inside and tag not in MARKDOWN:
            self.found.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag == "article" and self.inside:
            self.inside -= 1


def foreign(site: Path) -> list[str]:
    out = []
    for page in sorted(site.rglob("*.html")):
        text = page.read_text()
        if CONTENT not in text:
            continue
        parser = Foreign()
        parser.feed(text)
        if parser.found:
            out.append(f"{page.relative_to(site)}: <{'>, <'.join(sorted(set(parser.found)))}>")
    return out


def main(argv: list[str]) -> int:
    zensical = shutil.which("zensical")
    if zensical is None:
        print("docs_build: zensical is not on PATH; make sync installs it", file=sys.stderr)
        return 2
    failed = False
    for tree in map(Path, argv):
        done = subprocess.run([zensical, "build", "--clean", "--strict", "-f", "zensical.toml"],
                              cwd=tree, check=False)
        if done.returncode != 0:
            print(f"docs_build: {tree}: zensical warned (above)", file=sys.stderr)
            failed = True
            continue
        for line in foreign(tree / "site"):
            print(f"docs_build: {tree}: {line}: a placeholder or a raw HTML block; escape it "
                  "or keep it in one line of a code span", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
