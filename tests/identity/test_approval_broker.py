"""The approval broker's role: the files it renders from the binding against the shape of the
approval tools' examples, and the binding (doc/model/approvals.md)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519

from fundament_host import approval_directory as sync
from fundament_model import load_site
from fundament_model.approvals import release_pin
from fundament_model.bindings import Refusal
from fundament_model.errors import ModelError
from fundament_model.operations import monitored_units
from fundament_model.profile_table import bound_values

ROOT = Path(__file__).resolve().parents[2]
ROLE = (ROOT / "collections" / "ansible_collections" / "fundament" / "identity" / "roles"
        / "approval_broker")
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
PREFIX = "fundament.identity.approval_broker."
AS_OF = "2026-11-24T10:15:00Z"
SHA = "0" * 64
ADMINS = "ent-approval-broker-admin"

# The members of the tools' examples (crates/p-age/contrib: page.json, site.json,
# directory.json), written here rather than vendored.
SETTINGS = {"site", "listen", "tls_cert", "tls_key", "broker_key", "site_ca", "certificates",
            "state_dir", "log", "administrators_group", "waiting_per_agent", "max_connections",
            "max_connections_per_address"}
SITE_FILE = {"v", "persons", "hosts", "groups"}
PERSON = {"name", "keys"}
PURPOSES = {"confirmed", "automatic", "delegation", "connection"}
DIRECTORY = {"v", "source", "as_of", "active", "members"}


def _public(kind: str = "ed25519") -> str:
    """A throwaway key's public line; the private half never leaves memory."""
    private = (ed25519.Ed25519PrivateKey.generate() if kind == "ed25519"
               else ec.generate_private_key(ec.SECP256R1()))
    return private.public_key().public_bytes(serialization.Encoding.OpenSSH,
                                             serialization.PublicFormat.OpenSSH).decode()


def _site(tmp_path: Path, release: bool = True, administered: bool = True) -> Path:
    """A copy of the local fixture site binding a broker on jump, a service for agents on
    quorum, carol with approval keys, and the two public halves the store writes."""
    site = tmp_path / "example-two"
    shutil.copytree(SITES / "example-two", site)
    services = yaml.safe_load((site / "services.yml").read_text())
    broker: dict = {}
    if release:
        broker["release"] = {"path": "/srv/tools.tar.gz", "sha256": SHA}
    services["approvals"] = {"type": "approval-broker", "provided_by": {"host": "jump"},
                             "params": broker}
    services["agents"] = {"type": "player", "provided_by": {"host": "quorum"},
                          "params": {"groups": ["team"], "release": {
                              "url": "https://releases.example.net/tools.tar.gz", "sha256": SHA}}}
    (site / "services.yml").write_text(yaml.safe_dump(services, sort_keys=False))
    persons = yaml.safe_load((site / "persons.yml").read_text())
    persons["carol"]["approval_keys"] = {
        p: {"key": _public("p256" if p != "confirmed" else "ed25519")} for p in PURPOSES}
    if administered:
        identity = yaml.safe_load((site / "identity.yml").read_text())
        identity["groups"][ADMINS] = {"tier": "entitlement", "gid": 2003}
        (site / "identity.yml").write_text(yaml.safe_dump(identity, sort_keys=False))
        persons["carol"]["groups"].append(ADMINS)
    (site / "persons.yml").write_text(yaml.safe_dump(persons, sort_keys=False))
    for ref in ("site/ca/approvals", "service/approvals/signing-key"):
        half = site / "public" / f"{ref}.pub"
        half.parent.mkdir(parents=True, exist_ok=True)
        half.write_text(_public() + "\n")
    return site


def _bound(site_dir: Path, as_of: str | None = AS_OF, host: str = "jump") -> dict:
    values, problems = bound_values(load_site(site_dir, as_of=as_of), host)
    assert problems == []
    return {k.removeprefix(PREFIX): p.value for k, p in values.items() if k.startswith(PREFIX)}


