"""The base roles' model side: bound options, the five bindings, the FQDN, the predicates,
the automation key's public half, the projection of bound values (design note base-roles
1-2, 6)."""

from __future__ import annotations

import os
from dataclasses import replace

import pytest

from fundament_model import ModelError, host_slots, inventory, load_site
from fundament_model import bindings as bindings_module
from fundament_model.bindings import Lookup, Refusal, check_windows
from fundament_model.catalogue import product_catalogue
from fundament_model.inventory import lookup_expression
from fundament_model.profile_table import (
    PREDICATES,
    Param,
    bound_values,
    params_for,
    role_list,
)
from fundament_model.query import fqdn, names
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
        assert rows[role] == name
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


def test_bound_and_per_host_are_disjoint_and_declared():
    problems: list[str] = []
    specs = {"argument_specs": {"main": {"options": {
        "demo_a": {"type": "str", "default": ""}, "demo_b": {"type": "str", "default": ""}}}}}
    entry = role_entry("x.y.demo", specs, {"bound": ["demo_a", "demo_c"],
                                           "per_host": ["demo_a"]}, problems)
    assert problems == ["role x.y.demo: demo_a is bound and per_host; the binding is its one "
                        "writer",
                        "role x.y.demo: bound names demo_c, which the role does not declare"]
    assert entry["bound"] == ["demo_a", "demo_c"]


def test_a_binding_returning_one_key_too_many_or_too_few_fails(site, monkeypatch):
    real = bindings_module.bind_fail2ban
    monkeypatch.setattr(bindings_module, "bind_fail2ban",
                        lambda s, h: {**real(s, h), "fail2ban_extra": 1})
    _, problems = bound_values(site, "hv1")
    assert any("returns fail2ban_extra, fail2ban_ignore" in p for p in problems)
    monkeypatch.setattr(bindings_module, "bind_fail2ban", lambda s, h: {})
    _, problems = bound_values(site, "hv1")
    assert any("returns nothing" in p for p in problems)


def test_a_lookup_outside_the_hosts_slots_is_refused(site, monkeypatch):
    monkeypatch.setattr(bindings_module, "bind_disk_encryption", lambda s, h: {
        "disk_encryption_passphrase": Lookup("host/hv1/disk-passphrase"),
        "disk_encryption_tpm": True, "disk_encryption_kit_prefix": "/opt/fundament",
        "disk_encryption_textfile_dir": "/var/lib/node_exporter/textfile"})
    _, problems = bound_values(site, "desk1")
    assert any("looks up host/hv1/disk-passphrase, which is no slot of host desk1" in p
               for p in problems)


def test_every_lookup_a_binding_emits_is_in_the_hosts_slots(site, second):
    for s in (site, second):
        for host in s.hosts:
            for key, param in bound_values(s, host)[0].items():
                if isinstance(param.value, Lookup):
                    assert param.value.ref in host_slots(s, host), (host, key)


@pytest.mark.parametrize("rel, old, new", [
    ("site.yml", 'mirrors: {debian: "https://mirror.example.org/debian"}',
     'mirrors: {debian: "https://mirror.example.org/deb\\nian"}'),
    ("maintenance.yml", 'install: "*-*-* 05:00"', 'install: "*-*-* 05:00\\nX"'),
])
def test_a_control_character_in_a_bound_site_value_is_refused_at_load(copy, rel, old, new):
    copy.replace(rel, old, new)
    with pytest.raises(ModelError):
        copy.load()


def test_an_upstream_with_a_line_break_is_refused_on_a_converged_provider(copy_two):
    # The second site's hypervisor serves time; an appliance provider binds nothing.
    copy_two.replace("services.yml", "time:\n  type: ntp\n  provided_by: {host: hv1}\n",
                     "time:\n  type: ntp\n  provided_by: {host: hv1}\n"
                     '  params: {upstream: ["ntp.example.org\\nallow 0.0.0.0/0"]}\n')
    with pytest.raises(ModelError, match="upstream"):
        copy_two.load()


def test_a_bound_control_character_is_named(site, monkeypatch):
    real = bindings_module.bind_base
    monkeypatch.setattr(bindings_module, "bind_base",
                        lambda s, h: {**real(s, h), "base_locale": "C.UTF-8\nX=1"})
    _, problems = bound_values(site, "hv1")
    assert any("base_locale" in p and "control character" in p for p in problems)


