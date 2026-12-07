"""SSH of the run (runner design note 7; decision 36 C1, C2; projection 3.4, traps 2, 5, 13).

The automation key lives in a run-scoped agent that the runner starts and stops; it is
read from the store into memory and piped into `ssh-add`, never written. Every ssh the run
makes reads the run's `ssh_config` through `-F`, so neither the operator's nor the system's
blocks apply. The run's seed file holds every public key the site holds, decided before
the run: play targets are strict from their host-key slot; a managed host whose public
half the site holds is strict on that half or the key the controller carried from earlier
runs; trust on first use only where neither exists, reported per host (C3, as revised).
"""

from __future__ import annotations

import ipaddress
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from fundament_model._check import NAME
from fundament_secrets.generators import ssh_fingerprint, ssh_line, ssh_public_key
from fundament_secrets.site import public_dir

from .ansible_cfg import AGENT, SSH_CONFIG, tool_env
from .errors import ConvergeError, Refused
from .settings import path_refusal, remove_run_dir, socket_dir

AUTOMATION_KEY = "site/automation-key"
KNOWN_HOSTS = "known_hosts"
SEED_HOSTS = "known_hosts.seed"
# Which key the run accepts per host, decided before the play and reported per host.
SLOT = "slot"  # a play target: its imported slot value only
HALF = "half"  # a host with a public half that presents it (probed before the play)
PRE_DELIVERY = "carried-pre-delivery"  # a host with a half presenting its carried line
CARRIED = "carried"  # no half: the line carried for this alias from earlier runs
FIRST_USE = "first-use"  # no half, nothing carried: trusted on first use
# No half, nothing carried by name, but the carried file holds hashed lines: ssh may pin
# the host through one of them; which, the runner does not compute (no own hashing).
HASHED = "hashed-line-present"
UNPROBED = "unprobed"  # a half or carried line, but the probe saw no key (ssh pins it)
MISMATCH = "refused"  # the probe saw neither the half nor the carried line
# A host with a half named by `--rekey` that presents neither: the key it presents is pinned
# for this run only, so its converge can install the slot key (a reinstalled host).
REKEY = "rekey"
AGENT_PID = "agent.pid"
# How long the agent may take to create its socket, and to exit on TERM.
AGENT_START_SEC = 5.0
AGENT_STOP_SEC = 5.0
TOOLS = ("ssh", "ssh-agent", "ssh-add")
# Options every connection of the run takes; host blocks come first, so theirs win.
COMMON = (
    ("IdentitiesOnly", "yes"),  # one identity offered: MaxAuthTries (trap 13)
    ("ForwardAgent", "no"),
    ("StrictHostKeyChecking", "accept-new"),
    ("GlobalKnownHostsFile", "/dev/null"),
    ("UpdateHostKeys", "no"),  # a host never rewrites the run's files
    ("HashKnownHosts", "no"),  # the merge reads aliases
    ("CheckHostIP", "no"),  # the alias is the identity, not the address
    ("BatchMode", "yes"),  # never a prompt
    ("PasswordAuthentication", "no"),
    ("KbdInteractiveAuthentication", "no"),
    ("CanonicalizeHostname", "no"),
    ("ProxyCommand", "none"),  # only a host block names a jump
)


# The one shape of a site string the run writes into ssh_config or an argv: a name or an
# address, never empty, whitespace, a control character, `%` (ssh tokens), `$` (ssh's ${ENV}
# in path options), a quote, shell or Host-pattern syntax, `@` or a leading `-` or `.`.
WORD = re.compile(r"[A-Za-z0-9_:][A-Za-z0-9_.:-]{0,254}")


def config_word(value: str, what: str) -> str:
    """`value` if it is a WORD, else Refused: the writer's own check of every site string,
    whatever the load checked (decision 46, ruling 2)."""
    if not isinstance(value, str) or not WORD.fullmatch(value):
        raise Refused(f"{what} {value!r} cannot be written into the run's ssh configuration "
                      "or command line")
    return value


