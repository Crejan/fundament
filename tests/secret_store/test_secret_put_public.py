"""An imported value of a pair slot gets the public file a generated one gets: `put`
derives it through the generator's own `public_of`, writes it through `_write_public` and
the CLI names it for the commit (the operator's first live run, C2)."""

from __future__ import annotations

import base64
import shutil
import subprocess
from pathlib import Path

import pytest
from secret_fakes import SLOTS, build_store, derived, ssh_key

from fundament_secrets import GeneratorError, SecretExists
from fundament_secrets.generators import generator

REF = "host/h1/ssh-host-key"
ROOT = Path(__file__).resolve().parents[2]


def _key() -> bytes:
    return ssh_key(bytes(range(32)))[0]


def test_put_of_an_ssh_key_writes_the_gates_public_line(store):
    store.put(REF, b"\n\n" + _key().rstrip(b"\n"))  # stored as ssh-keygen -y reads it
    assert store.get(REF) == _key()
    written = store.public_path(REF).read_text()
    # The derivation init uses, on the same key: one function for both paths.
    assert written == generator("ssh-key").public_of(_key()).public_half.decode() + "\n"
    assert written == ssh_key(bytes(range(32)))[1] + "\n"  # the slot's comment
    assert oct(store.public_path(REF).stat().st_mode & 0o777) == "0o644"


def test_init_and_put_derive_alike(store, make_store):
    public = store.init(REF)
    assert store.public_path(REF).read_text().strip() == public.fields["public_key"]
    secret = store.get(REF)
    again = make_store()
    shutil.rmtree(again.public_root, ignore_errors=True)
    again.put(REF, secret)
    assert again.public_path(REF).read_text().strip() == public.fields["public_key"]


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="no ssh-keygen on PATH")
@pytest.mark.parametrize("args", [["-t", "ed25519"], ["-t", "rsa", "-b", "2048"]])
def test_put_matches_ssh_keygen(make_store, tmp_path, args):
    slot = derived(REF, "blob", "generate", generator="ssh-key", params={"type": args[1]})
    store = make_store(slots=(slot, *SLOTS[1:]))
    key = tmp_path / "k"
    subprocess.run(["ssh-keygen", *args, "-N", "", "-C", "", "-q", "-f", str(key)],
                   check=True)
    store.put(REF, key.read_bytes())
    derived_line = store.public_path(REF).read_text().split()
    keygen = subprocess.run(["ssh-keygen", "-y", "-f", str(key)], capture_output=True,
                            text=True, check=True).stdout.split()
    assert derived_line[:2] == keygen[:2]


@pytest.mark.parametrize("value", [
    b"not a key at all\n",
    b"-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n-----END OPENSSH PRIVATE KEY-----\n",
    _key().replace(b"-----END", b"-----BROKEN"),
    b"Bag Attributes\n" + _key(),
    _key() + b"# root password of the bmc: hunter2\n",
    _key().replace(b"\n", b"\n!!!\n", 2),
    _key().replace(b"\n", b"\r\n"),
], ids=["text", "empty", "broken", "leading", "trailing", "in-block", "crlf"])
def test_a_value_that_is_no_key_is_refused_naming_the_ref(store, value):
    with pytest.raises(GeneratorError, match=f"{REF}: the value is not what the slot's "
                                              "generator ssh-key makes"):
        store.put(REF, value)
    assert not store.exists(REF) and not store.public_path(REF).exists()


def test_a_key_whose_private_part_does_not_match_its_header_is_refused(store):
    good = _key()
    other = ssh_key(bytes(range(1, 33)))[0]
    body = lambda pem: base64.b64decode("".join(pem.decode().splitlines()[1:-1]))  # noqa: E731
    a, b = body(good), body(other)
    # The header (public blob) of one key with the private section of the other.
    head = len(b"openssh-key-v1\0") + 4 + 4 + 4 + 4 + 4 + 51
    mixed = a[:head] + b[head:]
    pem = (b"-----BEGIN OPENSSH PRIVATE KEY-----\n" + base64.b64encode(mixed)
           + b"\n-----END OPENSSH PRIVATE KEY-----\n")
    with pytest.raises(GeneratorError, match="the value is not what the slot's generator"):
        store.put(REF, pem)


