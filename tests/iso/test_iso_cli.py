"""`fundament iso build`: the site argument, as every fundament command takes it (fix-7)."""

from __future__ import annotations

from pathlib import Path

import pytest

from fundament_iso import cli as iso_cli


def test_build_takes_the_site_optionally_and_resolves_a_relative_one(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(iso_cli, "build", lambda site, layout, keyboard: seen.append(site))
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