def address_word(value: str, what: str) -> str:
    """A WORD that is an IP address: a Host pattern treats `*?!,` as syntax."""
    config_word(value, what)
    try:
        ipaddress.ip_address(value)
    except ValueError:
        raise Refused(f"{what} {value!r} is not an IP address; the run writes addresses "
                      "only") from None
    return value


def alias_word(value: str, what: str) -> str:
    """A WORD that is a model host name (HostKeyAlias, a seed line's host field)."""
    config_word(value, what)
    if not NAME.fullmatch(value):
        raise Refused(f"{what} {value!r} is not a model host name")
    return value


def resolve_tools(path: str | None = None) -> dict[str, str]:
    """The absolute path of every ssh program, resolved on PATH once (reported)."""
    out, missing = {}, []
    for name in TOOLS:
        found = shutil.which(name, path=path)
        if found is None:
            missing.append(name)
        elif problem := path_refusal(os.path.abspath(found)):
            raise Refused(f"{name}: {problem}")
        else:
            out[name] = os.path.abspath(found)
    if missing:
        raise Refused(f"{', '.join(missing)} not found on PATH; the converge needs OpenSSH")
    return out


def play_targets(site, managed: tuple[str, ...]) -> frozenset[str]:
    """Hosts with a login that the converge does not manage (decision 36 C5)."""
    return frozenset(h for h, host in site.hosts.items()
                     if host.login is not None and h not in managed and host.reached)


def ssh_hosts(inv) -> dict[str, dict]:
    """The hosts ssh connects to: an address and no other connection plugin."""
    return {h: v for h, v in inv.hosts.items()
            if v.get("ansible_host") and not v.get("ansible_connection")}


def _q(path: Path) -> str:
    """A path as one ssh_config argument (path_refusal keeps `"` and `%` out)."""
    return f'"{path}"'


def jump_command(ssh: str, config: Path, hop: str, user: str | None = None) -> str:
    """A jump's ProxyCommand: the same ssh with the same file, forwarding to `[%h]:%p`
    through `hop`. ssh hands it to `sh -c` after expanding %h and %p: every word quoted.
    [%h]: -W takes host:port, and an IPv6 address needs the brackets."""
    login = f"-l {shlex.quote(user)} " if user is not None else ""
    return (f"{shlex.quote(ssh)} -F {shlex.quote(str(config))} {login}"
            f"-W '[%h]:%p' {shlex.quote(hop)}")


def host_block(head: list[str], host: str, files: list[Path] | None = None,
               proxy: str | None = None) -> str:
    """A host's block: `head`, then strict on `files` when given, then its ProxyCommand."""
    lines = list(head)
    if files:
        lines += ["  StrictHostKeyChecking yes",
                  f"  UserKnownHostsFile {' '.join(_q(f) for f in files)}"]
    if proxy is not None:
        if "\n" in proxy or "\r" in proxy:
            raise Refused(f"{host}: the jump's ProxyCommand would span lines")
        lines.append(f"  ProxyCommand {proxy}")
    return "\n".join(lines)


def defaults_block(pattern: str, options) -> str:
    return f"Host {pattern}\n" + "\n".join(f"  {k} {v}" for k, v in options)


@dataclass(frozen=True)
class End:
    """A host a run reaches beside its inventory, by address and key alone: an end of a
    part's pack, the one run that reaches hosts of two loads. `alias` names it in the run
    and is no model host name; `key` is the public half of its host key as its own load
    commits it, `load` that load in the snapshot, whose automation key it admits."""
    alias: str
    address: str
    user: str
    key: str
    load: Path


def end_hosts(run: Path, end: End) -> Path:
    """The file an end's block is strict on: its own key and no other line."""
    return run / f"{KNOWN_HOSTS}.{end.alias}"


