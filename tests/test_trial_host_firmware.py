"""A UEFI trial machine's firmware and variable store are its own, never shared."""

from __future__ import annotations

import importlib.util
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "trial-host" / "trial_host.py"


def _tool(home: Path, monkeypatch):
    monkeypatch.setenv("TRIAL_HOST_HOME", str(home))
    spec = importlib.util.spec_from_file_location(f"trial_host_{home.name}", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _package(tool) -> Path:
    """What the unpacked `ovmf` package holds, as far as the tool reads it."""
    package = tool.PREFIX / tool.OVMF_DIR
    package.mkdir(parents=True)
    (package / tool.OVMF_CODE).write_bytes(b"code")
    for name in tool.OVMF_VARS.values():
        (package / name).write_bytes(b"variables of " + name.encode())
    return package


def test_a_uefi_machine_has_firmware_and_variable_store_of_its_own(tmp_path, monkeypatch):
    first = _tool(tmp_path / "one", monkeypatch)
    second = _tool(tmp_path / "two", monkeypatch)
    packaged = _package(first)
    _package(second)
    for tool in (first, second):
        tool.VM.mkdir(parents=True)
        tool.make_firmware("on")

    # The guest writes its variables (a key enrolled, a MOK queued): nothing else sees them.
    first.path("ovmf_vars.fd").write_bytes(b"a MOK queued")
    assert second.path("ovmf_vars.fd").read_bytes() == b"variables of OVMF_VARS_4M.ms.fd"
    assert (packaged / first.OVMF_VARS["on"]).read_bytes() == b"variables of OVMF_VARS_4M.ms.fd"

    # A snapshot keeps the variables with the disks, and a restore returns them.
    first.snapshot_variables("snapshot", "fresh")
    first.path("ovmf_vars.fd").write_bytes(b"more changed")
    first.snapshot_variables("restore", "fresh")
    assert first.path("ovmf_vars.fd").read_bytes() == b"a MOK queued"

    # Only a machine that has a variable store is a UEFI machine: the flash is read-only code
    # and writable variables, both its own files.
    cmd = " ".join(first.firmware_args())
    assert f"file={first.path('ovmf_code.fd')}" in cmd
    assert f"file={first.path('ovmf_vars.fd')}" in cmd
    second.path("ovmf_vars.fd").unlink()
    assert second.firmware_args() == ["-machine", "pc"]
