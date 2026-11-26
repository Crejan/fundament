"""The CLI's build hook: the wheel carries the product's hand-written docs.

`fundament doc` copies them into every site's tree, so a site with the installed release
reads the pages of its own release. Taken from the repository beside the package: `doc/`
without `generated/` (untracked, `make docs` builds it, and `fundament doc` generates its
own reference), and `model/README.md`, which the pages link. They land under
`fundament_cli/product/` in the checkout's layout, where `release.doc_root()` finds them.
force-include, as for the collections in pyproject.toml; a directory there would take
`generated/` along, so the files are listed here.
"""

from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

TARGET = "fundament_cli/product"
GENERATED = "generated"
README = Path("model", "README.md")


class ProductDocsHook(BuildHookInterface):
    PLUGIN_NAME = "custom"

    def initialize(self, version: str, build_data: dict) -> None:
        if version == "editable":
            return
        checkout = Path(self.root).resolve().parents[1]
        doc = checkout / "doc"
        if not doc.is_dir() or not (checkout / README).is_file():
            raise RuntimeError(f"no product docs at {doc} and {checkout / README}: build "
                               "fundament-cli from the repository (`make wheels`)")
        forced = build_data.setdefault("force_include", {})
        for path in sorted(doc.rglob("*.md")):
            rel = path.relative_to(checkout)
            if rel.parts[1] != GENERATED:
                forced[str(path)] = f"{TARGET}/{rel.as_posix()}"
        forced[str(checkout / README)] = f"{TARGET}/{README.as_posix()}"
