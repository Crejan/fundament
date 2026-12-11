"""The base roles' model side: bound options, the five bindings, the FQDN, the predicates,
the automation key's public half, the projection of bound values."""

from __future__ import annotations

from dataclasses import replace

import pytest

from fundament_model import ModelError, host_slots, inventory
from fundament_model import bindings as bindings_module
from fundament_model.bindings import Lookup, Refusal
from fundament_model.catalogue import product_catalogue
from fundament_model.inventory import lookup_expression
from fundament_model.profile_table import (
    PREDICATES,
    Param,
    bound_values,
    params_for,
    role_list,
)
from fundament_model.rolespecs import role_entry

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleAutomationKey fundament@controller"
BINDINGS = {"base": "fundament.linux.base", "admin_keys": "fundament.linux.admin_keys",
            "fail2ban": "fundament.linux.fail2ban",
            "unattended_updates": "fundament.linux.unattended_updates",
            "disk_encryption": "fundament.linux.disk_encryption"}


def _public(root, text: str) -> None:
    path = root / "public" / "site"
    path.mkdir(parents=True, exist_ok=True)
    (path / "automation-key.pub").write_text(text)


# -- bound options ---------------------------------------------------------------------

def test_every_bound_row_names_its_binding_and_the_keys_equal_the_bound_set(site, second):
    cat = product_catalogue()
    rows = {r.role: r.bind for r in cat.profiles["base"]}
    for name, role in BINDINGS.items():
        assert rows[role] == (name,)
        assert cat.roles[role].bound, role
    for s in (site, second):
        for host in s.hosts:
            entries = {e.role for e in role_list(s, host)}
            for name, role in BINDINGS.items():
                if role in entries:
                    out = getattr(bindings_module, f"bind_{name}")(s, host)
                    assert set(out) == s.catalogue.roles[role].bound, (host, role)


@pytest.mark.parametrize("rel, where", [
    ("catalogue/profiles.yml", "profiles.yml site class workstation"),
    ("catalogue/hardware/generic-server.yml", "hardware generic-server"),
])
def test_no_level_sets_a_bound_option(copy, rel, where):
    if rel.endswith("profiles.yml"):
        copy.replace(rel, "  workstation: {params: {example.site.journal.journal_cap: 2G}}",
                     "  workstation: {params: {example.site.journal.journal_cap: 2G,\n"
                     "                         fundament.linux.base.base_fqdn: x.example.org}}")
    else:
        copy.append(rel, "  fundament.linux.base.base_timezone: Etc/UTC\n")
    with pytest.raises(ModelError) as caught:
        copy.load()
    assert any(where in p and "base_" in p and "is bound" in p for p in caught.value.problems)


def test_a_host_cannot_set_a_bound_option(copy):
    copy.append("hosts/desk1.yml", "  fundament.linux.disk_encryption.disk_encryption_tpm: false\n")
    with pytest.raises(ModelError, match="disk_encryption_tpm is bound"):
        copy.load()


def test_bound_names_declared_options():
    problems: list[str] = []
    specs = {"argument_specs": {"main": {"options": {
        "demo_a": {"type": "str", "default": ""}, "demo_b": {"type": "str", "default": ""}}}}}
    entry = role_entry("x.y.demo", specs, {"bound": ["demo_a", "demo_c"]}, problems)
    assert problems == ["role x.y.demo: bound names demo_c, which the role does not declare"]
    assert entry["bound"] == ["demo_a", "demo_c"]


def test_a_binding_returning_one_key_too_many_or_too_few_fails(site, monkeypatch):
    real = bindings_module.bind_fail2ban
    monkeypatch.setattr(bindings_module, "bind_fail2ban",
                        lambda s, h: {**real(s, h), "fail2ban_extra": 1})
    _, problems = bound_values(replace(site), "hv1")
    assert any("returns fail2ban_extra, fail2ban_ignore" in p for p in problems)
    monkeypatch.setattr(bindings_module, "bind_fail2ban", lambda s, h: {})
    _, problems = bound_values(replace(site), "hv1")
    assert any("returns nothing" in p for p in problems)


def test_a_lookup_outside_the_hosts_slots_is_refused(site, monkeypatch):
    monkeypatch.setattr(bindings_module, "bind_disk_encryption", lambda s, h: {
        "disk_encryption_passphrase": Lookup("host/hv1/disk-passphrase"),
        "disk_encryption_install_passphrase": "",
        "disk_encryption_tpm": True, "disk_encryption_kit_prefix": "/opt/fundament",
        "disk_encryption_textfile_dir": "/var/lib/node_exporter/textfile"})
    _, problems = bound_values(replace(site), "desk1")
    assert any("looks up host/hv1/disk-passphrase, which is no slot of host desk1" in p
               for p in problems)


