"""A place service on the site without a realm, signed in at an external issuer."""

from __future__ import annotations

import pytest

from fundament_model.bindings import Refusal, bind_dcv_server, bind_place
from fundament_model.profile_table import input_refusals

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPlaceSample place\n"
RELEASE = {"url": "https://example.org/place.tar.gz", "sha256": "0" * 64}
BINDING = {"url": "https://example.org/binding-0-cp312-abi3-any.whl", "sha256": "1" * 64}


@pytest.fixture
def desks(copy_hosted):
    """The hosted site with a seat on desk1 and place on docs."""
    copy_hosted.replace("segments.yml", "office:\n  role: internal\n",
                        "office:\n  role: internal\n  zone: office\n")
    copy_hosted.replace("hosts/desk1.yml", "os: debian-12", "os: ubuntu-24.04-server")
    copy_hosted.replace("hosts/desk1.yml", "classes: [workstation, camera-host]",
                        "classes: [desktop, camera-host]")
    copy_hosted.append("hosts/desk1.yml",
                       "  fundament.workstation.dcv_server.dcv_server_seat_group: engineers\n")
    services = copy_hosted.data("services.yml")
    office = {"segments": ["office"]}
    services |= {
        "metrics": {"type": "prometheus", "provided_by": {"host": "docs"}, **office},
        "web": {"type": "reverse-proxy", "provided_by": {"host": "docs"}, **office},
        "seat": {"type": "dcv", "provided_by": {"host": "desk1"}, "params": {"license": ""},
                 **office},
        "desks": {"type": "place", "provided_by": {"host": "docs"}, **office,
                  "params": {"release": RELEASE, "binding": BINDING},
                  "publish": [{"names": ["desks"], "via": "web", "endpoint": "http",
                               "auth": {"oidc": {"groups": ["admins-it", "engineers"]}}}]}}
    copy_hosted.write("services.yml", services)
    for rel in ("public/account/place-dcv/ssh-key.pub", "public/host/desk1/ssh-host-key.pub"):
        (copy_hosted.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (copy_hosted.root / rel).write_text(KEY)
    return copy_hosted


def test_a_site_without_a_realm_models_place_without_a_refusal(desks):
    site = desks.load()
    for host in ("docs", "desk1"):
        assert not [k for k in input_refusals(site, host) if k.startswith("fundament.workstation")]
    bound = bind_place(site, "docs")
    [seat] = bound["place_import"]["resources"]
    # Groups as the gate asserts them under an issuer without a groups claim.
    assert seat["reserve_groups"] == ["engineers@example.org"]
    # The administrators are the entitlement's, and the gate admits them unnamed.
    assert seat["admin_groups"] == bound["place_admin_groups"] == ["ent-place-admin@example.org"]
    assert "ent-place-admin@example.org" in bound["place_allowed_groups"]
    assert seat["capabilities"]["dcv"]["host"] == "desk1.office.example.org"
    seen = bind_dcv_server(site, "desk1")
    assert seen["dcv_server_login_mode"] == "gdm_autologin"
    assert seen["dcv_server_manager_account"] == "place-dcv"
    assert seen["dcv_server_manager_key"] == KEY.strip()


def test_an_address_never_names_another_persons_login(desks):
    persons = desks.data("persons.yml")
    persons["ann"]["mail"] = "a.sample@example.org"
    desks.write("persons.yml", persons)
    logins = {r["address"]: r["login"]
              for r in bind_place(desks.load(), "docs")["place_login_addresses"]}
    assert logins["a.sample@example.org"] == "ann"
    assert logins["ann@example.org"] == ""


def test_a_seat_group_the_gate_does_not_admit_is_refused(desks):
    desks.replace("services.yml", "- admins-it\n        - engineers\n", "- admins-it\n")
    refused = bind_place(desks.load(), "docs")["place_import"]
    assert isinstance(refused, Refusal) and "does not admit engineers" in refused.why


def test_a_seat_has_one_manager(desks):
    services = desks.data("services.yml")
    services["seats"] = {"type": "seat-manager", "provided_by": {"host": "docs"},
                         "segments": ["office"],
                         "params": {"account": "svc-desks", "entitled_group": "engineers"},
                         "publish": [{"names": ["seats"], "via": "web", "endpoint": "http",
                                      "auth": "none"}]}
    desks.write("services.yml", services)
    refused = bind_dcv_server(desks.load(), "desk1")["dcv_server_manager_key"]
    assert isinstance(refused, Refusal) and "seat-manager" in refused.why
