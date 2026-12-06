"""A host in the model that is not installed yet: what it keeps, what no run reaches."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from fundament_cli.converge.errors import Refused
from fundament_cli.converge.targets import targets
from fundament_model import host_slots, hubs_of, load_site, providers, role_list, run_slots
from fundament_model.derived import all_flows
from fundament_model.inventory import inventory
from fundament_model.policy_lock import lock_text
from fundament_model.profile_table import params_for
from fundament_model.secret_slots import installed_hosts

EXAMPLE = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites" / "example"


@pytest.fixture(scope="module")
def site():
    return load_site(EXAMPLE)


@pytest.fixture
def plan(tmp_path):
    """The example site with the named hosts planned."""
    made = []

    def make(*names: str):
        folder = tmp_path / str(len(made)) / "example"
        made.append(folder)
        shutil.copytree(EXAMPLE, folder)
        for name in names:
            with (folder / "hosts" / f"{name}.yml").open("a") as handle:
                handle.write("planned: true\n")
        return load_site(folder)
    return make


def test_a_host_not_installed_yet_keeps_its_rules_on_the_other_hosts(site, plan):
    planned = plan("store")
    assert planned.hosts["store"].planned
    assert lock_text(planned) == lock_text(site)
    assert all_flows(planned) == all_flows(site)
    assert providers(planned, "metrics") == providers(site, "metrics") == ["store"]
    for host in sorted(set(site.hosts) - {"store"}):
        assert role_list(planned, host) == role_list(site, host)
        assert params_for(planned, host) == params_for(site, host)
    assert role_list(planned, "store") == role_list(site, "store")


def test_a_run_reaches_no_host_that_is_not_installed_yet(site, plan):
    planned = plan("store", "anchor1")
    inv = inventory(planned)
    whole = targets(planned, inv, [])
    assert "store" not in whole.hosts and "anchor1" not in whole.hosts
    assert whole.hosts == tuple(h for h in inventory(site).groups["managed"]
                                if h not in ("store", "anchor1"))
    assert inv.groups["planned"] == ("anchor1", "store")
    assert all("store" not in members and "anchor1" not in members
               for group, members in inv.groups.items() if group != "planned")
    for name in ("store", "anchor1"):
        with pytest.raises(Refused, match="planned, not installed yet"):
            targets(planned, inv, [name])
    # The scraper is a hub of the installed host and not installed: reported, never reached.
    only = plan("store")
    limited = targets(only, inventory(only), ["spoke1"])
    assert "store" not in limited.hub_only
    assert hubs_of(only, "spoke1") == hubs_of(site, "spoke1")
    assert limited.planned.keys() == {"store"}
    assert hubs_of(only, "store") == ()
    # The metrics server's scrape config leaves out what is not there.
    from fundament_model.bindings import bind_prometheus

    scraped = {t["labels"]["instance"]
               for job in bind_prometheus(planned, "store")["prometheus_scrape_jobs"].values()
               for t in job["targets"]}
    assert "anchor1" not in scraped
    assert {"hv1", "jump"} <= scraped


def test_a_run_is_asked_only_for_the_secrets_its_targets_read(site, plan):
    whole = set(run_slots(site, installed_hosts(site)))
    limited = set(run_slots(site, ["anchor1"]))
    assert limited < whole and "site/disk-passphrase" in whole
    assert limited - {"site/automation-key"} <= host_slots(site, "anchor1")
    assert "person/alice/certificate" not in limited
    assert "site/disk-passphrase" not in limited
    planned = plan("desk1")
    now = set(run_slots(planned, installed_hosts(planned)))
    assert "site/disk-passphrase" not in now
    # What the host itself reads waits for its installation; the directory, an installed hub,
    # arms its join entry as ever.
    assert whole - now >= {"site/disk-passphrase", "host/desk1/ssh-host-key",
                           "host/desk1/dkms-mok-key"}
    assert "host/desk1/join-password" in now
    assert now - whole == set()
