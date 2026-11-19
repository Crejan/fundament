"""The unseal check over fake blkid, lsblk, clevis and cryptsetup: each slot sorted into its
state, the key never written, printed or logged, the report and the gauge written
atomically."""

from __future__ import annotations

import json
import stat

import pytest

from fundament_host import disks
from fundament_host.metrics import parse_metrics

KEY = "unsealed-key-material-that-must-stay-in-process"


@pytest.fixture
def fakes(script, tmp_path):
    """Two LUKS devices: /dev/vda3 under / with tpm2 slots 1 (unseals) and 2 (stale, the
    TPM refuses), /dev/vdb1 a data volume with slot 1 whose key opens nothing."""
    calls = tmp_path / "calls"
    blkid = script("blkid", 'echo "blkid $*" >> "${0%/*}/calls"\n'
                   'case "$*" in\n'
                   '  "-t TYPE=crypto_LUKS -o device") printf "/dev/vda3\\n/dev/vdb1\\n" ;;\n'
                   '  *vda3) echo 11111111-aaaa ;;\n  *vdb1) echo 22222222-bbbb ;;\nesac\n')
    lsblk = script("lsblk", 'case "$*" in *vda3) printf "\\n\\n/\\n/boot/efi\\n" ;;'
                   ' *) printf "\\n/srv\\n" ;; esac\n')
    clevis = script("clevis", f'echo "clevis $*" >> "${{0%/*}}/calls"\n'
                    'case "$*" in\n'
                    "  \"luks list -d /dev/vda3\") printf \"1: tpm2 '{}'\\n2: tpm2 '{}'\\n"
                    "3: tang '{}'\\n\" ;;\n"
                    "  \"luks list -d /dev/vdb1\") printf \"1: tpm2 '{}'\\n\" ;;\n"
                    f'  "luks pass -d /dev/vda3 -s 1") printf "{KEY}" ;;\n'
                    '  "luks pass -d /dev/vda3 -s 2") echo "tpm refused" >&2; exit 1 ;;\n'
                    '  "luks pass -d /dev/vdb1 -s 1") printf "wrong" ;;\n'
                    'esac\n')
    cryptsetup = script("cryptsetup", f'echo "cryptsetup $*" >> "${{0%/*}}/calls"\n'
                        'read -r k || true\n'
                        f'[ "$k" = "{KEY}" ] && exit 0\nexit 2\n')
    pcrs = tmp_path / "tpm0" / "pcr-sha256"
    pcrs.mkdir(parents=True)
    for n in ("0", "2", "7"):
        (pcrs / n).write_text(f"{n * 64}\n")
    tpm = tmp_path / "tpmrm0"
    tpm.write_text("")
    return {"binaries": {"blkid": blkid, "lsblk": lsblk, "clevis": clevis,
                         "cryptsetup": cryptsetup},
            "tpm": str(tpm), "pcr_root": str(tmp_path / "tpm0"), "calls": calls}


def _disks(fakes, tpm: str | None = None) -> disks.Disks:
    return disks.Disks(fakes["binaries"], tpm_node=tpm or fakes["tpm"],
                       pcr_root=fakes["pcr_root"])


def test_each_slot_is_sorted_into_its_state(fakes):
    report = disks.check(_disks(fakes), "sha256", "0,2,7")
    root, data = report["devices"]
    assert root == {"device": "/dev/vda3", "uuid": "11111111-aaaa", "root": True,
                    "slots": [{"slot": 1, "state": "unsealing"},
                              {"slot": 2, "state": "stale"}], "state": "unsealing"}
    assert data["root"] is False and data["state"] == "stale"  # the key opens nothing
    assert report["tpm"] is True and report["pcrs"] == {n: n * 64 for n in ("0", "2", "7")}
    calls = fakes["calls"].read_text()
    assert "luks pass -d /dev/vda3 -s 1" in calls and "unlock" not in calls  # trap 9
    assert "cryptsetup open --test-passphrase --key-file=- -S 1 /dev/vda3" in calls
    assert KEY not in calls  # never in an argv


def test_no_luks_device_is_an_empty_report(script, fakes):
    none = script("blkid", "exit 2\n")
    d = disks.Disks({**fakes["binaries"], "blkid": none}, tpm_node=fakes["tpm"],
                    pcr_root=fakes["pcr_root"])
    assert disks.check(d, "sha256", "0,2,7")["devices"] == []
    broken = script("blkid", "exit 4\n")
    d = disks.Disks({**fakes["binaries"], "blkid": broken}, tpm_node=fakes["tpm"])
    with pytest.raises(RuntimeError, match="blkid failed"):
        disks.check(d, "sha256", "0,2,7")


def test_d7_the_report_carries_status_only(fakes):
    """What the converge reads back (the report the role slurps) holds
    devices, slots and states, never key material."""
    report = disks.check(_disks(fakes), "sha256", "0,2,7")
    assert set(report) == {"devices", "tpm", "pcrs"}
    for device in report["devices"]:
        assert set(device) == {"device", "uuid", "root", "slots", "state"}
        assert all(set(slot) == {"slot", "state"} for slot in device["slots"])
    assert KEY not in json.dumps(report)


def test_main_writes_report_and_gauge_atomically_and_never_the_key(fakes, monkeypatch,
                                                                   tmp_path, capsys, umask_077):
    real = disks.Disks

    class Bound(real):
        def __init__(self):
            super().__init__(fakes["binaries"], tpm_node=fakes["tpm"],
                             pcr_root=fakes["pcr_root"])

    monkeypatch.setattr(disks, "Disks", Bound)
    report, metric = tmp_path / "run" / "report.json", tmp_path / "unseal.prom"
    assert disks.main(["--report", str(report), "--metric", str(metric),
                       "--pcr-bank", "sha256", "--pcr-ids", "0,2,7"]) == 0
    for path in (report, metric):
        assert stat.S_IMODE(path.stat().st_mode) == 0o644
        assert KEY not in path.read_text()
    assert json.loads(report.read_text())["devices"][0]["state"] == "unsealing"
    assert parse_metrics(metric.read_text())
    out = capsys.readouterr()
    assert KEY not in out.out + out.err
    assert out.out.strip() == "/dev/vda3=unsealing /dev/vdb1=stale"

def _with(fakes, script, clevis: str, cryptsetup: str) -> disks.Disks:
    return disks.Disks({**fakes["binaries"], "clevis": script("clevis2", clevis),
                        "cryptsetup": script("cryptsetup2", cryptsetup)},
                       tpm_node=fakes["tpm"], pcr_root=fakes["pcr_root"])


@pytest.mark.parametrize("dump", [
    'case "$1" in luksDump) exit 1 ;; esac\n',  # LUKS1 or a failure: cannot say
    'case "$1" in luksDump) echo \'{"tokens": {"0": {"type": "clevis"}}}\' ;; esac\n',
])
def test_l3_a_failed_list_is_a_failure_never_no_slot(fakes, script, dump):
    d = _with(fakes, script, "sleep 0; exit 1\n", dump)
    with pytest.raises(RuntimeError, match="/dev/vda3: clevis luks list failed"):
        disks.tpm2_slots(d, "/dev/vda3")


