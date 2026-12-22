"""The restore run refuses a state whose proxy lets the vendor's push service through."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools" / "trial-host"


def _run_tool(home: Path, monkeypatch):
    monkeypatch.setenv("TRIAL_HOST_HOME", str(home))
    monkeypatch.syspath_prepend(str(TOOLS))
    for name in ("trial_host", "restore_run"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    import restore_run  # noqa: PLC0415

    return restore_run


@pytest.mark.parametrize("name", ["push.zulipchat.com", ".zulipchat.com"])
def test_a_restore_run_refuses_a_state_whose_proxy_lets_the_vendors_push_service_through(
    tmp_path, monkeypatch, name
):
    tool = _run_tool(tmp_path, monkeypatch)
    tool.refuse_push_name()  # the program's own list and an empty state: nothing lets it through

    (tmp_path / "allow-extra.txt").write_text(f"{name}  # an installer asked\n")
    with pytest.raises(tool.Deviation, match="push.zulipchat.com"):
        tool.refuse_push_name()
