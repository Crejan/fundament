"""Decision 48, ruling 3: every pattern check matches the whole value. With `match`, an
anchored `$` admits a trailing newline; each pattern below refuses one, and the guiding
review's L1 reproduction (a backup repository and a service keyed with a newline) is
refused at load.
"""

from __future__ import annotations

import ast
import re
import shutil
from pathlib import Path

import pytest

from fundament_model import (
    ModelError,
    _check,
    load_identity,
    load_net,
    load_site,
    load_storage,
    load_virt,
    loader,
    params,
    secret_slots,
)
from fundament_secrets import RefError, kinds, parse_ref, refs, routes

ROOT = Path(__file__).resolve().parents[2]
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
B64 = "./" + "A" * 20

PATTERNS = [
    ("_check.NAME", _check.NAME, "anchor1"),
    ("_check.DOTTED", _check.DOTTED, "example.org"),
    ("_check.MAC", _check.MAC, "02:00:00:00:0a:09"),
    ("_check.ROLE", _check.ROLE, "fundament.linux.host_kit"),
    ("_check._RANGE", _check._RANGE, "60000-60010"),
    ("_check.LOGIN", _check.LOGIN, "robot"),
    ("load_identity._DURATION", load_identity._DURATION, "12h"),
    ("load_identity._DATE", load_identity._DATE, "2026-10-28"),
    ("load_identity.SSH_KEY", load_identity.SSH_KEY, "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5 op@desk"),
    ("load_net._KEY", load_net._KEY, "opt1"),
    ("load_net._PCI", load_net._PCI, "0000:01:00.0"),
    ("load_virt._PCI", load_virt._PCI, "0000:01:00.0"),
    ("load_virt._USB", load_virt._USB, "1d6b:0002"),
    ("load_virt._CPUSET", load_virt._CPUSET, "0-3,8"),
    ("load_virt._SHA256", load_virt._SHA256, "a" * 64),
    ("load_storage._DATASET", load_storage._DATASET, "tank/home"),
    ("load_storage._MODE", load_storage._MODE, "0750"),
    ("params._PARAM", params._PARAM, "host_kit_prefix"),
    ("params._URL_PATH", params._URL_PATH, "/uv/mirror"),
    ("loader._REALM", loader._REALM, "EXAMPLE.ORG"),
    ("refs._SEGMENT", refs._SEGMENT, "anchor1"),
    ("routes._TYPE", routes._TYPE, "git-crypt"),
    ("kinds.6", kinds._HASHES["6"], "$6$salt$" + "a" * 86),
    ("kinds.5", kinds._HASHES["5"], "$5$salt$" + "a" * 43),
    ("kinds.y", kinds._HASHES["y"], "$y$j9T$salt$" + "a" * 43),
    ("kinds.2b", kinds._HASHES["2b"], "$2b$12$" + "a" * 53),
    ("kinds.2y", kinds._HASHES["2y"], "$2y$12$" + "a" * 53),
]


@pytest.mark.parametrize(("label", "pattern", "valid"), PATTERNS, ids=[p[0] for p in PATTERNS])
def test_a_trailing_newline_is_refused(label, pattern, valid):
    assert pattern.fullmatch(valid), label
    assert pattern.fullmatch(valid + "\n") is None, label
    assert not pattern.pattern.startswith("^") and not pattern.pattern.endswith("$"), label


def test_every_slot_row_pattern_refuses_a_trailing_newline():
    rows = secret_slots._row_keys()
    assert rows
    for _entity, pattern in rows:
        sample = pattern.pattern.replace("[a-z0-9-]+", "x").replace("\\", "")
        assert pattern.fullmatch(sample), pattern.pattern
        assert pattern.fullmatch(sample + "\n") is None, pattern.pattern


