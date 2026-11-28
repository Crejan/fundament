"""A read-only pull account gets a local forward to a hop's guest and nothing beyond it.

sshd applies the first instance of a keyword among the Match blocks that hold
(sshd_config(5)), so pull_source's drop-in must sort before ssh_server's hardening, whose
forwarding-open block would hand remote forwards out; and a key option after `restrict`
re-enables only what it names (sshd(8)), so `port-forwarding` must follow it.
"""

import datetime
import pathlib

import jinja2
import yaml

ROLES = pathlib.Path(__file__).resolve().parents[2] / "collections/ansible_collections/fundament"
PULL = ROLES / "observability/roles/pull_source"
KEY = "ssh-ed25519 AAAAexampleinventedkey scanner@example.org"


def render(name: str, **inputs) -> str:
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(PULL / "templates")),
                             trim_blocks=True, undefined=jinja2.StrictUndefined,
                             keep_trailing_newline=True)
    env.globals["now"] = lambda utc=False, fmt="%Y-%m-%d": datetime.datetime.now(
        datetime.UTC).strftime(fmt)
    defaults = yaml.safe_load((PULL / "defaults/main.yml").read_text())
    return env.get_template(name).render(**{**defaults, **inputs})


def _dest(role: pathlib.Path, src: str) -> str:
    tasks = yaml.safe_load((role / "tasks/main.yml").read_text())
    return next(t["ansible.builtin.template"]["dest"] for t in tasks
                if t.get("ansible.builtin.template", {}).get("src") == src)


def test_a_pull_account_gets_a_local_forward_and_nothing_beyond_it():
    accounts = {"inventory-pull": {"dir": "/var/lib/inv", "key": KEY, "from": "192.0.2.1/32",
                                   "expiry_days": 365, "forward": ["198.51.100.10:22"]},
                "log-pull": {"dir": "/var/log/remote", "key": KEY, "from": "192.0.2.2/32",
                             "expiry_days": 365, "forward": []}}
    dropin = _dest(PULL, "sshd_pull_source.conf.j2")
    hardening = _dest(ROLES / "linux/roles/ssh_server", "sshd_hardening.conf.j2")
    assert pathlib.Path(dropin).parent == pathlib.Path(hardening).parent
    assert pathlib.Path(dropin).name < pathlib.Path(hardening).name
    lines = [line.strip() for line in render("sshd_pull_source.conf.j2",
                                             pull_source_accounts=accounts).splitlines()
             if line.strip() and not line.startswith("#")]
    assert lines == ["Match User inventory-pull,log-pull", "AllowTcpForwarding local",
                     "AllowStreamLocalForwarding no", "PermitTunnel no", "GatewayPorts no"]
    hop = render("authorized_keys.j2", item={"key": "inventory-pull",
                                             "value": accounts["inventory-pull"]})
    assert hop.index(",port-forwarding,") > hop.index(",restrict,")
    assert ',permitopen="198.51.100.10:22",' in hop
    plain = render("authorized_keys.j2", item={"key": "log-pull", "value": accounts["log-pull"]})
    assert "port-forwarding" not in plain and "permitopen" not in plain
