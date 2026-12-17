"""A cloud start with a directory server and no `ca` service: the person's first certificate
needs the directory's answer, and the directory is behind the gateway. A running responder
shuts the gateway's public SSH, so its first start waits until the site holds the directory's
CA certificate, which the operator commits last."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from test_gateway_way import _cloud_site, _edit, _write
from test_ikev2_revocation import Pki, _cannot_run, _inputs, _pem, _run_role

from fundament_model import load_site
from fundament_model.bindings import bind_ikev2_responder
from fundament_model.inventory import inventory
from fundament_model.vpn import holder_ask


def _directory_cloud_site(tmp_path: Path) -> Path:
    """The gateway fixture with a directory on the gateway's container and no `ca` service."""
    root = _cloud_site(tmp_path)
    services = yaml.safe_load((root / "services.yml").read_text())
    del services["signer"]
    services["directory"] = {"type": "identity", "provided_by": {"host": "guest"},
                             "segments": ["hub-net"]}
    _write(root, "services.yml", services)
    guest = yaml.safe_load((root / "hosts/guest.yml").read_text())
    _write(root, "hosts/guest.yml", {**guest, "os": "rhel-9", "classes": ["directory-server"]})
    _edit(root, "virt.yml", "images:\n", "images:\n  rhel-incus: {kind: incus-image, "
          "os: rhel-9, arch: amd64, source: 'images:rockylinux/9', version: '9', "
          "cloud_init: none}\n")
    persons = yaml.safe_load((root / "persons.yml").read_text())
    _write(root, "persons.yml", {login: {k: v for k, v in row.items() if k != "groups"}
                                 for login, row in persons.items()})
    identity = (root / "identity.yml").read_text()
    (root / "identity.yml").write_text(
        "realm:\n  ticket: {max_life: 18h, max_renew: 7d}\n  hbac: enforced\n"
        "  id_range: {first: 1000, last: 199999}\n  domain: realm.example.net\n" + identity)
    return root


def test_a_directory_sites_responder_waits_for_the_directory_s_ca_where_no_signer_issues(
        tmp_path):
    """The wait is stated for that kind of site alone, and ends with the committed file. The
    directory's host, which the certificate play asks, is dialled through the gateway."""
    root = _directory_cloud_site(tmp_path)
    site = load_site(root)
    assert "public/realm-ca.pem" in bind_ikev2_responder(site, "gw")["ikev2_responder_hold"]
    assert holder_ask(site, "carol")["host"] == "guest"
    assert inventory(site).hosts["guest"]["fundament_jump"]["host"] == "gw"

    pki = Pki(tmp_path)
    (root / "public/realm-ca.pem").write_text(_pem(pki.root))
    assert bind_ikev2_responder(load_site(root), "gw")["ikev2_responder_hold"] == ""


def test_a_site_without_a_directory_or_with_a_signer_has_no_wait(tmp_path):
    root = _cloud_site(tmp_path)  # local accounts, with a ca service
    assert bind_ikev2_responder(load_site(root), "gw")["ikev2_responder_hold"] == ""
    services = yaml.safe_load((root / "services.yml").read_text())
    del services["signer"]
    _write(root, "services.yml", services)
    assert bind_ikev2_responder(load_site(root), "gw")["ikev2_responder_hold"] == ""


def _waiting_inputs(tmp_path: Path, pki: Pki) -> dict:
    return {**_inputs(pki, "", tmp_path / "kit"),
            "ikev2_responder_authorities": [{"name": "fundament-vpn-ca", "pem": _pem(pki.root)}],
            "ikev2_responder_crl": {},
            "ikev2_responder_hold": "the directory has not answered yet"}


SAID = "The responder is installed and admits nobody: the directory has not answered yet"


@pytest.mark.skipif(_cannot_run() is not None, reason=_cannot_run() or "")
def test_a_responder_that_waits_stays_down(tmp_path):
    """The role's tasks on an empty host: the package's install, a start by hand and a second
    converge leave strongSwan down. apt, systemd and swanctl are stand-ins; that systemd leaves
    a unit inactive where ExecCondition fails is not measured here."""
    pki = Pki(tmp_path)
    result = _run_role(tmp_path, pki, _waiting_inputs(tmp_path, pki), {})
    for name in ("check", "first", "again"):
        assert result[name]["rc"] == 0, result[name]["output"]
        assert SAID in result[name]["output"], name
        assert not result[name]["running"], name
    assert not result["hand"]["running"]
    assert re.search(r"changed=0 ", result["again"]["output"]), result["again"]["output"]


@pytest.mark.skipif(_cannot_run() is not None, reason=_cannot_run() or "")
def test_a_started_responder_is_never_held(tmp_path):
    """The converge without the wait starts a responder that waited; a wait stated after that
    takes nothing down. The stand-ins are those of the test above."""
    pki = Pki(tmp_path)
    result = _run_role(tmp_path, pki, _waiting_inputs(tmp_path, pki), {"scenario": "released"})
    assert not result["first"]["running"] and SAID in result["first"]["output"]
    released = result["released"]
    assert released["rc"] == 0, released["output"]
    assert released["running"] and released["strongswan_enabled"]
    assert SAID not in released["output"]
    held = result["held_again"]
    assert held["rc"] == 0 and held["running"] and SAID not in held["output"], held["output"]
