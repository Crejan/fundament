"""nvidia_desktop's session limit patches: the shipped scripts are the pinned upstream commit, the
driver versions the role accepts are the ones both scripts list, and the marker re-patches on a
new driver or a changed patch for the same one, never on a pin bump alone.

ansible-playbook cannot start in the sandbox; the role's own expressions (vars/main.yml, the
assert, the conditions of tasks/patch.yml) are rendered through ansible's templar, with the
lookups replaced by the files they read.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections/ansible_collections/fundament/workstation/roles/nvidia_desktop"
FILES = ROLE / "files"
PIN = json.loads((FILES / "nvidia-patch.lock.json").read_text())

os.environ.setdefault("ANSIBLE_LOCAL_TEMP", str(ROOT / ".cache" / "ansible-tmp"))


def _load(rel: str):
    from ansible.parsing.dataloader import DataLoader

    return DataLoader().load_from_file(str(ROLE / rel), trusted_as_template=True)


def _task(rel: str, prefix: str) -> dict:
    found = [t for t in _load(rel) if str(t.get("name", "")).startswith(prefix)]
    assert len(found) == 1, prefix
    return found[0]


def _variables(version: str, **extra) -> dict:
    """The role's vars with the lookups' results in place, as a play would see them."""
    role_vars = dict(_load("vars/main.yml"))
    role_vars["nvidia_desktop_upstream"] = PIN
    role_vars["nvidia_desktop_patch_sources"] = {
        "nvenc": (FILES / "patch.sh").read_text(), "fbc": (FILES / "patch-fbc.sh").read_text()}
    return {**role_vars, "nvidia_desktop_driver_version": version, **extra}


def _render(expression, variables):
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    return Templar(loader=DataLoader(), variables=variables).template(trust_as_template(expression))


def _holds(condition, variables) -> bool:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    return Templar(loader=DataLoader(), variables=variables).evaluate_conditional(condition)


@pytest.mark.parametrize("name", sorted(PIN["files"]))
def test_each_script_is_the_pinned_upstream_file(name):
    digest = hashlib.sha256((FILES / name).read_bytes()).hexdigest()
    assert digest == PIN["files"][name], (
        f"{name} is not {PIN['repository']}@{PIN['commit']}: refresh it with "
        "make vendor/nvidia-patch COMMIT=<sha>, never by hand")


def _lists() -> dict:
    return _render("{{ nvidia_desktop_patch_lists }}", _variables("0"))


def test_the_default_driver_is_one_both_scripts_list():
    lists = _lists()
    default = _load("defaults/main.yml")["nvidia_desktop_driver_version"]
    assert len(lists["nvenc"]) > 100 and len(lists["fbc"]) > 100
    assert default in lists["nvenc"] and default in lists["fbc"]
    assert lists["nvenc"][default].startswith("s/")


def test_a_version_one_patch_does_not_list_is_refused_with_the_list():
    lists = _lists()
    only_nvenc = next(v for v in lists["nvenc"] if v not in lists["fbc"])
    check = _task("tasks/main.yml", "Refuse a driver version")["ansible.builtin.assert"]
    variables = _variables(only_nvenc)
    assert not _holds(check["that"], variables)
    message = _render(check["fail_msg"], variables)
    assert f"{only_nvenc} is not listed by patch-fbc.sh at" in message
    assert PIN["commit"][:12] in message
    default = _load("defaults/main.yml")["nvidia_desktop_driver_version"]
    assert default in message.split("Both list: ")[1].split(", ")
    assert only_nvenc not in message.split("Both list: ")[1].split(", ")
    assert _holds(check["that"], _variables(default))


def _patches(version: str, found: list[str], **extra) -> tuple[bool, bool, str]:
    """Whether patch.yml patches, whether it restores first, and the marker it writes."""
    variables = _variables(version, nvidia_desktop_patch="nvenc",
                           nvidia_desktop_patched={"stdout_lines": found}, **extra)
    variables["nvidia_desktop_stale"] = bool(found)  # the include's vars in tasks/main.yml
    apply = _task("tasks/patch.yml", "Apply the NVENC")["when"]
    restore = _task("tasks/patch.yml", "Restore the library the NVENC")["when"]
    return (all(_holds(c, variables) for c in apply), all(_holds(c, variables) for c in restore),
            _render("{{ nvidia_desktop_patch_marker }}", variables))


def test_a_new_driver_patches_without_a_restore():
    default = _load("defaults/main.yml")["nvidia_desktop_driver_version"]
    applies, restores, marker = _patches(default, [])
    assert applies and not restores
    assert marker.startswith(f"nvenc patched {default} sed=")
    assert marker.endswith(f" upstream={PIN['commit']}")


def test_the_same_patch_under_another_pin_does_not_repatch():
    default = _load("defaults/main.yml")["nvidia_desktop_driver_version"]
    _, _, marker = _patches(default, [])
    earlier = marker.rsplit(" upstream=", 1)[0] + " upstream=" + "0" * 40
    applies, restores, _ = _patches(default, [earlier])
    assert not applies and not restores


def test_a_changed_patch_for_the_same_driver_restores_then_patches():
    default = _load("defaults/main.yml")["nvidia_desktop_driver_version"]
    for line in (f"nvenc patched {default} sed=0000000000000000 upstream={'0' * 40}",
                 f"nvenc patched {default}"):
        applies, restores, _ = _patches(default, [line])
        assert applies and restores, line
