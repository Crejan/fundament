"""The model's build hook: no wheel or sdist leaves without a role catalogue that is the
build of the roles it describes.

`catalogue/roles.yml` is untracked and built by `make catalogue/roles` from the roles'
argument specs, which live outside this package (`collections/`). An installed package
reads only that file, so a build refuses it missing, unparsable, or, where the repository's
`collections/` is beside the package, different from a regeneration from it (an argument
spec edited without a rebuild). A build from an sdist has no `collections/` and checks the
parse only: the sdist was checked when it was built. An editable install is exempt: in a
checkout the loader generates the catalogue from `collections/` and never reads the file.
"""

from pathlib import Path

import yaml
from hatchling.builders.hooks.plugin.interface import BuildHookInterface

ROLES = Path("src") / "fundament_model" / "catalogue" / "roles.yml"
MAKE = "run `make catalogue/roles` in the repository before building fundament-model " \
       "(`make wheels` does both)"


class RolesCatalogueHook(BuildHookInterface):
    PLUGIN_NAME = "custom"

    def initialize(self, version: str, build_data: dict) -> None:
        if version == "editable":
            return
        root = Path(self.root)
        path = root / ROLES
        if not path.is_file():
            raise RuntimeError(f"{ROLES} is missing: {MAKE}")
        text = path.read_text()
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise RuntimeError(f"{ROLES} does not parse ({exc}): {MAKE}") from None
        if not isinstance(data, dict):
            raise RuntimeError(f"{ROLES} is not a mapping of role to declaration: {MAKE}")
        collections = root.parent.parent / "collections"
        if not (collections / "ansible_collections").is_dir():
            return
        try:
            # The dev environment's own package (the build runs without isolation there).
            from fundament_model.rolespecs import collect, render
        except ImportError:
            raise RuntimeError(
                f"{ROLES} cannot be compared with {collections}: build without isolation "
                "from the dev environment (`make wheels`)") from None
        if render(collect(collections)) != text:
            raise RuntimeError(f"{ROLES} differs from a build of {collections}: {MAKE}")