def test_no_check_in_the_model_or_the_store_uses_match():
    """Every compiled pattern is applied with fullmatch; the one prefix capture is the hash
    scheme, whose value is then held by a whole-value pattern of its scheme; the other is
    git-crypt's version scan, which reads a program's output, not a value."""
    allowed = {("kinds.py", "_SCHEME"), ("gitcrypt.py", "re")}
    for package in ("model/src/fundament_model", "secret_store/src/fundament_secrets"):
        for path in sorted((ROOT / "python" / package).glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                        and node.func.attr in ("match", "search") \
                        and isinstance(node.func.value, ast.Name):
                    assert (path.name, node.func.value.id) in allowed, \
                        f"{path.name}:{node.lineno} {node.func.value.id}.{node.func.attr}"


def test_the_tools_slug_refuses_a_trailing_newline():
    source = (ROOT / "tools" / "worktree.py").read_text()
    found = re.search(r'SLUG_RE = re\.compile\(r"([^"]+)"\)', source)
    assert found and "SLUG_RE.fullmatch(" in source and "SLUG_RE.match(" not in source
    assert re.fullmatch(found.group(1), "fix-3\n") is None


def test_parse_ref_refuses_a_segment_with_a_newline():
    with pytest.raises(RefError):
        parse_ref("site/backup/spare\n/key")
    with pytest.raises(RefError):
        parse_ref("host/anchor1\n/ssh-host-key")


def test_a_hash_with_a_trailing_line_is_refused():
    from fundament_secrets import KindError

    good = "$6$salt$" + "a" * 86
    assert kinds.decode("hash", good.encode()) == good
    with pytest.raises(KindError):
        kinds.decode("hash", (good + "\nx").encode())


def test_an_authorized_key_line_is_a_whole_line():
    key = load_identity.SSH_KEY
    assert key.fullmatch("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5")
    assert key.fullmatch("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5 op@desk one")
    assert not key.fullmatch("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5\nssh-rsa AAAA")
    assert not key.fullmatch('ssh-ed25519 AAAA,command="/bin/sh"')
    assert not key.fullmatch("ssh-ed25519 AAAA op\x07")
    assert not key.fullmatch('command="/bin/sh" ssh-ed25519 AAAA')


def _copy(tmp_path: Path) -> Path:
    site = tmp_path / "example"
    shutil.copytree(SITES / "example", site)
    return site


def test_l1_a_backup_repository_keyed_with_a_newline_is_refused(tmp_path):
    site = _copy(tmp_path)
    backups = (site / "backups.yml").read_text()
    assert "  offsite: {" in backups
    (site / "backups.yml").write_text(backups.replace(
        "  offsite: {", '  "spare\\n": {provider: vault-box, path: /repos/spare}\n  offsite: {', 1))
    with pytest.raises(ModelError, match=r"backups.yml: the key 'spare\\n' holds a newline"):
        load_site(site)


def test_l1_a_service_keyed_with_a_newline_is_refused(tmp_path):
    site = _copy(tmp_path)
    with open(site / "services.yml", "a") as f:
        f.write('"node-metrics2\\n":\n  type: node-exporter\n  provided_by: {class: managed}\n'
                '  monitoring: {via: [admin, office, remote]}\n')
    with pytest.raises(ModelError,
                       match=r"services.yml: the key 'node-metrics2\\n' holds a newline"):
        load_site(site)


@pytest.mark.parametrize("command", ["fundament-diag-dispatch agent\n",
                                     "/usr/bin/rrsync -ro\nX11Forwarding yes",
                                     "/usr/bin/rrsync\t-ro", "/usr/bin/rrsync\x7f"])
def test_a_command_account_command_with_a_control_character_is_refused(command):
    from fundament_model._check import Check

    c = Check()
    spec = {"command": command, "from": "site", "expiry_days": 365, "at": "providers"}
    load_identity.command_accounts_of(c, {"diag-agent": spec}, "class managed", "catalogue")
    assert any("holds a control character" in p for p in c.problems), c.problems
    c = Check()
    load_identity.command_accounts_of(c, {"diag-agent": {**spec, "command": "/usr/bin/x -ro"}},
                                      "class managed", "catalogue")
    assert c.problems == []
