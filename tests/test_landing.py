"""The landing set takes a slow group where the change touches its area (tools/landing.toml)."""

from __future__ import annotations


def test_a_change_in_a_slow_groups_area_runs_that_group_at_the_landing(run_tool):
    def plan(*paths: str) -> list[str]:
        done = run_tool("landing.py", "--plan", "--paths", *paths)
        assert done.returncode == 0, done.stderr
        return done.stdout.splitlines()

    def ran(*paths: str) -> list[str]:
        return [line.split()[2] for line in plan(*paths) if line.startswith("landing: ran ")]

    roles = "collections/ansible_collections/fundament/linux/roles"
    assert ran(f"{roles}/ldap_client/tasks/sockets.yml") == ["live_ldap_client"]
    assert ran(f"{roles}/package_lists/tasks/main.yml") == ["live_package_lists"]
    assert "live_ldap_client" in plan(f"{roles}/base/tasks/main.yml")[-1]
    # The catalogue is built and checked from every argument spec before the tests run, so a spec
    # joins no live group; a role's catalogue row (meta/fundament.yml) does; a README no test reads.
    assert ran(f"{roles}/fail2ban/meta/argument_specs.yml") == []
    assert "live_runner" in ran(f"{roles}/fail2ban/meta/fundament.yml")
    assert ran(f"{roles}/ldap_client/README.md") == []
    # A module is called by name: the provision play runs the Verda modules, no other play does.
    verda = "collections/ansible_collections/fundament/cloud/plugins/modules/verda_image_info.py"
    assert ran(verda) == ["live_provision"]
    assert ran("python/secret_store/src/fundament_secrets/store.py") == [
        "secret_hold", "person_commands", "handbook_docs"]
    assert ran("python/model/src/fundament_model/catalogue/profiles.yml") == ["handbook_docs"]
    assert ran("tools/probe/handlib.py") == ["hand_scripts"]
    assert ran("doc/model/terms.md") == []
    assert plan("tests/conftest.py") == ["landing: full check (tests/conftest.py changed)"]
