"""p-layer's role: the settings of the root daemon and of the service it renders against the
keys of the approval tools' examples, and the binding (doc/model/approvals.md)."""

from __future__ import annotations

import base64
import json
import shutil
import tomllib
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
# ab530d0), written here rather than vendored; the reader refuses an unknown member.
SERVICE = {"host", "service_key", "used_dir", "listen", "tls_cert", "tls_key", "max_waiting",
           "broker", "daemon_socket", "host_key"}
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


def _render(name: str, bound: dict, change_socket: bool = False) -> str:
    from ansible.template import trust_as_template

    return _templar(_variables(bound, change_socket)).template(
        trust_as_template((ROLE / "templates" / name).read_text()))


def _keys_check(bound: dict, build_info: str, change_socket: bool = False) -> str | None:
    """The release check of tasks/keys.yml as settings.yml imports it for /etc/p-layer.toml:
    None where it holds, else its message."""
    imported = next(t for t in _load("tasks/settings.yml") if "import_tasks" in str(t))
    check = _load("tasks/keys.yml")[0]
    content = base64.b64encode(build_info.encode()).decode()
    variables = _variables(bound, change_socket, player_build_info={"content": content})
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
                        "user_group": "ent-rt-tuning"}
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
