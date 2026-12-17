"""Approvals: the broker and the services for agents, the two files the broker reads, the
approvals CA's slot, and the checks a site binding them meets (doc/model/approvals.md)."""

from __future__ import annotations

import json
import re
from dataclasses import replace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519

from fundament_model import ModelError, all_flows, approval_directory, approval_view
from fundament_model.approvals import agent_services, agent_url, setup_members
from fundament_model.secret_slots import derive

SHA = "0" * 64
AS_OF = "2026-11-24T10:15:00Z"

# The shape of the approval tools' example site file and directory.json (their stage 2
# form): member -> type, nested as the examples nest them.
SITE_FILE = {"v": int, "persons": list, "hosts": list, "groups": list}
PERSON = {"name": str, "keys": dict}
PURPOSES = {"confirmed", "automatic", "delegation", "connection"}
KEY_ROW = {"key": str, "verified_on": str}  # verified_on optional
HOST = {"name": str, "key": str}
DIRECTORY = {"v": int, "source": str, "as_of": str, "active": list, "members": dict}


def _public(kind: str = "ed25519") -> str:
    """A throwaway key's public line; the private half never leaves memory."""
    private = (ed25519.Ed25519PrivateKey.generate() if kind == "ed25519"
               else ec.generate_private_key(ec.SECP256R1()))
    return private.public_key().public_bytes(serialization.Encoding.OpenSSH,
                                             serialization.PublicFormat.OpenSSH).decode()


def _keys(verified: bool = True) -> dict:
    return {p: {"key": _public("p256" if p != "confirmed" else "ed25519")}
            | ({"verified_on": "2026-11-10"} if verified else {})
            for p in ("confirmed", "automatic", "delegation", "connection")}


def _bind(copy, broker: str, player: str, groups: list[str], release: bool = True,
          **broker_params) -> None:
    services = copy.data("services.yml")
    services["approvals"] = {"type": "approval-broker", "provided_by": {"host": broker},
                             "params": {"release": {"path": "/srv/tools.tar.gz", "sha256": SHA},
                                        **broker_params}}
    services["agents"] = {"type": "player", "provided_by": {"host": player},
                          "params": {"groups": groups, "release": {
                              "url": "https://releases.example.net/tools.tar.gz",
                              "sha256": SHA}}}
    if not release:
        for name in ("approvals", "agents"):
            del services[name]["params"]["release"]
    copy.write("services.yml", services)


def _approver(copy, login: str, **keys_kw) -> None:
    persons = copy.data("persons.yml")
    persons[login]["approval_keys"] = _keys(**keys_kw)
    copy.write("persons.yml", persons)


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def _shape(value, expected: dict, optional: tuple[str, ...] = ()) -> None:
    assert isinstance(value, dict)
    assert set(expected) - set(optional) <= set(value) <= set(expected), sorted(value)
    for member, kind in expected.items():
        if member in value:
            assert isinstance(value[member], kind), member


def test_the_two_views_have_the_shape_of_the_tools_stage_2_files(copy_two):
    _bind(copy_two, "jump", "quorum", ["team"])
    _approver(copy_two, "carol")
    _approver(copy_two, "dave", verified=False)
    people = copy_two.data("persons.yml")
    people["frank"] = {**{k: v for k, v in people["dave"].items() if k != "approval_keys"},
                       "uid": 1004, "groups": ["team", "family", "ent-media"],
                       "mail": "frank@example.net"}
    copy_two.write("persons.yml", people)
    site = copy_two.load()
    view = approval_view(site)
    _shape(view, SITE_FILE)
    assert view["v"] == 1 and view["groups"] == ["team"]
    assert [p["name"] for p in view["persons"]] == ["carol", "dave"]
    for person in view["persons"]:
        _shape(person, PERSON)
        assert set(person["keys"]) == PURPOSES
        for row in person["keys"].values():
            _shape(row, KEY_ROW, optional=("verified_on",))
            assert len(row["key"].split()) == 2  # type and blob; a comment may name a person
    assert "verified_on" not in view["persons"][1]["keys"]["confirmed"]
    # The agents' host by its model name with its host key; the broker's host is no member.
    assert [h["name"] for h in view["hosts"]] == ["quorum"]
    _shape(view["hosts"][0], HOST)
    directory = approval_directory(site, AS_OF)
    _shape(directory, DIRECTORY)
    assert (directory["v"], directory["source"], directory["as_of"]) == (1, "model", AS_OF)
    assert directory["active"] == ["carol", "dave"]
    assert directory["members"] == {"team": ["carol"]}
    assert set(directory["members"]["team"]) <= set(directory["active"])
    # An enabled person without approval keys is in neither; no member but the five of the file.
    listed = [directory["active"], *directory["members"].values()]
    assert all("frank" not in names for names in listed)
    assert set(directory) == set(DIRECTORY)
    # Pure and byte-stable: the same model gives the same bytes.
    assert json.dumps(approval_view(copy_two.load()), sort_keys=True) == json.dumps(
        view, sort_keys=True)
    with pytest.raises(ModelError, match="not a UTC time to the second"):
        approval_directory(site, "2026-11-24 10:15")


