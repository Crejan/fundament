"""The Linux IKEv2 responder and the online signer's revocation list: the gateway converges
before any signer serves one, without a current list it admits nobody, and its first start is a
converge's."""

from __future__ import annotations

import datetime as dt
import io
import json
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import jinja2
import pytest
import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from stand_in import stand_in

from fundament_host import ikev2_crl

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections/ansible_collections/fundament/network/roles/ikev2_responder"
INSIDE = Path(__file__).with_name("ikev2_host_namespace.py")
BIN = Path(sys.executable).parent
NOW = dt.datetime.now(dt.UTC)
DAY = dt.timedelta(days=1)

# systemd as it answers: a start whose ExecCondition fails succeeds and leaves the unit
# inactive. The state lies beside the link the program is run by, or on /run where bound over
# the host's own.
SYSTEMCTL = """#!/usr/bin/env python3
import json, os, re, shlex, subprocess, sys
here = os.path.dirname(sys.argv[0])
state = "/run/units.json" if here == "/usr/bin" else os.path.join(here, "units.json")
try:
    with open(state) as handle:
        units = json.load(handle)
except OSError:
    units = {"active": [], "enabled": []}
verb, unit = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "")
def put(kind, there):
    units[kind] = sorted(set(units[kind]) - {unit} | ({unit} if there else set()))
    with open(state, "w") as handle:
        json.dump(units, handle)
if verb == "is-active":
    print("active" if unit in units["active"] else "inactive")
    sys.exit(0 if unit in units["active"] else 3)
if verb == "is-enabled":
    sys.exit(0 if unit in units["enabled"] else 1)
if verb in ("enable", "disable"):
    put("enabled", verb == "enable")
if verb in ("start", "restart"):
    drops = "/etc/systemd/system/%s.service.d" % unit
    ran = True
    if here == "/usr/bin" and os.path.isdir(drops):
        for name in sorted(os.listdir(drops)):
            with open(os.path.join(drops, name)) as handle:
                for line in re.findall(r"^ExecCondition=(.*)$", handle.read(), re.M):
                    ran = ran and subprocess.run(shlex.split(line)).returncode == 0
    put("active", ran)
if verb == "stop":
    put("active", False)
"""
SWANCTL = """#!/usr/bin/env python3
import sys
if sys.argv[1] == "--list-conns":
    print("ikev2-seg: IKEv2, no reauthentication")
"""
# The package as Debian installs it: its directories, then the unit enabled and started.
APT = """#!/usr/bin/python
import os, subprocess
from ansible.module_utils.basic import AnsibleModule
module = AnsibleModule(supports_check_mode=True, argument_spec={
    "name": {"type": "list"}, "state": {"type": "str"}, "update_cache": {"type": "bool"}})
installed = os.path.isdir("/etc/swanctl")
if not installed and not module.check_mode:
    for name in ("x509", "x509ca", "x509crl", "private", "conf.d"):
        os.makedirs("/etc/swanctl/" + name)
    for verb in ("enable", "start"):
        subprocess.run(["/usr/bin/systemctl", verb, "strongswan"], check=True)
module.exit_json(changed=not installed)
"""
SYSTEMD = """#!/usr/bin/python
import subprocess
from ansible.module_utils.basic import AnsibleModule
module = AnsibleModule(supports_check_mode=True, argument_spec={
    "name": {"type": "str"}, "enabled": {"type": "bool"}, "state": {"type": "str"},
    "daemon_reload": {"type": "bool"}})
name = (module.params["name"] or "").removesuffix(".service")
def ctl(*args):
    return subprocess.run(["/usr/bin/systemctl", *args], capture_output=True).returncode
changed = False
wanted = module.params["enabled"]
if wanted is not None and (ctl("is-enabled", name) == 0) != wanted:
    changed = True
    module.check_mode or ctl("enable" if wanted else "disable", name)
state = module.params["state"]
verb = {"started": "start", "stopped": "stop", "restarted": "restart",
        "reloaded": "reload"}.get(state)
if verb and not (verb == "start" and ctl("is-active", name) == 0):
    changed = True
    module.check_mode or ctl(verb, name)
module.exit_json(changed=changed)
"""