def test_every_lookup_a_binding_emits_is_in_the_hosts_slots(site, second):
    for s in (site, second):
        for host in s.hosts:
            for key, param in bound_values(s, host)[0].items():
                if isinstance(param.value, Lookup):
                    assert param.value.ref in host_slots(s, host), (host, key)


# -- the bindings ----------------------------------------------------------------------

def test_bind_base(site, second):
    hv1 = params_for(site, "hv1")
    get = {k.rpartition(".")[2]: v for k, v in hv1.items()}
    assert get["base_fqdn"] == Param("hv1.admin.example.org", "binding")
    assert get["base_hosts_address"].value == "192.0.2.10"
    assert get["base_mirror_debian"].value == "https://mirror.example.org/debian"
    assert get["base_machine"].value
    assert get["boot_consoles"].value == ["ttyS1", "tty0"]
    assert get["base_time_upstream"].value == [] and get["base_time_allow"].value == []
    assert get["base_time_servers"].value  # the firewall's ntp addresses
    fw_sources = bindings_module.bind_base(site, "jump")
    assert not fw_sources["base_machine"]
    # A provider follows its upstream and serves its endpoints' segments.
    hv = bindings_module.bind_base(second, "hv1")
    assert hv["base_time_allow"] == ["198.51.100.0/26", "2001:db8:1:10::/64"]
    assert "198.51.100.10" not in hv["base_time_servers"]  # never itself


