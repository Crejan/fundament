"""A responder whose first start waits for the directory's CA certificate: the role's tasks on an
empty host under the real ansible-playbook, in namespaces, with the wait given as an input. The
model's statement of the wait is tests/network/test_ikev2_first_start.py; this file reads no
model, so a change to the model does not run it."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_ikev2_revocation import Pki, _cannot_run, _inputs, _pem, _run_role


def _waiting_inputs(tmp_path: Path, pki: Pki) -> dict:
    return {**_inputs(pki, "", tmp_path / "kit"),
            "ikev2_responder_authorities": [{"name": "fundament-vpn-ca", "pem": _pem(pki.root)}],
            "ikev2_responder_crl": {},
            "ikev2_responder_hold": "the directory has not answered yet"}


SAID = "The responder is installed and admits nobody: the directory has not answered yet"


@pytest.mark.skipif(_cannot_run() is not None, reason=_cannot_run() or "")
def test_a_responder_that_waits_stays_down(tmp_path):
    """The role's tasks on an empty host: the package's install, a start by hand and a second
    converge leave strongSwan down. apt, systemd and swanctl are stand-ins; that systemd leaves
    a unit inactive where ExecCondition fails is not measured here."""
    pki = Pki(tmp_path)
    result = _run_role(tmp_path, pki, _waiting_inputs(tmp_path, pki), {})
    for name in ("check", "first", "again"):
        assert result[name]["rc"] == 0, result[name]["output"]
        assert SAID in result[name]["output"], name
        assert not result[name]["running"], name
    assert not result["hand"]["running"]
    assert re.search(r"changed=0 ", result["again"]["output"]), result["again"]["output"]


@pytest.mark.skipif(_cannot_run() is not None, reason=_cannot_run() or "")
def test_a_started_responder_is_never_held(tmp_path):
    """The converge without the wait starts a responder that waited; a wait stated after that
    takes nothing down. The stand-ins are those of the test above."""
    pki = Pki(tmp_path)
    result = _run_role(tmp_path, pki, _waiting_inputs(tmp_path, pki), {"scenario": "released"})
    assert not result["first"]["running"] and SAID in result["first"]["output"]
    released = result["released"]
    assert released["rc"] == 0, released["output"]
    assert released["running"] and released["strongswan_enabled"]
    assert SAID not in released["output"]
    held = result["held_again"]
    assert held["rc"] == 0 and held["running"] and SAID not in held["output"], held["output"]