def end_blocks(run: Path, ends: Sequence[End]) -> list[str]:
    """One block per end, ahead of the inventory's (the first value of an option wins): its
    address, strict on its own file, offering its own load's identity. Nothing of the run's
    seed or carried file, where a twin stands under its original's name, speaks for an end."""
    blocks: list[str] = []
    taken: dict[str, str] = {}
    for end in ends:
        alias = config_word(end.alias, "end")
        if NAME.fullmatch(alias):
            raise Refused(f"end {alias!r} could be a model host's name")
        address = address_word(end.address, f"{alias}'s address")
        if taken.setdefault(address, alias) != alias:
            raise Refused(f"{taken[address]} and {alias} share the address {address}; one "
                          "ssh_config block cannot tell their host keys apart")
        blocks.append(host_block(
            [f"Host {address}", f"  HostKeyAlias {alias}",
             f"  User {config_word(end.user, f'{alias} user')}",
             f"  IdentityFile {_q(half_path(end.load, AUTOMATION_KEY))}"],
            alias, [end_hosts(run, end)]))
    return blocks


def pin_ends(run: Path, ends: Sequence[End]) -> None:
    """Each end's file, from the half its load commits; an end without a key is refused."""
    for end in ends:
        key = key_of(end.key)
        if key is None:
            raise Refused(f"{end.alias}: its load commits no host key to pin it on")
        _write(end_hosts(run, end), f"{end.alias} {key}\n")


def ssh_config(run: Path, inv, site_dir: Path, ssh: str, modes: Mapping[str, str],
               ends: Sequence[End] = ()) -> str:
    """One block per ssh host keyed by its address (`ansible_host`), aliased to the model
    host; a jump as a ProxyCommand through the same file; then the run's defaults. `modes`
    names the strict hosts: SLOT reads the seed file only, HALF the seed file then the
    carried one; every other host inherits accept-new on the carried file. `ends`: the
    blocks of a pack's two ends, first (`end_blocks`)."""
    hosts = ssh_hosts(inv)
    by_address: dict[str, str] = {}
    for host, variables in sorted(hosts.items()):
        other = by_address.setdefault(variables["ansible_host"], host)
        if other != host:
            raise Refused(f"ssh hosts {other} and {host} share the address "
                          f"{variables['ansible_host']}; one ssh_config block cannot tell "
                          "their host keys apart")
    config = run / SSH_CONFIG
    blocks = end_blocks(run, ends)
    for address, host in sorted(by_address.items()):
        head = [f"Host {address_word(address, f'{host} ansible_host')}",
                f"  HostKeyAlias {alias_word(host, 'host')}"]
        mode = modes.get(host)
        files = None
        if mode in (SLOT, HALF):
            files = [run / SEED_HOSTS] + ([run / KNOWN_HOSTS] if mode == HALF else [])
        proxy = None
        jump = hosts[host].get("fundament_jump")
        if jump:
            user = config_word(jump["user"], f"{host}'s jump user")
            hop = address_word(jump["address"], f"{host}'s jump address")
            proxy = jump_command(ssh, config, hop, user)
        blocks.append(host_block(head, host, files, proxy))
    common = [("IdentityFile", _q(half_path(site_dir, AUTOMATION_KEY))),
              ("IdentityAgent", _q(socket_dir(run) / AGENT)), *COMMON[:2],
              ("UserKnownHostsFile", _q(run / KNOWN_HOSTS)), *COMMON[2:]]
    blocks.append(defaults_block("*", common))
    return "# Written by fundament converge for one run.\n\n" + "\n\n".join(blocks) + "\n"


# A session (`fundament ssh`, `fundament cp`) takes the run's options but trusts no host on
# first use, and shares no connection: none outlives the session's agent.
SESSION = (*((k, "yes" if k == "StrictHostKeyChecking" else v) for k, v in COMMON),
           ("ControlMaster", "no"), ("ControlPath", "none"))


