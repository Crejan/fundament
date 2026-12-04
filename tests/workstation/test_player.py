"""p-layer's role: the settings of the root daemon and of the service it renders against the
keys of the approval tools' examples, and the binding (doc/model/approvals.md)."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import tomllib
from datetime import datetime
from pathlib import Path

import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from fundament_model import load_site
from fundament_model.approvals import approval_view
from fundament_model.bindings import Refusal
from fundament_model.profile_table import bound_values

ROOT = Path(__file__).resolve().parents[2]
ROLE = (ROOT / "collections" / "ansible_collections" / "fundament" / "workstation" / "roles"
        / "player")
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
PREFIX = "fundament.workstation.player."
SHA = "0" * 64
CA = "site/ca/approvals"

# The keys of the tools' example daemon settings (crates/p-layer/contrib/p-layer.toml), written
# here rather than vendored, and `user_group` as the tools settled it; the role writes these.
EXAMPLE_KEYS = {"socket", "sample_interval", "user_group"}
# The change socket's keys (the same example at 44a747e): both or neither; the reader refuses an
# unknown key, and the daemon an account or group the host lacks.
CHANGE_KEYS = {"change_socket_account": "player-svc", "change_socket_group": "player-change"}
# The members of the tools' example service settings (crates/p-layer/contrib/player.json at
# 06cd3b1), written here rather than vendored; the reader refuses an unknown member. url and
# host_cert are both or neither: with them the service enters itself in the broker's list.
SERVICE = {"host", "service_key", "used_dir", "listen", "tls_cert", "tls_key", "max_waiting",
           "broker", "daemon_socket", "host_key"}
ENTRY = {"url", "host_cert"}
# The service's keys line before url and host_cert, as `player keys` builds it at the tools
# commit d387f0b.
SERVICE_KEYS_LINE = ("keys: player /etc/player.json host service_key used_dir listen tls_cert "
                     "tls_key max_waiting broker broker.address broker.server_name "
                     "broker.tls_root broker.site_ca daemon_socket host_key\n")
BROKER = {"address", "server_name", "tls_root", "site_ca"}
# A BUILD-INFO's head, and the daemon's keys line `player keys` printed at the tools commit
# cdf9039 (their install document, section 4).
BUILD_INFO = "commit 0000\nbinary: player (package p-layer, features: service)\n"
KEYS_LINE = ("keys: player /etc/p-layer.toml socket listen admin_group user_group sample_interval "
             "debug_wrapper debug_wrapper.id debug_wrapper.command change_socket_account "
             "change_socket_group\n")


def _public() -> str:
    """A throwaway key's public line; the private half never leaves memory."""
    return ed25519.Ed25519PrivateKey.generate().public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()


def _site(tmp_path: Path, release: bool = True, ca: bool = True) -> Path:
    """The local fixture site with a broker on jump and the service for agents on quorum."""
    site = tmp_path / "example-two"
    shutil.copytree(SITES / "example-two", site)
    services = yaml.safe_load((site / "services.yml").read_text())
    player: dict = {"groups": ["team"]}
    if release:
        player["release"] = {"url": "https://releases.example.net/tools.tar.gz", "sha256": SHA}
    services["approvals"] = {"type": "approval-broker", "provided_by": {"host": "jump"},
                             "params": {"release": {"path": "/srv/tools.tar.gz", "sha256": SHA}}}
    services["agents"] = {"type": "player", "provided_by": {"host": "quorum"}, "params": player}
    (site / "services.yml").write_text(yaml.safe_dump(services, sort_keys=False))
    if ca:
        half = site / "public" / f"{CA}.pub"
        half.parent.mkdir(parents=True, exist_ok=True)
        half.write_text(_public() + "\n")
    return site


def _bound(site_dir: Path) -> dict:
    values, problems = bound_values(load_site(site_dir), "quorum")
    assert problems == []
    return {k.removeprefix(PREFIX): p.value for k, p in values.items() if k.startswith(PREFIX)}


def _load(rel: str):
    from ansible.parsing.dataloader import DataLoader

    return DataLoader().load_from_file(str(ROLE / rel), trusted_as_template=True)


def _variables(bound: dict, change_socket: bool = False, **extra) -> dict:
    return {**_load("defaults/main.yml"), **_load("vars/main.yml"), **bound,
            "player_change_socket_bound": change_socket, **extra}


def _templar(variables: dict):
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    return Templar(loader=DataLoader(), variables=variables)


