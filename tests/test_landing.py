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
    # The store is imported by many tests, so it runs the groups that import it, not only the
    # ones whose areas name it.
    assert {"secret_hold", "person_commands", "handbook_docs"} <= set(
        ran("python/secret_store/src/fundament_secrets/store.py"))
    assert ran("python/model/src/fundament_model/catalogue/profiles.yml") == ["handbook_docs"]
    assert ran("tools/probe/handlib.py") == ["hand_scripts"]
    assert ran("doc/model/terms.md") == []
    assert plan("tests/conftest.py") == ["landing: full check (tests/conftest.py changed)"]


def test_a_change_runs_every_test_that_reads_what_it_changed(run_tool):
    # 4df47041 changed the model's bindings, entities and servers; the red test of the play
    # target's login is in a slow group whose areas named only the projection's own files, and
    # three landings did not run it. A group now also joins for any file its tests import.
    done = run_tool("landing.py", "--plan", "--paths",
                    "python/model/src/fundament_model/entities.py")
    assert done.returncode == 0, done.stderr
    ran = [line.split()[2] for line in done.stdout.splitlines() if line.startswith("landing: ran ")]
    assert "inventory_projection" in ran
    # A group that stops at the model joins for the model modules it names and no other: the
    # offboarding reads the leaver's ends and the loader, the compact output reads no model.
    assert not {"live_offboard", "live_provision", "live_compact_output"} & set(ran)
    done = run_tool("landing.py", "--plan", "--paths",
                    "python/model/src/fundament_model/leaver.py")
    assert "landing: ran live_offboard" in done.stdout
    assert "landing: ran live_compact_output" not in done.stdout
    # A change to a file no test imports or opens joins nothing by the closure.
    done = run_tool("landing.py", "--plan", "--paths", "tools/probe/README.md")
    assert "landing: ran inventory_projection" not in done.stdout


def test_a_landing_run_names_where_its_time_went(run_tool, tmp_path):
    cases = [("tests/cli/test_a.py", 30.0), ("tests/cli/test_a.py", 12.5),
             ("tests/b/test_b.py", 9.0), ("tests/c/test_c.py", 8.0), ("tests/d/test_d.py", 7.0),
             ("tests/e/test_e.py", 6.0), ("tests/f/test_f.py", 1.0),
             ("tests/cli/test_converge_cli.py", 4.0)]
    report = tmp_path / "report.xml"
    report.write_text("<testsuites><testsuite>" + "".join(
        f'<testcase classname="x" name="t{n}" file="{path}" time="{seconds}"/>'
        for n, (path, seconds) in enumerate(cases)) + "</testsuite></testsuites>")
    done = run_tool("landing.py", "--slowest-of", str(report), "--before-first-test", "1.46", "4",
                    "--paths", "python/cli/src/fundament_cli/converge/play.py")
    assert done.returncode == 0, done.stderr
    line = done.stdout.strip()
    assert line.startswith("landing: first test after 1.5 s of wall time on 4 workers; "
                           "slowest tests/cli/test_a.py 42.5 s, tests/b/test_b.py 9.0 s, ")
    assert "tests/e/test_e.py 6.0 s" in line and "tests/f/test_f.py" not in line
    assert "live_runner 4.0 s" in line and "not wall time" in line