def session_modes(inv, strict: frozenset[str], halves: Mapping[str, list[str]],
                  carried: Mapping[str, list[str]]) -> dict[str, str]:
    """The ssh hosts a session pins, by the files their block reads: a play target SLOT
    (the seed file only), a host with a half HALF and one with a carried line CARRIED (the
    seed then the carried copy). A host the converge would trust on first use has none."""
    out = {}
    for host in sorted(ssh_hosts(inv)):
        if host in strict:
            out[host] = SLOT
        elif halves.get(host):
            out[host] = HALF
        elif carried.get(host):
            out[host] = CARRIED
    return out


def session_config(session: Path, inv, site_dir: Path, site: str, ssh: str,
                   modes: Mapping[str, str], agent: Path) -> str:
    """One block per pinned host, `Host <host>.<site>` (a model name has no dot): HostName
    its address, HostKeyAlias the host, User its login, strict on the session's files, the
    run's jump ProxyCommand through the carrier's block or ProxyCommand none. The defaults
    under `Host *.<site>`, so the file sets nothing for any other name."""
    alias_word(site, "site")
    hosts = ssh_hosts(inv)
    config = session / SSH_CONFIG
    blocks = []
    for host, mode in sorted(modes.items()):
        variables = hosts[host]
        head = [f"Host {alias_word(host, 'host')}.{site}",
                f"  HostName {address_word(variables['ansible_host'], f'{host} ansible_host')}",
                f"  HostKeyAlias {host}",
                f"  User {config_word(variables['ansible_user'], f'{host} ansible_user')}"]
        files = [session / SEED_HOSTS] + ([] if mode == SLOT else [session / KNOWN_HOSTS])
        jump = variables.get("fundament_jump")
        proxy = "none"
        if jump:
            carrier = alias_word(jump["host"], f"{host}'s carrier")
            proxy = jump_command(ssh, config, f"{carrier}.{site}")
        blocks.append(host_block(head, host, files, proxy))
    defaults = [("IdentityFile", _q(half_path(site_dir, AUTOMATION_KEY))),
                ("IdentityAgent", _q(agent)), *SESSION[:2],
                ("UserKnownHostsFile", _q(session / SEED_HOSTS)), *SESSION[2:]]
    blocks.append(defaults_block(f"*.{site}", defaults))
    return ("# Written by fundament ssh for one session.\n\n" + "\n\n".join(blocks) + "\n")


# -- keys and fingerprints ----------------------------------------------------------------


def key_of(line: str) -> str | None:
    """`<type> <base64>` of the key a public key line holds, with or without a leading
    host field; None when it holds none."""
    key = ssh_public_key(line)
    return None if key is None else ssh_line(key)


def fingerprint(key: str) -> str:
    """The SHA256 fingerprint of a `key_of` key."""
    return ssh_fingerprint(ssh_public_key(key))


def half_path(site_dir: Path, ref: str) -> Path:
    """The file of a ref's public half for the load at `site_dir`, a site's directory or a
    part's path in it."""
    return public_dir(site_dir) / f"{ref}.pub"


def _public(site_dir: Path, ref: str) -> str | None:
    path = half_path(site_dir, ref)
    try:
        return key_of(path.read_text(encoding="utf-8"))
    except OSError:
        return None


def half_lines(site_dir: Path, host: str, ref: str) -> list[str]:
    """`<host> <type> <key>` from the site's public half of `ref`, none when it does not
    exist; a half behind a link or not a regular file, or one that holds no key, is
    refused: a strict host's key comes from the checkout the boundary checked."""
    path = half_path(site_dir, ref)
    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        return []
    if not stat.S_ISREG(mode) or os.path.realpath(path) != str(path):
        raise Refused(f"{path}: the public half of {host}'s host key is a link or not a "
                      "regular file; the run reads host keys from the site checkout only")
    lines = strict_lines(host, path.read_text(encoding="utf-8", errors="replace"))
    if not lines:
        raise Refused(f"{path}: holds no public key; the run cannot pin {host}'s host key")
    return lines


