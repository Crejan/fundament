"""Artifacts a converge fetches with no checksum to hold them against: a finding each, listed
only. A missing checksum loads and the converge warns at the task that fetches; a wrong one
always stops. What the product pins itself (a digest in the repository, default or role table)
is never optional and is no finding.

Two sources: the site's image rows (`virt.yml`) that name a URL and no `sha256`, and the roles
whose digest a site states beside a version or URL of its own. A role pins the one version or
URL its default names, so only a site that states another one needs its own digest.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .entities import Site

Options = dict[str, Any]  # a role's options by name: what the host resolves, or the role's defaults


@dataclass(frozen=True)
class Unchecked:
    role: str  # the role's FQCN
    artifact: str  # what is fetched, for the line
    option: str  # the option that states the digest
    # Whether the host fetches with no digest the product or the site holds; the product pins
    # the one version or URL the role's own default names.
    missing: Callable[[Options, Options], bool]


# The digest sits beside the version or URL a site states; the role pins the default's.
TABLE = (
    Unchecked("fundament.edge.zulip", "the chat server's installer", "zulip_installer_sha256",
              lambda v, d: not v["zulip_installer_sha256"]
              and v["zulip_version"] != d["zulip_version"]),
    Unchecked("fundament.workstation.dcv_server", "the remote desktop bundle",
              "dcv_server_package_sha256",
              lambda v, d: not v["dcv_server_package_sha256"]
              and bool(v["dcv_server_package_url"])),
    Unchecked("fundament.workstation.nvidia_desktop", "the GPU driver's installer",
              "nvidia_desktop_driver_sha256",
              lambda v, d: not v["nvidia_desktop_driver_sha256"]
              and (bool(v["nvidia_desktop_driver_url"])
                   or v["nvidia_desktop_driver_version"] != d["nvidia_desktop_driver_version"])),
    Unchecked("fundament.network.opnsense_bootstrap", "the appliance's bootstrap script",
              "opnsense_bootstrap_sha256",
              lambda v, d: not v["opnsense_bootstrap_sha256"]
              and v["opnsense_bootstrap_url"] != d["opnsense_bootstrap_url"]),
    Unchecked("fundament.observability.diag", "the diagnostics package", "diag_wheel_sha256",
              lambda v, d: not v["diag_wheel_sha256"] and bool(v["diag_wheel"])),
    Unchecked("fundament.network.mesh_peer", "the mesh vendor's repository key",
              "mesh_peer_key_sha256", lambda v, d: not v["mesh_peer_key_sha256"]),
    Unchecked("fundament.identity.step_ca", "the CA vendor's repository key",
              "step_ca_apt_key_sha256", lambda v, d: not v["step_ca_apt_key_sha256"]),
)


def unchecked_fetches(site: Site) -> list[str]:
    """One line per image row fetched by URL with no `sha256`, and per host and artifact of
    `TABLE` whose digest a site leaves out where the product holds none."""
    from .profile_table import level_values  # profile_table imports the bindings

    out = [f"image {image.name} (virt.yml): fetched from {image.source} without a checksum; a "
           "missing one loads and the converge warns, a wrong one stops: state `sha256` "
           "beside `source`, the digest the vendor publishes"
           for image in sorted(site.virt.images.values(), key=lambda i: i.name)
           if image.kind != "incus-image" and "://" in image.source and not image.sha256]
    for host in sorted(site.hosts):
        values = level_values(site, host)[0]
        for row in TABLE:
            if f"{row.role}.{row.option}" not in values:
                continue
            params = site.catalogue.roles[row.role].params
            given = {name: values[f"{row.role}.{name}"].value for name in params
                     if f"{row.role}.{name}" in values}
            defaults = {name: spec.default for name, spec in params.items()}
            if row.missing(given, defaults):
                out.append(f"host {host}: {row.artifact} is fetched without a checksum; a "
                           "missing one loads and the converge warns, a wrong one stops: "
                           f"state {row.option} (`{row.role.rsplit('.', 1)[1]}`, a host or "
                           "class `params` value), the digest the vendor publishes or one "
                           "you computed from a file you looked at")
    return out
