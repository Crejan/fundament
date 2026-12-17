"""Base and observability (R3.10): presence, install layout, maintenance, reboot tiers,
observability.yml, the contributions block, monitored units, diag nouns, jobs."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    diag_nouns,
    install_layout,
    monitored_units,
    observability_contributions,
    presence,
    product_catalogue,
    reboot_tiers,
)
from fundament_model.entities import DIAG_CORE_NOUNS, Schedule


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_presence(site, second):
    assert presence(site, "desk1") == "on-demand"  # laptop implies workstation
    assert presence(site, "spoke1") == "ephemeral"  # the host's own
    assert presence(site, "hv1") == "always"
    assert presence(second, "desk1") == "on-demand"


def test_install_layout_from_kind_and_class(site):
    assert install_layout(site, "desk1") == "encrypted"
    assert install_layout(site, "hv1") == "plain"
    assert install_layout(site, "vm1") == "plain"
    assert install_layout(site, "store") is None
    assert install_layout(site, "fw") is None


def test_maintenance(site, second):
    m = site.maintenance
    assert m.windows == {"refresh": "*-*-* 04:00", "install": "*-*-* 05:00",
                         "apply": "Sun 06:00", "jitter": "30m"}
    assert (m.scope, m.exclude, m.overdue_days) == ("security", ("hypervisor",), 14)
    assert m.feature_updates == {"classes": ("workstation",), "reference_host": "desk1"}
    assert second.maintenance.scope == "all"


def test_reboot_tiers_follow_the_converge_tiers_backwards_or_are_declared(site, second):
    # Converged hosts only (managed), the hypervisor tier never: clients first (desk1),
    # then shared services (jump, spoke1), then storage (store, the nfs provider).
    assert reboot_tiers(site) == (("desk1",), ("anchor1", "jump", "spoke1"),
                                  ("dir1", "store"))
    # store provides the IdP: identity is the earliest tier among its services.
    assert reboot_tiers(second) == (("desk1", "lab1"), ("store", "jump"))


def test_jobs(site):
    job = site.jobs["homes-snapshot"]
    assert (job.command, job.runbook, job.after, job.idle) == (
        "/usr/local/sbin/snapshot-homes", "snapshots", ("zfs-mount.service",), True)
    assert job.schedules[1] == Schedule("daily", "2d", "1h", "daily")


def test_observability_yml(site):
    obs = site.observability
    assert obs.receivers["ops"].driver == "zulip" and obs.receivers["mail"].persons == (
        "alice",)
    assert (obs.digest, obs.relay) == ({"receiver": "mail", "schedule": "daily"},
                                       "mail.example.org:25")
    assert obs.retention == {"metrics_days": 30, "logs_days": 90}
    assert obs.dashboard_roles == {"admin": "admins", "editor": "team"}
    assert obs.diag == {"identities": {"alice": {"nouns": ["sys"]}}}


def test_contributions_are_the_active_blocks(site, copy):
    c = observability_contributions(site)
    assert {"cloud-booking", "disk-unseal", "idp", "nfs-server", "node", "node-anchor",
            "updates", "wiki"} <= set(c.rules)
    assert c.rules["node"]["disk_free_percent"] == 5
    assert c.rules["wiki"] == {"max_latency_ms": 500}
    assert {"nfs-per-client", "node", "wiki"} <= set(c.dashboards)
    assert set(map(tuple, (sorted(x.items()) for x in c.collectors))) == {
        (("entry", "fundament-nfsd-exporter"), ("name", "nfsd"), ("tier", "slow")),
        (("entry", "fundament-updates-collect"), ("name", "updates"), ("tier", "slow")),
        (("entry", "fundament-cert-expiry"), ("name", "certificates"), ("tier", "slow"))}
    assert c.sources["updates"] == ("class managed",)
    assert c.sources["wiki"] == ("service type wiki",)
    assert {"id", "nfs-server", "sys", "wiki"} <= set(diag_nouns(site))
    copy.replace("services.yml", "files:\n  type: nfs", "files:\n  type: smb")
    copy.replace("storage.yml", "  user-scratch:\n    service: files\n    dataset: nas/scratch\n"
                 "    export: /srv/user-scratch\n    clients: staff\n    sec: krb5p\n"
                 "    mount: {path: /scratch, classes: [workstation]}\n", "")
    copy.replace("storage.yml", "    sec: krb5p\n", "")
    copy.replace("storage.yml", "    options: {crossmnt: true}\n", "")
    copy.replace("storage.yml", "    sec: sys\n", "")
    copy.replace("storage.yml", "    binds:\n      - {host: jump, path: /scratch, ro: true, "
                 "subdir: shared}\n", "")
    assert "nfs-server" not in observability_contributions(copy.load()).rules


def test_monitored_units(site):
    assert monitored_units(site, "hv1") == (
        "dnsmasq.service", "nginx.service", "node_exporter.service",
        "ssh.service",
        "homes-snapshot-hourly.service", "homes-snapshot-daily.service",
        "backup-homes.service", "backup-homes-prune.service", "backup-homes-check.service",
        "backup-replica.service")
    assert "nfs-server.service" in monitored_units(site, "store")
    assert monitored_units(site, "jump")[-3:] == (
        "wiki-index.timer", "sssd.service", "fundament-krb-sync.service")
    # A realm member's client: monitored there, on no other host and on no local site.
    assert "sssd.service" in monitored_units(site, "desk1")
    assert "sssd.service" not in monitored_units(site, "hv1")


@pytest.mark.parametrize("rel, old, new, problem", [
    ("observability.yml", "  wiki: {params: {max_latency_ms: 500}}\n", "",
     "observability.yml pack wiki: param max_latency_ms is required"),
    ("observability.yml", "max_latency_ms: 500", "max_latency_ms: fast",
     "pack wiki: param max_latency_ms 'fast' is not a int"),
    ("observability.yml", "  node: {params:", "  kernel: {params:",
     "pack kernel: no active entry ships that rule pack"),
    ("observability.yml", "persons: [alice]", "persons: [bob]",
     "receiver mail: person bob has no mail"),
    ("observability.yml", "kind: chat", "kind: pager", "kind 'pager' is not one of"),
    ("observability.yml", "editor: team", "editor: crew",
     "dashboard_roles editor: no identity group crew"),
    ("observability.yml", "{receiver: mail,", "{receiver: pager,",
     "digest: no receiver pager"),
    ("maintenance.yml", "scope: security", "scope: kernel", "scope 'kernel' is not one of"),
    ("maintenance.yml", "reference_host: desk1", "reference_host: desk9",
     "reference_host desk9 is no host"),
    ("maintenance.yml", "exclude: [hypervisor]", "exclude: [unknown-class]",
     "maintenance.yml: class unknown-class is not in the catalogue"),
    ("jobs.yml", "    - {on_calendar: hourly, stale_after: 3h, mode: hourly}\n", "",
     None),
    ("jobs.yml", "mode: hourly}", "mode: daily}", "two schedules need a mode each"),
    ("jobs.yml", "command: /usr/local/sbin/snapshot-homes", "command: snapshot-homes",
     "command snapshot-homes is not an absolute path"),
    ("hosts/spoke1.yml", "presence: ephemeral", "presence: sometimes",
     "presence 'sometimes' is not one of"),
    ("catalogue/classes.yml", "  presence: on-demand", "  presence: maybe",
     "class kiosk: presence 'maybe'"),
])
def test_operations_refusals(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    if problem is None:
        copy.load()
    else:
        fails(copy, problem)


def test_the_identity_tier_reboots_last(site):
    # The directory's provider joins store (the IdP's) in the identity tier, rebooted after
    # the shared services it precedes in the converge.
    assert reboot_tiers(site)[-1] == ("dir1", "store")


# The nouns of the diag tool's verb table (its registry.NOUNS), which `diag sudoers` checks
# the policy against. The package is not importable here: keep this in step with the release
# a site names.
DIAG_TOOL_NOUNS = {"dcv", "fs", "id", "mon", "net", "nfs-client", "nfs-server", "pve", "pxe",
                   "rt", "sys"}


def test_every_diag_noun_the_product_binds_is_a_noun_the_diag_tool_knows():
    product = product_catalogue()
    bound = set(DIAG_CORE_NOUNS) | {
        v for entry in (*product.service_types.values(), *product.classes.values())
        if entry.observability for v in entry.observability.verbs}
    assert bound - DIAG_TOOL_NOUNS == set()


