"""A part of a site is described in one file of the site (`parts/<name>.yml`) and loads as a
load of its own, `<site>/<name>`: the contracts and their traps, on the invented site
example-home and its part example-away, to which its benches travel and where a twin of its
keeper runs."""

from __future__ import annotations

import ipaddress
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from fundament_cli.converge import targets
from fundament_cli.converge.errors import Refused
from fundament_model import ModelError, inventory, load_site, part, secret_slots
from fundament_model.entities import ExtraName, Ref
from fundament_model.people import person_profile
from fundament_model.policy_lock import lock_lines
from fundament_model.profile_table import Param, level_values, role_list
from fundament_model.query import addresses, fqdn
from fundament_model.resolve import site_addresses
from fundament_model.secret_site import view
from fundament_model.secret_slots import derive

SITES = Path(__file__).resolve().parent / "fixtures" / "sites"
HOME = SITES / "example-home"
PART = "example-away"
FILE = f"parts/{PART}.yml"


@pytest.fixture(scope="module")
def home():
    return load_site(HOME)


@pytest.fixture(scope="module")
def away():
    return load_site(HOME / PART)


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """A copy of the site, its part with it."""
    return Path(shutil.copytree(HOME, tmp_path.resolve() / HOME.name))


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text, f"{old!r} not in {path}"
    path.write_text(text.replace(old, new))


def _write(copy: Path, rel: str, old: str | None, new: str) -> None:
    """`new` in place of `old` in the file, or appended to it where `old` is None."""
    path = copy / rel
    if old is None:
        path.write_text((path.read_text() if path.exists() else "") + new)
    else:
        _edit(path, old, new)


def _problems(path: Path) -> list[str]:
    with pytest.raises(ModelError) as caught:
        load_site(path)
    return caught.value.problems


def _own_addresses(site) -> set[str]:
    return {a for rec in site_addresses(site) for a in (rec.address, rec.address6) if a}


def test_site_and_part_are_two_loads(home, away):
    """From outside one site with a part, inside two loads. The site's holds nothing of the
    part: none of its hosts, no address in its ranges. The part's takes its own host files,
    the twin and the travelling machines, and holds no address of the site's hosts; its
    settings, identity and persons are the site's, under its own name."""
    own, twin, travelling = {"case", "kiosk"}, {"vault"}, {"bench-1", "bench-2"}
    assert set(away.hosts) == own | twin | travelling
    assert "kiosk" not in home.hosts and home.part is None
    assert {n for n, h in away.hosts.items() if h.twin} == twin
    assert {n for n, h in away.hosts.items() if h.travelling} == travelling
    assert not _own_addresses(home) & _own_addresses(away)
    ranges = [s.prefix for s in away.segments.values()]
    assert not [a for a in _own_addresses(home)
                if any(ipaddress.ip_address(a) in r for r in ranges)]
    assert (away.info.name, away.info.part_of) == (PART, "example-home")
    assert (away.info.base_domain, away.info.realm, away.info.release) == (
        home.info.base_domain, home.info.realm, home.info.release)
    assert away.persons == home.persons and set(away.persons) == {"fay"}
    assert away.identity.accounts == home.identity.accounts
    # A run of the site: none of the part's hosts in its inventory, no slot of theirs.
    assert not own & set(inventory(home).hosts)
    assert not [d.ref for d in derive(home)[0] if d.ref.split("/")[1] in own]
    assert home.part_hosts == dict.fromkeys(sorted(own), PART)