def test_the_approvals_ca_derives_from_the_broker_binding(copy):
    from collection_loader import init_collections

    from fundament_secrets.generators import generator

    init_collections()
    from ansible_collections.fundament.core.plugins.action import site_ca_sign

    _bind(copy, "anchor1", "store", ["admins"])
    site = copy.load()
    slots = {d.ref: d.slot for d in derive(site)[0]}
    ca = slots["site/ca/approvals"]
    assert (ca.generator, ca.pinned) == ("ssh-key", True)
    assert "service/approvals/signing-key" in slots

    class Store:  # the store calls the action makes, over the fixture's derived refs
        values = {"site/ca/approvals": generator("ssh-key").generate()[0]}

        def derived(self, ref):
            if ref not in slots:
                raise LookupError(f"{ref}: no slot derives this ref")
            return ref

        def get(self, ref, kind):
            return self.values[ref]

    args = {"kind": "ssh_user", "ca": "site/ca/approvals", "names": ["alice:confirmed"],
            "key_id": "alice-confirmed", "public_key": _public(), "current": "", "days": 90,
            "renew_days": 60, "person": "", "member_of": None, "common_name": ""}
    out = site_ca_sign.ActionModule.act(None, Store(), args, {})
    assert out["changed"] and out["certificate"].startswith("ssh-ed25519-cert-v01@openssh.com")


def test_an_approval_service_listens_with_the_host_certificate_from_the_site_ca(copy_two):
    """Each provider holds the host's certificate for the DNS name its clients dial. The unit
    that listens, whose key systemd copies only at its start, is left to its own role, which
    checks the unit's files before the restart."""
    from fundament_model.bindings import bind_host_tls
    from fundament_model.profile_table import role_list
    from fundament_model.query import fqdn

    _bind(copy_two, "jump", "quorum", ["team"])
    site = copy_two.load()
    for host, unit in (("jump", "page.service"), ("quorum", "p-layer-agents.service")):
        assert "fundament.linux.host_tls" in [e.role for e in role_list(site, host)]
        bound = bind_host_tls(site, host)
        assert bound["host_tls_names"][0] == fqdn(site, host)
        assert unit not in bound["host_tls_reload"]


def test_a_service_for_agents_reaches_the_broker_with_no_flow_declared(copy_two):
    _bind(copy_two, "jump", "quorum", ["team"])
    flow = next(f for f in all_flows(copy_two.load()) if f.origin == "approval")
    assert (flow.name, flow.source.name, flow.target.name, flow.hosts, flow.endpoints) == (
        "approval-quorum-agents", "quorum", "approvals", ("jump",), ("https",))


def test_a_person_an_agents_service_admits_has_an_account_on_its_hosts(copy_two):
    # dave is in family, which jump's and quorum's classes do not admit.
    _bind(copy_two, "jump", "quorum", ["family"])
    _approver(copy_two, "dave")
    fails(copy_two, "service agents: person dave (group family) has no account on quorum")
    identity = copy_two.data("identity.yml")
    identity["access"]["managed"] = ["family"]
    copy_two.write("identity.yml", identity)
    copy_two.load()


def test_the_names_the_tools_refuse_are_no_approvers_login(copy_two):
    persons = copy_two.data("persons.yml")
    persons["broker"] = {**persons["carol"], "uid": 1990, "approval_keys": _keys()}
    copy_two.write("persons.yml", persons)
    copy_two.load()  # inert on a site that binds no broker
    _bind(copy_two, "jump", "quorum", ["team"])
    fails(copy_two, "person broker: the approval tools refuse broker as a person's name")