def trust(keys: Mapping, strict: frozenset[str], halves: Mapping[str, list[str]],
          carried: Mapping[str, list[str]], hashed: bool = False
          ) -> tuple[dict[str, str], dict[str, str]]:
    """(ssh_config mode, trust word) per model host with a host key, before the play:
    play targets SLOT; a host with a half HALF until its probe says which key it presents
    (`accepted`); else CARRIED, or FIRST_USE (accept-new on the carried file), HASHED
    when the carried file holds hashed lines."""
    modes, words = {}, {}
    for host in sorted(set(keys) | set(strict)):
        if host in strict:
            modes[host] = words[host] = SLOT
        elif halves.get(host):
            modes[host] = words[host] = HALF
        else:
            words[host] = (CARRIED if carried.get(host) else HASHED if hashed
                           else FIRST_USE)
    return modes, words


def known_prints(halves: Mapping[str, list[str]],
                 carried: Mapping[str, list[str]]) -> dict[str, set[str]]:
    """Each host's fingerprints the controller knows: its public half's and its carried
    lines'."""
    return {h: set(_prints([*halves.get(h, ()), *carried.get(h, ())]))
            for h in set(halves) | set(carried)}


def _prints(lines) -> list[str]:
    return sorted({fingerprint(k) for line in lines if (k := key_of(line))})


def accepted(host: str, presented: list[str], halves: Mapping[str, list[str]],
             carried: Mapping[str, list[str]], rekey: bool = False) -> tuple[str | None, str]:
    """Which key a host with a public half or a carried line presented to its probe, and
    a line saying so: HALF, PRE_DELIVERY (a host with a half on the line carried for this
    alias, never another's), CARRIED (no half, its carried line), UNPROBED when the probe
    saw no key, REKEY for a host with a half that `--rekey` names, None when it matches
    neither: an impostor, or a host whose key changed; the run refuses it before the play.
    `presented` are fingerprints."""
    if not presented:
        return UNPROBED, f"{host}: the probe saw no key; its connections stay strict"
    half, mine = _prints(halves.get(host, ())), _prints(carried.get(host, ()))
    shown = set(presented)
    if shown & set(half):
        return HALF, f"{host}: presents its public half"
    if shown & set(mine):
        return (PRE_DELIVERY if half else CARRIED), f"{host}: presents the line carried for it"
    if rekey and half:
        return REKEY, (f"{host} presented {', '.join(presented)}, accepted for this run only "
                       "by --rekey; its converge installs its slot key")
    return None, (f"{host} presented {', '.join(presented)}, which is neither its public "
                  f"half ({', '.join(half) or 'none'}) nor the line carried for it "
                  f"({', '.join(mine) or 'none'})")


@dataclass
class FirstContact:
    host: str
    fingerprint: str
    matches_public: bool | None  # None: no public half to compare with


