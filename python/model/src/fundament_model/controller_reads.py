"""The provider slots the product's controller plays read, by play.

A controller play runs on the implicit localhost and reads a provider's credential there for
the provider's API. `fundament play` hands a play its set (`fundament_play.controller_refs`);
the secret lookup renders a provider slot on the controller from that set alone, so a converge,
which declares none, never does. A slot that only these plays read is in no converge's gate
but where the gate makes it (`secret_slots.run_slots`), and the handbook names the plays as
its readers.
"""

from __future__ import annotations

from .cloud import account_token_ref
from .edge import deploy_key_ref, public_dns_token_ref
from .entities import Site
from .hosted import admin_key_ref, hosted_ldap
from .mesh import mesh_token_ref


def controller_refs(site: Site) -> dict[str, frozenset[str]]:
    """`<collection>.<playbook>` -> the provider slots its controller tasks may read: for a
    play that takes a host, provider or service, the slots of every one the site has."""
    kinds: dict[str, list[str]] = {}
    for name, spec in site.info.providers.items():
        kinds.setdefault(str(spec.get("type")), []).append(name)
    placed = {account_token_ref(h.cloud.provider, h.cloud.account)
              for h in site.hosts.values() if h.cloud is not None}
    public = {ref} if (ref := public_dns_token_ref(site)) else set()
    hosted = hosted_ldap(site)
    people = {admin_key_ref(hosted.name)} if hosted is not None else set()
    plays = {
        "network.mesh_inventory": {mesh_token_ref(n) for n in kinds.get("mesh", ())},
        "network.mesh_converge": {mesh_token_ref(n) for n in kinds.get("mesh", ())},
        # The placement's account, and the public names it points at the new address.
        "cloud.provision": placed | (public if placed else set()),
        "cloud.build_cloud_node_image": placed,
        # The placement's account, and the public names it withdraws.
        "cloud.delete_cloud_vm": placed | (public if placed else set()),
        "cloud.list_cloud_bases": {account_token_ref(n, a) for n in kinds.get("cloud", ())
                                   for a in site.info.providers[n].get("accounts") or {}},
        "cloud.sync_public_dns": public,
        "cloud.web_deploy": {deploy_key_ref(spec["target"]) for svc in site.services.values()
                             if svc.type == "static-site"
                             for spec in (svc.params.get("sites") or {}).values()
                             if "target" in spec},
        "identity.onboard": people,
        "identity.offboard": people,
        "identity.person_status": people,
        # A person's memberships, where the hosted directory holds them.
        "network.vpn_client_cert": people,
        "network.vpn_groups": people,
        "network.vpn_list": people,
        "network.vpn_sign": people,
    }
    return {play: frozenset(refs) for play, refs in plays.items() if refs}