def test_a_part_goes_by_its_sites_key_and_its_own_name(home, away):
    """One function gives the key: a part's converge settings and run state go by its site's
    key with its own name, a form no site's key takes; its store is its site's, where its
    refs stay bare and its halves lie in its own directory, named so in a finding."""
    assert home.info.key == home.info.store_key == "example-home.example.org"
    assert away.info.store_key == home.info.store_key
    assert away.info.key == "example-home.example.org+example-away"
    for site in (home, away):
        assert view(site, HOME).key == home.info.store_key
    seen = view(away, HOME / PART)
    assert (seen.name, seen.part, seen.site_dir) == ("example-home", PART, HOME)
    assert seen.public == HOME / "public" / "parts" / PART
    assert {d.ref for d in seen.slots} == {d.ref for d in derive(away)[0]}
    missing = [f for f in away.findings if "ssh-host-key.pub is missing" in f]
    assert missing and all(f"public/parts/{PART}/host/" in f
                           and f"fundament secret SITE/{PART} init" in f for f in missing)
    assert any(f"public/parts/{PART}/site/automation-key.pub is missing" in f
               for f in away.findings)


def test_travelling_machine_keeps_its_fqdn(home, away):
    """A bench of the listed class is a device here, under its FQDN in the site, at its index
    plus the offset with its MAC; the parked bench, the machine of another class and the
    BMC's row stay behind."""
    for name in ("bench-1", "bench-2"):
        assert away.hosts[name].kind == "device"
        assert fqdn(away, name) == fqdn(home, name) is not None
        assert {(a.segment, a.index, a.mac) for a in addresses(away, name)} == {
            (a.segment, a.index + 100, a.mac) for a in addresses(home, name)
            if a.interface != "bmc" and a.segment in away.segments}
    assert not {"bench-3", "shelf"} & set(away.hosts)


def test_travelling_machine_is_never_a_converge_target(away):
    """The operator's acceptance: no machine that travels is converged or reconfigured from
    the part. It is no inventory host, a limit naming it is refused, and it derives no slot."""
    inv = inventory(away)
    travelling = sorted(name for name, h in away.hosts.items() if h.travelling)
    assert travelling and not set(travelling) & set(inv.hosts)
    refs = [d.ref for d in derive(away)[0]]
    assert not [r for r in refs for v in travelling if r.startswith(f"host/{v}/")]
    for name in travelling:
        with pytest.raises(Refused, match=f"--limit {name}: a travelling machine of site "
                                          "example-home"):
            targets.targets(away, inv, [name])


def test_twin_keeps_its_fqdn(home, away):
    """The keeper's twin is the site's host whole under its FQDN there, on the part's node
    and twin storage, at its index in the site; it is converged here with slots of its own.
    Its value for a role it does not run here is dropped and named, never kept silently, and
    the part's class value lies above the site's."""
    vault, there = away.hosts["vault"], home.hosts["vault"]
    assert fqdn(away, "vault") == fqdn(home, "vault") is not None
    assert (vault.kind, vault.classes, vault.interfaces) == (
        there.kind, there.classes, there.interfaces)
    assert (vault.placement.parent, vault.placement.storage, vault.placement.vmid) == (
        "case", "case-ct", there.placement.vmid)
    rows = {(r.segment, r.index, r.static, r.plain) for r in away.rows if r.owner == "vault"}
    assert rows == {(r.segment, r.index, r.static, r.plain)
                    for r in home.rows if r.owner == "vault"}
    assert targets.targets(away, inventory(away), ["vault"]).hosts == ("vault",)
    assert "host/vault/ssh-host-key" in {d.ref for d in derive(away)[0]}
    assert there.params and not vault.params
    assert [f for f in away.findings if f.startswith("twin vault:")] == [
        "twin vault: 1 value(s) of site example-home for fundament.linux.fail2ban, "
        "which it does not run here, dropped (fundament.linux.fail2ban.fail2ban_maxretry)"]
    values = level_values(away, "vault")[0]
    assert values["fundament.linux.host_kit.host_kit_keep_builds"] == Param(2, "part-class")
    assert values["fundament.linux.ssh_server.ssh_server_allow_groups"] == Param(
        ["root", "bench-team"], "site-class")
    assert level_values(home, "vault")[0][
        "fundament.linux.host_kit.host_kit_keep_builds"] == Param(5, "site-class")