def _render(name: str, bound: dict) -> dict:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    def load(rel: str) -> dict:  # as a role's files load: their strings are templates
        return DataLoader().load_from_file(str(ROLE / rel), trusted_as_template=True)

    variables = {**load("defaults/main.yml"), **load("vars/main.yml"), **bound}
    text = Templar(loader=DataLoader(), variables=variables).template(
        trust_as_template((ROLE / "templates" / name).read_text()))
    return json.loads(text)


def test_the_files_the_role_renders_have_the_shape_of_the_tools_examples(tmp_path):
    bound = _bound(_site(tmp_path))
    settings = _render("page.json.j2", bound)
    assert set(settings) == SETTINGS
    assert settings["log"] == "stderr" and settings["listen"] == ["0.0.0.0:8443"]
    assert settings["administrators_group"] == ADMINS
    assert all(type(settings[k]) is int for k in ("waiting_per_agent", "max_connections",
                                                  "max_connections_per_address"))
    view = _render("site.json.j2", bound)
    assert set(view) == SITE_FILE
    assert [set(p) for p in view["persons"]] == [PERSON]
    assert set(view["persons"][0]["keys"]) == PURPOSES
    assert [h["name"] for h in view["hosts"]] == ["quorum"]
    directory = _render("directory.json.j2", bound)
    assert set(directory) == DIRECTORY
    assert (directory["as_of"], directory["active"], directory["members"]) == (
        AS_OF, ["carol"], {"team": ["carol"]})
    # A local site whose broker host has no holder has no such group: the settings name none.
    assert set(_render("page.json.j2", _bound(_site(tmp_path / "none", administered=False)))) == (
        SETTINGS - {"administrators_group"})


def _directory_site(tmp_path: Path, fixture: str, host: str, person: str, group: str,
                    **params) -> Path:
    """A copy of a fixture site with a directory, the broker and a service for agents on
    `host`, `person` with approval keys."""
    site = tmp_path / fixture
    shutil.copytree(SITES / fixture, site)
    services = yaml.safe_load((site / "services.yml").read_text())
    release = {"path": "/srv/tools.tar.gz", "sha256": SHA}
    services["approvals"] = {"type": "approval-broker", "provided_by": {"host": host},
                             "params": {"release": release, **params}}
    services["agents"] = {"type": "player", "provided_by": {"host": host},
                          "params": {"groups": [group], "release": release}}
    (site / "services.yml").write_text(yaml.safe_dump(services, sort_keys=False))
    persons = yaml.safe_load((site / "persons.yml").read_text())
    persons[person]["approval_keys"] = {p: {"key": _public()} for p in PURPOSES}
    (site / "persons.yml").write_text(yaml.safe_dump(persons, sort_keys=False))
    for ref in ("site/ca/approvals", "service/approvals/signing-key"):
        half = site / "public" / f"{ref}.pub"
        half.parent.mkdir(parents=True, exist_ok=True)
        half.write_text(_public() + "\n")
    return site


@pytest.mark.parametrize(("fixture", "host", "person", "group", "source"), [
    ("example", "jump", "alice", "team", "freeipa"),
    ("example-hosted", "docs", "ann", "engineers", "hosted-ldap")])
