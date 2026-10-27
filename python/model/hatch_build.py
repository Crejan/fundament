"""The model's build hook: no wheel or sdist leaves without the built role catalogue.

`catalogue/roles.yml` is untracked and built by `make catalogue/roles` from the roles'
argument specs, which live outside this package (`collections/`); a build that ran
without it would ship a package that loads no site. An editable install is exempt: the
loader generates the catalogue from a source checkout itself.
"""

from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

ROLES = Path("src") / "fundament_model" / "catalogue" / "roles.yml"


class RolesCatalogueHook(BuildHookInterface):
    PLUGIN_NAME = "custom"

    def initialize(self, version: str, build_data: dict) -> None:
        if version == "editable":
            return
        if not (Path(self.root) / ROLES).is_file():
            raise RuntimeError(
                f"{ROLES} is missing: run `make catalogue/roles` in the repository before "
                "building fundament-model (`make wheels` does both)")