@dataclass
class KnownHosts:
    """The carried file of managed hosts and the seed file of every key the site holds.
    An alias's lines are those whose host field is exactly the alias (the run writes
    plain aliases: HashKnownHosts no); a marker, pattern or host-list line is the
    operator's and is carried untouched, never read as an alias's key."""

    run: Path
    state: Path
    carried: dict[str, list[str]] = field(default_factory=dict)
    hashed: bool = False

    def prepare(self, seed_lines: list[str], model_hosts: set[str]) -> None:
        text = carried_text(self.state)
        _write(self.run / KNOWN_HOSTS, text)
        _write(self.run / SEED_HOSTS, "".join(f"{line}\n" for line in seed_lines))
        self.carried, self.hashed = carried_lines(text, model_hosts)

    def pin(self, host: str, keys: list[str]) -> None:
        """Add `keys` (`key_of` keys) for `host` to this run's seed file, which is never
        carried."""
        alias_word(host, "known_hosts alias")
        with open(self.run / SEED_HOSTS, "a", encoding="utf-8") as handle:
            handle.writelines(f"{host} {key}\n" for key in keys)

    def merge_back(self, model_hosts: set[str], keys: dict, site_dir: Path,
                   generated: Mapping[str, Mapping] | None = None,
                   drop: frozenset[str] = frozenset()) -> list[FirstContact]:
        """Write the model hosts' lines of the run's file into the carried file
        (atomically; every other line stays as it was), none of an alias in `drop` (its
        probe showed its half, or it was rekeyed: the key carried before is not accepted
        again), and name each alias seen for the first time, compared with its public half:
        the snapshot's (`site_dir`), else the one the gate minted in this run (`generated`,
        the play report's public fields), never the worktree."""
        path = self.run / KNOWN_HOSTS
        seen = _by_alias(path.read_text(encoding="utf-8"), model_hosts) if path.is_file() else {}
        seen = {alias: lines for alias, lines in seen.items() if alias not in drop}
        text = carried_text(self.state)
        kept = [line for line in text.splitlines() if _host_field(line) not in model_hosts]
        kept += [line for a in sorted(seen) for line in seen[a]]
        _replace(self.state, kept)
        contacts = []
        for alias in sorted(set(seen) - set(self.carried)):
            for line in seen[alias]:
                found = key_of(line)
                if found is None:
                    continue
                key = keys.get(alias)  # a generated key's public half is a site file
                public = None
                if key is not None and key.public:
                    public = _public(site_dir, key.ref)
                    if public is None:
                        minted = ((generated or {}).get(key.ref) or {}).get("public_key")
                        public = key_of(minted) if isinstance(minted, str) else None
                contacts.append(FirstContact(alias, fingerprint(found),
                                             None if public is None else public == found))
        return contacts


def carried_text(state: Path) -> str:
    """This controller's carried file, empty when there is none."""
    source = state / KNOWN_HOSTS
    return source.read_text(encoding="utf-8") if source.is_file() else ""


def carried_lines(text: str, model_hosts: set[str]) -> tuple[dict[str, list[str]], bool]:
    """A carried file's lines by model alias, and whether it holds a hashed line."""
    return (_by_alias(text, model_hosts),
            any(_host_field(line).startswith("|1|") for line in text.splitlines()))


def _replace(state: Path, lines: list[str]) -> None:
    """The carried file rewritten atomically: a private file renamed over it."""
    tmp = state / f".{KNOWN_HOSTS}.{os.getpid()}"
    try:
        _write(tmp, "".join(f"{line}\n" for line in lines))
        os.replace(tmp, state / KNOWN_HOSTS)
    finally:
        tmp.unlink(missing_ok=True)


@dataclass(frozen=True)
class Imported:
    merged: list[tuple[str, str]]  # (alias, fingerprint) of each key added
    present: int  # keys carried here already
    skipped: dict[str, int]  # why -> how many lines


def _not_imported(field: str, model_hosts: set[str]) -> str | None:
    if field.startswith("|"):
        return "hashed"
    if field.startswith("@"):
        return "marker"
    if any(c in field for c in "*?!,[]"):
        return "pattern"
    return None if field in model_hosts else "not a model host"