def test_a_different_public_file_stops_the_put_and_replace_swaps_both(store):
    store.public_path(REF).parent.mkdir(parents=True, exist_ok=True)
    store.public_path(REF).write_text("ssh-ed25519 AAAAother x\n")
    with pytest.raises(SecretExists, match="holds another public key.*put --replace"):
        store.put(REF, _key())
    assert not store.exists(REF)
    store.put(REF, _key(), replace=True)
    assert store.public_path(REF).read_text().startswith("ssh-ed25519 ")
    assert "AAAAother" not in store.public_path(REF).read_text()


KEYS = Path(__file__).with_name("keys")


def test_c4_a_mismatched_file_is_refused_on_put_and_replace_without_a_half(make_store):
    """Review 1: no public/<ref>.pub on either path; the file's own key decides."""
    ref = "host/h1/bmc-key"
    store = make_store(slots=(*SLOTS, derived(ref, "blob", "generate", generator="ssh-key")))
    with pytest.raises(GeneratorError, match="does not match the public key the file carries"):
        store.put(ref, (KEYS / "ed25519-mismatch").read_bytes())
    assert not store.exists(ref) and not store.public_path(ref).exists()
    good = (KEYS / "ed25519").read_bytes()
    store.put(ref, good)
    store.public_path(ref).unlink()
    with pytest.raises(GeneratorError, match="does not match the public key the file carries"):
        store.put(ref, (KEYS / "ed25519-mismatch").read_bytes(), replace=True)
    assert store.get(ref) == good


def test_a_same_key_with_another_comment_in_the_public_file_still_stops_the_put(store):
    store.public_path(REF).parent.mkdir(parents=True, exist_ok=True)
    store.public_path(REF).write_text(ssh_key(bytes(range(32)))[1] + " other\n")
    with pytest.raises(SecretExists, match="holds another public key"):
        store.put(REF, _key())


def test_a_failed_put_leaves_no_public_file(store):
    store.put(REF, _key())
    store.public_path(REF).unlink()
    with pytest.raises(SecretExists):
        store.put(REF, ssh_key(bytes(range(1, 33)))[0])  # create-only: a value exists
    assert not store.public_path(REF).exists()


def test_a_wireguard_import_gets_its_public_key(make_store):
    ref = "host/h1/wg"
    store = make_store(slots=(*SLOTS, derived(ref, "text", "generate", generator="wireguard")))
    secret, public = generator("wireguard").generate()
    store.put(ref, secret)
    assert store.public_path(ref).read_bytes().strip() == public.public_half
    with pytest.raises(GeneratorError, match=ref):
        store.put("host/h1/wg", b"short", replace=True)


def test_a_slot_without_a_pair_writes_no_public_file(store):
    store.put("service/idp/admin-password", b"x" * 40)
    assert not store.public_path("service/idp/admin-password").exists()


def test_the_binding_renders_after_the_put_and_the_commit(tmp_path):
    from fundament_model import load_site
    from fundament_model.bindings import Refusal, bind_admin_keys

    site_dir = tmp_path / "example"
    shutil.copytree(ROOT / "tests" / "model" / "fixtures" / "sites" / "example", site_dir)
    refusal = bind_admin_keys(load_site(site_dir), "hv1")["admin_keys_automation_key"]
    assert isinstance(refusal, Refusal)
    assert "fundament secret put --from-file site/automation-key KEYFILE" in refusal.why
    assert "commit the file" in refusal.why
    store = build_store(site_dir, slots=(derived("site/automation-key", "blob", "generate",
                                                 generator="ssh-key"),))
    store.put("site/automation-key", _key())
    # The commit is the operator's; the loader reads the file the put wrote.
    key = bind_admin_keys(load_site(site_dir), "hv1")["admin_keys_automation_key"]
    assert key == (site_dir / "public" / "site" / "automation-key.pub").read_text().strip()


