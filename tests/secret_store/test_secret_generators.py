"""Generators: the RFC vectors, the public half only, parameters, and an ssh-keygen check."""

import base64
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from fundament_secrets import GeneratorError, decode, parse_slot
from fundament_secrets.generators import (
    RSA_E,
    ed25519_public,
    generator,
    openssh_ed25519,
    openssh_rsa,
    probably_prime,
    rsa_key,
    x25519,
)

H = bytes.fromhex


def test_rfc7748_x25519_function_vector():
    k = H("a546e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449ac4")
    u = H("e6db6867583030db3594c1a424b15f7c726624ec26b3353b10a903a6d0ab1c4c")
    assert x25519(k, u) == H("c3da55379de9c6908e94ea4df28d084f32eccf03491c71f754b4075577a28552")


def test_rfc7748_diffie_hellman_vector():
    base = (9).to_bytes(32, "little")
    alice = H("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a")
    bob = H("5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb")
    alice_pub, bob_pub = x25519(alice, base), x25519(bob, base)
    assert alice_pub == H("8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a")
    assert bob_pub == H("de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f")
    shared = H("4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742")
    assert x25519(alice, bob_pub) == x25519(bob, alice_pub) == shared


@pytest.mark.parametrize("seed, public", [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c"),
])
def test_rfc8032_ed25519_public_vectors(seed, public):
    assert ed25519_public(H(seed)) == H(public)


def test_wireguard_returns_only_the_public_key():
    secret, public = generator("wireguard").generate()
    private = base64.b64decode(decode("text", secret))
    assert len(private) == 32
    assert public.public_half == base64.b64encode(x25519(private, (9).to_bytes(32, "little")))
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


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="ssh-keygen is not installed")
def test_ssh_keygen_derives_the_same_public_key(tmp_path: Path):
    seed = H("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
    pem, line, _fp = openssh_ed25519(seed, "probe")
    key = tmp_path / "key"
    key.write_bytes(pem)
    os.chmod(key, 0o600)
    out = subprocess.run(["ssh-keygen", "-y", "-f", str(key)], capture_output=True, text=True,
                         check=True).stdout.strip()
    assert out.split()[:2] == line.split()[:2]
    fp = subprocess.run(["ssh-keygen", "-l", "-E", "sha256", "-f", str(key)],
                        capture_output=True, text=True, check=True).stdout.split()[1]
    assert fp == _fp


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


def test_miller_rabin():
    assert probably_prime(2**127 - 1) and probably_prime(65537) and probably_prime(1999)
    for composite in (1, 561, 41041, 2**128 + 1, 1999 * 2003, (2**61 - 1) * (2**89 - 1)):
        assert not probably_prime(composite)


@pytest.fixture(scope="module")
def rsa2048():
    return rsa_key(2048)


def test_rsa_key_is_consistent(rsa2048):
    n, e, d, iqmp, p, q = rsa2048
    assert n == p * q and n.bit_length() == 2048 and e == RSA_E == 65537
    assert (q * iqmp) % p == 1
    assert probably_prime(p) and probably_prime(q) and p != q
    message = 0x0123456789ABCDEF
    assert pow(pow(message, e, n), d, n) == message


def test_rsa_generator_returns_line_and_fingerprint_only():
    secret, public = generator("ssh-key").generate({"type": "rsa", "bits": 2048, "comment": "bmc"})
    assert secret.startswith(b"-----BEGIN OPENSSH PRIVATE KEY-----\n")
    assert public.fields["type"] == "rsa" and public.fields["bits"] == "2048"
    assert public.public_half.decode().startswith("ssh-rsa ")
    assert public.public_half.decode().endswith(" bmc")
    assert b"PRIVATE" not in repr(public).encode()


KEYGEN = shutil.which("ssh-keygen")
needs_keygen = pytest.mark.skipif(KEYGEN is None, reason="ssh-keygen is not installed")


def _keygen(*args: str) -> str:
    return subprocess.run([KEYGEN, *args], capture_output=True, text=True, check=True).stdout


@needs_keygen
def test_ssh_keygen_reads_the_rsa_key(tmp_path: Path, rsa2048):
    pem, line, fingerprint = openssh_rsa(rsa2048, "probe")
    key = tmp_path / "key"
    key.write_bytes(pem)
    os.chmod(key, 0o600)
    assert _keygen("-y", "-f", str(key)).split()[:2] == line.split()[:2]
    pub = tmp_path / "key.pub"
    pub.write_text(line + "\n")
    listed = _keygen("-l", "-E", "sha256", "-f", str(pub)).split()
    assert listed[0] == "2048" and listed[1] == fingerprint and listed[-1] == "(RSA)"


def _unpack(data: bytes, pos: int) -> tuple[bytes, int]:
    n = int.from_bytes(data[pos:pos + 4], "big")
    return data[pos + 4:pos + 4 + n], pos + 4 + n


def _parse_openssh(pem: bytes) -> tuple[str, list[bytes], str, bytes]:
    """key type, the private fields as raw strings, the comment, the check bytes."""
    body = base64.b64decode(b"".join(pem.strip().splitlines()[1:-1]))
    assert body.startswith(b"openssh-key-v1\0")
    pos = len(b"openssh-key-v1\0")
    for _ in range(3):  # cipher, kdf, kdf options
        _, pos = _unpack(body, pos)
    pos += 4  # key count
    _, pos = _unpack(body, pos)  # public blob
    private, _ = _unpack(body, pos)
    check, pos = private[:4], 8
    key_type, pos = _unpack(private, pos)
    count = 6 if key_type == b"ssh-rsa" else 2
    fields = []
    for _ in range(count):
        field, pos = _unpack(private, pos)
        fields.append(field)
    comment, _ = _unpack(private, pos)
    return key_type.decode(), fields, comment.decode(), check


@needs_keygen
@pytest.mark.parametrize("args", [("-t", "rsa", "-b", "2048"), ("-t", "ed25519")])
def test_encoding_matches_a_key_ssh_keygen_wrote(tmp_path: Path, args):
    key = tmp_path / "theirs"
    _keygen(*args, "-N", "", "-C", "made by keygen", "-q", "-f", str(key))
    theirs = key.read_bytes()
    key_type, fields, comment, check = _parse_openssh(theirs)
    if key_type == "ssh-rsa":
        values = tuple(int.from_bytes(f, "big") for f in fields)
        ours, line, _ = openssh_rsa(values, comment, check)
    else:
        ours, line, _ = openssh_ed25519(fields[1][:32], comment, check)
    assert ours == theirs
    assert line == (tmp_path / "theirs.pub").read_text().strip()
