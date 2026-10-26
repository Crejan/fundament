"""`selftest`: the cases pass on the controller, the metric is written once, `-I -m` isolates."""

from __future__ import annotations

import os
import subprocess
import sys

from fundament_host import __version__, selftest
from fundament_host.metrics import parse_metrics


def test_check_proves_without_writing(tmp_path, capsys):
    metric = tmp_path / "kit.prom"
    assert selftest.main(["--check", "--metric", str(metric)]) == 0
    out = capsys.readouterr().out.splitlines()[-1]
    assert out.startswith(f"checked python={sys.version.split()[0]} core={__version__} build=")
    assert "tls_ca=" in out
    assert not metric.exists()


def test_metric_is_written_only_when_it_differs(tmp_path, capsys):
    metric = tmp_path / "kit.prom"
    assert selftest.main(["--metric", str(metric)]) == 0
    assert capsys.readouterr().out.splitlines()[-1].startswith("wrote ")
    first = metric.stat().st_mtime_ns
    families = parse_metrics(metric.read_text())
    assert [m.name for m in families] == [selftest.BUILD_INFO]
    assert families[0].value == 1
    assert set(families[0].labels) == {"python", "core", "build"}
    assert families[0].labels["core"] == __version__
    assert selftest.main(["--metric", str(metric)]) == 0
    assert capsys.readouterr().out.splitlines()[-1].startswith("unchanged ")
    assert metric.stat().st_mtime_ns == first


def test_build_id_comes_from_the_real_prefix(monkeypatch, tmp_path):
    build = tmp_path / "builds" / "abc123"
    venv = build / "venv"
    venv.mkdir(parents=True)
    (tmp_path / "current").symlink_to(build)
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "current" / "venv"))
    assert selftest.build_id() == "abc123"
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "elsewhere" / "venv"))
    assert selftest.build_id() == "unknown"


def test_require_tls_trust_makes_zero_anchors_fatal(monkeypatch, capsys):
    monkeypatch.setattr(selftest, "tls_anchors", lambda: 0)
    assert selftest.main(["--check"]) == 0
    assert "warning: no trust anchors" in capsys.readouterr().err
    assert selftest.main(["--check", "--require-tls-trust"]) == 1


def test_a_failing_case_names_itself(monkeypatch, capsys):
    def broken():
        raise RuntimeError("deliberate")

    monkeypatch.setattr(selftest, "CASES", [("broken", broken)])
    assert selftest.main(["--check"]) == 1
    assert capsys.readouterr().err == "case 1 broken: RuntimeError: deliberate\n"


def test_entered_program_runs_isolated_from_a_planted_module(tmp_path):
    planted = tmp_path / "fundament_host"
    planted.mkdir()
    (planted / "__init__.py").write_text("raise SystemExit(99)\n")
    (planted / "selftest.py").write_text("raise SystemExit(98)\n")
    env = {**os.environ, "PYTHONPATH": str(tmp_path)}
    hijacked = subprocess.run([sys.executable, "-m", "fundament_host.selftest", "--check"],
                              env=env, capture_output=True, text=True)
    assert hijacked.returncode == 99
    isolated = subprocess.run([sys.executable, "-I", "-m", "fundament_host.selftest", "--check"],
                              env=env, capture_output=True, text=True)
    assert isolated.returncode == 0, isolated.stderr
    assert isolated.stdout.splitlines()[-1].startswith("checked ")
