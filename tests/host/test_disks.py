"""The unseal check over fake blkid, lsblk, clevis and cryptsetup: each slot sorted into its
state, the key never written, printed or logged, the report and the gauge written
atomically."""

from __future__ import annotations

import ast
import json
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from fundament_host import disks
from fundament_host.metrics import parse_metrics

KEY = "unsealed-key-material-that-must-stay-in-process"


@pytest.fixture
def fakes(script, tmp_path):
    """Two LUKS devices: /dev/vda3 under / with tpm2 slots 1 (unseals) and 2 (stale, the
    TPM refuses), /dev/vdb1 a data volume with slot 1 whose key opens nothing."""
    calls = tmp_path / "calls"
    blkid = script("blkid", f'echo "blkid $*" >> {calls}\n'
                   'case "$*" in\n'
                   '  "-t TYPE=crypto_LUKS -o device") printf "/dev/vda3\\n/dev/vdb1\\n" ;;\n'
                   '  *vda3) echo 11111111-aaaa ;;\n  *vdb1) echo 22222222-bbbb ;;\nesac\n')
    lsblk = script("lsblk", 'case "$*" in *vda3) printf "\\n\\n/\\n/boot/efi\\n" ;;'
                   ' *) printf "\\n/srv\\n" ;; esac\n')
    clevis = script("clevis", f'echo "clevis $*" >> {calls}\n'
                    'case "$*" in\n'
                    "  \"luks list -d /dev/vda3\") printf \"1: tpm2 '{}'\\n2: tpm2 '{}'\\n"
                    "3: tang '{}'\\n\" ;;\n"
                    "  \"luks list -d /dev/vdb1\") printf \"1: tpm2 '{}'\\n\" ;;\n"
                    f'  "luks pass -d /dev/vda3 -s 1") printf "{KEY}" ;;\n'
                    '  "luks pass -d /dev/vda3 -s 2") echo "tpm refused" >&2; exit 1 ;;\n'
                    '  "luks pass -d /dev/vdb1 -s 1") printf "wrong" ;;\n'
                    'esac\n')
    cryptsetup = script("cryptsetup", f'echo "cryptsetup $*" >> {calls}\n'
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


def test_without_a_tpm_nothing_is_unsealed(fakes, tmp_path):
    report = disks.check(_disks(fakes, str(tmp_path / "no-tpm")), "sha256", "0,2,7")
    assert [d["state"] for d in report["devices"]] == ["no_tpm", "no_tpm"]
    assert "luks pass" not in fakes["calls"].read_text()


def test_a_device_without_slots_is_unbound():
    assert disks.device_state([], True) == "unbound"
    assert disks.device_state([{"slot": 1, "state": "stale"}], True) == "stale"


def test_no_luks_device_is_an_empty_report(script, fakes):
    none = script("blkid", "exit 2\n")
    d = disks.Disks({**fakes["binaries"], "blkid": none}, tpm_node=fakes["tpm"],
                    pcr_root=fakes["pcr_root"])
    assert disks.check(d, "sha256", "0,2,7")["devices"] == []
    broken = script("blkid", "exit 4\n")
    d = disks.Disks({**fakes["binaries"], "blkid": broken}, tpm_node=fakes["tpm"])
    with pytest.raises(RuntimeError, match="blkid failed"):
        disks.check(d, "sha256", "0,2,7")


def test_the_gauge_is_one_hot_per_device_with_a_checked_time(fakes):
    report = disks.check(_disks(fakes), "sha256", "0,2,7")
    samples = disks.metrics(report, 1700000000)
    states = {(m.labels["device"], m.labels["state"]): m.value for m in samples
              if m.name == disks.STATE}
    assert states[("11111111-aaaa", "unsealing")] == 1
    assert sum(v for (dev, _), v in states.items() if dev == "11111111-aaaa") == 1
    assert states[("22222222-bbbb", "stale")] == 1
    assert [m.value for m in samples if m.name == disks.CHECKED] == [1700000000]


def test_d7_the_report_carries_status_only(fakes):
    """Decision 51, D7: what the converge reads back (the report the role slurps) holds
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


def test_main_refuses_a_pin_out_of_grammar(tmp_path):
    assert disks.main(["--report", str(tmp_path / "r"), "--pcr-bank", "sha256 x",
                       "--pcr-ids", "0,2,7"]) == 2
    assert disks.main(["--report", str(tmp_path / "r"), "--pcr-bank", "sha256",
                       "--pcr-ids", "0;7"]) == 2


def test_the_program_holds_the_key_in_one_function_only():
    """The key is bound in slot_unseals alone and handed only to cryptsetup's stdin."""
    tree = ast.parse(Path(disks.__file__).read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name != "slot_unseals":
            assert "key" not in {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}, \
                node.name
    source = Path(disks.__file__).read_text()
    assert "print(key" not in source and "_log.info(\"%s\", key" not in source


def test_the_entry_points_import_isolated():
    """-I: the program runs without the source tree on sys.path (the kit's venv)."""
    for module in ("fundament_host.disks", "fundament_host.updates.collect",
                   "fundament_host.updates.restart"):
        done = subprocess.run([sys.executable, "-I", "-c", f"import {module}"],
                              capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr


# -- review L3: "no slot" is not "clevis failed" ------------------------------------------

def _with(fakes, script, clevis: str, cryptsetup: str) -> disks.Disks:
    return disks.Disks({**fakes["binaries"], "clevis": script("clevis2", clevis),
                        "cryptsetup": script("cryptsetup2", cryptsetup)},
                       tpm_node=fakes["tpm"], pcr_root=fakes["pcr_root"])


def test_l3_an_unbound_header_reads_as_no_slot(fakes, script):
    d = _with(fakes, script, 'echo "No pins" >&2; exit 1\n',
              'case "$1" in luksDump) echo \'{"keyslots": {"0": {}}, "tokens": {}}\' ;; '
              '*) exit 2 ;; esac\n')
    assert disks.tpm2_slots(d, "/dev/vda3") == []


@pytest.mark.parametrize("dump", [
    'case "$1" in luksDump) exit 1 ;; esac\n',  # LUKS1 or a failure: cannot say
    'case "$1" in luksDump) echo \'{"tokens": {"0": {"type": "clevis"}}}\' ;; esac\n',
])
def test_l3_a_failed_list_is_a_failure_never_no_slot(fakes, script, dump):
    d = _with(fakes, script, "sleep 0; exit 1\n", dump)
    with pytest.raises(RuntimeError, match="/dev/vda3: clevis luks list failed"):
        disks.tpm2_slots(d, "/dev/vda3")


def test_l3_main_reports_the_failure_for_the_role(fakes, script, monkeypatch, tmp_path):
    failing = _with(fakes, script, 'case "$2" in list) exit 1 ;; esac\n',
                    'case "$1" in luksDump) exit 1 ;; esac\nexit 2\n')

    class Bound(disks.Disks):
        def __init__(self):
            self.__dict__.update(failing.__dict__)

    monkeypatch.setattr(disks, "Disks", Bound)
    report = tmp_path / "report.json"
    assert disks.main(["--report", str(report), "--pcr-bank", "sha256",
                       "--pcr-ids", "0,2,7"]) == 1
    assert "clevis luks list failed" in json.loads(report.read_text())["error"]


def test_l3_the_role_stops_on_a_failed_check_before_any_bind():
    root = Path(__file__).resolve().parents[2] / "collections" / "ansible_collections" \
        / "fundament" / "linux" / "roles" / "disk_encryption" / "tasks"
    import yaml

    check = yaml.safe_load((root / "check.yml").read_text())
    names = [t["name"] for t in check]
    assert names.index("Drop the previous unseal report") < names.index("Run the unseal check")
    guard = check[names.index("Refuse a failed unseal check")]["ansible.builtin.assert"]
    assert "'error' not in disk_encryption_found" in guard["that"]
    main = [t["name"] for t in yaml.safe_load((root / "main.yml").read_text())]
    assert main.index("Check every tpm2 slot") < main.index("Bind a tpm2 slot")
