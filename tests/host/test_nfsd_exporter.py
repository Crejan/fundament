"""fundament-nfsd-exporter's contract with node_exporter: replaces the source's shell script."""

from __future__ import annotations

import stat

from fundament_host import nfsd, parse_metrics


def _proc(root, name='"Linux NFSv4.2 desk1.example.org"', status="courtesy"):
    client = root / "clients" / "7"
    client.mkdir(parents=True)
    (client / "info").write_text(
        f'clientid: 0xabc\naddress: "192.0.2.10:894"\nstatus: {status}\n'
        f"seconds from last renew: 42\nname: {name}\ncallback state: DOWN\n"
        "admin-revoked states: 3\n")
    (client / "states").write_text(
        "- 0x1: { type: open, x }\n- 0x2: { type: deleg, x }\n- 0x3: { type: lock, x }\n")
    (root / "pool_stats").write_text(
        "# pool packets-arrived sockets-enqueued threads-woken threads-timedout\n0 5 4 3 2\n")


def _written(tmp_path, monkeypatch):
    monkeypatch.setattr(nfsd, "ROOT", tmp_path / "proc")
    out = tmp_path / "nfsd.prom"
    assert nfsd.main(["--out", str(out)]) == 0
    return out


def test_a_client_is_published_under_its_bare_address_with_its_states(tmp_path, monkeypatch):
    _proc(tmp_path / "proc")
    out = _written(tmp_path, monkeypatch)
    assert stat.S_IMODE(out.stat().st_mode) == 0o644  # node_exporter drops anything else whole
    samples = {m.name: m for m in parse_metrics(out.read_text()) if m.value is not None}
    labels = {"client": "desk1", "addr": "192.0.2.10", "clientid": "0xabc"}
    assert samples["nfsd_client_states"].labels == labels
    assert samples["nfsd_client_states"].value == 3
    assert samples["nfsd_client_delegations"].value == 1
    assert samples["nfsd_client_last_renew_seconds"].value == 42
    assert samples["nfsd_client_admin_revoked_states"].value == 3
    assert samples["nfsd_client_courtesy"].value == 1
    assert samples["nfsd_client_callback_up"].value == 0
    assert samples["nfsd_pool_threads_timedout_total"].value == 2
    assert samples["nfsd_clients_total"].value == 1


def test_a_free_text_name_falls_back_to_the_address(tmp_path, monkeypatch):
    _proc(tmp_path / "proc", name='"weird name!"')
    out = _written(tmp_path, monkeypatch)
    sample = next(m for m in parse_metrics(out.read_text()) if m.name == "nfsd_client_info"
                  and m.value is not None)
    assert sample.labels["client"] == "192.0.2.10" and sample.labels["status"] == "courtesy"


def test_the_file_goes_when_nfsd_is_not_loaded(tmp_path, monkeypatch):
    out = tmp_path / "nfsd.prom"
    out.write_text("old\n")
    assert _written(tmp_path, monkeypatch) == out and not out.exists()
