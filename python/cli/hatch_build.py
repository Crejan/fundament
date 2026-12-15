"""The CLI's build hook: the wheel carries the product's hand-written docs and the commit it
was built from.

`fundament doc` copies the docs into every site's tree, so a site with the installed release
reads the pages of its own release. Taken from the repository beside the package: `doc/`
without `generated/` (untracked, `make docs` builds it, and `fundament doc` generates its
own reference), and `model/README.md`, which the pages link. They land under
`fundament_cli/product/` in the checkout's layout, where `release.doc_root()` finds them.
force-include, as for the collections in pyproject.toml; a directory there would take
`generated/` along, so the files are listed here.

The commit is the checkout's HEAD and whether its tree held changes git does not have
(`git status`, untracked files included): `fundament_cli/build-info.json`, generated into a
temporary directory for the build and never tracked, which `release.build_commit()` reads.
"""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

TARGET = "fundament_cli/product"
GENERATED = "generated"
README = Path("model", "README.md")
BUILD_INFO = "fundament_cli/build-info.json"


def _git(checkout: Path, *args: str, optional: bool = False) -> str:
    try:
        done = subprocess.run(["git", "--no-optional-locks", "-C", str(checkout), *args],
                              capture_output=True, text=True, check=not optional)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(f"git cannot name the commit of {checkout}: {exc}; build "
                           "fundament-cli from a git checkout (`make wheels`)") from None
    return done.stdout if done.returncode == 0 else ""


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
        tag = _git(checkout, "rev-parse", "--verify", "--quiet",
                   f"refs/tags/v{self.metadata.version}^{{commit}}", optional=True).strip()
        info = {"commit": _git(checkout, "rev-parse", "--verify", "HEAD").strip(),
                "dirty": bool(_git(checkout, "status", "--porcelain").strip()),
                "tag_commit": tag or None}
        self._scratch = Path(tempfile.mkdtemp(prefix="fundament-build-info-"))
        written = self._scratch / "build-info.json"
        written.write_text(json.dumps(info, sort_keys=True) + "\n", encoding="utf-8")
        forced[str(written)] = BUILD_INFO

    def finalize(self, version: str, build_data: dict, artifact_path: str) -> None:
        if scratch := getattr(self, "_scratch", None):
            shutil.rmtree(scratch, ignore_errors=True)
