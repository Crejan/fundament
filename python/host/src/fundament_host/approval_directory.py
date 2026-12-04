"""fundament-approval-directory: the approval broker's directory.json on a site with a directory,
one run per timer fire on the broker's host, as root.

It asks for the groups the model's services name, the roles that hold one of them (their
members count as its members) and the persons of the broker's site file, nobody else, and
replaces the file by rename only when every question was answered in full. A directory that
does not answer, cuts an answer short, names another server for part of it or no longer holds
a group changes nothing and fails the run: the broker keeps the standing file and refuses it
past its age.

freeipa: bound as the host's own principal (GSSAPI over LDAPS, the keytab the join wrote). A
person whose entry is found and not locked (nsAccountLock) is active. An identity that may not
read that attribute would see every account unlocked: a hand check proves it can.

hosted-ldap: bound by the host's LDAP client certificate. The provider states no suspension, so
a person is active who is found as a member of one of the groups.

fundament-approval-directory-age is a fast-tier collector on every broker's host: how old the
directory.json the broker holds is and the age it refuses it at, as `page status` says both.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from typing import Any

from .files import atomic_write
from .ldif import escape_filter, parse_ldif
from .log import journal
from .metrics import Metric, metric, write_metrics
from .process import run
from .query import CommandFailed
from .settings import SettingsError, load_settings

SETTINGS = "/etc/fundament/approval-directory.json"
FREEIPA, HOSTED = "freeipa", "hosted-ldap"
SCHEMA = {
    "source": str, "uri": str, "user_base": str, "group_base": str, "persons": list,
    "groups": list, "output": str, "ca_cert": str, "holders": (dict, {}),
    # freeipa
    "keytab": (str, ""), "principal": (str, ""),
    # hosted-ldap
    "certificate": (str, ""), "key": (str, ""),
}
NEEDS = {FREEIPA: ("keytab", "principal"), HOSTED: ("certificate", "key")}
NET_TIMEOUT = 20  # s to reach a server
TIME_LIMIT = 60  # s the server may take; past it ldapsearch exits non-zero
CHILD_TIMEOUT = 90  # s; the kill comes later, so ldapsearch says why in its own words
KINIT_TIMEOUT = 30
AS_OF = "%Y-%m-%dT%H:%M:%SZ"  # the one form the broker reads

# The broker's own program and settings, by the approval tools' names.
STATUS = ("/usr/local/bin/page", "status", "--config", "/etc/page.json")
# Done, degraded (a stale file among it), a person or the broker without a certificate: each
# prints the whole text.
ANSWERED = (0, 5, 6, 7)
STATUS_TIMEOUT = 30  # s; under the fast tier's own
# The one place the age shows before the file is too old; --format json lists conditions only.
_AGE = re.compile(r"^directory age seconds: (\d+) \(directory_max_age_seconds: (\d+|not set)\)$",
                  re.MULTILINE)

log = journal("fundament-approval-directory")


class Refused(Exception):
    """The run keeps the file as it is and fails."""


def settings(path: str) -> dict[str, Any]:
    cfg = load_settings(path, SCHEMA)
    if cfg["source"] not in NEEDS:
        raise SettingsError(f"{path}: source: neither {FREEIPA} nor {HOSTED}")
    if missing := [k for k in NEEDS[cfg["source"]] if not cfg[k]]:
        raise SettingsError(f"{path}: source {cfg['source']} needs {', '.join(missing)}")
    return cfg


def _child(argv: list[str], env: dict[str, str], timeout: float) -> str:
    # The environment is only what is named: no LDAPRC or KRB5CCNAME of the caller's reaches
    # the child, and TLS verification cannot be configured away.
    result = run(argv, timeout=timeout, env=env)
    if not result.ok:
        raise Refused(str(CommandFailed.of(argv, result, timeout=timeout)))
    return result.stdout


def _bind(cfg: dict[str, Any], scratch: str) -> tuple[list[str], dict[str, str]]:
    """How ldapsearch authenticates: its arguments and environment."""
    env = {"LC_ALL": "C", "LDAPTLS_CACERT": cfg["ca_cert"], "LDAPTLS_REQCERT": "demand"}
    if cfg["source"] == HOSTED:
        return ["-x"], env | {"LDAPTLS_CERT": cfg["certificate"], "LDAPTLS_KEY": cfg["key"]}
    ccache = f"FILE:{os.path.join(scratch, 'ccache')}"
    _child(["kinit", "-k", "-t", cfg["keytab"], "-c", ccache, cfg["principal"]],
           {"LC_ALL": "C"}, KINIT_TIMEOUT)
    # TLS protects the connection: no second SASL layer inside it. -N: the server's principal
    # is the URI's name, not what reverse DNS says.
    return ["-Y", "GSSAPI", "-Q", "-N", "-O", "maxssf=0"], env | {"KRB5CCNAME": ccache}


def _search(cfg: dict[str, Any], bind: tuple[list[str], dict[str, str]], base: str,
            attribute: str, names: list[str], attributes: list[str],
            ) -> list[tuple[str, dict[str, list[str]]]]:
    """The entries under `base` whose `attribute` is one of `names`, as (dn, {attribute:
    values}), attribute names lowercased."""
    wanted = "".join(f"({attribute}={escape_filter(name)})" for name in names)
    args, env = bind
    text = _child(["ldapsearch", "-LLL", "-o", "ldif-wrap=no", "-o",
                   f"nettimeout={NET_TIMEOUT}", "-l", str(TIME_LIMIT), *args, "-H", cfg["uri"],
                   "-b", base, "-s", "sub", f"(|{wanted})", *attributes], env, CHILD_TIMEOUT)
    if any(line.startswith(("ref:", "# ref")) for line in text.splitlines()):
        raise Refused(f"{base}: the answer refers to another server for a part of it")
    try:
        entries = parse_ldif(text)
    except ValueError as exc:
        raise Refused(f"{base}: {exc}") from None
    return [(dn, {k: [v.decode("utf-8", "replace") for v in values]
                  for k, values in entry.items()}) for dn, entry in entries]


def _by_name(entries: list[tuple[str, dict[str, list[str]]]], attribute: str,
             names: list[str]) -> dict[str, tuple[str, dict[str, list[str]]]]:
    """Each of `names` that was found -> its entry; the directory compares without case."""
    out: dict[str, tuple[str, dict[str, list[str]]]] = {}
    for name in names:
        found = [(dn, e) for dn, e in entries
                 if name.casefold() in (v.casefold() for v in e.get(attribute, []))]
        if len(found) > 1:
            raise Refused(f"{len(found)} entries answer to {attribute}={name}")
        if found:
            out[name] = found[0]
    return out


def read(cfg: dict[str, Any]) -> tuple[list[str], dict[str, list[str]]]:
    """`active` and `members` as the directory says them now; Refused where it did not say."""
    persons, groups = cfg["persons"], cfg["groups"]
    # A role that holds a group: the directory makes its members no member of the group.
    stand = {g: [g, *cfg["holders"].get(g, [])] for g in groups}
    asked = list(dict.fromkeys(name for names in stand.values() for name in names))
    freeipa = cfg["source"] == FREEIPA
    with tempfile.TemporaryDirectory() as scratch:
        bind = _bind(cfg, scratch)
        group_dns: dict[str, str] = {}
        if asked:
            found = _by_name(_search(cfg, bind, cfg["group_base"], "cn", asked, ["cn"]),
                             "cn", asked)
            # A group that is not there is no answer: it may be unreadable or renamed, and an
            # empty list would say its members left.
            if missing := [g for g in asked if g not in found]:
                raise Refused(f"{cfg['group_base']}: no group {', '.join(missing)}")
            group_dns = {g: found[g][0].casefold() for g in asked}
        people: dict[str, tuple[str, dict[str, list[str]]]] = {}
        if persons:
            attributes = ["uid", "memberOf", *(["nsAccountLock"] if freeipa else [])]
            people = _by_name(_search(cfg, bind, cfg["user_base"], "uid", persons, attributes),
                              "uid", persons)
    held = {login: {v.casefold() for v in entry.get("memberof", [])}
            for login, (_dn, entry) in people.items()}
    if freeipa:
        active = [p for p in persons if p in people and all(
            v.upper() == "FALSE" for v in people[p][1].get("nsaccountlock", []))]
    else:
        active = [p for p in persons if p in people and held[p] & set(group_dns.values())]
    return active, {g: [p for p in active if held[p] & {group_dns[n] for n in stand[g]}]
                    for g in groups}


def _standing(path: str) -> tuple[Any, Any]:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data["active"], data["members"]
    except (OSError, ValueError, KeyError, TypeError):
        return None, None


def sync(cfg: dict[str, Any]) -> None:
    # Read before the questions: the file never claims to be younger than its answer.
    as_of = time.strftime(AS_OF, time.gmtime())
    active, members = read(cfg)
    before = _standing(cfg["output"])
    atomic_write(cfg["output"], json.dumps(
        {"v": 1, "source": cfg["source"], "as_of": as_of, "active": active,
         "members": members}, indent=2) + "\n", mode=0o644)
    if before != (active, members):
        log.info("%s: active %s; members %s", cfg["output"], json.dumps(active),
                 json.dumps(members))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-approval-directory")
    parser.add_argument("--settings", default=SETTINGS)
    options = parser.parse_args(argv)
    try:
        cfg = settings(options.settings)
        sync(cfg)
    except (Refused, SettingsError, OSError) as exc:
        log.error("directory.json stays as it is: %s", exc)
        return 1
    return 0


def age_metrics(status: str, now: float) -> list[Metric]:
    """The `as_of` of the held file, as a time so that a collector that stops reads as ageing,
    and the limit; no sample for what the text does not say (no file held, no limit set)."""
    found = _AGE.search(status)
    as_of = int(now) - int(found[1]) if found else None
    limit = int(found[2]) if found and found[2] != "not set" else None
    return [metric("fundament_approval_directory_as_of_seconds",
                   "Unix time of the as_of of the directory.json the broker holds", as_of),
            metric("fundament_approval_directory_max_age_seconds",
                   "Age past which the broker refuses directory.json", limit)]


def age_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-approval-directory-age")
    parser.add_argument("--out", required=True, help="the textfile to write")
    args = parser.parse_args(argv)
    result = run(list(STATUS), timeout=STATUS_TIMEOUT)
    answered = result.started and not result.timed_out and result.returncode in ANSWERED
    # Written either way: an age nobody can read is no sample, never the last one.
    write_metrics(args.out, age_metrics(result.stdout if answered else "", time.time()))
    if answered:
        return 0
    print(f"no answer from page status (exit {result.returncode}): {result.stderr.strip()}",
          file=sys.stderr)
    return 1
