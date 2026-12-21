"""The trial machine's Ubuntu image is accepted only through a signed checksum it matches."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "trial-host" / "trial_host.py"

pytestmark = pytest.mark.skipif(not shutil.which("gpg") or not shutil.which("gpgv"),
                                reason="needs gpg and gpgv")


def _tool():
    spec = importlib.util.spec_from_file_location("trial_host_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _key(home: Path, name: str) -> Path:
    """A throwaway signing key in its own home; its public half as a keyring file."""
    home.mkdir(mode=0o700)
    env = os.environ | {"GNUPGHOME": str(home)}
    subprocess.run(["gpg", "--batch", "--passphrase", "", "--quick-generate-key", name],
                   env=env, check=True, capture_output=True)
    ring = home / "public.gpg"
    with ring.open("wb") as out:
        subprocess.run(["gpg", "--export"], env=env, check=True, stdout=out)
    return ring


def _sign(home: Path, sums: Path) -> Path:
    env = os.environ | {"GNUPGHOME": str(home)}
    sig = sums.with_name(sums.name + ".gpg")
    sig.unlink(missing_ok=True)
    subprocess.run(["gpg", "--batch", "--detach-sign", "-o", str(sig), str(sums)],
                   env=env, check=True, capture_output=True)
    return sig


@pytest.fixture(autouse=True)
def _no_agent_left(tmp_path):
    yield
    for home in ("signer", "other"):
        subprocess.run(["gpgconf", "--homedir", str(tmp_path / home), "--kill", "gpg-agent"],
                       capture_output=True)


def test_an_image_is_accepted_only_through_a_signed_checksum_it_matches(tmp_path):
    verify = _tool().verify_image
    ring = _key(tmp_path / "signer", "image signer <signer@example.org>")
    _key(tmp_path / "other", "someone else <other@example.org>")
    image = tmp_path / "ubuntu-0.0-server-cloudimg-amd64.img"
    image.write_bytes(b"the image")
    sums = tmp_path / "SHA256SUMS"
    sums.write_text(f"{hashlib.sha256(image.read_bytes()).hexdigest()} *{image.name}\n")
    sig = _sign(tmp_path / "signer", sums)

    verify(image, sums, sig, ring)

    image.write_bytes(b"an altered image")
    with pytest.raises(SystemExit, match="does not match its signed digest"):
        verify(image, sums, sig, ring)

    image.write_bytes(b"the image")
    sums.write_text(f"{hashlib.sha256(b'an altered image').hexdigest()} *{image.name}\n")
    with pytest.raises(SystemExit, match="is not signed"):
        verify(image, sums, sig, ring)

    sig = _sign(tmp_path / "other", sums)
    with pytest.raises(SystemExit, match="is not signed"):
        verify(image, sums, sig, ring)