def test_an_agents_type_runs_once_per_host(copy_two):
    _bind(copy_two, "jump", "quorum", ["team"])
    services = copy_two.data("services.yml")
    services["agents-two"] = services["agents"]
    copy_two.write("services.yml", services)
    fails(copy_two, "host quorum: services agents and agents-two are both of type player")


@pytest.mark.parametrize("change, problem", [
    ({"agents": {"groups": []}}, "service agents: groups is empty"),
    ({"agents": {"groups": ["nobody-here"]}},
     "service agents: group nobody-here is no identity group of the site"),
    ({"approvals": {"administrators_group": "team"}},
     "service approvals: param administrators_group is gone: who administers it holds the "
     "entitlement approval-broker-admin"),
    ({"approvals": {"release": {"path": "/srv/a.tar.gz", "url": "https://example.net/a",
                                "sha256": SHA}}},
     "service approvals param release: exactly one of path (on the controller) and url"),
    ({"agents": {"release": {"url": "https://example.net/a", "sha256": "abc"}}},
     "service agents param release: sha256 is the archive's digest"),
])
def test_a_binding_states_its_groups_and_release(copy_two, change, problem):
    _bind(copy_two, "jump", "quorum", ["team"])
    services = copy_two.data("services.yml")
    for name, params in change.items():
        services[name]["params"].update(params)
    copy_two.write("services.yml", services)
    fails(copy_two, problem)


class _Store:
    def exists(self, ref):
        return True

    def walk_warnings(self):
        return []


def test_a_required_param_only_its_role_reads_is_a_finding_that_refuses_its_hosts_converge(
        copy_two):
    from fundament_cli.converge import preflight
    from fundament_model.inventory import inventory
    from fundament_model.secret_slots import run_slots

    _bind(copy_two, "jump", "quorum", ["team"], release=False)
    site = copy_two.load()
    for host, svc, kind in (("jump", "approvals", "approval-broker"),
                            ("quorum", "agents", "player")):
        assert (f"host {host}: service {svc} (type {kind}) leaves out param release, required "
                "and read by its role only") in site.findings
    inv = inventory(site)

    def refusals(target):
        tier = inv.hosts[target]["fundament_tier"]
        run = {"site_dir": str(copy_two.root), "targets": [target], "hub_only": [],
               "tiers": {tier: [target]}, "slots": list(run_slots(site, [target]))}
        return preflight.check(site, inv, [target], run, site_dirs={str(copy_two.root)},
                               host_tiers={target: tier}, snapshot=None, checkouts=[],
                               store=_Store()).refusals

    assert any(r.startswith("host jump: service approvals (type approval-broker) leaves out "
                            "param release") for r in refusals("jump"))
    other = next(h for h in inv.hosts if h not in ("jump", "quorum")
                 and "fundament_tier" in inv.hosts[h])
    assert not any("param release" in r for r in refusals(other))
    # Stated but malformed is still a load refusal.
    services = copy_two.data("services.yml")
    services["agents"]["params"]["release"] = {"url": "https://example.net/a", "sha256": "abc"}
    copy_two.write("services.yml", services)
    fails(copy_two, "service agents param release: sha256 is the archive's digest")


def test_a_broker_that_serves_nobody_is_a_finding(copy_two):
    # Persons with keys and no broker: nothing.
    _approver(copy_two, "carol")
    assert not [f for f in copy_two.load().findings if "approval" in f]
    # A broker and a service for agents whose groups hold no approver.
    _bind(copy_two, "jump", "quorum", ["ent-media"])
    found = copy_two.load().findings
    assert ("service agents: no enabled person with approval keys is in its groups "
            "(ent-media), so its agents never get an approval") in found
    # The broker alone, and nobody with keys.
    persons = copy_two.data("persons.yml")
    del persons["carol"]["approval_keys"]
    copy_two.write("persons.yml", persons)
    services = copy_two.data("services.yml")
    del services["agents"]
    copy_two.write("services.yml", services)
    found = copy_two.load().findings
    assert ("service approvals: no enabled person holds approval keys, so the broker admits "
            "nobody; give the approvers approval_keys in persons.yml "
            "(doc/model/approvals.md)") in found
    assert ("service approvals: no service for agents is bound, so nothing ever asks the "
            "broker") in found


