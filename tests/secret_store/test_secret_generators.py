"""Generators: the public half only, parameters, the pair check, and the keys the
store's earlier generator wrote (`keys/`, committed once as it wrote them)."""

import base64

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa, x25519

from fundament_secrets import GeneratorError, decode, parse_slot
from fundament_secrets.generators import generator


def test_wireguard_returns_only_the_public_key():
    secret, public = generator("wireguard").generate()
    private = base64.b64decode(decode("text", secret))
    assert len(private) == 32
    key = x25519.X25519PrivateKey.from_private_bytes(private)
    assert public.public_half == base64.b64encode(key.public_key().public_bytes_raw())
    assert set(public.fields) == {"public_key"}
    assert secret.decode() not in repr(public)


def test_ssh_key_returns_line_and_fingerprint_only():
    secret, public = generator("ssh-key").generate({"comment": "host h1"})
    assert secret.startswith(b"-----BEGIN OPENSSH PRIVATE KEY-----\n")
    assert public.public_half.decode().startswith("ssh-ed25519 ")
    assert public.public_half.decode().endswith(" host h1")
    assert public.fields["fingerprint"].startswith("SHA256:")
    assert b"PRIVATE" not in repr(public).encode()


def test_ssh_key_parameters():
    gen = generator("ssh-key")
    with pytest.raises(GeneratorError, match="not one of"):
        gen.generate({"type": "dsa"})
    with pytest.raises(GeneratorError, match="rsa only"):
        gen.generate({"bits": 4096})
    with pytest.raises(GeneratorError, match="outside 2048"):
        gen.generate({"type": "rsa", "bits": 1024})
    with pytest.raises(GeneratorError, match="multiple of 8"):
        gen.generate({"type": "rsa", "bits": 2052})
    with pytest.raises(GeneratorError, match="unknown parameter"):
        gen.generate({"size": 1})


@pytest.mark.parametrize("params, length", [({}, 24), ({"length": "32"}, 32)])
def test_password_alnum(params, length):
    secret, public = generator("password").generate(params)
    assert len(secret) == length and secret.decode().isalnum()
    assert public.fields == {"length": str(length), "alphabet": "alnum"}
    assert public.public_half is None


def test_password_grouped_and_bounds():
    secret, _ = generator("password").generate({"alphabet": "grouped", "length": 16})
    groups = secret.decode().split("-")
    assert [len(g) for g in groups] == [4, 4, 4, 4]
    assert not set(secret.decode()) & set("01loi")
    with pytest.raises(GeneratorError, match="outside"):
        generator("password").generate({"length": 4})


def test_token_encodings():
    secret, public = generator("token").generate({"encoding": "hex", "bytes": 16})
    assert len(secret) == 32 and int(secret, 16) >= 0
    secret, _ = generator("token").generate()
    assert len(base64.urlsafe_b64decode(secret + b"=" * (-len(secret) % 4))) == 32
    assert public.fields == {"bytes": "16", "encoding": "hex"}


def test_every_generated_value_meets_its_kind():
    for name in ("password", "token", "wireguard", "ssh-key"):
        gen = generator(name)
        secret, _ = gen.generate()
        decode(gen.kind, secret)


def test_slot_checks_generator_kind_and_params():
    problems: list[str] = []
    assert parse_slot({"key": "k", "kind": "text", "gate": "generate", "generator": "ssh-key"},
                      "w", problems) is None
    assert "stores blob" in problems[0]
    problems = []
    assert parse_slot({"key": "k", "kind": "text", "gate": "generate", "generator": "password",
                       "params": {"size": 3}}, "w", problems) is None
    assert "unknown parameter" in problems[0]
    problems = []
    slot = parse_slot({"key": "ssh-host-key", "kind": "blob", "gate": "generate",
                       "generator": "ssh-key"}, "w", problems)
    assert problems == [] and slot.generator == "ssh-key"


def test_rsa_generator_returns_line_and_fingerprint_only():
    secret, public = generator("ssh-key").generate({"type": "rsa", "bits": 2048, "comment": "bmc"})
    assert secret.startswith(b"-----BEGIN OPENSSH PRIVATE KEY-----\n")
    assert public.fields["type"] == "rsa" and public.fields["bits"] == "2048"
    assert public.public_half.decode().startswith("ssh-rsa ")
    assert public.public_half.decode().endswith(" bmc")
    assert b"PRIVATE" not in repr(public).encode()


def _openssh(key) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
                             serialization.NoEncryption())


@pytest.mark.parametrize("make, params, message", [
    (lambda: rsa.generate_private_key(65537, 1024), {"type": "rsa"}, "at least 2048 bits"),
    (lambda: rsa.generate_private_key(3, 2048), {"type": "rsa"}, "exponent 65537"),
    (lambda: rsa.generate_private_key(65537, 2048), {}, "takes type ed25519, the key is rsa"),
    (ed25519.Ed25519PrivateKey.generate, {"type": "rsa"}, "takes type rsa, the key is ed25519"),
], ids=["rsa1024", "e3", "rsa-in-ed25519", "ed25519-in-rsa"])
def test_an_import_weaker_than_or_other_than_the_slot_is_refused(make, params, message):
    with pytest.raises(GeneratorError, match=message):
        generator("ssh-key").public_of(_openssh(make()), params)




def test_site_ca_generators_pair_their_halves():
    """site-ca: the X.509 CA's half is its certificate, checked against its key; the SSH CA's
    the known_hosts line clients append."""
    from fundament_secrets import encode

    secret, public = generator("x509-ca").generate()
    record = decode("record", secret)
    assert public.public_half.decode() == record["certificate"].rstrip("\n")
    assert generator("x509-ca").public_of(encode("record", record)) == public
    other = decode("record", generator("x509-ca").generate()[0])
    with pytest.raises(GeneratorError, match="not the key's"):
        generator("x509-ca").public_of(encode("record", {**record, "key": other["key"]}))
    secret, public = generator("ssh-ca").generate({"comment": "site-ca"})
    assert public.public_half.startswith(b"@cert-authority * ssh-ed25519 ")
    assert public.public_half.endswith(b" site-ca")