def test_twin_page_says_what_it_does_here(copy):
    """A twin's note in the site tells of its original's roles: it goes where the twin runs
    fewer of them here (the keeper signs no host certificate here), and a note its `twins`
    entry gives takes its place. The site's own host keeps its note."""
    there = "Signs the bench team's host certificates."
    _edit(copy / "hosts" / "vault.yml", "kind: container\n", f"kind: container\nnote: {there}\n")
    assert (load_site(copy).hosts["vault"].note, load_site(copy / PART).hosts["vault"].note) == (
        there, None)
    _edit(copy / FILE, "twins: [vault]", "twins: [{vault: {note: Keeps the bench team's files.}}]")
    assert load_site(copy / PART).hosts["vault"].note == "Keeps the bench team's files."


def test_part_never_reaches_its_site(home, away, copy):
    """The rows that keep the part from its site are derived: from every segment of the part
    to every prefix of the site, deny, logged, early and ahead of every row of the file. A
    row of the file cannot take their names, nothing in the file removes them, and a range
    inside the site's prefixes is refused."""
    prefixes = {str(p) for s in home.segments.values() for p in (s.prefix, s.prefix6) if p}
    assert {str(p) for p in away.foreign["site"].prefixes} == prefixes
    derived = away.flows[:len(away.segments)]
    assert [(f.source.name, f.target.kind, f.target.name, f.action, f.order, f.log)
            for f in derived] == [(s, "foreign", "site", "deny", "early", True)
                                  for s in away.segments]
    assert all(f.position > derived[-1].position for f in away.flows[len(derived):])
    for rel, old, new, problem in (
            (FILE, "  flows:\n", "  flows:\n    apart-office: {from: {segment: office}, "
             "to: {service: sshd}, action: allow}\n", "apart-office is the name of a row the "
             "load derives"),
            (FILE, "policy:\n", "policy:\n  foreign:\n    site: {prefix: 203.0.113.0/24}\n",
             "site is the name of a row the load derives"),
            (FILE, "office: 198.51.100.128/25", "office: 192.0.2.0/24",
             "a part's ranges lie outside its site's")):
        shutil.rmtree(copy)
        shutil.copytree(HOME, copy)
        _edit(copy / rel, old, new)
        problems = _problems(copy / PART)
        assert any(problem in p for p in problems), problems
    shutil.rmtree(copy)
    shutil.copytree(HOME, copy)
    _edit(copy / FILE, "policy:\n", "policy:\n  implicit_off: [apart-office]\n")
    kept = load_site(copy / PART)
    assert kept.flows[0].name == "apart-office"
    assert any("apart-office names no implicit flow; nothing is off" in f for f in kept.findings)


def test_part_has_no_ca(home, away, copy):
    """No CA for a part, its own or its site's: no CA slot, no host certificate role, and no
    half of the site's CA read, though the site has committed both; the site keeps its own.
    A host of the part that would hold a certificate of a site CA is refused."""
    assert home.ssh_ca_public and home.site_ca_cert
    assert (away.ssh_ca_public, away.site_ca_cert, away.site_ca_intermediate) == (
        None, None, None)
    assert {"site/ca/ssh", "site/ca/x509"} <= {d.ref for d in derive(home)[0]}
    assert not [d.ref for d in derive(away)[0] if d.ref.startswith("site/ca/")]
    role = "fundament.linux.ssh_host_cert"
    assert role in {r.role for r in role_list(home, "vault")}
    assert not [h for h in inventory(away).hosts if role in {r.role for r in role_list(away, h)}]
    _edit(copy / "hosts" / "kiosk.yml", "classes: [managed]", "classes: [tls-host]")
    problems = _problems(copy / PART)
    assert any("host kiosk: it would hold a host certificate of a site CA" in p
               and "a part has no CA" in p for p in problems), problems


