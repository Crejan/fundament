"""The targeted distributions' static system logins and groups (`catalogue/
system-accounts.yml`), product data a site's names may not take."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from importlib import resources

from ._check import LOGIN, Check
from .errors import ModelError
from .yamlio import read_yaml

FILE = "system-accounts.yml"


@dataclass(frozen=True)
class SystemAccounts:
    logins: frozenset[str]
    groups: frozenset[str]
    prefixes: tuple[str, ...]  # a package's system users and groups (systemd-*, _*)
    product: frozenset[str]  # users the product's roles create by a fixed name
    product_groups: frozenset[str]  # groups the product's roles create by a fixed name

    def login(self, name: str) -> bool:
        """A user of that name exists on the hosts, or its private group would clash."""
        return name in self.logins or name in self.groups or name.startswith(self.prefixes)

    def group(self, name: str) -> bool:
        return name in self.groups or name.startswith(self.prefixes)


@cache
def system_accounts() -> SystemAccounts:
    """The product's list; read from the package's catalogue only, never a site's."""
    c = Check()
    where = f"catalogue/{FILE}"
    data = read_yaml(resources.files(__package__) / "catalogue" / FILE)
    if not c.mapping(data, where, ("logins", "groups", "prefixes", "product", "product_groups")):
        raise ModelError(c.problems)
    out = SystemAccounts(frozenset(c.names(data, "logins", where, pattern=LOGIN)),
                         frozenset(c.names(data, "groups", where, pattern=LOGIN)),
                         c.names(data, "prefixes", where),
                         frozenset(c.names(data, "product", where, pattern=LOGIN)),
                         frozenset(c.names(data, "product_groups", where, pattern=LOGIN)))
    if c.problems:
        raise ModelError(c.problems)
    return out
