"""An imported value of a pair slot gets the public file a generated one gets: `put`
derives it through the generator's own `public_of`, writes it through `write_public` and
the CLI names it for the commit (the operator's first live run, C2)."""

from __future__ import annotations

import shutil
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


def test_a_different_public_file_stops_the_put_and_replace_swaps_both(store):
    store.public_path(REF).parent.mkdir(parents=True, exist_ok=True)
    store.public_path(REF).write_text("ssh-ed25519 AAAAother x\n")
    with pytest.raises(SecretExists, match="holds another public key.*put --replace"):
        store.put(REF, _key())
    assert not store.exists(REF)
    store.put(REF, _key(), replace=True)
    assert store.public_path(REF).read_text().startswith("ssh-ed25519 ")
    assert "AAAAother" not in store.public_path(REF).read_text()


def test_an_imported_key_matches_its_committed_public_half_whatever_the_comment(store):
    key, line = _key(), generator("ssh-key").public_of(_key()).public_half.decode()
    committed = f"{line.split()[0]} {line.split()[1]} runner@example  \n".encode()
    store.public_path(REF).parent.mkdir(parents=True, exist_ok=True)
    store.public_path(REF).write_bytes(committed)
    other = ssh_key(bytes(range(1, 33)))[0]
    with pytest.raises(SecretExists, match="holds another public key"):
        store.put(REF, other)
    assert not store.exists(REF)
    store.put(REF, key)
    assert store.get(REF) == key
    assert store.public_path(REF).read_bytes() == committed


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


def test_the_binding_renders_after_the_put_and_the_commit(tmp_path):
    from fundament_model import load_site
    from fundament_model.bindings import Refusal, bind_admin_keys

    site_dir = tmp_path / "example"
    shutil.copytree(ROOT / "tests" / "model" / "fixtures" / "sites" / "example", site_dir)
    refusal = bind_admin_keys(load_site(site_dir), "hv1")["admin_keys_automation_key"]
    assert isinstance(refusal, Refusal)
    assert "fundament secret put site/automation-key`, adding --from-file" in refusal.why
    assert "commit the file" in refusal.why
    store = build_store(site_dir, slots=(derived("site/automation-key", "blob", "generate",
                                                 generator="ssh-key"),))
    store.put("site/automation-key", _key())
    # The commit is the operator's; the loader reads the file the put wrote.
    key = bind_admin_keys(load_site(site_dir), "hv1")["admin_keys_automation_key"]
    assert key == (site_dir / "public" / "site" / "automation-key.pub").read_text().strip()

OTHER = ssh_key(bytes(range(1, 33)))[0]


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


