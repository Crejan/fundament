"""The receiving account's key file names the caller key and the forced command."""

import datetime
import pathlib

import jinja2
import yaml

ROLE = (pathlib.Path(__file__).resolve().parents[2]
        / "collections/ansible_collections/fundament/edge/roles/cert_receive")
KEY = "ssh-ed25519 AAAAexampleinventedkey issuer@example.org"


def render(**inputs):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ROLE / "templates")),
                             trim_blocks=True, undefined=jinja2.StrictUndefined,
                             keep_trailing_newline=True)
    # Ansible's `now`, the one global the template uses.
    env.globals["now"] = lambda utc=False, fmt="%Y-%m-%d": datetime.datetime.now(
        datetime.UTC).strftime(fmt)
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    return env.get_template("authorized_keys.j2").render(**{**defaults, **inputs})


def test_receiving_account_key_file_names_caller_key_and_forced_command():
    text = render(cert_receive_key=KEY, cert_receive_from="192.0.2.10,2001:db8::10")
    lines = text.splitlines()
    assert len(lines) == 1
    line = lines[0]
    forced = "/usr/bin/sudo -n /usr/local/sbin/fundament-cert-receive"
    assert line.startswith(f'command="{forced}",restrict,')
    assert 'from="192.0.2.10,2001:db8::10"' in line
    assert 'expiry-time="' in line
    assert line.endswith(" " + KEY)


def test_missing_caller_key_writes_no_key_line():
    assert render().strip() == ""