def _render(name: str, bound: dict, change_socket: bool = False, **extra) -> str:
    from ansible.template import trust_as_template

    return _templar(_variables(bound, change_socket, **extra)).template(
        trust_as_template((ROLE / "templates" / name).read_text()))


def _keys_check(bound: dict, build_info: str, change_socket: bool = False,
                tasks: str = "tasks/settings.yml", **extra) -> str | None:
    """The release check of tasks/keys.yml as `tasks` imports it (settings.yml for
    /etc/p-layer.toml, service.yml for /etc/player.json): None where it holds, else its
    message."""
    imported = next(t for t in _load(tasks)
                    if t.get("ansible.builtin.import_tasks") == "keys.yml")
    check = _load("tasks/keys.yml")[0]
    content = base64.b64encode(build_info.encode()).decode()
    variables = _variables(bound, change_socket, player_build_info={"content": content},
                           **extra)
    for name, value in [*imported["vars"].items(), *check["vars"].items()]:
        variables[name] = _templar(variables).template(value)
    assertion = check["ansible.builtin.assert"]
    if _templar(variables).evaluate_conditional(assertion["that"]):
        return None
    return _templar(variables).template(assertion["fail_msg"])


def test_the_settings_the_role_renders_carry_exactly_the_keys_of_the_tools_examples(tmp_path):
    bound = _bound(_site(tmp_path))
    settings = tomllib.loads(_render("p-layer.toml.j2", bound))
    assert set(settings) == EXAMPLE_KEYS
    assert settings == {"socket": "/run/p-layer/p-layer.sock", "sample_interval": "1s",
                        "user_group": "ent-thread-scheduling-use"}
    # Until the service half has made the account and the group the keys are absent, so a fresh
    # host's daemon starts on the first run.
    bound_socket = tomllib.loads(_render("p-layer.toml.j2", bound, change_socket=True))
    assert bound_socket == {**settings, **CHANGE_KEYS}
    service = json.loads(_render("player.json.j2", bound))
    assert set(service) == SERVICE and set(service["broker"]) == BROKER
    assert type(service["max_waiting"]) is int
    assert service["listen"] == "0.0.0.0:8444"
    assert service["broker"]["address"] == f"{service['broker']['server_name']}:8443"


def test_the_daemon_settings_carry_only_keys_the_release_states_it_accepts(tmp_path):
    bound = _bound(_site(tmp_path))
    assert _keys_check(bound, BUILD_INFO + KEYS_LINE, change_socket=True) is None
    # A key the line lacks is refused, naming the file and the key.
    message = _keys_check(bound, BUILD_INFO + KEYS_LINE.replace(" user_group", ""))
    assert message.startswith("/etc/p-layer.toml: the release's player does not accept "
                              "user_group, which the role writes there;")
    # A release without the line is refused whatever the role writes, naming the file and the
    # floor; an empty user_group is left out of the file.
    unset = {**bound, "player_user_group": ""}
    assert set(tomllib.loads(_render("p-layer.toml.j2", unset))) == {"socket", "sample_interval"}
    assert _keys_check(unset, BUILD_INFO) == (
        "A release built from the tools commit cdf9039 or later states the keys it accepts; "
        "this one states none for /etc/p-layer.toml.")


def _entry(bound: dict, cert: dict, live: dict) -> tuple[bool, str]:
    """The decision of tasks/service.yml whether the settings carry url and host_cert, on what
    ssh-keygen said of the certificate and of the live key."""
    task = next(t for t in _load("tasks/service.yml")
                if t.get("name") == "Note whether the service enters itself in the broker's list")
    now = datetime.now()
    variables = _variables(bound, player_host_cert_said=cert, player_host_key_print=live,
                           ansible_facts={
                               "date_time": {"date": now.strftime("%Y-%m-%d"),
                                             "time": now.strftime("%H:%M:%S")}})
    for name, value in task["vars"].items():
        variables[name] = _templar(variables).template(value)
    said = {k: _templar(variables).template(v) for k, v in task["ansible.builtin.set_fact"].items()}
    entry = said["player_service_entry"]
    return (entry if isinstance(entry, bool) else entry.strip() == "True",
            said["player_service_entry_why"].strip())


def _keygen(*argv: str) -> dict:
    done = subprocess.run(["ssh-keygen", *argv], capture_output=True, text=True, check=False)
    return {"rc": done.returncode, "stdout": done.stdout}