class Pki:
    """A throwaway VPN CA, the online signer under it and the lists it signs."""

    def __init__(self, directory: Path):
        self.directory = directory
        self.root_key, self.signer_key, self.tls_key = (
            ec.generate_private_key(ec.SECP256R1()) for _ in range(3))
        self.root = self._cert("vpn root", self.root_key, None, self.root_key, ca=True)
        self.signer = self._cert("vpn signer", self.signer_key, self.root, self.root_key, ca=True)
        self.tls = self._cert("signer", self.tls_key, self.root, self.root_key,
                              names=[x509.DNSName("localhost")])

    def _cert(self, name, key, issuer, issuer_key, ca=False, names=()):
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        built = (x509.CertificateBuilder().subject_name(subject)
                 .issuer_name(issuer.subject if issuer else subject).public_key(key.public_key())
                 .serial_number(x509.random_serial_number()).not_valid_before(NOW - DAY)
                 .not_valid_after(NOW + 30 * DAY)
                 .add_extension(x509.BasicConstraints(ca=ca, path_length=None), True)
                 .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
                 .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                     issuer_key.public_key()), False))
        if ca:
            built = built.add_extension(x509.KeyUsage(
                False, False, False, False, False, True, True, False, False), True)
        if names:
            built = built.add_extension(x509.SubjectAlternativeName(list(names)), False)
            built = built.add_extension(
                x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
        return built.sign(issuer_key, hashes.SHA256())

    def crl(self, until=NOW + DAY, key=None) -> str:
        key = key or self.signer_key
        built = (x509.CertificateRevocationListBuilder().issuer_name(self.signer.subject)
                 .last_update(until - 2 * DAY).next_update(until)
                 .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                     self.signer_key.public_key()), False))
        return built.sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode()

    def write(self, name: str, text: str) -> str:
        (self.directory / name).write_text(text)
        return str(self.directory / name)


def _pem(certificate) -> str:
    return certificate.public_bytes(serialization.Encoding.PEM).decode()


def _port() -> int:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        return free.getsockname()[1]


def _inputs(pki: Pki, url: str, kit: Path) -> dict:
    return {
        **yaml.safe_load((ROLE / "defaults/main.yml").read_text()),
        **yaml.safe_load((ROLE / "vars/main.yml").read_text()),
        "ikev2_responder_server_id": "vpn.example.org",
        "ikev2_responder_connections": [{"name": "seg", "identity": "*@seg.vpn.example.org",
                                         "pool": "192.0.2.0/27", "ranges": ["192.0.2.2-192.0.2.30"],
                                         "dns": [], "domains": [], "local_ts": []}],
        "ikev2_responder_addresses": [{"segment": "seg", "interface": "ipsec0",
                                       "address": "192.0.2.1"}],
        "ikev2_responder_authorities": [{"name": "fundament-vpn-ca", "pem": _pem(pki.root)},
                                        {"name": "fundament-vpn-signer", "pem": _pem(pki.signer)}],
        "ikev2_responder_crl": {"url": url, "root": _pem(pki.root), "signer": _pem(pki.signer)},
        "ikev2_responder_kit_prefix": str(kit),
        "ikev2_responder_timeout": 5,
    }


def _cannot_run() -> str | None:
    """Why the role cannot run in namespaces here, or None."""
    for tool in ("unshare", "ip", "mount", "openssl"):
        if shutil.which(tool) is None:
            return f"no {tool} on PATH"
    if not (BIN / "ansible-playbook").exists():
        return "no ansible-playbook beside the interpreter"
    probe = subprocess.run(
        ["unshare", "--user", "--map-root-user", "--net", "--mount", "sh", "-c",
         "mount -t tmpfs tmpfs /mnt && mkdir /mnt/u /mnt/w && mount -t overlay overlay -o "
         "lowerdir=/etc,upperdir=/mnt/u,workdir=/mnt/w,userxattr /etc"], capture_output=True)
    return None if probe.returncode == 0 else "no user namespace that may overlay /etc"


