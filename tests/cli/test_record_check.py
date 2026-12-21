"""The run's record holds no value of the store; the check names a ref, never its value."""

from __future__ import annotations

from secret_fakes import build_store

from fundament_cli.converge import record_check, report
from fundament_secrets.store import RESOLVED_ENV

PASSWORD_REF = "service/idp/admin-password"
LOGIN_REF = "host/h1/bmc-login"
PASSWORD = "Zx9-example-not-a-secret-value"
LOGIN = '{"password": "Qw3-another-invented-secret", "user": "admin"}'


def checked(tmp_path, monkeypatch, record: str) -> tuple[dict, str]:
    tmp_path.mkdir()
    store = build_store(tmp_path / "site")
    store.put(PASSWORD_REF, PASSWORD.encode())
    store.put(LOGIN_REF, LOGIN.encode())
    out = tmp_path / "out"
    out.mkdir()
    (out / "ansible.log").write_text(record)
    monkeypatch.setenv(RESOLVED_ENV, str(tmp_path / "resolved"))
    store.get(PASSWORD_REF)
    store.get(LOGIN_REF)
    facts: dict = {"site": "example", "exit": 0, "versions": {}, "targets": []}
    record_check.check(facts, store, record_check.read_names(tmp_path / "resolved"), out)
    return facts, report.text(facts)


def test_record_holds_no_store_value_and_a_hit_is_named_by_ref_file_and_line(
        tmp_path, monkeypatch):
    facts, text = checked(tmp_path / "clean", monkeypatch, "TASK [x]\nok\n")
    assert "record: 2 ref(s) the run read looked for in its record, none found" in text

    facts, text = checked(tmp_path / "dirty", monkeypatch,
                          f"TASK [x]\nok\nTASK [y]\nenv: {PASSWORD}\n")
    assert f"record: {PASSWORD_REF} is in ansible.log line 4" in text
    assert LOGIN_REF not in text and "none found" not in text
    assert (tmp_path / "dirty" / "out" / "ansible.log").stat().st_mode & 0o777 == 0o600
    for secret in (PASSWORD, "Qw3-another-invented-secret"):
        assert secret not in text and secret not in str(facts)