def test_a_parts_directory_is_a_restored_copy_or_the_part_does_not_load(copy):
    """A twin that provides the site's directory would bootstrap a realm of its own where
    the row does not state a restored copy: the part is refused, naming row and parameter."""
    _write(copy, "services.yml", None, "directory: {type: identity, provided_by: {host: vault}}\n")
    _edit(copy / "hosts" / "vault.yml", "classes: [keeper]", "classes: [keeper, directory-server]")
    _write(copy, "identity.yml", None,
           "realm: {ticket: {max_life: 18h, max_renew: 7d}, hbac: enforced,\n"
           "        id_range: {first: 1000, last: 199999}}\n")
    _edit(copy / "hosts" / "vault.yml", "os: debian-12", "os: rhel-9")
    _write(copy, "virt.yml", None,
           "  rocky-ct: {kind: template, os: rhel-9, arch: amd64, version: '9', cloud_init: none,\n"
           "             source: http://images.example.org/rocky-9-default.tar.xz}\n")
    _edit(copy / "persons.yml", "  groups: [bench-team]\n", "")
    load_site(copy)
    problems = _problems(copy / PART)
    assert any("service directory:" in p and "params.restored_copy: true" in p
               for p in problems), problems
    _write(copy, FILE, None,
           "services:\n  directory:\n    type: identity\n    provided_by: {host: vault}\n"
           "    params: {restored_copy: true}\n")
    load_site(copy / PART)


def _time_source(copy: Path) -> None:
    """The site's shelf serves time to the benches: a service a travelling machine reaches
    that has no twin, since the shelf is a machine and stays."""
    _write(copy, "services.yml", None, "time: {type: ntp, provided_by: {host: shelf}}\n")
    _write(copy, "policy.yml", None,
           "  bench-time: {from: {class: bench}, to: {service: time}, action: allow}\n")


def test_part_works_without_its_site(copy):
    """Every service of the site a travelling machine reaches there has a twin, a provider
    in the part, or a row in `not_needed`; one that has none is a finding naming it."""
    _time_source(copy)
    lacking = [f for f in load_site(copy / PART).findings if f.startswith(f"part {PART}:")]
    assert lacking == [
        f"part {PART}: service time of site example-home, which bench-1, bench-2 reach(es) "
        "there, has no twin and no provider in the part, which is kept from every provider "
        "there; state it under services, or name it under not_needed with the reason"]
    _write(copy, FILE, None, "not_needed: {time: The benches free-run for a day.}\n")
    assert not [f for f in load_site(copy / PART).findings if f.startswith(f"part {PART}:")]
    _edit(copy / FILE, "not_needed: {time:", "not_needed: {tine:")
    assert any("tine is no service of site example-home" in p for p in _problems(copy / PART))


def test_travelling_machine_its_site_keeps_from_the_parts_ssh_is_a_finding(copy):
    """The failure seen when a machine moved: its own firewall, the site's rules, admits the
    part's admin sources to no ssh. The part loads and says so."""
    _edit(copy / "policy.yml",
          "  away-ssh: {from: {foreign: away-office}, to: {service: sshd}, action: allow}\n", "")
    lines = [f for f in load_site(copy / PART).findings if f.startswith("travelling machine ")]
    assert [line.split(":")[0] for line in lines] == [
        "travelling machine bench-1", "travelling machine bench-2"]
    assert "198.51.100.128/25 of the part's admin-sources to no ssh" in lines[0]