# -- the bindings ----------------------------------------------------------------------

def test_bind_base(site, second):
    hv1 = params_for(site, "hv1")
    get = {k.rpartition(".")[2]: v for k, v in hv1.items()}
    assert get["base_fqdn"] == Param("hv1.admin.example.org", "binding")
    assert get["base_hosts_address"].value == "192.0.2.10"
    assert get["base_mirror_debian"].value == "https://mirror.example.org/debian"
    assert get["base_consoles"].value == ["ttyS1", "tty0"] and get["base_machine"].value
    assert get["base_time_upstream"].value == [] and get["base_time_allow"].value == []
    assert get["base_time_servers"].value  # the firewall's ntp addresses
    fw_sources = bindings_module.bind_base(site, "jump")
    assert fw_sources["base_consoles"] == [] and not fw_sources["base_machine"]
    # A provider follows its upstream and serves its endpoints' segments.
    hv = bindings_module.bind_base(second, "hv1")
    assert hv["base_time_allow"] == ["198.51.100.0/26", "2001:db8:1:10::/64"]
    assert "198.51.100.10" not in hv["base_time_servers"]  # never itself


def test_values_and_levels_of_the_hypervisor_class(site, second):
    for s in (site, second):
        hv1 = params_for(s, "hv1")
        assert hv1["fundament.linux.base.base_journal_cap"] == Param("8G", "product-class")
        assert hv1["fundament.linux.base.base_set_hostname"] == Param(False, "product-class")
        assert hv1["fundament.linux.base.base_hosts_loopback"] == Param(False, "product-class")
    desk = params_for(site, "desk1")
    assert desk["fundament.linux.base.base_journal_cap"] == Param("1G", "default")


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


def test_bind_fail2ban_is_the_admin_sources(site):
    assert bindings_module.bind_fail2ban(site, "hv1")["fail2ban_ignore"] == [
        "192.0.2.0/26", "198.51.100.128/26", "2001:db8:0:10::/64", "2001:db8:0:40::/64"]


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


@pytest.mark.parametrize("windows, problem", [
    ({"refresh": "*-*-* 04:40", "install": "*-*-* 05:00", "apply": "Sun 06:00",
      "jitter": "30m"}, "does not close before"),
    ({"refresh": "04:00", "install": "Mon,Sun 04:10", "apply": "Sun 06:00",
      "jitter": "1h"}, "(Mon refresh, Mon install)"),
    ({"refresh": "*-*-* 4:00", "install": "*-*-* 05:00", "apply": "Sun 06:00",
      "jitter": "30m"}, "is not a window"),
    ({"refresh": "*-*-* 24:00", "install": "*-*-* 05:00", "apply": "Sun 06:00",
      "jitter": "30m"}, "is not a window"),
    ({"refresh": "*-*-* 04:00", "install": "*-*-* 05:00", "apply": "Sun 06:00",
      "jitter": "30 m"}, "is not a delay"),
    ({"refresh": "*-*-* 04:00", "install": "*-*-* 05:00", "apply": "Sunday",
      "jitter": "30m"}, "is not a window"),
])
def test_window_grammar_and_refresh_before_install(windows, problem):
    with pytest.raises(ModelError, match=problem.replace("(", "\\(").replace(")", "\\)")):
        check_windows(windows, "x")


def test_windows_that_hold(site, second):
    check_windows({"refresh": "Sat 23:00", "install": "Sun 01:10", "apply": "Sun 06:00",
                   "jitter": "2h"}, "x")  # across midnight, closed before the install
    check_windows(dict(second.maintenance.windows), "x")  # 02:00 + 1h closes at 03:00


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

def test_fqdn_is_a_name_the_resolver_answers(site, second):
    for s in (site, second):
        for host in s.hosts:
            name = fqdn(s, host)
            if name is not None:
                assert name in {n.fqdn for n in names(s, host)}, host
    assert fqdn(site, "desk1") == "desk1.office.example.org"
    assert fqdn(site, "robot1") is None  # backend only, no zone


def test_a_host_without_an_fqdn_binds_empty(site):
    nameless = replace(site, segments={k: replace(v, zone=None) for k, v in
                                       site.segments.items()}, cache={})
    out = bindings_module.bind_base(nameless, "jump")
    assert (out["base_fqdn"], out["base_hosts_address"]) == ("", "")


# -- predicates ------------------------------------------------------------------------

