"""The locale Ansible is started under. Ansible ends at once unless `setlocale(LC_ALL, "")`
succeeds and `getlocale()` names UTF-8, so a caller in the C locale (a hand script that sorts
under `LC_ALL=C`) would stop everything that starts it."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Mapping

# Neither name is on every platform: a minimal Linux may have the first alone, a Mac may
# lack it.
LOCALES = ("C.UTF-8", "en_US.UTF-8")
# Ansible's own test, in a child: the answer depends on the libc, the variables and Python's
# coercion of a C locale, which this process cannot read off the mapping.
PROBE = "import locale; locale.setlocale(locale.LC_ALL, ''); print(locale.getlocale()[1])"


def utf8_env(environ: Mapping[str, str]) -> dict[str, str]:
    """`environ` unchanged where Ansible accepts its locale, else with `LC_ALL` naming the
    first of LOCALES that passes. Where none does, unchanged: Ansible's refusal says why."""
    env = dict(environ)
    for candidate in (env, *({**env, "LC_ALL": name} for name in LOCALES)):
        if _accepted(candidate):
            return candidate
    return env


def _accepted(env: dict[str, str]) -> bool:
    done = subprocess.run([sys.executable, "-I", "-c", PROBE], env=env, capture_output=True,
                          text=True, check=False)
    return done.stdout.strip().lower() in ("utf-8", "utf8")