def test_bind_admin_keys_root_persons_and_the_home_fallback(site, copy):
    out = bindings_module.bind_admin_keys(site, "hv1")
    assert out["admin_keys_root_persons"] == [
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKeyAlice alice@example.org"]
    # No half written yet: a refusal naming the file, never a key file without it.
    assert isinstance(out["admin_keys_automation_key"], Refusal)
    assert "public/site/automation-key.pub is missing" in out["admin_keys_automation_key"].why
    assert out["admin_keys_home_fallback"]  # the hypervisor keeps local homes
    # The workstation class mounts the homes share at /home: no fallback to a share.
    assert not bindings_module.bind_admin_keys(site, "desk1")["admin_keys_home_fallback"]
    # A disabled person with root is absent.
    copy.replace("persons.yml", "  enabled: false\n", "  enabled: false\n  root: true\n")
    loaded = copy.load()
    assert bindings_module.bind_admin_keys(loaded, "hv1")["admin_keys_root_persons"] == \
        out["admin_keys_root_persons"]
    # Moving the share off /home gives the workstation its fallback back.
    copy.replace("storage.yml", "mount: {path: /home,", "mount: {path: /srv/homes,")
    assert bindings_module.bind_admin_keys(copy.load(), "desk1")["admin_keys_home_fallback"]


def test_bind_unattended_updates(site, second):
    hv1 = bindings_module.bind_unattended_updates(site, "hv1")
    assert (hv1["unattended_updates_refresh"], hv1["unattended_updates_install"],
            hv1["unattended_updates_jitter"]) == ("*-*-* 04:00", "*-*-* 05:00", "30m")
    assert hv1["unattended_updates_kernel_hold"] == {
        "series": "6.8", "reason": "the board hangs on the next series"}
    assert hv1["unattended_updates_kit_prefix"] == "/opt/fundament"
    desk = bindings_module.bind_unattended_updates(second, "desk1")
    assert desk["unattended_updates_kernel_hold"] == {"series": "", "reason": ""}
    # Without a maintenance.yml the role's defaults, from the catalogue, are the windows.
    bare = replace(site, maintenance=None)
    assert bindings_module.bind_unattended_updates(bare, "hv1")["unattended_updates_refresh"] \
        == site.catalogue.roles["fundament.linux.unattended_updates"].params[
            "unattended_updates_refresh"].default


def test_a_bad_window_fails_the_load(copy):
    copy.replace("maintenance.yml", 'refresh: "*-*-* 04:00"', 'refresh: "*-*-* 04:45"')
    with pytest.raises(ModelError, match="does not close before the install window"):
        copy.load()


def test_bind_disk_encryption(site):
    out = bindings_module.bind_disk_encryption(site, "desk1")
    assert out["disk_encryption_passphrase"] == Lookup("host/desk1/disk-passphrase")
    assert out["disk_encryption_tpm"] is True  # the desktop row's tpm
    assert out["disk_encryption_textfile_dir"] == "/var/lib/node_exporter/textfile"


# -- the FQDN --------------------------------------------------------------------------


# -- predicates ------------------------------------------------------------------------

def test_encrypted_layout_and_kernel_audit(site):
    assert PREDICATES["encrypted_layout"](site, "desk1")
    assert not PREDICATES["encrypted_layout"](site, "hv1")
    assert not PREDICATES["encrypted_layout"](site, "jump")  # a container installs nothing
    assert PREDICATES["kernel_audit"](site, "hv1") and PREDICATES["kernel_audit"](site, "spoke1")
    assert not PREDICATES["kernel_audit"](site, "jump")
    assert not PREDICATES["kernel_audit"](site, "fw")


# -- the automation key's public half ---------------------------------------------------

def test_the_public_half_is_read_at_load(copy):
    assert copy.load().automation_public is None  # absent: not a problem
    _public(copy.root, KEY + "\n")
    loaded = copy.load()
    assert loaded.automation_public == KEY
    assert bindings_module.bind_admin_keys(loaded, "hv1")["admin_keys_automation_key"] == KEY


# -- the projection --------------------------------------------------------------------

def test_the_projection_carries_bound_values_and_records_the_lookup(site, second):
    inv = inventory(site)
    desk = inv.hosts["desk1"]
    assert desk["base_fqdn"] == "desk1.office.example.org"
    assert desk["disk_encryption_passphrase"] == lookup_expression("host/desk1/disk-passphrase")
    assert inv.lookups["desk1"]["disk_encryption_passphrase"] == "host/desk1/disk-passphrase"
    assert desk["fundament_params"]["fundament.linux.disk_encryption.disk_encryption_passphrase"] \
        == {"secret": "host/desk1/disk-passphrase", "level": "binding"}
    assert desk["fundament_params"]["fundament.linux.base.base_fqdn"] == {
        "value": "desk1.office.example.org", "level": "binding"}
    assert "disk_encryption_passphrase" not in inv.hosts["hv1"]
    assert all("disk_encryption_passphrase" not in v for v in inventory(second).lookups.values())

def _relinked(site, link: str):
    """The second site with its cluster on another segment, past the loader."""
    cluster = replace(site.virt.clusters["pair"], link=link)
    return replace(site, virt=replace(site.virt, clusters={"pair": cluster}))


def test_d2_the_hosts_address_is_the_cluster_attachment_from_the_model(second):
    from fundament_model.query import address

    hv1 = params_for(second, "hv1")
    assert hv1["fundament.linux.base.base_hosts_loopback"] == Param(False, "product-class")
    assert hv1["fundament.linux.base.base_hosts_address"] == Param(
        address(second, "hv1", "admin"), "binding")  # the cluster's link segment
    moved = _relinked(second, "backend")
    assert bindings_module.hosts_address(moved, "hv1") == address(moved, "hv1", "backend")
    # A host whose class keeps the loopback line binds no address.
    assert params_for(second, "desk1")["fundament.linux.base.base_hosts_address"].value == ""


def test_d5_a_missing_half_loads_and_the_binding_refuses_naming_the_file(site, copy):
    from fundament_model.inventory import refused_inputs

    assert site.automation_public is None  # loads
    found = refused_inputs(site)["hv1"]["fundament.linux.admin_keys.admin_keys_automation_key"]
    assert "public/site/automation-key.pub is missing" in found
    assert "admin_keys_automation_key" not in inventory(site).hosts["hv1"]
    _public(copy.root, KEY + "\n")
    loaded = copy.load()
    assert "hv1" not in refused_inputs(loaded)
    assert inventory(loaded).hosts["hv1"]["admin_keys_automation_key"] == KEY




def test_log_sink_listens_on_udp_only_when_its_service_declares_it(site, copy):
    assert bindings_module.bind_log_aggregator(site, "store")["log_aggregator_udp_port"] == 0
    copy.replace("services.yml", "  params: {transport: plain-tcp}\n",
                 "  params: {transport: plain-tcp}\n"
                 "  endpoints:\n    udp: {port: 5514, proto: udp}\n")
    out = bindings_module.bind_log_aggregator(copy.load(), "store")
    assert (out["log_aggregator_udp_port"], out["log_aggregator_tcp_port"]) == (5514, 514)