def test_encrypted_layout_and_kernel_audit(site):
    assert PREDICATES["encrypted_layout"](site, "desk1")
    assert not PREDICATES["encrypted_layout"](site, "hv1")
    assert not PREDICATES["encrypted_layout"](site, "jump")  # a container installs nothing
    assert PREDICATES["kernel_audit"](site, "hv1") and PREDICATES["kernel_audit"](site, "spoke1")
    assert not PREDICATES["kernel_audit"](site, "jump")
    assert not PREDICATES["kernel_audit"](site, "fw")


def test_ssh_beyond_segment_both_ways_on_one_flow_edit(copy_two):
    loaded = copy_two.load()
    assert not PREDICATES["ssh_beyond_segment"](loaded, "desk1")
    assert "fundament.linux.fail2ban" not in {e.role for e in role_list(loaded, "desk1")}
    copy_two.append("policy.yml", "  guests-ssh: {from: {segment: guest}, to: {service: sshd},"
                                  " action: allow}\n")
    edited = copy_two.load()
    assert PREDICATES["ssh_beyond_segment"](edited, "desk1")
    assert "fundament.linux.fail2ban" in {e.role for e in role_list(edited, "desk1")}


def test_ssh_beyond_segment_on_the_first_site(site):
    assert PREDICATES["ssh_beyond_segment"](site, "hv1")  # the admin pool reaches it
    assert not PREDICATES["ssh_beyond_segment"](site, "fw")  # provides no ssh service


# -- the automation key's public half ---------------------------------------------------

def test_the_public_half_is_read_at_load(copy):
    assert copy.load().automation_public is None  # absent: not a problem
    _public(copy.root, KEY + "\n")
    loaded = copy.load()
    assert loaded.automation_public == KEY
    assert bindings_module.bind_admin_keys(loaded, "hv1")["admin_keys_automation_key"] == KEY


@pytest.mark.parametrize("text", [
    KEY + "\n" + KEY + "\n",  # two lines
    KEY + "\ngarbage\n",
    "command=\"x\" " + KEY + "\n",  # options before the key
    "not a key\n",
])
def test_a_public_half_that_is_not_one_key_line_is_refused(copy, text):
    _public(copy.root, text)
    with pytest.raises(ModelError, match="automation-key.pub is not one whole SSH public key"):
        copy.load()


def test_a_public_half_that_is_a_link_is_refused(copy, tmp_path):
    target = tmp_path / "elsewhere.pub"
    target.write_text(KEY + "\n")
    (copy.root / "public" / "site").mkdir(parents=True)
    os.symlink(target, copy.root / "public" / "site" / "automation-key.pub")
    with pytest.raises(ModelError, match="is not a regular file"):
        copy.load()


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


def test_a_mirror_is_https_or_signed_http_and_nothing_else(copy):
    copy.replace("site.yml", "https://mirror.example.org/debian", "ftp://mirror.example.org/debian")
    with pytest.raises(ModelError, match="neither https nor http"):
        copy.load()


def test_the_product_rows_carry_their_reasons():
    rows = {r.role: r for r in product_catalogue().profiles["base"]}
    for role in ("fundament.linux.unattended_updates", "fundament.linux.disk_encryption"):
        assert rows[role].after == ("fundament.linux.host_kit",) and rows[role].why
    assert rows["fundament.linux.disk_encryption"].phase == "harden"  # D1
    assert (rows["fundament.linux.fail2ban"].when, rows["fundament.linux.auditd"].when,
            rows["fundament.linux.disk_encryption"].when) == (
        "ssh_beyond_segment", "kernel_audit", "encrypted_layout")


def test_the_site_loads_unchanged_with_the_product_layer(sites_dir):
    assert load_site(sites_dir / "example").automation_public is None


# -- decision 51 -----------------------------------------------------------------------

def _relinked(site, link: str):
    """The second site with its cluster on another segment, past the loader."""
    cluster = replace(site.virt.clusters["pair"], link=link)
    return replace(site, virt=replace(site.virt, clusters={"pair": cluster}), cache={})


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


