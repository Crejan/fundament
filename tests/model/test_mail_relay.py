"""a_relay_login_is_never_sent_without_tls: the load refuses a relay row with a login and no TLS,
and where the row has a login over TLS, what the alert manager and the chat server render demands
TLS."""

from __future__ import annotations

import json
import re
from pathlib import Path

import jinja2
import pytest
import yaml

from fundament_model import ModelError
from fundament_model.bindings import bind_alertmanager, bind_zulip

COLLECTIONS = Path(__file__).resolve().parents[2] / "collections/ansible_collections/fundament"
ALERTMANAGER = COLLECTIONS / "observability/roles/alertmanager"
ZULIP = COLLECTIONS / "edge/roles/zulip"
OPEN = "mail-relay: {type: smtp-relay, host: mail.example.org, port: 25, tls: none}"
LOGIN = ("mail-relay: {type: smtp-relay, host: mail.example.org, port: 587, tls: starttls, "
         "user: relay@example.org}")
CHAT = ("chat:\n  type: zulip\n  provided_by: {host: spoke1}\n  segments: [remote]\n  publish:\n"
        "    - {names: [chat], via: self, endpoint: https, auth: none, listen: remote}\n"
        "alerts:\n  type: alerting\n  provided_by: {host: spoke1}\n  segments: [remote]\n")


def _role_values(role: Path, bound: dict) -> dict:
    return {**yaml.safe_load((role / "defaults/main.yml").read_text()), **bound}


def _alertmanager_global(site) -> dict:
    values = _role_values(ALERTMANAGER, bind_alertmanager(site, "spoke1"))
    values["alertmanager_mail"] = True
    values["alertmanager_chat"] = values["alertmanager_issues"] = False
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ALERTMANAGER / "templates")),
                             trim_blocks=True, undefined=jinja2.StrictUndefined)
    env.filters["to_json"] = json.dumps
    return yaml.safe_load(env.get_template("alertmanager.yml.j2").render(**values))["global"]


def _zulip_tls_lines(site) -> dict[str, bool]:
    from ansible.module_utils.parsing.convert_bool import boolean
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    values = _role_values(ZULIP, bind_zulip(site, "spoke1"))
    values.update(yaml.safe_load((ZULIP / "vars/main.yml").read_text()))
    templar = Templar(loader=DataLoader(), variables=values)
    return {row["name"]: boolean(templar.template(trust_as_template(row["held"])))
            for row in values["zulip_mail_tls_settings"]}


def test_a_relay_login_is_never_sent_without_tls(copy):
    copy.append("services.yml", CHAT)
    copy.replace("people.yml", "wiki-account: true}", "wiki-account: true, chat: false}")
    copy.replace("people.yml", "wiki-account: false}", "wiki-account: false, chat: false}")
    copy.replace("site.yml", OPEN, OPEN.replace("tls: none", "tls: none, user: relay@example.org"))
    with pytest.raises(ModelError, match=re.escape("user with tls none")):
        copy.load()

    copy.replace("site.yml", OPEN.replace("tls: none", "tls: none, user: relay@example.org"), LOGIN)
    site = copy.load()
    glob = _alertmanager_global(site)
    assert glob["smtp_require_tls"] is True and glob["smtp_auth_username"] == "relay@example.org"
    assert "smtp_auth_password" not in glob and "smtp_auth_password_file" in glob
    assert _zulip_tls_lines(site) == {"EMAIL_USE_TLS": True, "EMAIL_USE_SSL": False}
