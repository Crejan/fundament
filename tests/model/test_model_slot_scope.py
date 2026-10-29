"""Decision 46, ruling 3, the model's side: the slots a host may look up, the projection's
own lookups, and site params in the lookup shape refused at load."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, host_slots, inventory, run_slots
from fundament_model.inventory import lookup_expression
from fundament_model.params import lookup_shaped
from fundament_model.query import providers
from fundament_model.secret_slots import account_hosts, active_accounts, command_blocks, derive
from fundament_secrets.refs import parse_ref


def test_host_slots_are_the_hosts_own_its_services_and_its_carried_accounts(site):
    assert host_slots(site, "jump") == {
        "account/diag-agent/ssh-key", "account/wiki-mirror/ssh-key",
        "host/jump/ssh-host-key", "host/jump/join-password",
        "service/proxy/oidc-client-secret",
        "service/wiki/admin-password", "service/wiki/oidc-client-secret"}
    assert not any(ref.startswith(("site/", "person/", "host/hv1/"))
                   for ref in host_slots(site, "jump"))


def test_a_pointer_is_in_scope_as_derived_and_as_resolved(site):
    scope = host_slots(site, "desk1")
    assert {"host/desk1/disk-passphrase", "site/disk-passphrase"} <= scope
    assert "site/automation-key" not in scope


def _run_slots_before(site, hosts):
    """run_slots as 0.5.2 computed it, kept here as the reference the refactor must equal."""
    run = set(hosts)
    slots, shared, _ = derive(site)
    services = {s for s in site.services if run & set(providers(site, s))}
    command = {name for entry, block in command_blocks(site) for name, acct in block.items()
               if run & set(account_hosts(site, entry, acct))}
    identity = set(active_accounts(site))
    out = set()
    for ref in {d.ref for d in slots} | set(shared):
        parsed = parse_ref(ref)
        ns, entity = parsed.namespace, parsed.entity
        if (ns == "site" or ns == "person" or (ns == "host" and entity in run)
                or (ns == "service" and entity in services)
                or (ns == "account" and (entity in command or entity in identity))):
            out.add(str(shared.get(ref, ref)))
    return tuple(sorted(out))


@pytest.mark.parametrize("fixture", ["site", "second"])
def test_run_slots_are_unchanged_by_the_refactor(request, fixture):
    s = request.getfixturevalue(fixture)
    for hosts in [[h] for h in sorted(s.hosts)] + [sorted(s.hosts), []]:
        assert run_slots(s, hosts) == _run_slots_before(s, hosts), hosts


def test_the_projection_records_its_own_lookups(second):
    inv = inventory(second)
    assert inv.lookups == {"lab1": {"ansible_become_password": "host/lab1/become-password"}}
    assert inv.hosts["lab1"]["ansible_become_password"] == lookup_expression(
        "host/lab1/become-password") == \
        "{{ lookup('fundament.core.secret', 'host/lab1/become-password') }}"
    for host, recorded in inv.lookups.items():
        assert set(recorded.values()) <= host_slots(second, host)


@pytest.mark.parametrize("value, shaped", [
    ("{{ lookup('fundament.core.secret', 'site/automation-key') }}", True),
    ("{{ lookup('pipe', 'id') }}", True),
    ("{{- query('env', 'HOME') }}", True),
    ("{{q('file','/etc/passwd')}}", True),
    ("fundament.core.secret", True),
    (["ok", {"k": "{{ lookup('x') }}"}], True),
    ({"{{ lookup('x') }}": 1}, True),
    ("{{ $labels.instance }} is down", True),  # Go template text: Jinja cannot lex it
    ("https://example.org/uv", False),
    (3, False),
])
def test_lookup_shaped(value, shaped):
    assert lookup_shaped(value) is shaped


def class_param(copy, key: str, value) -> None:
    data = copy.data("catalogue/profiles.yml")
    data.setdefault("classes", {}).setdefault("managed", {}).setdefault("params", {})[key] = value
    copy.write("catalogue/profiles.yml", data)


@pytest.mark.parametrize("value", [
    "{{ lookup('fundament.core.secret', 'site/automation-key') }}",
    "{{ lookup('pipe', 'id') }}",
])
def test_a_site_class_param_in_the_lookup_shape_is_refused_at_load(copy, value):
    """q1-param, the load side."""
    class_param(copy, "fundament.core.host_kit.host_kit_uv_bin", value)
    with pytest.raises(ModelError, match=re.escape(
            "profiles.yml site class managed param fundament.core.host_kit.host_kit_uv_bin: "
            "the value is a lookup expression; a secret is bound by the slot model, never by "
            "a param")):
        copy.load()


@pytest.mark.parametrize("fixture", ["site", "second"])
def test_run_slots_are_built_from_host_slots(request, fixture):
    """Decision 47 B3: the gate (the runner's run_slots) and the pre-flight (its own
    run_slots) read one scope, host_slots, plus the site-wide slots."""
    s = request.getfixturevalue(fixture)
    _, shared, _ = derive(s)
    everything = set(run_slots(s, []))
    for host in sorted(s.hosts):
        mine = {str(shared.get(r, r)) for r in host_slots(s, host)}
        assert set(run_slots(s, [host])) == everything | mine, host


@pytest.mark.parametrize("value", [
    "{{ 1 and lookup('fundament.core.' ~ 'secret', 'site/automation-key') }}",  # review L1
    "{{ (lookup)('pipe', 'id') }}",
    "{{ ['a'] | map('x') | list and query('fundament.core.' + 'secret', 'x') }}",
    "{% set k = q('env', 'HOME') %}{{ k }}",
    "prefix {{ x if y else lookup('pipe', 'id') }} suffix",
    "{{ lookup('pipe', 'id')",  # an unclosed region still counts
])
def test_a_lookup_anywhere_in_a_template_region_is_lookup_shaped(value):
    assert lookup_shaped(value)


@pytest.mark.parametrize("value", ["lookup failed: {{ value }}", "{{ item.lookup }}",
                                   "q(x) outside any template", "{{ x | default('q') }}",
                                   "{% if query_count > 1 %}many{% endif %}"])
def test_lookup_words_outside_a_name_token_stay_data(value):
    assert not lookup_shaped(value)


@pytest.mark.parametrize("value", [
    "{{ '}}' ~ lookup('pipe', 'echo PWN') }}",  # follow-up L1a: `}}` in a literal
    "{% set x = '%}' %}{{ x ~ lookup('pipe', 'id') }}",
    "#jinja2:variable_start_string:'[[', variable_end_string:']]'\n[[ lookup('pipe', 'id') ]]",
    "plain text #jinja2:variable_start_string:'[['",
    "{{ $labels.q }} query failed",  # not tokenizable: fail closed
    "{{ with query \"up\" }}{{ . }}{{ end }}",  # follow-up L1b, accepted false positive
    "{{ 'unclosed }}",
])
def test_the_lexer_refuses_what_a_delimiter_scan_misses(value):
    assert lookup_shaped(value)


def test_the_reviewers_payload_is_refused_at_load(copy):
    class_param(copy, "fundament.core.host_kit.host_kit_uv_bin",
                "{{ 1 and lookup('fundament.core.' ~ 'secret', 'site/automation-key') }}")
    with pytest.raises(ModelError, match="host_kit_uv_bin: the value is a lookup expression"):
        copy.load()


def test_a_site_role_default_in_the_lookup_shape_is_refused(copy):
    """Review L3: a site roles.yml default lands as a host variable like any param."""
    copy.replace("catalogue/roles.yml", "      default: 10\n",
                 "      default: \"{{ lookup('pipe', 'id') }}\"\n      type: str\n    x:\n"
                 "      default: 1\n")
    with pytest.raises(ModelError, match="roles.yml example.site.backup_agent "
                                         "backup_agent_nice default: the value is a lookup"):
        copy.load()


def test_a_person_profile_delivery_param_in_the_lookup_shape_is_refused(copy_two):
    """Review L3: delivery params of a person profile."""
    copy_two.replace("people.yml", "chat: {display_color: red}",
                     "chat: {display_color: \"{{ query('pipe', 'id') }}\"}")
    with pytest.raises(ModelError, match="params chat display_color: the value is a lookup "
                                         "expression"):
        copy_two.load()


def test_the_follow_up_payloads_are_refused_at_load(copy):
    for value in ("{{ '}}' ~ lookup('pipe', 'echo PWN') }}",
                  "#jinja2:variable_start_string:'[[', variable_end_string:']]'\n"
                  "[[ lookup('pipe', 'id') ]]"):
        class_param(copy, "fundament.core.host_kit.host_kit_uv_bin", value)
        with pytest.raises(ModelError, match="host_kit_uv_bin: the value is a lookup"):
            copy.load()


def test_a_record_field_default_in_the_lookup_shape_is_refused(copy):
    """Follow-up L3a: a record's field defaults are filled after the param check; the
    filled value a host gets is checked too."""
    copy.replace("catalogue/roles.yml", "        irq_affinity:\n          default: ''\n",
                 "        irq_affinity:\n          default: \"{{ lookup('pipe', 'id') }}\"\n")
    with pytest.raises(ModelError) as caught:
        copy.load()
    assert any("realtime_tuning default: the value is a lookup" in p
               for p in caught.value.problems), caught.value.problems


def test_a_record_value_filled_with_a_field_default_is_checked_after_filling():
    from fundament_model._check import Check
    from fundament_model.entities import ParamSpec, RoleSpec
    from fundament_model.params import role_values

    field = ParamSpec("f", "str", None, "{{ lookup('pipe', 'id') }}", False, None)
    spec = ParamSpec("r", "record", None, None, True, {"f": field})
    c = Check()
    out = role_values(c, {"x.y.z": RoleSpec("x.y.z", {"r": spec}, frozenset())},
                      {"x.y.z.r": {}}, "here")
    assert out == {} and c.problems == [
        "here param x.y.z.r: the value is a lookup expression; a secret is bound by the "
        "slot model, never by a param"]