def test_on_a_site_with_a_directory_a_job_on_the_brokers_host_keeps_directory_json(
        tmp_path, fixture, host, person, group, source):
    """The role renders no directory.json there: it renders the settings the sync's own schema
    takes, tells the broker the age to refuse the file past, and the sync is a job of the
    model, so the job metrics and alerts cover it."""
    site_dir = _directory_site(tmp_path, fixture, host, person, group)
    bound = _bound(site_dir, host=host)
    assert bound["approval_broker_directory"] == {}
    assert bound["approval_broker_as_of"] == AS_OF
    assert _render("page.json.j2", bound)["directory_max_age_seconds"] == 259200
    rendered = tmp_path / "approval-directory.json"
    rendered.write_text(json.dumps(_render("approval-directory.json.j2", bound)))
    settings = sync.settings(str(rendered))
    assert (settings["source"], settings["persons"], settings["groups"]) == (
        source, [person], [group])
    assert settings["output"] == "/etc/page/directory.json"
    if source == "freeipa":
        assert settings["uri"] == "ldaps://dir1.office.example.org:636"
        assert settings["principal"] == "host/jump.example.org@EXAMPLE.ORG"
        assert settings["user_base"] == "cn=users,cn=accounts,dc=realm,dc=example,dc=org"
    else:
        # The files ldap_client writes.
        client = (ROLE.parents[2] / "linux" / "roles" / "ldap_client" / "templates"
                  / "sssd.conf.j2").read_text()
        assert f"ldap_tls_cert = {settings['certificate']}\n" in client
        assert f"ldap_tls_key = {settings['key']}\n" in client
    site = load_site(site_dir, as_of=AS_OF)
    job = site.jobs["approval-directory"]
    assert (job.host, job.schedules[0].on_calendar) == (host, "*:0/5")
    assert job.command == "/usr/local/sbin/fundament-approval-directory"
    assert "approval-directory.service" in monitored_units(site, host)
    # A local site writes the file from the model, and states no age: it ages from a commit.
    local = _bound(_site(tmp_path / "local"))
    assert local["approval_broker_directory_sync"] == {}
    assert "directory_max_age_seconds" not in _render("page.json.j2", local)


def test_a_brokers_host_outside_the_realm_is_a_finding_that_refuses_its_converge(tmp_path):
    site = load_site(_directory_site(tmp_path, "example", "anchor1", "alice", "team"),
                     as_of=AS_OF)
    refused = bound_values(site, "anchor1")[0][f"{PREFIX}approval_broker_directory_sync"].value
    assert isinstance(refused, Refusal) and "no realm member" in refused.why
    assert refused.why in site.findings


def test_the_age_is_one_the_broker_takes(tmp_path):
    site_dir = _directory_site(tmp_path, "example", "jump", "alice", "team",
                               directory_max_age_seconds=30)
    with pytest.raises(ModelError, match="directory_max_age_seconds"):
        load_site(site_dir)


def test_the_settings_pin_the_tag_pledge_was_built_as_and_no_url(tmp_path):
    """client_release as the tools' reader takes it (crates/p-age/src/config.rs at 06cd3b1; the
    example page.json has none): tag and a hash, the two values the bundle carries."""
    site_dir = _site(tmp_path)
    services = yaml.safe_load((site_dir / "services.yml").read_text())
    services["approvals"]["params"]["client_release"] = {
        "tag": "release-2026-11-30", "sha256": "a" * 64,
        "url": "https://downloads.example.org/pledge-arm64-darwin.tar.gz"}
    (site_dir / "services.yml").write_text(yaml.safe_dump(services, sort_keys=False))
    settings = _render("page.json.j2", _bound(site_dir))
    assert set(settings) == SETTINGS | {"client_release"}
    # The bundle's release member is the same function's (setup_members).
    assert settings["client_release"] == release_pin(load_site(site_dir)) == {
        "tag": "release-2026-11-30", "sha256": f"sha256:{'a' * 64}"}


def test_the_broker_binding_carries_the_converges_as_of_and_refuses_a_left_out_release(tmp_path):
    bound = _bound(_site(tmp_path))
    assert bound["approval_broker_directory"]["as_of"] == AS_OF
    assert bound["approval_broker_key_ref"] == "service/approvals/signing-key"
    certified = bound["approval_broker_certified"]
    assert [(c["file"], c["principal"], c["key_id"]) for c in certified] == [
        ("carol-confirmed-cert.pub", "carol:confirmed", "carol-confirmed"),
        ("carol-automatic-cert.pub", "carol:automatic", "carol-automatic")]
    # Outside a converge no time is stated: the role refuses the empty map, nothing stands in.
    assert _bound(_site(tmp_path / "check"), as_of=None)["approval_broker_directory"] == {}
    # A release left out refuses the role's input with the one line the host's finding says.
    site = load_site(_site(tmp_path / "unstated", release=False), as_of=AS_OF)
    release = bound_values(site, "jump")[0][f"{PREFIX}approval_broker_release"].value
    assert isinstance(release, Refusal) and release.why in site.findings
    assert sum("leaves out param release" in f and "jump" in f for f in site.findings) == 1


