"""A site role whose secret lies beyond its host's own scope, written into a copy of the
second fixture site: the shape the first real converge failed on (fix-7). Shared by the model
tests and the inventory plugin's parse test."""

from __future__ import annotations

import shutil
from pathlib import Path

import yaml

SITES = Path(__file__).resolve().parent / "model" / "fixtures" / "sites"
ROLE = Path("collections/ansible_collections/example/site/roles")
SAMBA = "example.site.samba"


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text, f"{old!r} not in {path}"
    path.write_text(text.replace(old, new))


def resolver_row(root: Path, role: str, bind: str) -> None:
    """A profile `resolver` with one row, on a class of the second site's store."""
    _replace(root / "catalogue/profiles.yml", "profiles:\n  desk:",
             f"profiles:\n  resolver:\n    - {{role: {role}, phase: service, {bind}}}\n  desk:")
    with (root / "catalogue/classes.yml").open("a") as handle:
        handle.write("resolver:\n  description: The house resolver.\n  kinds: [container]\n"
                     "  implies: [managed]\n  profiles: [resolver]\n")
    _replace(root / "hosts/store.yml", "classes: [file-server]",
             "classes: [file-server, resolver]")


def samba_role(root: Path, target: str, bind: str = "bind: [site_persons]") -> None:
    """`example.site.samba` on the store, its `samba_passwords` option taking `target`."""
    meta = root / ROLE / "samba" / "meta"
    meta.mkdir(parents=True, exist_ok=True)
    (meta / "argument_specs.yml").write_text(yaml.safe_dump({"argument_specs": {"main": {
        "short_description": "x", "options": {
            "samba_persons": {"type": "dict", "required": True},
            "samba_passwords": {"type": "dict", "required": True}}}}}))
    (meta / "fundament.yml").write_text(yaml.safe_dump({"bound": ["samba_persons"],
                                                        "secrets": {"samba_passwords": target}}))
    resolver_row(root, SAMBA, bind)


def persons_secret_site(dst: Path) -> Path:
    """The second site with a site role taking one password per person (`persons:`)."""
    shutil.copytree(SITES / "example-two", dst)
    samba_role(dst, "persons:smb-password/smbfiles")
    return dst