def test_d2_a_hypervisor_without_a_cluster_attachment_is_a_load_finding(second, site):
    from fundament_model.inventory import check_findings, refused_inputs

    moved = _relinked(second, "backend")  # hv2 holds no backend attachment
    refusal = bindings_module.hosts_address(moved, "hv2")
    assert isinstance(refusal, Refusal) and "never to 127.0.1.1" in refusal.why
    found = refused_inputs(moved)
    assert "fundament.linux.base.base_hosts_address" in found["hv2"]
    assert "hv1" not in found or "fundament.linux.base.base_hosts_address" not in found["hv1"]
    assert refusal.why in check_findings(moved)
    # Outside a cluster the FQDN's attachment; without one, a finding again.
    nameless = replace(site, segments={k: replace(v, zone=None) for k, v in
                                       site.segments.items()}, cache={})
    assert isinstance(bindings_module.hosts_address(nameless, "hv1"), Refusal)
    proj = inventory(moved).hosts["hv2"]
    assert "base_hosts_address" not in proj  # no value, never a fallback
    assert proj["fundament_params"]["fundament.linux.base.base_hosts_address"]["refused"]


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


@pytest.mark.parametrize("value, signed, problem", [
    ("http://mirror.example.org/debian", False, "the scheme is not https"),
    ("http://mirror.example.org/debian", True, None),
    ("https://mirror.example.org/debian", True, None),
    ("ftp://mirror.example.org/debian", True, "neither https nor http"),
])
def test_http_only_on_a_signed_url(value, signed, problem):
    from fundament_model.params import url_problem

    got = url_problem(value, signed)
    assert (got is None) if problem is None else (problem in got)


def test_an_http_mirror_loads_on_the_signed_option(copy):
    copy.replace("site.yml", "https://mirror.example.org/debian", "http://mirror.example.org/debian")
    spec = product_catalogue().roles["fundament.linux.base"].params["base_mirror_debian"]
    assert spec.type == "url" and spec.signed
    assert params_for(copy.load(), "hv1")["fundament.linux.base.base_mirror_debian"].value == \
        "http://mirror.example.org/debian"


def test_an_http_url_on_an_unsigned_option_is_refused_at_load(copy):
    copy.replace("catalogue/profiles.yml",
                 "  workstation: {params: {example.site.journal.journal_cap: 2G}}",
                 "  workstation: {params: {example.site.journal.journal_cap: 2G,\n"
                 "    fundament.linux.host_kit.host_kit_uv_mirror: http://mirror.example.org/uv}}")
    with pytest.raises(ModelError, match="host_kit_uv_mirror.*the scheme is not https"):
        copy.load()


def test_signed_names_a_url_option():
    problems: list[str] = []
    specs = {"argument_specs": {"main": {"options": {"demo_a": {"type": "str", "default": ""}}}}}
    role_entry("x.y.demo", specs, {"signed": ["demo_a"]}, problems)
    assert problems == ["role x.y.demo: signed names demo_a, which url does not list"]


# -- review L1: a weekly timeline -------------------------------------------------------

@pytest.mark.parametrize("refresh, install, jitter, holds", [
    ("Mon 23:50", "Tue 00:05", "30m", False),  # crosses midnight into the install
    ("*-*-* 23:00", "*-*-* 01:00", "30m", True),  # closes two hours before
    ("Sun 23:30", "Mon 00:10", "1h", False),  # across the week's end
    ("*-*-* 02:00", "*-*-* 03:00", "1h", True),  # closes as the install opens
    ("*-*-* 05:00", "*-*-* 05:00", "1s", False),  # the same start
    ("Sat 23:00", "Sun 00:10", "2h", False),
])
def test_l1_refresh_and_install_on_a_weekly_timeline(refresh, install, jitter, holds):
    windows = {"refresh": refresh, "install": install, "apply": "Sun 06:00", "jitter": jitter}
    if holds:
        check_windows(windows, "x")
    else:
        with pytest.raises(ModelError, match="does not close before"):
            check_windows(windows, "x")


@pytest.mark.parametrize("where", ["public", "public/site"])
def test_a_linked_public_directory_is_refused(copy, tmp_path, where):
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "site").mkdir(parents=True)
    (elsewhere / "site" / "automation-key.pub").write_text(KEY + "\n")
    if where == "public":
        (copy.root / "public" / "realm-ca.pem").rename(elsewhere / "realm-ca.pem")
        (copy.root / "public").rmdir()
        os.symlink(elsewhere, copy.root / "public")
    else:
        os.symlink(elsewhere / "site", copy.root / "public" / "site")
    with pytest.raises(ModelError, match="link"):
        copy.load()