def _run_role(tmp_path: Path, pki: Pki, inputs: dict, signer: dict) -> dict:
    """The role as it is under ansible-playbook on an empty host in namespaces, apt, systemd
    and swanctl taken from stand-ins; `signer` is what the scenario with a signer serves."""
    role = tmp_path / "roles/responder"
    shutil.copytree(ROLE, role)
    for tasks in (role / "tasks").glob("*.yml"):
        tasks.write_text(tasks.read_text()
                         .replace("ansible.builtin.apt:", "stand_in.host.apt:")
                         .replace("ansible.builtin.systemd:", "stand_in.host.systemd:"))
    modules = tmp_path / "collections/ansible_collections/stand_in/host/plugins/modules"
    modules.mkdir(parents=True)
    (modules / "apt.py").write_text(APT)
    (modules / "systemd.py").write_text(SYSTEMD)
    play = tmp_path / "play.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "vars": {**inputs, "ansible_python_interpreter": sys.executable},
        "tasks": [{"ansible.builtin.include_role": {"name": "responder"}}]}]))

    plan = {"playbook": str(play), "ansible_playbook": str(BIN / "ansible-playbook"),
            # root's PATH, which holds sysctl and swanctl.
            "env": {"HOME": str(tmp_path / "home"), "ANSIBLE_NOCOLOR": "1",
                    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                    "ANSIBLE_ROLES_PATH": str(tmp_path / "roles"),
                    "ANSIBLE_COLLECTIONS_PATH": str(tmp_path / "collections"),
                    "ANSIBLE_LOCAL_TEMP": str(tmp_path / "ansible")},
            "systemctl": stand_in(tmp_path / "bin/systemctl", SYSTEMCTL),
            "swanctl": stand_in(tmp_path / "bin/swanctl", SWANCTL), **signer}
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    run = subprocess.run(["unshare", "--user", "--map-root-user", "--net", "--mount",
                          sys.executable, "-I", str(INSIDE), str(tmp_path / "plan.json")],
                         capture_output=True, text=True, timeout=300)
    assert run.returncode == 0, run.stdout + run.stderr
    return json.loads(run.stdout.splitlines()[-1])


@pytest.mark.skipif(_cannot_run() is not None, reason=_cannot_run() or "")
def test_a_gateway_hosts_responder_starts_first_at_a_converge_never_by_the_timer(tmp_path):
    """The order of a site's first run: the role's tasks, check run and real run, on an empty
    host while nothing answers at the signer's URL; then the signer serves, and the command of
    the installed timer places the list and starts nothing, so public SSH stays open for what
    is still to be signed; the next converge starts the responder, and from then on the timer
    brings a stopped one back. apt, systemd and swanctl are stand-ins; files, templates, the
    host program, openssl and the TLS fetch are real. Needs user namespaces that may overlay
    /etc; skipped where it cannot."""
    pki = Pki(tmp_path)
    port = _port()
    kit = tmp_path / "kit"
    (kit / "current/venv/bin").mkdir(parents=True)
    (kit / "current/venv/bin/fundament-ikev2-crl").symlink_to(BIN / "fundament-ikev2-crl")
    result = _run_role(tmp_path, pki, _inputs(pki, f"https://localhost:{port}/1.0/crl?pem", kit),
                       {"port": port, "crl": pki.write("served.crl", pki.crl()),
                        "tls_cert": pki.write("tls.pem", _pem(pki.tls)),
                        "tls_key": pki.write("tls.key", pki.tls_key.private_bytes(
                            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode())})
    check, first, timer, second, back = (
        result[k] for k in ("check", "first", "timer", "second", "back"))
    assert check["rc"] == 0, check["output"]
    assert "admits nobody" in check["output"].split('"msg": "check mode: the real run fetches')[1]
    assert first["rc"] == 0, first["output"]
    said = "The responder is installed and admits nobody"
    assert said in first["output"] and "converge the signer" in first["output"]
    assert not first["running"] and not first["list"]
    assert not first["strongswan_enabled"] and first["timer"]
    # The signer serves: the timer's own command places the list; the responder stays down.
    assert timer["rc"] == 0, timer["output"]
    assert timer["list"] and not timer["running"] and not timer["strongswan_enabled"]
    assert second["rc"] == 0, second["output"]
    assert said not in second["output"]
    assert second["running"] and second["strongswan_enabled"]
    assert back["rc"] == 0 and back["running"], back["output"]


def test_a_responder_without_a_current_revocation_list_admits_nobody(tmp_path):
    """strongSwan admits a certificate while it holds no list, so without a current one the unit
    does not start and a running one is stopped: no list, a list the daemon would ignore, a
    lapsed one. openssl is real; systemd is the stand-in. What the daemon then does with a list
    that lapses while it runs is its policy `ifuri`, measured on strongSwan 6.0.1, not here."""
    pki = Pki(tmp_path)
    systemctl = stand_in(tmp_path / "systemctl", SYSTEMCTL)
    held = tmp_path / "held.crl"
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "url": f"https://localhost:{_port()}/1.0/crl?pem",  # nothing answers there
        "root": pki.write("root.pem", _pem(pki.root)),
        "signer": pki.write("signer.pem", _pem(pki.signer)),
        "crl": str(held), "systemctl": systemctl, "openssl": shutil.which("openssl"),
        "swanctl": stand_in(tmp_path / "swanctl", SWANCTL), "timeout": 5,
        "loaded": str(tmp_path / "loaded"), "lock": str(tmp_path / "lock")}))

    def ctl(*args: str) -> str:
        return subprocess.run([systemctl, *args], capture_output=True, text=True).stdout.strip()

    def program(command: str) -> int:
        return ikev2_crl.main(["--settings", str(settings), command])

    other = ec.generate_private_key(ec.SECP256R1())
    ctl("enable", "strongswan")
    for case, text in (("none", None), ("lapsed", pki.crl(until=NOW - DAY / 24)),
                       ("another key's", pki.crl(key=other)), ("no list", "not a CRL\n")):
        held.unlink(missing_ok=True)
        if text:
            held.write_text(text)
        assert program("gate") == 1, case
        ctl("start", "strongswan")  # running, as before the list lapsed
        program("refresh")
        assert ctl("is-active", "strongswan") == "inactive", case

    held.write_text(pki.crl())
    assert program("gate") == 0
    program("refresh")
    assert ctl("is-active", "strongswan") == "active"

    # The gate holds a start the program did not ask for, and no connection takes a client
    # past a lapsed list.
    inputs = _inputs(pki, "https://signer.example.org/1.0/crl?pem", Path("/opt/kit"))
    render = jinja2.Environment(trim_blocks=True, undefined=jinja2.StrictUndefined)
    drop = render.from_string((ROLE / "templates/strongswan-crl.conf.j2").read_text()).render(
        **inputs)
    assert "ExecCondition=/usr/local/sbin/fundament-ikev2-crl gate" in drop
    conf = render.from_string((ROLE / "templates/swanctl.conf.j2").read_text()).render(**inputs)
    assert "revocation = ifuri" in conf and "revocation = relaxed" not in conf