@pytest.mark.parametrize("rel, old, new, problem", [
    ("hosts/bench-1.yml", "kind: machine\n", f"kind: machine\npart: {PART}\n",
     "bench-1 has no interfaces table, yet the row names interface lan0"),
    (FILE, "    5: {owner: kiosk", "    50: {owner: bench-2, mac: \"02:00:00:00:a2:01\"}\n"
     "    5: {owner: kiosk", "its attachments come from there"),
    (FILE, "    5: {owner: kiosk", "    110: {owner: kiosk", "its index in the site plus the "
     "offset"),
    (FILE, "    5: {owner: kiosk", "    31: {owner: kiosk", "twin vault's from site "
     "example-home (its index in the site)"),
    (FILE, "twins: [vault]", "twins: [vault, shelf]", "a machine without a placement in its "
     "site"),
    (FILE, "twins: [vault]", "twins: [vault, nothing]", "nothing is no host of site"),
    (FILE, "node: case", "node: kiosk-2", "node kiosk-2 is no host of the part"),
    (FILE, "ranges:\n  office: 198.51.100.128/25", "segments:\n  office: {role: internal, "
     "prefix: 198.51.100.128/25, zone: booth, interface_prefix: lan}",
     "a twin keeps its FQDN"),
])
def test_a_twin_and_a_travelling_machine_have_one_home(copy, rel, old, new, problem):
    """A twin and a travelling machine come whole from the site and only from there: a row
    or an index of the part's that one takes is refused, and so is a twin the site holds no
    guest of, a node the part lacks, or a zone that would rename them. A host file that
    names the part leaves the site: a row of the site that still names its interface is
    refused, since the site holds such a host as a device."""
    _write(copy, rel, old, new)
    problems = _problems(copy / PART)
    assert any(problem in p for p in problems), problems


def test_part_is_addressed_beside_the_sites_directories(copy):
    """`<site>/<part>` names `parts/<part>.yml`: a name a directory of the site carries is
    refused, a host file names a part that exists, and the site's load reads no part's
    file, so a broken one never stops the site."""
    (copy / "parts" / "hosts.yml").write_text("node: case\n")
    assert any("no part is named hosts" in p for p in _problems(copy))
    (copy / "parts" / "hosts.yml").unlink()
    _edit(copy / "hosts" / "kiosk.yml", f"part: {PART}", "part: elsewhere")
    assert any("host kiosk: part elsewhere is no part of the site" in p for p in _problems(copy))
    _edit(copy / "hosts" / "kiosk.yml", "part: elsewhere", f"part: {PART}")
    (copy / FILE).write_text(yaml.safe_dump({"nodes": ["case"]}))
    assert load_site(copy).part is None
    assert any(f"{FILE}: missing node" in p for p in _problems(copy / PART))


def test_a_part_states_its_controller_where_the_sites_is_none_of_its_own(home, away, copy):
    """site.yml is taken whole but for the controller's place: the site's sits on a segment
    the part has not, the part's file names its own, and without it the load names the key."""
    assert (home.info.controller, away.info.controller) == (
        Ref("segment", "yard"), Ref("segment", "office"))
    _edit(copy / FILE, "controller: {segment: office}\n", "")
    problems = _problems(copy / PART)
    assert any("the controller of site example-home is segment yard, which the part does not "
               "have; write controller:" in p for p in problems), problems


def test_what_follows_from_the_site_fits_the_part(home, away, copy):
    """What a part takes of its site never stops its load for being the site's: a delivery
    whose type has no provider in the part is off there, a followed service is cut to the
    part's segments in every member that names them and left out where none is left, and a
    home is a login the site knows."""
    assert person_profile(home, "fay").deliveries == {"board": True}
    assert person_profile(away, "fay").deliveries == {"board": False}
    assert {"agent", "yard-agent", "board"} <= set(home.services)
    assert not {"yard-agent", "board"} & set(away.services)
    assert [e.segments for e in away.services["agent"].endpoints] == [("office",)]
    assert (home.services["agent"].monitoring.via, away.services["agent"].monitoring.via) == (
        ("yard", "office"), ("office",))
    assert away.part.homes == ("fay",)
    _edit(copy / FILE, "homes: [fay]", "homes: [nobody]")
    assert any("homes: nobody is no person and no account of site example-home" in p
               for p in _problems(copy / PART))


