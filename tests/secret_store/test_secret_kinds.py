"""Kinds: what each accepts and refuses, byte stability, and errors that hold no value."""

import pytest

from fundament_secrets import KindError, decode, encode
from fundament_secrets.kinds import normalise

YESCRYPT = "$y$j9T$" + "a" * 22 + "$" + "b" * 43
SHA512 = "$6$saltsalt$" + "c" * 86
SHA512_ROUNDS = "$6$rounds=5000$salt$" + "c" * 86
SHA256 = "$5$salt$" + "d" * 43
BCRYPT = "$2b$12$" + "e" * 53


def test_text_round_trip_and_trailing_newline():
    assert encode("text", "s3cret") == b"s3cret"
    assert decode("text", b"s3cret\n") == "s3cret"
    assert normalise("text", b"s3cret\n") == b"s3cret"


@pytest.mark.parametrize("data", [b"", b"\n", b"a\nb", b"a\r", b"a\0b", b"\xff"])
def test_text_refusals(data):
    with pytest.raises(KindError):
        decode("text", data, ref="site/x")


def test_record_is_json_with_string_values_sorted():
    data = encode("record", {"b": "2", "a": "1"})
    assert data == b'{"a": "1", "b": "2"}\n'
    assert decode("record", data) == {"a": "1", "b": "2"}


@pytest.mark.parametrize("data", [b"{}", b"[]", b'{"a": 1}', b'{"a": true}', b"a: b",
                                  b'{"": "x"}', b'{"a": null}'])
def test_record_refusals(data):
    with pytest.raises(KindError):
        decode("record", data)


@pytest.mark.parametrize("value", [YESCRYPT, SHA512, SHA512_ROUNDS, SHA256, BCRYPT,
                                   BCRYPT.replace("2b", "2y")])
def test_hash_schemes_accepted(value):
    assert decode("hash", value.encode() + b"\n") == value


@pytest.mark.parametrize("value", ["$1$salt$" + "x" * 22, "abJnggxhB/yWI", "$6$salt$short",
                                   "$2a$12$" + "e" * 53, "$y$j9T$salt$" + "b" * 42, "plain"])
def test_hash_refusals(value):
    with pytest.raises(KindError):
        decode("hash", value.encode())


def test_blob_is_bytes_and_not_empty():
    assert decode("blob", b"\x00\x01") == b"\x00\x01"
    with pytest.raises(KindError):
        decode("blob", b"")
    with pytest.raises(KindError):
        encode("blob", "text")


def test_unknown_kind():
    with pytest.raises(KindError, match="not one of"):
        encode("yaml", "x")


def test_errors_name_ref_and_rule_never_the_value():
    with pytest.raises(KindError) as exc:
        decode("text", b"hunter2\nhunter3", ref="site/x")
    assert "site/x" in str(exc.value) and "hunter" not in str(exc.value)
    with pytest.raises(KindError) as exc:
        decode("record", b'{"user": "admin", "password": 5}', ref="site/r")
    assert "password" in str(exc.value) and "admin" not in str(exc.value)
