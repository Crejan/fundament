"""A value's SHA-512 crypt string, made in the controller process by passlib.

One scheme, salt and rounds for the product, so one value and seed give one string on every
controller: ansible-core's `password_hash` picks libxcrypt or passlib by what the controller
has, and the two write the same value differently.
"""

from __future__ import annotations

import hashlib

from ansible.errors import AnsibleFilterError

# The count `openssl passwd -6` and login.defs use; passlib leaves it out of the string, which
# is then `$6$<salt>$<hash>` as every distribution reads it.
ROUNDS = 5000
SALT_LENGTH = 16


def sha512_crypt(value, seed):
    """`value`'s SHA-512 crypt string, salted from the first 16 hex digits of
    sha256(`seed`): the same for the same value and seed, never a random salt."""
    try:
        from passlib.hash import sha512_crypt as scheme
    except ImportError as exc:
        raise AnsibleFilterError(
            "fundament.core.sha512_crypt needs passlib, a dependency of fundament-cli; an "
            "installed release carries it, a source checkout gets it with `make sync`") from exc
    salt = hashlib.sha256(str(seed).encode()).hexdigest()[:SALT_LENGTH]
    return scheme.using(salt=salt, rounds=ROUNDS).hash(str(value))


class FilterModule:
    def filters(self):
        return {"sha512_crypt": sha512_crypt}