def test_a_parts_host_with_a_row_in_the_site_is_held_as_a_device(home, copy):
    """The node's address at home: the site's row keeps naming the part's own host, and the
    site's load holds it as a device with that row would be held, under that one name. Its
    lock and findings are those of a site that states the device."""
    assert (home.hosts["case"].kind, home.hosts["case"].classes) == ("device", ())
    assert [(a.segment, a.index) for a in addresses(home, "case")] == [("office", 40)]
    assert "case" not in inventory(home).hosts
    with pytest.raises(Refused, match="--limit case: a host of part example-away"):
        targets.targets(home, inventory(home), ["case"])
    (copy / "hosts" / "case.yml").write_text("kind: device\n")
    stated = load_site(copy)
    assert lock_lines(stated) == lock_lines(home) and stated.findings == home.findings


def test_a_provider_the_part_reaches_is_not_lacking(home):
    """The finding and the isolation read one set: a provider is lacking where every address
    of it lies in what the part is kept from. A cloud guest's public name stands on its
    provider's address, which the model holds nowhere, so the part reaches it."""
    kept_from = part._site_prefixes(home)
    assert {str(p) for p in kept_from} == {str(p) for seg in home.segments.values()
                                           for p in (seg.prefix, seg.prefix6) if p}
    assert not part._reached(home, "shelf", kept_from)
    shelf = replace(home.hosts["shelf"], kind="cloud_vm",
                    names=(ExtraName("shelf-public", None, False, True),))
    assert part._reached(replace(home, hosts={**home.hosts, "shelf": shelf}), "shelf", kept_from)


def _site_receivers_and_providers(copy: Path) -> None:
    """The site's alerting receivers and providers, which the part loads whole."""
    _write(copy, "site.yml", None, "providers:\n  dns-host: {type: public-dns, zone: example.org,"
           " driver: rfc2136}\n  vault-box: {type: offsite-backup, kind: sftp-box,"
           " host: backup.example.net, port: 23, account: u0001}\n")
    _write(copy, "persons.yml", "  given: Fay", "  mail: fay@example.org\n  given: Fay")
    (copy / "observability.yml").write_text(
        "alerting:\n  receivers:\n    chat: {kind: chat, driver: zulip,"
        " settings: {stream: ops}, group: bench-team}\n    mail: {kind: mail, persons: [fay]}\n")


def test_a_part_keeps_every_secret_one_of_its_hosts_reads(copy, monkeypatch):
    """A pointer a host of the part reads keeps its owner, though the owner lies under the
    site's prefixes; a pointer under them that no host reads leaves the part's pointers and
    its run's slots. Pointers are crafted: no row of the product yields one there."""
    _site_receivers_and_providers(copy)
    real = secret_slots.derive_all
    read, unread = "host/vault/admin-copy", "site/alerting/mail/smtp"

    def crafted(site):
        slots, shared, problems = real(site)
        if site.part is None:
            return slots, shared, problems
        return ([d for d in slots if d.ref != unread], {
            **shared, read: "site/provider/vault-box/admin-key",
            unread: "site/alerting/chat/bot"}, problems)

    monkeypatch.setattr(secret_slots, "derive_all", crafted)
    away = load_site(copy / PART)
    slots, shared, _ = secret_slots.derive(away)
    refs = {d.ref for d in slots}
    assert "site/provider/vault-box/admin-key" in refs and read in shared
    assert unread not in shared and "site/alerting/chat/bot" not in refs
    run = secret_slots.run_slots(away, ["vault"])
    assert "site/provider/vault-box/admin-key" in run
    assert not {unread, "site/alerting/chat/bot"} & set(run)


def test_a_part_asks_for_no_secret_that_only_its_site_uses(copy):
    """Alerting receivers and providers are the site's entities and the part loads them whole;
    a part's store resolves nothing outside its prefix, so a slot of them nothing in the part
    reads would stop its run on a value it never holds."""
    _site_receivers_and_providers(copy)
    site = secret_slots.derive(load_site(copy))[0]
    mine = secret_slots.derive(load_site(copy / PART))[0]
    only = secret_slots.SITE_ONLY
    assert [d.ref for d in site if d.ref.startswith(only)]
    assert not [d.ref for d in mine if d.ref.startswith(only)]
