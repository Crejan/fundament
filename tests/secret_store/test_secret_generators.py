"""Generators: the public half only, parameters, the pair check, and the keys the
store's earlier generator wrote (`keys/`, committed once as it wrote them)."""

import base64
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa, x25519

from fundament_secrets import GeneratorError, decode, generators, parse_slot
from fundament_secrets.generators import generator

KEYS = Path(__file__).with_name("keys")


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


def test_unknown_generator_lists_the_known():
    with pytest.raises(GeneratorError, match="password"):
        generator("nope")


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


@pytest.mark.parametrize("name, params", [
    ("ed25519", {"comment": "c"}), ("rsa", {"type": "rsa", "comment": "c"})])
def test_a_key_the_earlier_generator_wrote_keeps_its_public_half(name, params):
    public = generator("ssh-key").public_of((KEYS / name).read_bytes(), params)
    line = (KEYS / f"{name}.pub").read_text().split()[:2]
    assert public.public_half.decode() == " ".join(line) + " c"
    assert public.fields["fingerprint"] == (KEYS / f"{name}.fp").read_text().strip()
    if name == "rsa":
        assert public.fields["bits"] == "2048"


def test_a_wireguard_value_the_earlier_generator_wrote_keeps_its_public_key():
    public = generator("wireguard").public_of((KEYS / "wireguard").read_bytes())
    assert public.public_half == (KEYS / "wireguard.pub").read_bytes().strip()


@pytest.mark.parametrize("make, params", [
    (ed25519.Ed25519PrivateKey.generate, {}),
    (lambda: rsa.generate_private_key(65537, 2048), {"type": "rsa"})])
def test_a_signature_that_does_not_verify_with_the_carried_key_is_refused(
        monkeypatch, make, params):
    value = make().private_bytes(serialization.Encoding.PEM,
                                 serialization.PrivateFormat.OpenSSH,
                                 serialization.NoEncryption())
    other = make().public_key()
    monkeypatch.setattr(generators, "_embedded", lambda value: other)
    monkeypatch.setattr(generators, "ssh_line", lambda key: "same")  # defeat the comparison
    with pytest.raises(GeneratorError, match="signature of the private key does not verify"):
        generator("ssh-key").public_of(value, params)


@pytest.mark.parametrize("name, message", [
    ("rsa-bad-d", "Invalid private key"),
    ("ed25519-passphrase", "passphrase-protected"),
    ("ecdsa", "neither ssh-ed25519 nor ssh-rsa"),
])
def test_a_broken_protected_or_foreign_key_is_refused(name, message):
    with pytest.raises(GeneratorError, match=message):
        generator("ssh-key").public_of((KEYS / name).read_bytes())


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


def test_a_wireguard_value_wg_would_refuse_is_refused():
    secret, _ = generator("wireguard").generate()
    alphabet = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    padding_bit = secret[:42] + bytes([alphabet[alphabet.index(secret[42]) ^ 1]]) + secret[43:]
    assert base64.b64decode(padding_bit) == base64.b64decode(secret)
    for value in (padding_bit, b" " + secret):
        with pytest.raises(GeneratorError, match="not a base64 WireGuard private key"):
            generator("wireguard").public_of(value)
    generator("wireguard").public_of(secret + b"\n")


def test_a_line_that_loads_as_another_key_type_holds_no_key():
    ca, host = ed25519.Ed25519PrivateKey.generate(), ed25519.Ed25519PrivateKey.generate()
    now = 1_700_000_000
    cert = (serialization.SSHCertificateBuilder().public_key(host.public_key())
            .type(serialization.SSHCertificateType.HOST).valid_principals([b"h1"])
            .valid_after(now).valid_before(now + 60).sign(ca))
    raw = host.public_key().public_bytes_raw()

    def field(b: bytes) -> bytes:
        return len(b).to_bytes(4, "big") + b

    sk = b"sk-ssh-ed25519@openssh.com"
    sk_line = f"{sk.decode()} {base64.b64encode(field(sk) + field(raw) + field(b'ssh:')).decode()}"
    for line in (f"h1 {cert.public_bytes().decode()}", sk_line):
        assert generators.ssh_public_key(line) is None
    assert generators.ssh_public_key(f"h1 {generators.ssh_line(host.public_key())}")
