"""The slots a host may look up, the projection's
own lookups, and site params in the lookup shape refused at load."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, host_keys, host_slots, inventory, run_slots
from fundament_model.bindings import bind_lxc_container, guests_on
from fundament_model.inventory import lookup_expression
from fundament_model.params import lookup_shaped
from fundament_model.secret_slots import derive, guest_host_keys


def test_host_slots_are_the_hosts_own_its_services_and_its_carried_accounts(site):
    assert host_slots(site, "jump") == {
        "account/diag-agent/ssh-key", "account/wiki-mirror/ssh-key",
        "account/inventory-pull/ssh-key",
        "host/jump/ssh-host-key", "host/jump/join-password",
        "service/wiki/admin-password", "service/wiki/oidc-client-secret",
        # the seat manager: its secrets and its account's keytab
        "service/seats/secret-key", "service/seats/oidc-client-secret",
        "account/svc-desktops/keytab",
        # the restic repository it backs up to, which its backup binding hands it
        "site/backup/offsite/key", "site/backup/offsite/password"}
    assert not any(ref.startswith(("person/", "host/hv1/")) or (
        ref.startswith("site/") and not ref.startswith("site/backup/offsite/"))
        for ref in host_slots(site, "jump"))


def test_a_repositorys_secrets_reach_only_the_entry_host_and_the_host_its_cold_restore_names(
        copy):
    """The key and password of a repository are admitted to the entry's host, and to the one host
    its `cold_restore` names: with it as without it, to no other."""
    refs = {"site/backup/offsite/key", "site/backup/offsite/password"}

    def holders(site):
        return {h for h in site.hosts if refs <= host_slots(site, h)}

    assert holders(copy.load()) == {"hv1", "jump"}
    copy.replace("backups.yml", "check: {schedule: monthly, read_groups: 2, timeout: 1h, "
                 "stale_after: 32d}\n", "check: {schedule: monthly, read_groups: 2, timeout: 1h, "
                 "stale_after: 32d}\n    cold_restore: {host: desk1, schedule: monthly, "
                 "timeout: 30m, stale_after: 40d}\n")
    assert holders(copy.load()) == {"hv1", "jump", "desk1"}


@pytest.mark.parametrize("fixture", ["site", "second"])
def test_host_reads_no_other_hosts_host_key_but_its_containers(request, fixture):
    """ssh_host_key's slot is in its own host's scope and, for a container, in its node's, which
    places it at the guest's birth (ws-8ug); in no other host's, so a guest reads only its own.
    The node's binding hands exactly the guests whose half the site holds, from that scope."""
    site = request.getfixturevalue(fixture)
    keys = {h: k.ref for h, k in host_keys(site).items() if k.public}
    for host in site.hosts:
        scope = host_slots(site, host)
        assert host not in keys or keys[host] in scope
        containers = {keys[g] for g in guests_on(site, host, "container") if g in keys}
        assert {ref for other, ref in keys.items() if other != host} & scope == containers, host
    born = {g: r["host_key"] for g, r in
            bind_lxc_container(site, "hv1")["lxc_container_guests"].items() if r["host_key"]}
    assert {r["ref"] for r in born.values()} <= host_slots(site, "hv1")
    assert set(born) == {g for g in guests_on(site, "hv1", "container")
                         if g in keys and g in site.host_key_public}
    assert host_slots(site, "hv1") & {keys[g] for g in guests_on(site, "hv1", "container")
                                      if g in keys}


def test_a_pointer_is_in_scope_as_derived_and_as_resolved(site):
    scope = host_slots(site, "desk1")
    assert {"host/desk1/disk-passphrase", "site/disk-passphrase"} <= scope
    assert "site/automation-key" not in scope


def _refs(recorded: dict) -> set[str]:
    """A host's recorded refs, a per-person map's included."""
    return {r for v in recorded.values() for r in (v.values() if isinstance(v, dict) else (v,))}