def _setup(copy):
    """The second fixture site with a broker, its pinned client and the three anchors."""
    _bind(copy, "jump", "quorum", ["team"], client_release={"tag": "v1.2.3", "sha256": SHA})
    site = copy.load()
    return replace(site, approval_ca_public=f"{_public()} a-comment")


def test_the_bundle_names_one_ssh_ca_the_sites_own(copy_two):
    site = _setup(copy_two)
    members = setup_members(site)
    assert members["ssh_ca"] == " ".join(site.ssh_ca_public.split()[:2])
    assert members["approvals_ca"] == " ".join(site.approval_ca_public.split()[:2])


def test_the_bundles_anchors_are_three_different_keys(copy_two):
    site = _setup(copy_two)
    with pytest.raises(ModelError, match="two of them are one key"):
        setup_members(replace(site, approval_ca_public=site.ssh_ca_public))
    with pytest.raises(ModelError, match="public/site/ca/x509.pub is missing"):
        setup_members(replace(site, site_ca_cert=None))


def test_the_bundle_carries_the_vpn_a_person_dials_and_where_it_renews(copy_two):
    site = _setup(copy_two)
    vpn = setup_members(site)["vpn"]
    assert list(vpn) == ["server", "remote_id", "client_ca", "domain", "signer"]
    # The name the appliance answers on and authenticates as; the VPN CA's own certificate,
    # never the TLS root; the domain of the segments' identities; the online signer's URL.
    assert vpn["server"] == vpn["remote_id"] == "vpn.example.net"
    assert vpn["client_ca"] == site.site_ca_vpn != site.site_ca_cert
    assert vpn["domain"] == "vpn.example.net"
    assert re.fullmatch(r"https://[a-z0-9.-]+(:[0-9]+)?", vpn["signer"]), vpn["signer"]
    assert vpn["signer"].startswith("https://hv2.")


def test_a_site_whose_persons_take_no_vpn_has_no_vpn_member(copy_two):
    for name in ("remote", "roam"):
        copy_two.replace("segments.yml", f"{name}:\n  members: family\n",
                         f"{name}:\n")
    assert "vpn" not in setup_members(_setup(copy_two))


def test_a_site_without_a_signer_has_no_vpn_member(copy_two):
    """The chain ends in the signer's intermediate and the certificate renews there: where the
    controller signs, the certificate is not the enrolment's."""
    services = copy_two.data("services.yml")
    del services["signer"]
    copy_two.write("services.yml", services)
    assert "vpn" not in setup_members(_setup(copy_two))


def test_the_vpn_ca_is_a_fourth_anchor_that_is_none_of_the_others(copy_two):
    from fundament_model.approvals import _certificate_key

    site = _setup(copy_two)
    same = replace(site, site_ca_vpn=site.site_ca_cert)
    assert _certificate_key(same.site_ca_vpn) == _certificate_key(same.site_ca_cert)
    with pytest.raises(ModelError, match="two of them are one key"):
        setup_members(same)


def test_a_site_without_a_pinned_client_has_no_bundle(copy_two):
    _bind(copy_two, "jump", "quorum", ["team"])
    with pytest.raises(ModelError, match="client_release states no tag and sha256"):
        setup_members(replace(copy_two.load(), approval_ca_public=_public()))


@pytest.mark.parametrize(("release", "problem"), [
    ({"tag": "v 1", "sha256": SHA}, "client_release: tag is a letter or digit"),
    ({"sha256": SHA}, "client_release: tag is a letter or digit"),
    ({"tag": "v1", "sha256": "sha256:" + SHA}, "client_release: sha256 is the package's digest"),
])
def test_a_client_release_has_the_form_the_bundle_carries(copy_two, release, problem):
    _bind(copy_two, "jump", "quorum", ["team"], client_release=release)
    fails(copy_two, problem)


def test_an_agent_reaches_a_service_by_its_hosts_dns_name_and_path(copy_two):
    _bind(copy_two, "jump", "quorum", ["team"])
    site = copy_two.load()
    [agent] = agent_services(site)
    url = agent_url(site, agent)
    assert re.fullmatch(r"https://quorum\.[a-z.-]+\.example\.net:8444/mcp", url), url
