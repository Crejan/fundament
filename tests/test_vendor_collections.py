"""fix-15: vendoring stages the lock's collections and swaps them in only when all installed;
a Galaxy failure leaves the vendored tree as it was."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "vendor_collections.py"


@pytest.fixture
def vendor(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("vendor_collections_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    base = tmp_path / "collections" / "ansible_collections"
    (base / "fundament" / "core").mkdir(parents=True)
    lock = tmp_path / "collections" / "requirements.lock.json"
    lock.write_text(json.dumps({"collections": [{"name": "ns.one", "version": "2.0.0"}]}))
    for name, value in {"ROOT": tmp_path, "COLLECTIONS": tmp_path / "collections",
                        "BASE": base, "LOCK": lock, "ATTEMPTS": 2,
                        "SHARED": tmp_path / "shared"}.items():
        monkeypatch.setattr(module, name, value)

    def installed(path: Path) -> dict[str, str]:
        return {f"{v.parent.parent.name}.{v.parent.name}": v.read_text()
                for v in path.glob("ansible_collections/*/*/VERSION")}

    monkeypatch.setattr(module, "installed", installed)
    module.galaxy_works = True

    def galaxy(*args: str) -> subprocess.CompletedProcess:
        if not module.galaxy_works:
            return subprocess.CompletedProcess(args, 1, "", "IncompleteRead")
        if args[0] == "download":
            fetched = Path(args[args.index("-p") + 1])
            fetched.mkdir(parents=True)
            (fetched / "requirements.yml").write_text("collections: []\n")
            return subprocess.CompletedProcess(args, 0, "", "")
        target = Path(args[args.index("-p") + 1]) / "ansible_collections"
        (target / "ns" / "one").mkdir(parents=True)
        (target / "ns" / "one" / "VERSION").write_text("2.0.0")
        (target / "ns.one-2.0.0.info").mkdir()
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(module, "galaxy", galaxy)
    old = base / "ns" / "one"
    old.mkdir(parents=True)
    (old / "VERSION").write_text("1.0.0")
    (base / "ns.one-1.0.0.info").mkdir()
    return module


def test_a_failed_download_leaves_the_vendored_tree(vendor, capsys):
    vendor.galaxy_works = False
    with pytest.raises(SystemExit, match="left as they were"):
        vendor.install()
    assert (vendor.BASE / "ns" / "one" / "VERSION").read_text() == "1.0.0"
    assert (vendor.BASE / "ns.one-1.0.0.info").is_dir()
    assert (vendor.BASE / "fundament" / "core").is_dir()


def test_a_complete_install_replaces_it(vendor, capsys):
    assert vendor.install() == 0
    assert (vendor.BASE / "ns" / "one" / "VERSION").read_text() == "2.0.0"
    assert sorted(p.name for p in vendor.BASE.iterdir()) == ["fundament", "ns", "ns.one-2.0.0.info"]
    assert not [p for p in (vendor.ROOT / ".cache").iterdir()]
