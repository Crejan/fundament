"""Name pools: in use and parked derive from the hosts; a parked or retired name is never
free; park and retire are plans that load."""

import shutil

import pytest
from intake_fakes import SITES

from fundament_intake import names
from fundament_intake.errors import IntakeError
from fundament_intake.plan import apply_plan
from fundament_model import ModelError, load_site


def test_report_and_next(site_dir):
    site = load_site(site_dir)
    r = names.report(site)
    stars = next(p for p in r.pools if p.pool == "stars")
    assert stars.in_use == ("hv1",) and stars.retired == ("altair",)
    assert stars.free == ("vega", "deneb", "rigel")
    assert next(p for p in r.pools if p.pool == "peaks").parked == ("old1",)
    assert names.next_name(site) == "vega"
    assert names.next_name(site, "peaks") == "everest"


@pytest.mark.parametrize("name, reason", [
    ("hv1", "in use"), ("old1", "parked"), ("altair", "retired"), ("zeta", "no pool")])
def test_check_refuses(site_dir, name, reason):
    assert reason in names.check(load_site(site_dir), name)


def test_park_and_retire_plans(site_dir):
    site = load_site(site_dir)
    plan = names.plan_park(site_dir, site, "desk1")
    assert "+parked: true" in plan.diff()
    apply_plan(plan)
    site = load_site(site_dir)
    assert site.hosts["desk1"].parked and names.check(site, "desk1").endswith("parked: true)")
    plan = names.plan_retire(site_dir, site, "vega", "lost in transit")
    assert "# intake: the pools" in plan.files[0].new  # comments survive
    apply_plan(plan)
    assert load_site(site_dir).names.retired["vega"] == "lost in transit"
    with pytest.raises(IntakeError):
        names.plan_retire(site_dir, load_site(site_dir), "hv1", "away")


def test_a_plan_is_checked_as_the_site_loads_in_place(tmp_path):
    """A site reading shared roles beside itself in its repository: the plan's check sees
    them, and leaves the site unwritten until the plan is applied."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    site_dir = repo / "sites" / "example"
    shutil.copytree(SITES / "example", site_dir)
    shutil.move(site_dir / "collections", repo / "collections")
    with (site_dir / "site.yml").open("a") as handle:
        handle.write("site_roles: ../../collections\n")
    host = site_dir / "hosts" / "desk1.yml"
    before = host.read_text()
    plan = names.plan_park(site_dir, load_site(site_dir), "desk1")
    assert host.read_text() == before
    apply_plan(plan)
    assert load_site(site_dir).hosts["desk1"].parked


def test_a_name_in_two_pools_is_refused(site_dir):
    path = site_dir / "names.yml"
    path.write_text(path.read_text().replace("everest]", "everest, vega]"))
    with pytest.raises(ModelError, match="vega is in both stars and peaks"):
        load_site(site_dir)
