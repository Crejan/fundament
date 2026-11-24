"""A person's approval keys against every other key the site holds, and what the issuer of
approval certificates certifies."""

from __future__ import annotations

from typing import Any

from fundament_secrets.generators import ssh_line, ssh_public_key

from .entities import Site
from .people import active_accounts, persons

# The purposes the issuer certifies, each under the principal `<login>:<purpose>`.
CERTIFIED = ("confirmed", "automatic")


def _same(line: str) -> str | None:
    """A key's type and blob, what two lines of one key share; None for a line that is no
    loadable key (it equals no approval key, which load checked)."""
    key = ssh_public_key(line)
    return ssh_line(key) if key is not None else None


def _held(site: Site) -> list[tuple[str, str]]:
    """Every key line the site holds that is not an approval key, with its owner."""
    out = [(f"person {p.login}'s login key", k) for p in site.persons.values()
           for k in p.keys]
    out += [(f"account {a.name}'s pubkey", a.pubkey) for a in active_accounts(site).values()
            if a.pubkey]
    out += [("the automation key", site.automation_public)] if site.automation_public else []
    out += [("the site's SSH CA", site.ssh_ca_public)] if site.ssh_ca_public else []
    for what, halves in (("account {}'s key", site.account_public),
                         ("estate {}'s node key", site.node_keys),
                         ("host {}'s config push key", site.config_push_keys),
                         ("host {}'s cluster key", site.cluster_keys),
                         ("host {}'s SSH host key", site.host_key_public),
                         ("host {}'s carrier key", site.carrier_keys)):
        out += [(what.format(name), line) for name, line in sorted(halves.items())]
    return out


def check_approval_keys(site: Site) -> list[str]:
    """No approval key is another person's approval key, a login key of any person, an
    account's pubkey or a public half the site holds; disabled persons count."""
    held: dict[str, str] = {}
    for owner, line in _held(site):
        if (same := _same(line)) is not None:
            held.setdefault(same, owner)
    problems: list[str] = []
    for login in sorted(site.persons):
        for purpose, row in site.persons[login].approval_keys.items():
            same = _same(row.key)
            mine = f"person {login}'s approval key {purpose}"
            if same is not None and (other := held.setdefault(same, mine)) != mine:
                problems.append(f"person {login} approval_keys {purpose}: the same key as "
                                f"{other}; an approval key is no other key")
    return problems


def approval_principals(login: str) -> tuple[str, ...]:
    """The names a person's approval certificates carry, one per certificate."""
    assert ":" not in login, login  # _check.LOGIN holds no colon
    return tuple(f"{login}:{purpose}" for purpose in CERTIFIED)


def approval_signers(site: Site) -> list[dict[str, Any]]:
    """What the issuer certifies: per enabled person with approval keys, by login, the
    login and its certified keys by purpose."""
    return [{"login": p.login, "keys": {purpose: p.approval_keys[purpose].key
                                        for purpose in CERTIFIED}}
            for p in sorted(persons(site), key=lambda p: p.login) if p.approval_keys]