def test_url_and_host_cert_are_written_both_or_neither(tmp_path):
    bound = _bound(_site(tmp_path))
    assert bound["player_url"].startswith("https://") and bound["player_url"].endswith(":8444/mcp")
    entered = json.loads(_render("player.json.j2", bound, player_service_entry=True))
    assert set(entered) == SERVICE | ENTRY and set(entered["broker"]) == BROKER
    assert (entered["url"], entered["host_cert"]) == (
        bound["player_url"], "/etc/ssh/ssh_host_ed25519_key-cert.pub")
    assert set(json.loads(_render("player.json.j2", bound))) == SERVICE
    # The release's keys line must list both, else nothing of the file is written; the message
    # names the floor.
    entry_line = SERVICE_KEYS_LINE.replace(" host_key\n", " host_key url host_cert\n")
    assert _keys_check(bound, BUILD_INFO + entry_line, tasks="tasks/service.yml",
                       player_service_entry=True) is None
    message = _keys_check(bound, BUILD_INFO + SERVICE_KEYS_LINE, tasks="tasks/service.yml",
                          player_service_entry=True)
    assert message.startswith("/etc/player.json: the release's player does not accept url, "
                              "host_cert") and "06cd3b1 or later" in message


def test_only_a_certificate_of_the_live_host_key_valid_now_enters_the_service(tmp_path):
    """A certificate player service check refuses would fail the handlers before phase harden
    renews it, so the host would never converge again: such a one leaves both members out."""
    for name in ("ca", "host", "other"):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "", "-f",
                        str(tmp_path / name)], check=True)

    def certified(key: str, valid: str) -> Path:
        subprocess.run(["ssh-keygen", "-q", "-s", str(tmp_path / "ca"), "-I", "quorum", "-h",
                        "-n", "quorum", "-V", valid, str(tmp_path / f"{key}.pub")], check=True)
        return tmp_path / f"{key}-cert.pub"

    live = _keygen("-l", "-E", "sha256", "-f", str(tmp_path / "host.pub"))
    bound = _bound(_site(tmp_path / "site"))
    assert _entry(bound, _keygen("-L", "-f", str(certified("host", "-1d:+1d"))), live) == (
        True, "")
    other = _keygen("-L", "-f", str(certified("other", "-1d:+1d")))
    assert _entry(bound, other, live)[1].endswith("certifies another key than "
                                                    "/etc/ssh/ssh_host_ed25519_key.pub")
    lapsed = _keygen("-L", "-f", str(certified("host", "-3d:-1d")))
    assert _entry(bound, lapsed, live)[1].endswith("is not valid now")
    missing = _keygen("-L", "-f", str(tmp_path / "none-cert.pub"))
    assert _entry(bound, missing, live)[1].endswith("is not there or ssh-keygen cannot read it")
    assert _entry({**bound, "player_url": ""}, {}, {}) == (False, "")


def test_a_dry_run_skips_a_file_for_its_own_new_directory_alone(tmp_path):
    """The service's directory exists and only the drop-in's is new (it came with the TLS
    credential): the dry run still shows the settings it can compare and announces no
    install."""
    tasks = {t.get("name"): t for t in _load("tasks/service.yml")}
    variables = _variables(_bound(_site(tmp_path)), ansible_check_mode=True)
    dirs = _templar(variables).template(variables["player_service_dirs"])
    variables["player_service_dirs_held"] = {"results": [
        {"item": d, "stat": {"exists": not d["path"].endswith(".service.d")}} for d in dirs]}
    noted = tasks["Note the service's directories a dry run cannot write into"]
    variables["player_service_dirs_new"] = _templar(variables).template(
        noted["ansible.builtin.set_fact"]["player_service_dirs_new"])

    def runs(name: str) -> bool:
        return _templar(variables).evaluate_conditional(tasks[name]["when"])

    assert runs("Write the approvals CA's public half")
    assert runs("Write the settings the check reads")
    assert not runs("Hand the service the host's TLS key as a credential")
    said = tasks["Say what the dry run cannot show in the new directories"]
    assert runs(said["name"])
    message = _templar(variables).template(said["ansible.builtin.debug"]["msg"])
    assert message.startswith("check mode: /etc/systemd/system/p-layer-agents.service.d not there")
    assert "tls.conf" in message and "/etc/player:" not in message


def test_the_service_host_is_the_name_the_broker_site_file_lists(tmp_path):
    site_dir = _site(tmp_path)
    bound = _bound(site_dir)
    assert [h["name"] for h in approval_view(load_site(site_dir))["hosts"]] == [
        bound["player_host"]]