def test_a_check_run_of_the_responder_is_green_where_the_real_run_passes(tmp_path, monkeypatch):
    """A signer renewed since the host's last converge serves a list under its new certificate;
    the real run places that certificate first and passes. The check run does not place it, so
    it judges the list by the certificate it is handed (`--signer -`, the one the real run
    places) and ends green; a real run takes no such override and still refuses a list the
    held certificate does not match. openssl is real; the fetch is the list's source."""
    old, new = Pki(tmp_path / "old"), Pki(tmp_path)
    (tmp_path / "old").mkdir(exist_ok=True)
    served = new.crl()
    monkeypatch.setattr(ikev2_crl, "fetch_crl", lambda url, root: (served, ""))
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "url": "https://signer.example.org/1.0/crl?pem",
        "root": new.write("root.pem", _pem(new.root)),
        "signer": old.write("signer.pem", _pem(old.signer)),  # the host holds the old one
        "crl": str(tmp_path / "held.crl"), "systemctl": stand_in(tmp_path / "systemctl", SYSTEMCTL),
        "openssl": shutil.which("openssl"), "swanctl": stand_in(tmp_path / "swanctl", SWANCTL),
        "timeout": 5, "loaded": str(tmp_path / "loaded"), "lock": str(tmp_path / "lock")}))

    def refresh(*args: str, stdin: str = "") -> int:
        monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
        return ikev2_crl.main(["--settings", str(settings), "refresh", *args])

    assert refresh("--mode", "check") == 1  # the held certificate is not the list's authority
    assert refresh("--mode", "check", "--signer", "-", stdin=_pem(new.signer)) == 0
    with pytest.raises(SystemExit):
        refresh("--signer", "-", stdin=_pem(new.signer))  # a real run judges by the host's own
    assert not (tmp_path / "held.crl").exists()
