"""Refs: the grammar, the namespaces, prefixes and the pluggable entity check."""

from types import SimpleNamespace

import pytest

from fundament_secrets import RefError, entity_check, parse_prefix, parse_ref
from fundament_secrets.refs import MAX_SEGMENT, under


@pytest.mark.parametrize("text", [
    "site/directory/admin-password", "host/h1/bmc-login", "service/idp/bootstrap-password",
    "account/svc-desktops/keytab", "person/p1/onboarding-password", "host/h1/tls/key",
])
def test_valid_refs(text):
    assert parse_ref(text) == text


@pytest.mark.parametrize("text", [
    "", "site", "host/h1", "other/x/y", "host/../y", "host/h1/.key", "host/h1/key.pem",
    "host/H1/key", "host//key", "/host/h1/key", "host/h1/key/", "host/-a/key", 7, None,
])
def test_invalid_refs(text):
    with pytest.raises(RefError):
        parse_ref(text)


def test_segment_length_is_bounded():
    parse_ref("site/" + "a" * MAX_SEGMENT)
    with pytest.raises(RefError, match="longer"):
        parse_ref("site/" + "a" * (MAX_SEGMENT + 1))


def test_parts_of_a_ref():
    ref = parse_ref("host/h1/tls/key")
    assert (ref.namespace, ref.entity, ref.key) == ("host", "h1", "tls/key")
    site = parse_ref("site/directory/admin-password")
    assert (site.namespace, site.entity, site.key) == ("site", None, "directory/admin-password")


def test_prefixes_and_whole_segments():
    assert parse_prefix("host") == "host"
    assert parse_prefix("site/licences") == "site/licences"
    with pytest.raises(RefError):
        parse_prefix("hosts")
    assert under("host/h1/key", "host/h1")
    assert not under("host/h10/key", "host/h1")
    assert under("host/h1/key", "")


def test_entity_check_against_the_view():
    view = SimpleNamespace(entities={"host": frozenset({"h1"}), "person": None})
    check = entity_check(view)
    assert check(parse_ref("host/h1/key")) is None
    assert "not in the model" in check(parse_ref("host/h2/key"))
    assert check(parse_ref("person/anyone/key")) is None  # not modelled yet: accepted
    assert check(parse_ref("service/x/key")) is None  # absent namespace: accepted
    assert check(parse_ref("site/key")) is None