def test_the_projection_records_its_own_lookups(second):
    inv = inventory(second)
    # A local person's password, on every host that admits the person.
    carol = {"local_accounts_passwords": {"carol": "person/carol/password"}}
    assert inv.lookups == {"hv1": {
                               "pxe_server_install_passphrase":
                                   "service/netboot/install-passphrase",
                               "pxe_server_root_password_hash":
                                   "service/netboot/install-root-hash",
                               # The mesh provider's key
                               "mesh_peer_setup_key": "site/provider/overlay/setup-key",
                               **carol},
                           "lab1": {"ansible_become_password": "host/lab1/become-password"},
                           # dns-zone: the cloud source's account token on the zone host
                           "hv2": {"dns_zone_token": "site/provider/nimbus/lookup/token",
                                   **carol},
                           "fw": {"opnsense_converge_api_key": "host/fw/api-key",
                                  "opnsense_converge_api_secret": "host/fw/api-secret"},
                           "desk1": {"local_accounts_passwords": {
                               "carol": "person/carol/password",
                               "dave": "person/dave/password"}},
                           "jump": carol, "quorum": carol, "store": carol}
    assert inv.hosts["lab1"]["ansible_become_password"] == lookup_expression(
        "host/lab1/become-password") == \
        "{{ lookup('fundament.core.secret', 'host/lab1/become-password') }}"
    for host, recorded in inv.lookups.items():
        assert _refs(recorded) <= host_slots(second, host)


@pytest.mark.parametrize("value, shaped", [
    ("{{ lookup('fundament.core.secret', 'site/automation-key') }}", True),
    ("{{ lookup('pipe', 'id') }}", True),
    ("{{- query('env', 'HOME') }}", True),
    ("{{q('file','/etc/passwd')}}", True),
    ("fundament.core.secret", True),
    (["ok", {"k": "{{ lookup('x') }}"}], True),
    ({"{{ lookup('x') }}": 1}, True),
    ("{{ $labels.instance }} is down", True),  # Go template text: Jinja cannot lex it
    ("https://example.org/uv", False),
    (3, False),
])
def test_lookup_shaped(value, shaped):
    assert lookup_shaped(value) is shaped


def class_param(copy, key: str, value) -> None:
    data = copy.data("catalogue/profiles.yml")
    data.setdefault("classes", {}).setdefault("managed", {}).setdefault("params", {})[key] = value
    copy.write("catalogue/profiles.yml", data)


@pytest.mark.parametrize("value", [
    "{{ lookup('fundament.core.secret', 'site/automation-key') }}",
    "{{ lookup('pipe', 'id') }}",
])
def test_a_site_class_param_in_the_lookup_shape_is_refused_at_load(copy, value):
    """q1-param, the load side."""
    class_param(copy, "fundament.linux.host_kit.host_kit_uv_bin", value)
    with pytest.raises(ModelError, match=re.escape(
            "profiles.yml site class managed param fundament.linux.host_kit.host_kit_uv_bin: "
            "the value is a lookup expression; a secret is bound by the slot model, never by "
            "a param")):
        copy.load()


@pytest.mark.parametrize("fixture", ["site", "second"])
def test_run_slots_are_built_from_host_slots(request, fixture):
    """The gate (the runner's run_slots) and the pre-flight (its own
    run_slots) read one scope, host_slots, plus the site-wide slots; a node's run gates none of
    its containers' host keys (ws-8ug), which it only reads: a guest key its gate made would come
    too late for the guest the same run creates."""
    s = request.getfixturevalue(fixture)
    _, shared, _ = derive(s)
    everything = set(run_slots(s, []))
    for host in sorted(s.hosts):
        guests = {f"host/{g}/ssh-host-key" for g in guest_host_keys(s, host)}
        mine = {str(shared.get(r, r)) for r in host_slots(s, host) - guests}
        assert set(run_slots(s, [host])) == everything | mine, host
        assert not guests & set(run_slots(s, [host])), host




@pytest.mark.parametrize("name", ["site", "second"])
def test_no_lookup_returns_a_blob(name, request):
    # The secret lookup refuses a blob, so a binding hands a blob's ref to the role,
    # which places it with fundament.core.secret_file; the cluster key was a lookup once.
    site = request.getfixturevalue(name)
    kinds = {str(d.ref): d.slot.kind for d in derive(site)[0]}
    blobs = {host: {ref for ref in _refs(refs) if kinds.get(ref) == "blob"}
             for host, refs in inventory(site).lookups.items()}
    assert {host: found for host, found in blobs.items() if found} == {}