def import_carried(state: Path, text: str, model_hosts: set[str], source: Path
                   ) -> Imported:
    """Another controller's carried lines (`text`) merged into this one's carried file:
    plain lines whose host field is a model alias, as `<alias> <type> <key>`; every line
    here stays. A key whose type is carried here (or earlier in `text`) for the same alias
    with another key refuses the whole import, naming both fingerprints, and nothing is
    written. Hashed lines, markers, patterns, other names and lines without a key are
    skipped and counted."""
    current = carried_text(state)
    have = {alias: {k for line in lines if (k := key_of(line))}
            for alias, lines in _by_alias(current, model_hosts).items()}
    merged: list[tuple[str, str]] = []
    skipped: dict[str, int] = {}
    present, clashes, clashed = 0, [], {}
    for line in text.splitlines():
        field = _host_field(line)
        if not field or field.startswith("#"):
            continue
        why = _not_imported(field, model_hosts)
        key = None if why else key_of(line)
        if why is None and key is None:
            why = "without a key"
        if why is not None:
            skipped[why] = skipped.get(why, 0) + 1
            continue
        mine = have.setdefault(field, set())
        if key in mine:
            present += 1
            continue
        other = sorted(k for k in mine if k.split()[0] == key.split()[0])
        if other:
            clashes.append(f"{field}: {fingerprint(other[0])} carried here, "
                           f"{fingerprint(key)} in the file")
            clashed[field] = None
            continue
        mine.add(key)
        merged.append((field, key))
    if clashes:
        drop = "; ".join(
            f"carried here: {shlex.join(['ssh-keygen', '-R', a, '-f', str(state / KNOWN_HOSTS)])}"
            f", in the file: {shlex.join(['ssh-keygen', '-R', a, '-f', str(source)])}"
            for a in clashed)
        raise Refused("; ".join(clashes) + "; a host presents one key of a type, so one of "
                      "each pair is not the host's: check both out of band and drop the wrong "
                      f"line ({drop}); nothing was written")
    if merged:
        _replace(state, current.splitlines() + [f"{a} {k}" for a, k in merged])
    return Imported([(a, fingerprint(k)) for a, k in merged], present, skipped)


def _host_field(line: str) -> str:
    fields = line.split(maxsplit=1)
    return fields[0] if fields else ""


def _by_alias(text: str, aliases: set[str]) -> dict[str, list[str]]:
    """Each alias's own lines, once each, in file order."""
    out: dict[str, list[str]] = {}
    for line in text.splitlines():
        if (alias := _host_field(line)) in aliases and line.strip() not in out.get(alias, []):
            out.setdefault(alias, []).append(line.strip())
    return out


def _write(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)


def strict_lines(host: str, value: bytes | str) -> list[str]:
    """`<host> <type> <key>` for every public key line of a host-key slot value."""
    alias_word(host, "known_hosts alias")
    text = value.decode() if isinstance(value, bytes) else str(value)
    out = []
    for line in text.splitlines():
        found = key_of(line)
        if found is not None:  # cryptography's spelling: no site text reaches the file
            out.append(f"{host} {found}")
    return out


def scan(run: Path, tools: dict[str, str], host: str, address: str,
         timeout: float = 30.0, options: Sequence[str] = ()) -> list[str]:
    """The fingerprints of `scan_keys`."""
    return [fingerprint(k) for k in scan_keys(run, tools, host, address, timeout, options)]


def scan_keys(run: Path, tools: dict[str, str], host: str, address: str,
              timeout: float = 30.0, options: Sequence[str] = ()) -> list[str]:
    """The keys (`key_of`) a host presents, read through its block's hop with key exchange
    only (authentication fails after the key is recorded); the file is never trusted. The
    hop to a carrier is the block's ProxyCommand, which authenticates through the run's
    agent: the agent must hold the key before a scan."""
    scan_dir = run / "scan"
    scan_dir.mkdir(mode=0o700, exist_ok=True)
    file = scan_dir / host
    try:
        target = address_word(address, f"{host}'s address")
        # `options` first: the first value of an option wins.
        subprocess.run([tools["ssh"], "-F", str(run / SSH_CONFIG), *options,
                        "-o", f"UserKnownHostsFile={_q(file)}",
                        "-o", "StrictHostKeyChecking=accept-new",
                        "-o", "PubkeyAuthentication=no",
                        "-o", f"IdentityAgent={_q(socket_dir(run) / AGENT)}", target, "true"],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout,
                       env=tool_env(os.environ, socket_dir(run) / AGENT), check=False)
        text = file.read_text(encoding="utf-8") if file.is_file() else ""
        return [k for line in text.splitlines() if (k := key_of(line))]
    except subprocess.TimeoutExpired:
        return []
    finally:
        file.unlink(missing_ok=True)


# -- the agent ----------------------------------------------------------------------------