def test_the_broker_takes_the_key_host_tls_makes_as_a_systemd_credential(tmp_path):
    """The TLS pair is host_tls's: the drop-in hands its key to the unit, the settings name the
    copy in the unit's credentials directory, and the check's settings differ in that path
    alone, under the transient check unit's."""
    tls = yaml.safe_load((ROLE.parents[2] / "linux" / "roles" / "host_tls" / "tasks"
                          / "main.yml").read_text())
    made = next(t for t in tls if "community.crypto.openssl_privatekey" in t)
    variables = yaml.safe_load((ROLE / "vars" / "main.yml").read_text())
    assert variables["approval_broker_tls_source"] == made[
        "community.crypto.openssl_privatekey"]["path"]
    bound = _bound(_site(tmp_path))
    settings = _render("page.json.j2", bound)
    assert settings["tls_key"] == "/run/credentials/page.service/tls.key"
    assert settings["tls_cert"] == "/etc/fundament/tls/host.pem"
    check = _render("page.json.j2", {**bound, "approval_broker_credentials":
                                     "/run/credentials/page-check.service"})
    assert check == {**settings, "tls_key": "/run/credentials/page-check.service/tls.key"}
    dropin = (ROLE / "templates" / "tls.conf.j2").read_text()
    assert "LoadCredential={{ approval_broker_credential }}:{{ approval_broker_tls_source }}" \
        in dropin
    # The check's argv is literal; it names the same unit, credential and settings.
    handler = yaml.safe_load((ROLE / "handlers" / "main.yml").read_text())[0]
    argv = handler["ansible.builtin.command"]["argv"]
    assert f"--unit={variables['approval_broker_check_unit']}" in argv
    assert "--property=LoadCredential=" + variables["approval_broker_credential"] + ":" \
        + variables["approval_broker_tls_source"] in argv
    assert argv[-1] == "/etc/page/check.json"


def test_a_new_pair_reaches_the_broker_behind_its_check_and_by_one_restart(tmp_path):
    """host_tls leaves the broker's unit alone, and the role notifies its own chain where the
    pair on disk is newer than the unit's copy of the key, made at its start: the check comes
    before the one restart."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    from fundament_model.bindings import bind_host_tls

    def load(role: Path, rel: str):
        return DataLoader().load_from_file(str(role / rel), trusted_as_template=True)

    host_tls = ROLE.parents[2] / "linux" / "roles" / "host_tls"
    bound = bind_host_tls(load_site(_site(tmp_path), as_of=AS_OF), "jump")
    assert "page.service" not in bound["host_tls_reload"]
    [restart] = load(host_tls, "handlers/main.yml")
    assert restart["loop"] == "{{ host_tls_reload }}"
    task = next(t for t in load(ROLE, "tasks/main.yml") if t.get("name")
                == "Restart a broker that holds an older TLS pair through the handlers")
    check = load(ROLE, "handlers/main.yml")[0]
    assert check["listen"] == task["notify"]
    assert "check" in check["ansible.builtin.command"]["argv"]

    def stat(mtime: float | None) -> dict:
        return {"stat": {"exists": False} if mtime is None else {"exists": True, "mtime": mtime}}

    def notified(pair: list[float | None], copy: float | None) -> bool:
        templar = Templar(loader=DataLoader(), variables={
            "approval_broker_tls_on_disk": {"results": [stat(m) for m in pair]},
            "approval_broker_tls_copy": stat(copy)})
        return all(templar.evaluate_conditional(when) for when in task["when"])

    assert notified([10.0, 30.0], 20.0)  # a pair written since the unit's start
    assert not notified([None, 20.0], 30.0)  # the unit started on the pair on disk
    assert not notified([10.0, 30.0], None)  # not running: another task starts it


def test_a_changed_administrators_group_does_not_leave_the_broker_on_its_old_settings():
    """The broker refuses a state directory at 0710 for a group its settings do not name, and a
    refused check ends the chain before the restart. The role takes the directory back to 0700
    where the group differs (also none, or a gid no group has any more) and notifies the chain,
    since the settings are already written; where the group is the settings', it leaves it."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    def load(rel: str):
        return DataLoader().load_from_file(str(ROLE / rel), trusted_as_template=True)

    task = next(t for t in load("tasks/main.yml") if t.get("name", "").startswith(
        "Take the state directory back"))
    assert task["notify"] == load("handlers/main.yml")[0]["listen"]
    assert task["ansible.builtin.file"]["mode"] == "0700"

    def reset(group: str, stat: dict) -> bool:
        templar = Templar(loader=DataLoader(), variables={
            "approval_broker_administrators_group": group,
            "approval_broker_state": {"stat": {"exists": True, **stat}}})
        return all(templar.evaluate_conditional(when) for when in task["when"])

    assert reset(ADMINS, {"mode": "0710", "gr_name": "approvers"})  # another group
    assert reset(ADMINS, {"mode": "0710"})  # the old gid has no group any more
    assert reset("", {"mode": "0710", "gr_name": "approvers"})  # no group named any more
    assert reset("", {"mode": "0710"})
    assert not reset(ADMINS, {"mode": "0710", "gr_name": ADMINS})  # the broker's own hand-over
    assert not reset(ADMINS, {"mode": "0700", "gr_name": "page-svc"})  # made once, not handed over
    assert not reset("", {"mode": "0700", "gr_name": "page-svc"})


