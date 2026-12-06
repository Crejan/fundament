"""`fundament iso build`: the site argument, as every fundament command takes it."""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from fundament_iso import cli as iso_cli
from fundament_iso.build import BuildError, medium
from fundament_model import load_site


def test_build_takes_the_site_optionally_and_resolves_a_relative_one(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(iso_cli, "build", lambda site, layout, keyboard, release: seen.append(site))
    (tmp_path / "one" / "hosts").mkdir(parents=True)
    (tmp_path / "one" / "site.yml").write_text("")
    monkeypatch.chdir(tmp_path / "one" / "hosts")
    assert iso_cli.main(["build"]) == 0
    assert iso_cli.main(["build", "--site", ".."]) == 0
    assert seen == [Path.cwd().parent] * 2
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as exc:
        iso_cli.main(["build"])
    assert exc.value.code == 2


def test_a_site_with_two_releases_names_the_medium_or_has_a_default_os(tmp_path):
    site_dir = tmp_path / "example"
    shutil.copytree(Path(__file__).parents[1] / "model/fixtures/sites/example", site_dir)
    virt = site_dir / "virt.yml"
    old = '    version: "24.04.5"\n    cloud_init: none\n'
    virt.write_text(virt.read_text().replace(
        old, old + "  ubuntu-installer-26:\n    kind: iso\n    os: ubuntu-26.04-server\n"
        "    arch: amd64\n    source: http://images.example.org/ubuntu-26.04.1-live.iso\n"
        '    version: "26.04.1"\n    cloud_init: none\n'))
    site = load_site(site_dir)
    assert medium(site, "26.04").os == "ubuntu-26.04-server"
    with pytest.raises(BuildError, match="Ubuntu 24.04, 26.04; site.yml default_os is none"):
        medium(site, None)
    with pytest.raises(BuildError, match="no iso image of release 22.04"):
        medium(site, "22.04")
    chosen = replace(site, info=replace(site.info, default_os="ubuntu-24.04-server"))
    assert medium(chosen, None).os == "ubuntu-24.04-server"