def test_the_cli_names_the_public_file_to_commit():
    source = (ROOT / "python" / "secret_store" / "src" / "fundament_secrets"
              / "cli.py").read_text()
    assert "(commit it to the site)" in source


# -- review N4: put --replace through descriptors only -----------------------------------

OTHER = ssh_key(bytes(range(1, 33)))[0]


def test_n4_a_linked_parent_is_refused_without_deleting_at_its_target(store, tmp_path):
    import os

    from fundament_secrets import StoreDenied

    store.put(REF, _key())
    target = tmp_path / "elsewhere"
    target.mkdir()
    victim = target / "ssh-host-key.pub"
    victim.write_text("ssh-ed25519 AAAAvictim x\n")
    host_dir = store.public_path(REF).parent
    for f in host_dir.iterdir():
        f.unlink()
    host_dir.rmdir()
    os.symlink(target, host_dir)
    with pytest.raises(StoreDenied):
        store.put(REF, OTHER, replace=True)
    assert victim.read_text() == "ssh-ed25519 AAAAvictim x\n"  # nothing deleted there
    assert store.get(REF) != OTHER  # and the private value unchanged


def test_n4_a_refused_write_restores_the_old_half(store, monkeypatch):
    store.put(REF, _key())
    before, private = store.public_path(REF).read_bytes(), store.get(REF)
    real = type(store)._write_public
    calls = []

    def refuse_new(self, path, data):
        calls.append(data)
        if len(calls) == 1:
            raise OSError("disk full")
        return real(self, path, data)

    monkeypatch.setattr(type(store), "_write_public", refuse_new)
    with pytest.raises(OSError, match="disk full"):
        store.put(REF, OTHER, replace=True)
    assert store.public_path(REF).read_bytes() == before
    assert store.get(REF) == private


def test_n4_an_interrupt_after_a_stored_replace_keeps_the_new_pair(store, monkeypatch):
    store.put(REF, _key())
    provider = store.provider(REF)
    real = type(provider).put

    def stored_then_interrupted(self, ref, data, replace=False):
        real(self, ref, data, replace=replace)
        raise KeyboardInterrupt

    monkeypatch.setattr(type(provider), "put", stored_then_interrupted)
    with pytest.raises(KeyboardInterrupt):
        store.put(REF, OTHER, replace=True)
    assert store.get(REF) == OTHER
    assert store.public_path(REF).read_text().strip() == \
        generator("ssh-key").public_of(OTHER).public_half.decode()


def test_n4_a_failed_replace_restores_the_old_pair(store, monkeypatch):
    store.put(REF, _key())
    before = store.public_path(REF).read_bytes()
    provider = store.provider(REF)

    def refused(self, ref, data, replace=False):
        raise OSError("push refused")

    monkeypatch.setattr(type(provider), "put", refused)
    with pytest.raises(OSError):
        store.put(REF, OTHER, replace=True)
    assert store.public_path(REF).read_bytes() == before


def test_a_fifo_as_the_public_half_is_refused_without_blocking(store):
    import os
    import threading

    from fundament_secrets import StoreDenied

    path = store.public_path(REF)
    path.parent.mkdir(parents=True, exist_ok=True)
    os.mkfifo(path)
    caught: list[BaseException] = []
    worker = threading.Thread(target=lambda: _try(caught, store), daemon=True)
    worker.start()
    worker.join(5)
    assert not worker.is_alive(), "the put blocked on a FIFO"
    assert caught and isinstance(caught[0], StoreDenied)
    assert not store.exists(REF)


def _try(caught, store):
    try:
        store.put(REF, _key())
    except BaseException as exc:  # noqa: BLE001 - handed to the asserting thread
        caught.append(exc)