def test_a_revoked_host_certificate_reaches_the_brokers_list(tmp_path):
    """The serial a site revoked is on the list the broker's host gets, signed by the site CA
    whose certificate is the bundle's tls_root, with a number above the last one; the broker's
    setting names the list only under a release stated to read it."""
    import datetime

    from collection_loader import init_collections
    from cryptography import x509

    from fundament_model.revocations import REVOKED_FILE
    from fundament_secrets import decode
    from fundament_secrets.generators import generator

    init_collections()
    from ansible_collections.fundament.core.plugins.action import site_ca_sign

    serial = "340282366920938463463374607431768211"

    def site_with(reads: bool | None, where: Path) -> Path:
        site = _site(where)
        (site / REVOKED_FILE).parent.mkdir(parents=True, exist_ok=True)
        (site / REVOKED_FILE).write_text(f"{serial} 2026-12-06T10:00:00Z\n")
        if reads is not None:
            services = yaml.safe_load((site / "services.yml").read_text())
            services["approvals"]["params"]["client_release"] = {
                "tag": "release-2026-12-17", "sha256": "a" * 64, "reads_tls_crl": reads}
            (site / "services.yml").write_text(yaml.safe_dump(services, sort_keys=False))
        return site

    older = _bound(site_with(False, tmp_path / "older"))
    assert "tls_crl" not in _render("page.json.j2", older)
    assert any("not stated to read the broker's list" in f
               for f in load_site(site_with(False, tmp_path / "again"), as_of=AS_OF).findings)

    reads = _bound(site_with(True, tmp_path / "reads"))
    assert _render("page.json.j2", reads)["tls_crl"] == "/etc/page/tls-crl.pem"
    assert reads["approval_broker_revoked"] == [{"serial": serial, "at": "2026-12-06T10:00:00Z"}]

    ca = decode("record", generator("x509-ca").generate()[0])
    ca_cert = x509.load_pem_x509_certificate(ca["certificate"].encode())
    args = {"revoked": reads["approval_broker_revoked"], "current": "", "days": 90,
            "renew_days": 30, "max_bytes": 16384}
    now = datetime.datetime.now(datetime.UTC)
    first, _ = site_ca_sign._crl(ca, args, now)
    later, _ = site_ca_sign._crl(ca, args, now + datetime.timedelta(days=1))
    lists = [x509.load_pem_x509_crl(p.encode()) for p in (first, later)]
    assert [r.serial_number for r in lists[1]] == [int(serial)]
    assert lists[1].is_signature_valid(ca_cert.public_key()) and lists[1].issuer == ca_cert.subject
    number = [c.extensions.get_extension_for_class(x509.CRLNumber).value.crl_number for c in lists]
    assert number[1] > number[0] > 0