class Agent:
    """`ssh-agent -D -a <run>/a`, a child of the runner, holding the one automation key; in
    the pack of a part, the site's beside the part's."""

    def __init__(self, run: Path, tools: dict[str, str]) -> None:
        self.run = run
        self.tools = tools
        self.socket = socket_dir(run) / AGENT
        self.process: subprocess.Popen | None = None

    def _env(self) -> dict[str, str]:
        return tool_env(os.environ, self.socket)

    def start(self) -> None:
        self.socket.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.process = subprocess.Popen(
            [self.tools["ssh-agent"], "-D", "-a", str(self.socket)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            env=self._env(), start_new_session=True)
        (self.run / AGENT_PID).write_text(f"{self.process.pid}\n")
        deadline = time.monotonic() + AGENT_START_SEC
        while not self.socket.exists():
            if self.process.poll() is not None:
                err = self.process.stderr.read().decode(errors="replace").strip()
                raise ConvergeError(f"ssh-agent exited: {err or self.process.returncode}")
            if time.monotonic() > deadline:
                raise ConvergeError(f"ssh-agent made no socket at {self.socket}")
            time.sleep(0.05)

    def add(self, key: bytes, lifetime: int) -> None:
        r = subprocess.run([self.tools["ssh-add"], "-q", "-t", str(lifetime), "-"],
                           input=key, capture_output=True, env=self._env(), check=False)
        if r.returncode != 0:
            raise ConvergeError("ssh-add refused the automation key: "
                                + r.stderr.decode(errors="replace").strip())

    def keys(self) -> list[str]:
        r = subprocess.run([self.tools["ssh-add"], "-L"], capture_output=True, text=True,
                           env=self._env(), check=False)
        return [line for line in r.stdout.splitlines() if line.strip()] \
            if r.returncode == 0 else []

    def verify(self, site_dir: Path, *others: Path) -> None:
        """The agent holds exactly the site's automation key; with `others`, a pack's other
        load, exactly that of each load."""
        held = [key_of(line) for line in self.keys()]
        halves = []
        for load in (site_dir, *others):
            public = _public(load, AUTOMATION_KEY)
            if public is None:
                raise ConvergeError(f"{half_path(load, AUTOMATION_KEY)} is missing or no "
                                    "public key; the run's IdentityFile names it")
            halves.append(public)
        # A set: one key imported for both loads is one key in the agent.
        if sorted(map(str, held)) != sorted(set(halves)):
            raise ConvergeError(
                f"the agent holds {len(held)} key(s), not exactly the public half "
                + " and ".join(str(half_path(load, AUTOMATION_KEY))
                               for load in (site_dir, *others)))

    def stop(self) -> None:
        if self.process is None:
            return
        subprocess.run([self.tools["ssh-add"], "-D"], capture_output=True, env=self._env(),
                       check=False)
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(AGENT_STOP_SEC)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process = None


def _process_command(pid: int) -> str | None:
    """The command line of a process, or None when it is gone or cannot be read (no /proc,
    no ps, as in an agent sandbox)."""
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(
            errors="replace").strip() or None
    except OSError:
        pass
    try:
        r = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True,
                           text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def clear_stale(run: Path, tools: dict[str, str]) -> None:
    """A dead runner's run directory: drop its agent's keys, stop the agent only when the
    pid file names an ssh-agent bound to the run's socket (a pid outlives a reboot and may
    be anyone's), then remove the run and socket directories."""
    socket = socket_dir(run) / AGENT
    if socket.exists():
        subprocess.run([tools["ssh-add"], "-D"], capture_output=True, check=False,
                       env=tool_env(os.environ, socket))
        try:
            pid = int((run / AGENT_PID).read_text().strip())
        except (OSError, ValueError):
            pid = None  # no pid file
        command = _process_command(pid) if pid is not None else None
        if command is not None and "ssh-agent" in command and str(socket) in command:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass  # gone meanwhile
    remove_run_dir(run)