def test_the_player_binding_refuses_what_is_not_committed(tmp_path):
    assert _bound(_site(tmp_path))["player_release"]["sha256"] == SHA
    site = load_site(_site(tmp_path / "unstated", release=False))
    release = bound_values(site, "quorum")[0][f"{PREFIX}player_release"].value
    assert isinstance(release, Refusal) and release.why in site.findings
    assert sum("leaves out param release" in f and "quorum" in f for f in site.findings) == 1
    # Without the approvals CA's half and the host key's half the host does not converge; the
    # host key's refusal is the load's finding, naming the init, one line.
    site_dir = _site(tmp_path / "halves", ca=False)
    (site_dir / "public" / "host" / "quorum" / "ssh-host-key.pub").unlink()
    site = load_site(site_dir)
    values = bound_values(site, "quorum")[0]
    ca = values[f"{PREFIX}player_ca_public"].value
    key = values[f"{PREFIX}player_host_key_public"].value
    assert isinstance(ca, Refusal) and f"public/{CA}.pub is missing" in ca.why
    assert isinstance(key, Refusal) and "init host/quorum/ssh-host-key" in key.why
    assert sum("init host/quorum/ssh-host-key" in f for f in site.findings) == 1
    assert key.why in site.findings


def test_the_service_takes_the_key_host_tls_makes_as_a_systemd_credential(tmp_path):
    """The service listens with host_tls's pair and verifies the broker by its root: the key is
    the unit's credential copy, the check's differs in that path alone, and the check's
    literal argv hands the same credential."""
    variables = _variables(_bound(_site(tmp_path)))
    service = json.loads(_render("player.json.j2", _bound(_site(tmp_path / "a"))))
    assert service["tls_key"] == "/run/credentials/p-layer-agents.service/tls.key"
    assert (service["tls_cert"], service["broker"]["tls_root"]) == (
        "/etc/fundament/tls/host.pem", "/etc/fundament/tls/ca.pem")
    check = json.loads(_render("player.json.j2", {
        **_bound(_site(tmp_path / "b")),
        "player_credentials": f"/run/credentials/{variables['player_check_unit']}"}))
    assert check == {**service, "tls_key": "/run/credentials/player-check.service/tls.key"}
    handler = next(h for h in _load("handlers/main.yml")
                   if h["name"] == "player: check the service's files as its account")
    argv = [str(a) for a in handler["ansible.builtin.command"]["argv"]]
    assert f"--unit={variables['player_check_unit']}" in argv
    assert f"--property=LoadCredential={variables['player_credential']}:" \
           f"{variables['player_tls_source']}" in argv
    assert argv[-1] == "/etc/player/check.json"


def test_a_new_pair_reaches_the_service_behind_its_check():
    """Where the pair on disk is newer than the unit's copy of the key, made at its start, the
    role notifies the service's chain, whose first handler is the check; host_tls restarts the
    unit from its renewal hook alone (tests/model/test_model_approvals.py)."""
    task = next(t for t in _load("tasks/service.yml") if t.get("name")
                == "Restart a service that holds an older TLS pair through the handlers")
    chain = [h for h in _load("handlers/main.yml") if h["listen"] == task["notify"]]
    assert chain[0]["name"] == "player: check the service's files as its account"

    def stat(mtime: float | None) -> dict:
        return {"stat": {"exists": False} if mtime is None else {"exists": True, "mtime": mtime}}

    def notified(pair: list[float | None], copy: float | None) -> bool:
        templar = _templar({"player_tls_on_disk": {"results": [stat(m) for m in pair]},
                            "player_tls_copy": stat(copy)})
        return all(templar.evaluate_conditional(when) for when in task["when"])

    assert notified([10.0, 10.0, 30.0], 20.0)  # a pair written since the unit's start
    assert not notified([None, 10.0, 20.0], 30.0)  # the unit started on the pair on disk
    assert not notified([10.0, 10.0, 30.0], None)  # not running: another task starts it


def test_the_public_half_lies_beside_every_service_host_key_the_roles_lay():
    linux = ROLE.parents[2] / "linux" / "roles" / "ssh_host_key"
    key = yaml.safe_load((linux / "vars/main.yml").read_text())["ssh_host_key_path"]
    tasks = yaml.safe_load((linux / "tasks/main.yml").read_text())
    half = next(t for t in tasks if t.get("name") == "Write its public half")
    assert half["ansible.builtin.template"] == {
        "src": "host-key.pub.j2", "dest": f"{key}.pub", "owner": "root", "group": "root",
        "mode": "0644"}
    # setup --if-due reads <host_key>.pub, so the service must name the key the role lays
    assert yaml.safe_load((ROLE / "vars/main.yml").read_text())["player_service_host_key"] == key
