"""The profile table: rows, a host's role list, its parameter values, tiers."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest

from fundament_model import (
    ModelError,
    Param,
    RoleEntry,
    load_site,
    params_for,
    params_redundant,
    product_catalogue,
    profiles,
    realm_member,
    reboot_tiers,
    role_list,
    tier_of,
)
from fundament_model._check import Check
from fundament_model.catalogue import _profiles
from fundament_model.entities import PHASES
from fundament_model.profile_table import PREDICATES

LAPTOP = "  laptop: {params: {example.site.journal.journal_forward: true}}"


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_the_product_table(site):
    cat = product_catalogue()
    assert cat.phases == PHASES
    assert [r.role for r in cat.profiles["base"]] == [f"fundament.linux.{r}" for r in (
        "base", "host_kit", "boot")] + ["fundament.network.wireguard"] + [
        f"fundament.linux.{r}" for r in (
        "udev_rules", "group_limits", "sshd", "ssh_host_key",
        "admin_keys",
        "local_accounts",
        "ldap_client",
        "host_tls", "ca_trust",
        "unattended_updates",
        "monitored_job", "ufw_base", "ssh_server", "ssh_host_cert", "fail2ban", "auditd",
        "disk_encryption")] + [
        f"fundament.edge.{r}" for r in (
            "acme_run_timer", "acme_issuer", "acme_cert", "nginx_reverse_proxy", "docs_portal")] + [
        "fundament.virt.qnetd", "fundament.network.mesh_peer",
        "fundament.network.dns_zone", "fundament.network.unbound_resolver",
        "fundament.network.unbound_stub_zones", "fundament.network.split_dns",
        "fundament.identity.step_ca", "fundament.identity.approval_broker",
        "fundament.workstation.player", "fundament.identity.porter"] + [
        f"fundament.enroll.{r}" for r in ("pxe_server", "meshcentral")] + [
        "fundament.edge.zulip", "fundament.cloud.booking", "fundament.cloud.node_anchor",
        "fundament.network.ikev2_responder", "fundament.network.wg_fallback_ssh",
        "fundament.workstation.seat_manager",
        "fundament.workstation.place",
        "fundament.edge.cert_receive",
        "fundament.enroll.bmc_setup"]
    assert [r.role for r in cat.profiles["directory-client"]] == [
        f"fundament.linux.{r}" for r in ("identity_client", "login_gate", "ticket_sync")]
    assert {r.when for r in cat.profiles["directory-client"]} == {"realm_member"}
    assert cat.classes["managed"].os_profiles == {
        "debian": ("base", "storage", "network-machine", "observability"),
        "ubuntu": ("base", "storage", "network-machine", "observability"),
        "rhel": ("base", "storage", "observability")}
    assert cat.classes["directory-client"].profiles == ("directory-client",)
    # The site's rows sort after the product's.
    assert min(r.position for r in site.catalogue.profiles["kiosk"]) >= sum(
        len(rows) for rows in cat.profiles.values())


def _without_hubs(entries):
    """The list without the observability rows, which every managed host grows."""
    return tuple(e for e in entries if not e.role.startswith("fundament.observability."))


def test_a_host_role_list_in_phase_then_table_order(site):
    assert _without_hubs(role_list(site, "hv1")) == (
        RoleEntry("fundament.linux.base", "os", ()),
        RoleEntry("fundament.linux.host_kit", "os", ()),
        RoleEntry("fundament.linux.boot", "os", ()),
        RoleEntry("fundament.linux.udev_rules", "os", ()),
        RoleEntry("fundament.network.interface_pinning", "os", ()),
        RoleEntry("fundament.virt.proxmox", "os", ()),
        RoleEntry("example.site.realtime", "os", ()),
        RoleEntry("fundament.linux.sshd", "access", ()),
        RoleEntry("fundament.linux.admin_keys", "access", ()),
        RoleEntry("fundament.storage.zfs_pool", "storage", ()),
        RoleEntry("fundament.storage.nfs_client", "storage", ()),  # the hypervisor's share
        RoleEntry("fundament.storage.backup", "storage", ()),
        RoleEntry("fundament.virt.container_state_datasets", "storage", ()),
        RoleEntry("example.site.vault_agent", "storage", ()),  # backups_on hv1
        RoleEntry("example.site.site_psu", "storage", ()),  # the board's BMC sensors
        RoleEntry("fundament.edge.acme_run_timer", "service", ()),  # the issuer's node
        RoleEntry("fundament.enroll.pxe_server", "service", ()),
        RoleEntry("fundament.storage.nfs_scratch", "service", ()),  # the scratch pool's host
        RoleEntry("fundament.storage.homes", "service", ()),
        RoleEntry("fundament.virt.lxc_container", "service", ()),  # guests on hv1
        RoleEntry("fundament.virt.proxmox_vm", "service", ()),
        RoleEntry("fundament.virt.proxmox_backup_job", "service", ()),  # its weekly dump
        RoleEntry("fundament.linux.monitored_job", "observe", ()),  # its snapshot job
        RoleEntry("fundament.storage.backup_seed", "observe", ()),  # after every service role
        RoleEntry("fundament.network.lldp", "observe", ()),
        RoleEntry("example.site.site_diag", "observe", ()),  # after the PSU exporter, by phase
        RoleEntry("fundament.linux.unattended_updates", "harden", ()),
        RoleEntry("fundament.linux.ssh_host_cert", "harden", ()),  # every site has its CA
        RoleEntry("fundament.linux.fail2ban", "harden", ()),
        RoleEntry("fundament.linux.auditd", "harden", ()),  # no encrypted class: no disk role
        RoleEntry("fundament.virt.proxmox_firewall", "harden", ()))
    assert [e.role for e in _without_hubs(role_list(site, "desk1"))] == [
        "fundament.linux.base", "fundament.linux.host_kit", "fundament.linux.boot",
        "fundament.linux.udev_rules", "fundament.linux.group_limits",
        "fundament.linux.performance", "fundament.linux.dkms_signing",
        "fundament.linux.dkms_module",
        "fundament.workstation.realtime_limits", "fundament.workstation.rt_tools",
        "fundament.network.network_interfaces", "example.site.journal",
        "example.site.gpu_driver", "example.site.nic_module", "fundament.linux.sshd",
        "fundament.linux.admin_keys",
        # A site row on a product predicate sorts after the product rows of its phase.
        "fundament.linux.identity_client", "fundament.linux.login_gate",
        "example.site.dir_client", "fundament.storage.nfs_client",
        "fundament.linux.user_scratch",  # /home is a share: caches go to the local disk
        "fundament.linux.ticket_sync",
        "fundament.linux.app_updates", "fundament.workstation.developer",
        "fundament.workstation.user_proxy", "fundament.network.workstation_network",
        "fundament.network.ptp", "fundament.network.lldp", "fundament.linux.unattended_updates",
        "fundament.linux.ufw_base",
        "fundament.linux.ssh_server", "fundament.linux.ssh_host_cert", "fundament.linux.fail2ban",
        "fundament.linux.auditd",
        "fundament.linux.disk_encryption"]
    assert role_list(site, "desk1")[12].tags == ("drivers",)
    assert profiles(site, "desk1") == ("base", "directory-client", "workstation", "storage",
                                       "network-machine", "network-endpoint", "observability",
                                       "laptop")


def test_predicates_select_rows(site, second, copy):
    assert realm_member(site, "desk1") and not realm_member(site, "hv1")
    assert not realm_member(second, "desk1")  # a local site has no realm to join
    # Homes on a share another host serves; the second site's share is not at /home.
    assert PREDICATES["network_homes"](site, "desk1")
    assert not PREDICATES["network_homes"](site, "hv1")
    assert not PREDICATES["network_homes"](second, "desk1")
    # The second site's board has no GPU: the kiosk row stays out.
    assert [e.role for e in _without_hubs(role_list(second, "desk1"))] == [
        "fundament.linux.base", "fundament.linux.host_kit", "fundament.linux.boot",
        "fundament.linux.udev_rules", "fundament.linux.group_limits",
        "fundament.linux.performance", "fundament.linux.dkms_signing",
        "fundament.workstation.realtime_limits", "fundament.workstation.rt_tools",
        "fundament.network.network_interfaces", "example.site.journal",
        "fundament.linux.sshd", "fundament.linux.admin_keys", "fundament.linux.local_accounts",
        # site-ca: the family share is NFS inside mutual TLS, on the host's certificate.
        "fundament.linux.host_tls", "fundament.storage.nfs_tls", "fundament.storage.nfs_client",
        "fundament.linux.app_updates", "fundament.workstation.developer",
        "fundament.workstation.user_proxy", "fundament.network.workstation_network",
        "fundament.network.ptp", "fundament.network.lldp", "fundament.linux.unattended_updates",
        "fundament.linux.ufw_base", "fundament.linux.ssh_server", "fundament.linux.ssh_host_cert",
        "fundament.linux.auditd"]
    copy.replace("catalogue/hardware/generic-desktop.yml",
                 "gpu: {vendor: example-gpu, driver: example-proprietary}\n", "")
    copy.replace("catalogue/hardware/generic-server.yml", "sensors: true", "sensors: false")
    loaded = copy.load()
    assert "example.site.gpu_driver" not in [e.role for e in role_list(loaded, "desk1")]
    assert "example.site.site_psu" not in [e.role for e in role_list(loaded, "hv1")]


def test_a_role_two_profiles_list_runs_once(copy):
    copy.replace("catalogue/profiles.yml", "  edge:\n",
                 "  edge:\n    - {role: example.site.journal, phase: harden}\n")
    copy.replace("hosts/desk1.yml", "classes: [laptop]", "classes: [laptop, edge-node]")
    copy.replace("catalogue/classes.yml", "  kinds: [cloud_vm]\n  implies: [managed]\n",
                 "  implies: [managed]\n")
    roles = [e for e in role_list(copy.load(), "desk1") if e.role == "example.site.journal"]
    assert roles == [RoleEntry("example.site.journal", "os", ())]  # the earliest row


def test_values_and_their_levels(site, second):
    hv1 = params_for(site, "hv1")
    assert hv1["example.site.realtime.realtime_governor"] == Param("performance", "hardware")
    assert hv1["example.site.realtime.realtime_isolcpus"] == Param("2-15", "cpu")
    assert hv1["example.site.realtime.realtime_tuning"] == Param(
        {"irq_affinity": "", "latency_us": 20}, "hardware")  # a record, filled in
    assert hv1["example.site.site_diag.site_diag_timeout"] == Param(60, "site-class")
    assert hv1["example.site.vault_agent.vault_agent_nice"] == Param(10, "default")
    desk = params_for(site, "desk1")
    assert desk["example.site.journal.journal_cap"] == Param("4G", "host")  # over 2G
    assert desk["example.site.journal.journal_forward"] == Param(True, "site-class")
    assert "example.site.kiosk.kiosk_idle_minutes" not in desk  # a role it does not run
    assert params_for(second, "desk1")["example.site.journal.journal_cap"] == Param(
        "8G", "site-class")


def test_a_product_class_value_sits_under_the_site_class(sites_dir):
    product = replace(product_catalogue(), class_params={
        "workstation": {"example.site.journal.journal_forward": False},
        "managed": {"fundament.linux.host_kit.host_kit_keep_builds": 3}})
    # The product layer names a fixture role here only because the test builds it.
    site = load_site(sites_dir / "example", product=product)
    desk = params_for(site, "desk1")
    assert desk["fundament.linux.host_kit.host_kit_keep_builds"] == Param(3, "product-class")
    assert desk["example.site.journal.journal_forward"] == Param(True, "site-class")


def test_two_classes_disagreeing_with_nothing_above_are_refused(copy):
    copy.replace("catalogue/profiles.yml", LAPTOP,
                 "  laptop: {params: {example.site.journal.journal_forward: true,\n"
                 "                    example.site.journal.journal_cap: 3G}}")
    copy.replace("hosts/desk1.yml", "params:\n  example.site.journal.journal_cap: 4G\n", "")
    fails(copy, "host desk1: example.site.journal.journal_cap: site-class values disagree "
                "(laptop '3G', workstation '2G')")


def test_a_host_value_decides_between_classes(copy):
    copy.replace("catalogue/profiles.yml", LAPTOP,
                 "  laptop: {params: {example.site.journal.journal_forward: true,\n"
                 "                    example.site.journal.journal_cap: 3G}}")
    assert params_for(copy.load(), "desk1")["example.site.journal.journal_cap"].value == "4G"


class _Store:
    def exists(self, ref):
        return True

    def walk_warnings(self):
        return []


def test_a_required_option_no_level_sets_loads_and_refuses_its_host_at_preflight(copy):
    from fundament_cli.converge import preflight
    from fundament_model.inventory import inventory
    from fundament_model.secret_slots import run_slots

    copy.role("example.site.edge_agent", {"edge_agent_token_file": {"type": "str"}})
    site = copy.load()
    why = ("host spoke1: example.site.edge_agent.edge_agent_token_file is required and no "
           "level sets it")
    assert why in site.findings
    inv = inventory(site)
    assert "edge_agent_token_file" not in inv.hosts["spoke1"]  # no half value
    assert inv.hosts["spoke1"]["fundament_params"][
        "example.site.edge_agent.edge_agent_token_file"]["refused"] == why

    def refusals(target):
        tier = inv.hosts[target]["fundament_tier"]
        run = {"site_dir": str(copy.root), "targets": [target], "hub_only": [],
               "tiers": {tier: [target]}, "slots": list(run_slots(site, [target]))}
        return preflight.check(site, inv, [target], run, site_dirs={str(copy.root)},
                               host_tiers={target: tier}, snapshot=None, checkouts=[],
                               store=_Store()).refusals

    assert any(r.startswith(why) for r in refusals("spoke1"))
    assert not any("edge_agent_token_file" in r for r in refusals("anchor1"))


def test_a_hardware_module_without_a_package_row_is_a_finding_at_load(copy):
    copy.replace("catalogue/hardware/generic-desktop.yml", "modules: [example-nic-oot]",
                 "modules: [example-nic-oot, example-nic-two]")
    assert ("host desk1: hardware generic-desktop lists the module(s) example-nic-two; "
            "fundament.linux.dkms_module.dkms_module_packages has no row for it"
            ) in copy.load().findings


def test_values_equal_to_a_default_are_reported(site):
    assert params_redundant(site) == [
        "profiles.yml site class rack-server: example.site.realtime.realtime_governor is the "
        "role default 'powersave'"]


@pytest.mark.parametrize("old, new, problem", [
    ("{role: example.site.kiosk, phase: service, bind: base}",
     "{role: example.site.lectern, phase: service}",
     "profile kiosk role example.site.lectern: no role example.site.lectern in the catalogue"),
    ("{role: example.site.kiosk, phase: service, bind: base}",
     "{role: example.site.kiosk, phase: late}",
     "profile kiosk role example.site.kiosk: phase late is not one of os, access"),
    ("{role: example.site.kiosk, phase: service, bind: base}",
     "{role: example.site.kiosk, phase: service, bind: base, when: has_kiosk}",
     "when has_kiosk is not one of acme_issuer, acme_issuer_node"),
    ("{role: example.site.kiosk, phase: service, bind: base}",
     "{role: fundament.linux.auditd, phase: service, bind: kiosk}",
     "bind kiosk: no binding bind_kiosk in fundament_model.bindings"),
    ("{role: example.site.kiosk, phase: service, bind: base}",
     "{role: example.site.kiosk, phase: service, bind: base, after: [example.site.journal]}",
     "profile kiosk row 0: after names the roles it follows and why the reason"),
    ("{role: example.site.kiosk, phase: service, bind: base}",
     "{role: example.site.kiosk, phase: service, bind: base, why: because}",
     "profile kiosk row 0: after names the roles it follows and why the reason"),
    ("{role: example.site.kiosk, phase: service, bind: base}",
     "{role: example.site.kiosk, phase: os, after: [example.site.site_diag], why: reads it}",
     "profile kiosk role example.site.kiosk: after example.site.site_diag (reads it), but the "
     "phases and table order run example.site.site_diag later"),
    ("{role: example.site.kiosk, phase: service, bind: base}",
     "{role: example.site.kiosk, phase: service, bind: base, after: [example.site.nothing], "
     "why: x}",
     "after example.site.nothing: no such role in the catalogue"),
    ("  edge:\n", "  base:\n    - {role: example.site.kiosk, phase: os}\n  edge:\n",
     "profile base is a product row"),
    ("profiles:\n", "phases: [os]\nprofiles:\n",
     "profiles.yml: phases are the product's; a site adds profiles only"),
    ("  workstation: {params:", "  lectern: {params:",
     "profiles.yml site class lectern: no class lectern"),
    ("example.site.journal.journal_cap: 2G", "example.site.journal.journal_size: 2G",
     "role example.site.journal declares no option journal_size"),
])
def test_bad_tables_are_refused(copy, old, new, problem):
    copy.replace("catalogue/profiles.yml", old, new)
    fails(copy, problem)


def test_a_class_names_only_profiles_that_exist(copy):
    copy.replace("catalogue/classes.yml", "  profiles: [kiosk]", "  profiles: [lectern]")
    fails(copy, "class kiosk: profile lectern is in no profiles.yml")


def test_the_product_phases_are_the_vocabulary():
    c = Check()
    _profiles(c, {"phases": ["access", "os"], "profiles": {}}, product=True)
    assert c.problems == ["profiles.yml: phases are the product's, in order: "
                          + ", ".join(PHASES)]


@pytest.mark.parametrize("rel, old, new, problem", [
    ("catalogue/hardware/generic-server.yml", "cpu: example-cpu16", "cpu: example-cpu32",
     "hardware generic-server: cpu example-cpu32 is no row of cpus.yml"),
    ("catalogue/cpus.yml", "realtime_isolcpus: 2-15", "realtime_isolcpus: [2]",
     "cpu example-cpu16 param example.site.realtime.realtime_isolcpus: [2] is not a str"),
    ("catalogue/cpus.yml", "  base_mhz: 2400\n", "",
     "cpu example-cpu16: missing base_mhz"),
    ("catalogue/hardware/generic-desktop.yml", "gpu: {vendor: example-gpu, driver: "
     "example-proprietary}", "gpu: {vendor: example-gpu}", "hardware generic-desktop gpu: "
     "missing driver"),
    ("catalogue/hardware/generic-server.yml", "sensors: true", "sensors: yes-please",
     "hardware generic-server bmc: sensors 'yes-please' is not true or false"),
])
def test_bad_hardware_and_cpu_rows_are_refused(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_hardware_rows_carry_selection_facts(site, second):
    desk = site.catalogue.hardware["generic-desktop"]
    assert desk.gpu == {"vendor": "example-gpu", "driver": "example-proprietary"}
    assert desk.modules == ("example-nic-oot",)
    cpu = site.catalogue.cpus["example-cpu16"]
    assert (cpu.model, cpu.cores, cpu.base_mhz) == ("Example CPU 16", 16, 2400)
    assert second.catalogue.hardware["generic-server"].bmc == {"protocol": "ipmi",
                                                               "sensors": False,
                                                               "serial_field": None}


def test_tiers(site, second):
    assert {h: tier_of(site, h) for h in ("fw", "hv1", "dir1", "store", "jump", "desk1")} == {
        "fw": "appliance", "hv1": "hypervisor", "dir1": "identity", "store": "identity",
        "jump": "shared", "desk1": "client"}
    # A host's own agents (ssh, node exporter) place nobody in the shared tier.
    assert tier_of(second, "desk1") == "client"
    types = site.catalogue.service_types
    assert (types["prometheus"].tier, types["ssh"].tier, types["nfs"].tier) == (
        "hub", "client", None)


def test_a_scraper_host_lands_in_hub(copy):
    # the client agents every managed host runs ranked a hub as a
    # client; they count only when the host provides nothing else.
    data = copy.data("services.yml")
    data["metrics"]["provided_by"] = {"host": "desk1"}
    copy.write("services.yml", data)
    site = copy.load()
    assert tier_of(site, "desk1") == "hub"
    assert "desk1" in reboot_tiers(site)[0]  # the hubs reboot first, reverse converge order


def test_a_type_tier_is_a_service_tier(copy):
    copy.replace("catalogue/service-types.yml", "  units: [wiki.service]\n",
                 "  units: [wiki.service]\n  tier: hypervisor\n")
    with pytest.raises(ModelError, match=re.escape("service type wiki: tier 'hypervisor' is "
                                                   "not one of")):
        copy.load()


def test_the_load_check_reads_the_one_predicate_vocabulary(copy, monkeypatch):
    from fundament_model import profile_table

    monkeypatch.setitem(profile_table.PREDICATES, "kiosk_screen", lambda site, host: True)
    copy.replace("catalogue/profiles.yml", "{role: example.site.kiosk, phase: service, bind: base}",
                 "{role: example.site.kiosk, phase: service, bind: base, when: kiosk_screen}")
    assert copy.load().catalogue.profiles["kiosk"][0].when == "kiosk_screen"


def test_a_guest_container_has_no_firewall_row_its_node_writes_it(site):
    """lxc_container is the sole writer of a container's rules; a node's are its manager's."""
    assert "fundament.linux.ufw_base" not in [e.role for e in role_list(site, "store")]
    assert "fundament.linux.ufw_base" not in [e.role for e in role_list(site, "hv1")]


def test_an_appliance_delegate_option_names_a_converged_host(copy):
    """The calls carry the appliance's API key: a delegate naming no converged host of the
    site is refused at load, naming the host, the option and the value."""
    key = "fundament.network.opnsense_converge.opnsense_converge_delegate"
    copy.append("hosts/fw.yml", f"params:\n  {key}: nohost\n")
    with pytest.raises(ModelError, match=re.escape(f"host fw: {key} (host) is 'nohost'")):
        copy.load()
    copy.replace("hosts/fw.yml", "nohost", "jump")
    assert params_for(copy.load(), "fw")[key].value == "jump"
