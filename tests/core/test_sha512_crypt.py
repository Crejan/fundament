"""fundament.core.sha512_crypt: one string for one value and seed on every controller, in the
`$6$<salt>$<hash>` form every distribution reads, with the rounds left implicit."""

import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "crypt_filter", ROOT / "collections/ansible_collections/fundament/core/plugins/filter/crypt.py")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)

# `openssl passwd -6 -salt d6e60551b61d7686 -in <file holding the value>`; the salt is the
# first 16 hex digits of sha256("sample-login"). The value is a fixture, no secret.
VECTOR = ("$6$d6e60551b61d7686$eJ.qo0YckGUL5mrmYBJC9R.Rekhh5Z/7YMNDqEAKWm7Q3R.HOjCmaq1SJhEke"
          "lMQge6I9V30OPQfxYHB6MFw10")


def test_password_hash_is_the_openssl_sha512_crypt_string():
    assert _module.sha512_crypt("fake-password-not-secret", "sample-login") == VECTOR
