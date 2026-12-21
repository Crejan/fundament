"""The role-surface check: a lexical check over a role's own code against the constructs
through which a site value reaches a second template language, a shell, the controller or
another host's variables (decisions 48 and 49).

A role option is untrusted data, never rendered; what a role's trusted expressions do with
it is the surface. `str.format`, `%` and `|format` are template languages of their own that
reach Python attributes; dunder names and `attr` reach them directly; a delegated task or a
`connection:` runs where an inventory host or the controller says; a shell reparses its
argument; `hostvars`, `vars` and the vars lookup reach another host's variables.
`rolespecs.collect` runs this over every role and every collection playbook and writes no
`roles.yml` while one problem stands; `site_roles` runs it over a site's roles.

It is lexical: a name computed at run time and handed to a construct the rules do not name
is beyond it. It refuses the constructs that take computed names (a lookup by a computed
plugin name, a computed subscript that is called, the vars magic), and the standing review
item of every role theme stays the control.

Scanned: every file under `tasks/`, `handlers/`, `defaults/`, `vars/` and `meta/` that
Ansible loads (`.yml`, `.yaml`, `.json`, no suffix), every file an include names inside
the role (as a task file), and every `templates/` file whole; `files/` ships verbatim
unless a task file includes it, and is scanned for the apt-insecure rule only. A role
takes no variables file (include_vars, vars_files): its variables are its vars/ and
defaults/, which the connection and target rules see. Keys are
scanned, `!unsafe` values skipped (but for apt-insecure). A string under a conditional key
is lexed as an expression, every other one as a template.
"""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

from .yamlio import MAX_BYTES, RoleLoader, UnsafeText, load_bounded

# Text the scan reads from templates/ and files/: 5 MB of template tokens peaked at 1 GB, so
# this holds it to some 200 MB. Binary files stay skipped, whatever their size.
MAX_TEXT = MAX_BYTES


class Deadline(BaseException):
    """The check ran out of time (`site_roles`); it names the file in hand. No Exception: no
    handler on the way may take it for a failure of that file."""


# (owner, path in the role, rule id, task name, task digest, form) -> why the hit is safe.
# The owner is the role FQCN or the playbook path under the root; the task is the
# innermost task (or play) the hit sits in, by name and by task_digest of the whole task
# (every key, YAML merge keys and aliases resolved); the form is the hit's own detail, for
# an argv the whole argv with its whitespace collapsed. So an exception lifts one
# construct in one unchanged task: any other hit in the file, any edit to the exempted
# form and any key added to the task (vars:, environment:, become_exe) is a hit again,
# and the problem names the new digest. One that matches nothing is itself a problem;
# site roles get none.
_UMASK = ("the umask wrapper sh -c 'umask 022 && exec \"$0\" \"$@\"': the script is a "
          "literal, the program and its arguments are positional parameters sh never parses, "
          "and host_kit_uv_bin is a canonical absolute path at load and in the role's guard, "
          "so exec never reads it as an option")
_HOST_KIT = "fundament.linux.host_kit"
_CONVERGE = "ansible_collections/fundament/core/playbooks/converge.yml"
_GUEST_STATE = "ansible_collections/fundament/virt/playbooks/guest_state.yml"
_GUEST_NODE = ("the guest's node as the projection names it (fundament_operator_run.node, the "
               "model's placement parent, a model host name), never a site value or the "
               "controller: only the node holds the container's run state")
EXCEPTIONS: dict[tuple[str, str, str, str, str, str], str] = {
    # The one writer of a product apt source.
    ("fundament.linux.apt_source", "tasks/main.yml", "apt-insecure",
     "Write the source of {{ apt_source_name }}", "fd6c1b2a149c96ed",
     "ansible.builtin.deb822_repository signed_by: '{{ _apt_source_keyring }}'"):
        "a keyring path: apt_source_keyring or /etc/apt/keyrings/<name>.asc, asserted an "
        "absolute path before this task, so deb822_repository never fetches a key itself",
    # The key as text, so a dry run compares it.
    ("fundament.linux.apt_source", "tasks/main.yml", "apt-insecure",
     "Write the signing key of {{ apt_source_name }}", "25b06d9c63550a72",
     "templated key: {{ _apt_source_key_text.content }}"):
        "the signing key fetched from apt_source_key_url, written into the keyring Signed-By "
        "names; apt still verifies every index against it",
    # The push delivery's caller: ssh with no remote command, so no argument reaches a shell
    # on the far side; the consumer's key line forces the receiver whatever is asked.
    ("fundament.edge.acme_issuer", "tasks/push.yml", "shell", "Push each certificate",
     "2c8266b3ff3fb66a",
     '["ssh", "-i", "/root/.ssh/id_cert_push", "-o", "BatchMode=yes", "-o", '
     '"IdentitiesOnly=yes", "-o", "UserKnownHostsFile={{ acme_issuer_push_known_hosts }}", '
     '"-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout={{ '
     'acme_issuer_connect_timeout }}", "-p", "{{ item.port }}", "{{ item.user }}@{{ '
     'item.host }}"]'):
        "an ssh client with options only and no command: the receiver's authorized_keys line "
        "(cert_receive) forces sudo -n fundament-cert-receive, which reads stdin alone",
    ("fundament.observability.grafana", "templates/grafana.ini.j2", "apt-insecure", "", "",
     "allow_insecure"):
        "the dashboard server's ini option oauth_allow_insecure_email_lookup, no apt switch",
    (_HOST_KIT, "tasks/env.yml", "shell",
     "Sync the {{ host_kit_env_name }} environment from its lock", "ecb58fe944eaf735",
     "{{ ['sh', '-c', 'umask 022 && exec \"$0\" \"$@\"', host_kit_uv_bin, 'sync', "
     "'--locked', '--no-dev', '--python', host_kit_python_version, '--project', "
     "host_kit_env_build] + host_kit_uv_extra_args + (['--python-install-mirror', "
     "host_kit_python_mirror] if host_kit_python_mirror else []) }}"): _UMASK,
    (_HOST_KIT, "tasks/env.yml", "shell",
     "Install the wheels of the {{ host_kit_env_name }} environment without resolving",
     "a6f47eb169051e02",
     "{{ ['sh', '-c', 'umask 022 && exec \"$0\" \"$@\"', host_kit_uv_bin, 'pip', "
     "'install', '--no-deps', '--no-index', '--python', host_kit_env_venv ~ '/bin/python'] "
     "+ (host_kit_env_wheel_files.files | map(attribute='path') | map('basename') | "
     "map('regex_replace', '^', host_kit_env_build ~ '/wheels/') | list) }}"): _UMASK,
    (_HOST_KIT, "tasks/env.yml", "shell",
     "Prove the {{ host_kit_env_name }} build with its own binaries", "de26d376cf1a11fd",
     "{{ [host_kit_env_venv ~ '/bin/' ~ host_kit_env_check[0]] + host_kit_env_check[1:] }}"):
        "a computed argv from the include vars of main.yml (host_kit_env_check, a product "
        "list naming the self-test entry point), run from the build's own venv bin",
    (_HOST_KIT, "tasks/main.yml", "shell", "Prune the uv cache", "b352835a01abf819",
     '["sh", "-c", "umask 022 && exec \\"$0\\" \\"$@\\"", "{{ host_kit_uv_bin }}", '
     '"cache", "prune"]'): _UMASK,
    (_HOST_KIT, "tasks/main.yml", "shell", "Probe the installed uv version",
     "ce49428149882fee", '["{{ host_kit_uv_bin }}", "--version"]'):
        "a templated program: host_kit_uv_bin is a canonical absolute path at load and in "
        "the role's guard",
    (_HOST_KIT, "tasks/main.yml", "shell", "Publish the build-info metric",
     "196f4cf144be7eaf",
     '["{{ host_kit_root }}/current/venv/bin/fundament-host-selftest", "--metric", '
     '"{{ host_kit_textfile_dir }}/{{ host_kit_metric_file }}"]'):
        "a templated program: the kit's own entry point under host_kit_root, a canonical "
        "absolute path at load and in the role's guard",
    # The kit's uv builds the diag package's environment, a program the model binds.
    **{("fundament.observability.diag", "tasks/install.yml", "shell", task, digest, form):
       "a templated program: diag_uv_bin is the kit's host_kit_uv_bin, a canonical absolute "
       "path at load and in the role's guard"
       for task, digest, form in (
           ("Create the venv on the kit's interpreter", "a4418b6782d4ea66",
            '["{{ diag_uv_bin }}", "venv", "--clear", "--python", "{{ diag_kit_prefix }}'
            '/current/venv/bin/python", "/opt/diag-tools/venv"]'),
           ("Install the wheel", "a41ccff7587c2c98",
            '["{{ diag_uv_bin }}", "pip", "install", "--no-deps", "--no-index", "--python", '
            '"/opt/diag-tools/venv/bin/python", "/opt/diag-tools/{{ diag_wheel | basename }}"]'))},
    # fundament.cloud: the literal list of tasks/user_layer.yml, one source for bake and update.
    **{(f"ansible_collections/fundament/cloud/playbooks/{book}.yml", "tasks/user_role.yml",
        "include", "Apply {{ cloud_node_role }}", "9d66379ea2141de2",
        "ansible.builtin.include_role name '{{ cloud_node_role }}'"):
        "the literal role list in tasks/user_layer.yml, each name fully qualified"
       for book in ("build_cloud_node_image", "update_cloud_node")},
    # fundament.enroll
    **{("fundament.enroll.bmc_setup", "tasks/main.yml", "delegate", task, digest, "delegate_to"):
        "the literal localhost, which no inventory host may be named (RESERVED_HOSTS): the BMC "
        "is reached from the controller, before the host has an OS"
       for task, digest in (
           ("Move the BMC login to the administrator password", "93cea2fa11167081"),
           ("Set the BIOS administrator password, stage the attributes and the power restore "
            "policy", "aa9b53d52ce43c1e"))},
    (_CONVERGE, "tasks/roles.yml", "include", "Apply the roles of the host", "ce13708c36416fbb",
     "ansible.builtin.include_role name '{{ fundament_row.run }}'"):
        "the runner's fundament_run rows, each a collection role name of the release "
        "(release.role_refusals, ROLE fullmatch), checked before the play starts",
    # An on-demand container's run state is held by its node and read or set there.
    **{(_CONVERGE, "tasks/operator_run.yml", "delegate", task, digest, "delegate_to"):
        _GUEST_NODE
       for task, digest in (
           ("Ask whether Incus is still to be installed for {{ inventory_hostname }}",
            "2bf54dc2d9979c92"),
           ("Ask the Incus host of {{ inventory_hostname }} whether it exists",
            "48a33285f5241535"),
           ("Ask the Proxmox node of {{ inventory_hostname }} whether it exists",
            "dacbd2c44df5b62c"),
           ("Read the run state of {{ inventory_hostname }} on its Incus host",
            "ca2e2af688ff6e88"),
           ("Read the run state of {{ inventory_hostname }} on its Proxmox node",
            "136f6518c0188aad"))},
    **{(_GUEST_STATE, "guest_state.yml", "delegate", task, digest, "delegate_to"): _GUEST_NODE
       for task, digest in (
           ("Read the run state of {{ inventory_hostname }} on its Incus host",
            "45f066a056c04c25"),
           ("Read the run state of {{ inventory_hostname }} on its Proxmox node",
            "0e5b4f84acd67474"),
           ("Start {{ inventory_hostname }} on its Incus host", "4e53ef1039c2059a"),
           ("Stop {{ inventory_hostname }} on its Incus host", "e57333fcb111802b"),
           ("Start {{ inventory_hostname }} on its Proxmox node", "e76cb3d2a3f9fe88"),
           ("Stop {{ inventory_hostname }} on its Proxmox node", "b9a7a718986b6c79"))},
    # step-ca: the VPN CA's certificate into a temp file the CRL fetch checks the signer by.
    ("fundament.network.opnsense_converge", "tasks/converge_crl.yml", "apt-insecure",
     "Write the VPN CA's root the fetch checks the signer by", "9b89eeedf2ac20d7",
     "templated key: {{ opnsense_converge_crl.root }}"):
        "a CA certificate in a temp file, removed after the fetch; no apt text",
    # fundament.storage
    ("fundament.storage.nfs_server", "files/24-nfs-server.conf", "apt-insecure", "", "",
     "trusted = yes"):
        "gssproxy's service option, in a file written to /etc/gssproxy: no apt text",
    # The pack of a part asks each end at its address before anything is read.
    ("ansible_collections/fundament/storage/playbooks/pack_part.yml", "pack_part.yml", "shell",
     "Ask each end at its address", "d07e1ebe36775cea",
     "{{ fundament_play.pack.ssh + ['-o', 'ConnectTimeout=10', item.address, 'true'] }}"):
        "the run's own ssh with its configuration file and an address, both the runner's "
        "(fundament_play, bound from the model, never -e), and the literal command true: "
        "no word of a site reaches a shell",
}

# (owner, rule) -> why every hit of that rule in that role is its mechanism, for a role whose
# calls a task-by-task digest would only restate.
ROLE_EXCEPTIONS: dict[tuple[str, str], str] = {
    # network collection
    ("fundament.network.network_interfaces", "shell"):
        "the netplan apply, a literal script run async so it survives the SSH drop",
    ("fundament.network.opnsense_bootstrap", "shell"):
        "raw: the FreeBSD image has no Python, and interpreter discovery hangs",
    ("fundament.network.opnsense_bootstrap", "args"):
        "raw takes its command line as a string, literal but for canonical paths and a release",
    ("fundament.network.opnsense_bootstrap", "apt-insecure"):
        "config.xml renders on the controller into a seed; the role writes no apt text",
    ("fundament.network.opnsense_captive_portal", "apt-insecure"):
        "index.html renders on the controller into an upload; the role writes no apt text",
    ("fundament.network.interface_pinning", "apt-insecure"):
        "a .link under /etc/systemd/network, named by a validated interface name",
    ("fundament.network.ptp", "apt-insecure"):
        "a config under /etc/linuxptp, named by a validated interface name",
    ("fundament.network.wg_fallback_ssh", "apt-insecure"):
        "a JSON settings file at a canonical path option; no apt key in it",
    ("fundament.network.wireguard", "apt-insecure"):
        "the wg-quick files under /etc/wireguard, mode 0600",
    ("fundament.network.dns_zone", "apt-insecure"):
        "each zone's JSON settings and token under the config dir, named by a service name",
    ("fundament.network.netbird_inventory", "apt-insecure"):
        "the mesh inventory's report renders on the controller into the run's output "
        "directory; the role writes no apt text",
    ("fundament.network.opnsense_bootstrap", "delegate"):
        "the reboot is watched from the carrier, the one host that sees the box go down",
    ("fundament.network.opnsense_converge", "delegate"):
        "the API calls run where the appliance's management address answers, a per-host input",
    ("fundament.network.opnsense_captive_portal", "delegate"):
        "the API call runs where the appliance's management address answers, a per-host input",
    # fundament.storage: the pack of a part, the one role that works on two hosts.
    ("fundament.storage.pack", "delegate"):
        "the host that is read is the delegate, under the name the play gives it (the "
        "runner's, bound by address and key, never a site value); each stream and each line "
        "of what was sent runs on the literal localhost, the controller between the two",
    ("fundament.storage.pack", "shell"):
        "a stream is two ssh sessions of the run joined by one pipe on the controller, the "
        "archive's digest one pipeline on either host; every word a site value reaches is "
        "quoted, a remote command's twice",
    ("fundament.storage.pack", "apt-insecure"):
        "one JSON line per thing sent, into the file the play names on the controller; the "
        "role writes no apt text",
}

RULES = {
    "size": "a text file too long to scan, under templates/ or files/; a role's own are far "
            "smaller, and the scan costs memory by the token",
    "lex": "a string Jinja cannot tokenize, or a #jinja2: header that changes its delimiters",
    "format-call": ".format or .format_map: str.format reads attributes of its arguments",
    "format-filter": "the format filter: printf formatting of a value",
    "percent": "the % operator: modulo and printf formatting cannot be told apart",
    "dunder": "a name or string literal starting __: Python internals",
    "attr": "the attr filter: attribute access by a computed name",
    "computed-call": "a call of a computed subscript: a method chosen by a computed name",
    "lookup": "a lookup or query whose plugin is not named by a plain literal",
    "delegate": "delegate_to, local_action or delegate_facts: Ansible resolves the delegate "
                "by inventory name and overrides connection: local (no product role "
                "delegates, decision 49)",
    "connection": "a connection keyword, or any ansible_* set by task vars, set_fact, "
                  "defaults or vars: the task runs where and how it says, the controller "
                  "included",
    "hostvars": "hostvars other than hostvars[inventory_hostname]: another host's variables "
                "template in that host's context (decision 49)",
    "vars": "the vars magic or the vars lookup (with_vars too): a variable named by a computed "
            "string, another host's hostvars included",
    "target": "a magic name (inventory_hostname, hostvars, vars, groups, ...) assigned by "
              "set, for, with, macro, loop_var, register, vars or set_fact",
    "shell": "shell, raw, script, a command without argv, an action naming one, an argv that "
             "is not a literal list or whose program is templated, an argv that runs a "
             "shell (with or without -c), su, runuser, ssh, watch or an interpreter on an "
             "inline program (behind sudo, env, nice, timeout, find -exec, uv run, uvx and "
             "the other wrappers too), or the pipe or lines lookup (with_pipe, with_lines too): "
             "a shell reparses its argument",
    "include": "an include whose path is templated or leaves the role, or a role included "
               "by a templated or non-literal name",
    "regex-anchor": "a match or search pattern ending in $, which admits a trailing newline; "
                    "end it with \\Z",
    "apt-insecure": "an apt source or option that skips the signature check (trusted=yes, "
                    "allow-insecure, allow-weak, allow-downgrade-to-insecure, force-yes, "
                    "Dir::Etc::Trusted*, the apt and package modules' force, deb: from a URL "
                    "or dpkg force flags, deb822_repository's trusted or a key from a URL, "
                    "their apt.conf and module spellings), the metadata's expiry or date "
                    "check (check-valid-until, check-date off), or an apt option or source "
                    "text built by templating: an http mirror is admitted only because apt "
                    "verifies what it fetches (decisions 51 and 53)",
    "vars-file": "include_vars, vars_files, vars_from, vars_prompt or a public role "
                 "include: variables from another file, a prompt or another role's scope "
                 "outrank or join the role's own, unseen by the connection and target rules; "
                 "a role's variables come from its vars/ and defaults/ only (decision 53)",
    "validate": "a validate: of a write that is templated, does not start with an absolute "
                "program or runs a shell: it runs as root on the new file, split into words, "
                "so a templated part adds words as well as values (decision 58)",
    "environment": "a task's environment: that is not a literal mapping with literal names, "
                   "or that names a variable the loader, an interpreter or a shell reads "
                   "code, paths, options or trust from (ENV_REFUSED: LD_*, *_PRELOAD, PATH, "
                   "PYTHON*, OPENSSL_*, GLIBC_TUNABLES, PERL5*, NODE_OPTIONS, GIT_*, the "
                   "shells' and the CA bundles' names among them): it reaches every program "
                   "the task runs; values may be templated (decision 58)",
    "args": "a module's arguments, a task's args: or vars: given as a template or a string, "
            "a templated key in task arguments or vars, or module_defaults (no product role "
            "needs it, and its values become any module's arguments): Ansible resolves them "
            "into names and values (ansible_* included) no rule sees (decision 53)",
}
# Every spelling of an apt switch that turns the signature check off: the source option
# (one-line and deb822), the apt.conf key and the apt module's parameter.
# force-yes is apt-get's old switch past an unauthenticated package; Check-Valid-Until off
# lets a man in the middle replay old signed metadata from an http mirror (review M2), and
# Check-Date off admits metadata dated in the future; Dir::Etc::Trusted* names the keys
# apt trusts (decision 53).
# apt reads a boolean through StringToBool: yes/true/with/on/enable and
# no/false/without/off/disable, else strtol base 0 (01 and 0x1 are 1).
_ON = r"[\"']?\s*[=:]\s*[\"']?(yes|true|with|on|enable|0*[1-9][0-9]*|0x0*[1-9a-f][0-9a-f]*)\b"
_OFF = (r"[\"']?\s*[=:]?\s*[\"']?(no|false|without|off|disable|0+|0x0+)(?![0-9a-z])")
# dpkg's force flags beyond the conf* choice, in apt.conf (Dpkg::Options "--force-all"),
# an argv (-o Dpkg::Options::=--force-bad-verify) and a dpkg.cfg.d line (force-all).
_DPKG_FORCE = r"(?<![a-z])(--force-|^[^\S\n]*force-)(?!conf(def|old|new|miss|ask)\b)[a-z]"
APT_INSECURE = re.compile(
    r"trusted" + _ON + r"|allow[-_]?insecure|allow[-_]?weak|"
    r"allow[-_]?downgrade[-_]?to[-_]?insecure|allow[-_]?unauthenticated|force[-_]?yes|"
    r"dir::etc::trusted|gpgvcommand|min[-_]?validtime|valid[-_]?until[-_]?min|"
    r"check[-_]?valid[-_]?until" + _OFF +
    r"|check[-_]?date" + _OFF + "|" + _DPKG_FORCE,
    re.IGNORECASE | re.MULTILINE)
# The names of those switches whatever their value: a line naming one and templating any
# part of itself is refused, the value computed or not.
APT_SWITCH = re.compile(
    r"\btrusted\b|allow[-_]?(insecure|weak|downgrade|unauthenticated)|force[-_]?yes|"
    r"check[-_]?(valid[-_]?until|date)|dir::etc::trusted|gpgvcommand|dpkg::options|"
    r"--force-", re.IGNORECASE)
# Text that is apt configuration: an apt.conf key, a deb822 field, a one-line source.
APT_TEXT = re.compile(
    r"::|^[^\S\n]*(types|uris|suites|components|signed-by|enabled|architectures|trusted)\s*:|"
    r"^[^\S\n]*deb(-src)?\s", re.IGNORECASE | re.MULTILINE)
_BRACKET = re.compile(r"\[[^\]]*\]")
_JINJA = re.compile(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", re.DOTALL)
# dpkg's --force-<thing> flags that only choose between configuration file versions; every
# other force flag (force-all, force-bad-verify, force-depends, ...) is a hit.
DPKG_CONF_FORCE = frozenset({"confdef", "confold", "confnew", "confmiss", "confask"})


def apt_hits(text: str, apt_text: bool = False) -> list[tuple[str, str]]:
    """(rule, match) for every apt switch in one string that skips the signature check,
    the string's templated spellings included. `apt_text`: the string is written under
    /etc/apt or /etc/dpkg (or reads as apt configuration or sources): Jinja may then fill
    plain values only (apt_text_hits)."""
    hits = [("apt-insecure", m.group(0)) for m in APT_INSECURE.finditer(text)]
    if "{{" not in text and "{%" not in text and "{#" not in text:
        return hits
    glued = _JINJA.sub(_literals, text)
    hits += [("apt-insecure", f"templated: {m.group(0)}") for m in APT_INSECURE.finditer(glued)
             if m.group(0) not in text]
    for line in text.splitlines():
        if _found(_JINJA, line) and _found(APT_SWITCH, _JINJA.sub("", line)):
            hits.append(("apt-insecure", f"templated switch: {' '.join(line.split())}"))
    if apt_text or _found(APT_TEXT, _JINJA.sub("", text).replace("[::]", "")):
        hits += apt_text_hits(text)
    return hits


# The statements apt text may carry: a loop or a condition over values, nothing that binds
# a name ({% set %}, macro, call, filter blocks build text the scan cannot see).
_APT_BLOCKS = frozenset({"for", "endfor", "if", "elif", "else", "endif"})


def apt_text_hits(text: str) -> list[tuple[str, str]]:
    """Apt configuration or sources built by templating: a statement other than for/if, a
    templated key or option bracket, a line whose key is a statement's output, and an
    expression that computes text from a string literal (a filter, a method, `~` or `+`
    on one). Plain variables in value positions stay."""
    from jinja2 import Environment, TemplateSyntaxError

    hits = []
    for region in _JINJA.finditer(text):
        body = region.group(0)
        if body.startswith("{%"):
            words = body[2:-2].strip("-+ \t\n").split()
            if not words or words[0] not in _APT_BLOCKS:
                hits.append(("apt-insecure", f"templated apt text: {' '.join(body.split())}"))
            continue
        if not body.startswith("{{"):
            continue
        try:
            tokens = [t for t in Environment().lexer.tokenize(body) if t.type != "whitespace"]
        except TemplateSyntaxError:
            continue
        opened: list[str] = []  # the brackets enclosing each token
        for i, tok in enumerate(tokens):
            if tok.type == "lbracket" and i and tokens[i - 1].type in (
                    "name", "rbracket", "rparen", "string"):
                opened.append("subscript")  # x['key']: a lookup, not a literal list
            elif tok.type in ("lbracket", "lparen", "lbrace"):
                opened.append(tok.type)
            elif tok.type in ("rbracket", "rparen", "rbrace") and opened:
                opened.pop()
            if tok.type != "string":
                continue
            after = tokens[i + 1].type if i + 1 < len(tokens) else ""
            before = tokens[i - 1].type if i else ""
            if after in ("pipe", "dot", "tilde", "add", "lbracket") \
                    or before in ("tilde", "add") or opened[-1:] == ["lbracket"]:
                hits.append(("apt-insecure",
                             f"templated apt text: {' '.join(body.split())}"))
                break
    for line in text.splitlines():
        if _found(_JINJA, line) and _templated_key(line):
            hits.append(("apt-insecure", f"templated key: {' '.join(line.split())}"))
    return hits


def _found(pattern: re.Pattern[str], text: str) -> bool:
    """Does `pattern` occur anywhere in `text`: a lexical scan, not a value check."""
    return next(pattern.finditer(text), None) is not None


def _literals(match: re.Match[str]) -> str:
    """An expression or statement region replaced by its string literals, joined (a
    `{% set %}` builds text from them too); a comment by nothing."""
    from jinja2 import Environment, TemplateSyntaxError

    region = match.group(0)
    if region.startswith("{#"):
        return ""
    try:
        return "".join(str(t.value) for t in Environment().lexer.tokenize(region)
                       if t.type == "string")
    except TemplateSyntaxError:
        return ""


def _templated_key(line: str) -> bool:
    """Is the key of an apt.conf or deb822 line, or a one-line source's option bracket,
    templated? A line of for/if statements alone and a quoted list element are values."""
    text = line.strip()
    if not text or text.startswith(("//", "#", '"')):
        return False
    if not _JINJA.sub("", text).strip():  # statements alone, or one expression: the key
        return any(m.group(0).startswith("{{") for m in _JINJA.finditer(text))
    if any(_found(_JINJA, b.group(0)) for b in _BRACKET.finditer(text)):
        return True
    while text.startswith("{%"):  # a leading statement's output joins the key
        close = text.find("%}")
        text = text[close + 2:].lstrip() if close != -1 else ""
        if text and not text.startswith(("{%", "{{")):
            return True
    key = re.split(r"[\s\"{=]|(?<!:):(?!:)", _JINJA.sub(lambda m: "\0" * len(m.group(0)), text),
                   maxsplit=1)[0]
    return "\0" in key


YAML_DIRS = ("tasks", "handlers", "defaults", "vars", "meta")
VAR_DIRS = frozenset({"defaults", "vars"})
YAML_SUFFIXES = frozenset({".yml", ".yaml", ".json", ""})
CONDITIONALS = frozenset({"when", "changed_when", "failed_when", "until"})
_MODULE_PREFIXES = ("", "ansible.builtin.", "ansible.legacy.")


def _modules(*names: str) -> frozenset[str]:
    return frozenset(p + m for p in _MODULE_PREFIXES for m in names)


ASSERT = _modules("assert")
SHELLS = _modules("shell", "raw", "script")
COMMANDS = _modules("command")
SET_FACT = _modules("set_fact")
VARS_FILES = _modules("include_vars") | {"vars_files"}
# The apt module's `force` "implies allow_unauthenticated" (ansible-core modules/apt.py);
# the package action hands every argument to apt; deb822_repository has module booleans.
APT_MODULES = _modules("apt", "package")
DEB822 = _modules("deb822_repository")
APT_KEY = _modules("apt_key")
APT_CALLS = APT_MODULES | DEB822 | APT_KEY | _modules("apt_repository", "dpkg_selections")
# Modules writing a file whose destination decides whether its text is apt's.
WRITERS = _modules("template", "copy", "lineinfile", "blockinfile", "replace", "ini_file")
TEMPLATES = _modules("template")
# The text arguments of a writer, which land in its destination.
WRITER_TEXT = ("content", "line", "block", "replace", "regexp", "section", "option", "value")
APT_DIRS = ("/etc/apt", "/etc/dpkg")
# A task's keywords (ansible-core 2.21 Task, Block, Play, IncludeRole attributes, with
# listen and local_action): every other key of a task is its module.
KEYWORDS = frozenset({
    "action", "allow_duplicates", "always", "any_errors_fatal", "args", "async", "async_val",
    "become", "become_exe", "become_flags", "become_method", "become_user", "block",
    "changed_when", "check_mode", "collections", "connection", "debugger", "delay",
    "delegate_facts", "delegate_to", "diff", "environment", "fact_path", "failed_when",
    "force_handlers", "gather_facts", "gather_subset", "gather_timeout", "handlers", "hosts",
    "ignore_errors", "ignore_unreachable", "listen", "local_action", "loop", "loop_control",
    "loop_with", "max_fail_percentage", "module_defaults", "name", "no_log", "notify",
    "order", "poll", "port", "post_tasks", "pre_tasks", "public", "register", "remote_user",
    "rescuable", "rescue", "retries", "roles", "rolespec_validate", "run_once", "serial",
    "strategy", "tags", "tasks", "throttle", "timeout", "until", "validate_argspec", "vars",
    "vars_files", "vars_prompt", "when"})
# The keys holding a list of tasks (or of plays' tasks).
TASK_LISTS = ("block", "rescue", "always", "tasks", "pre_tasks", "post_tasks", "handlers")
TASK_INCLUDES = _modules("include_tasks", "import_tasks", "include")
ROLE_INCLUDES = _modules("include_role", "import_role")
FROM_KEYS = ("tasks_from", "vars_from", "defaults_from", "handlers_from")
# run_once with delegation is a delegate_to; delegate_facts only means anything with one.
DELEGATES = frozenset({"delegate_to", "local_action", "delegate_facts"})
ACTIONS = frozenset({"action", "local_action"})
CONNECTION_KEYS = frozenset({"connection", "ansible_connection"})
# Magic names a role never assigns: the hostvars rule trusts inventory_hostname.
TARGETS = frozenset({"inventory_hostname", "inventory_hostname_short", "hostvars", "vars",
                     "groups", "group_names", "play_hosts", "ansible_play_hosts",
                     "ansible_play_hosts_all", "ansible_play_batch", "role_path",
                     "playbook_dir", "omit"})
LOOKUPS = frozenset({"lookup", "query", "q"})
SHELL_BINS = frozenset({"sh", "bash", "dash", "zsh", "ksh", "mksh", "ash", "csh", "tcsh",
                        "fish", "yash", "posh"})
# Programs that run the rest of their argv: a shell behind one is a shell.
WRAPPERS = frozenset({"env", "sudo", "doas", "nice", "ionice", "timeout", "flock", "nohup",
                      "setsid", "stdbuf", "chrt", "xargs", "busybox", "taskset", "unshare",
                      "nsenter", "chroot", "systemd-run", "runcon", "setpriv", "time",
                      "script", "pkexec", "exec"})
# They hand their command to a shell: su and runuser a login shell, ssh the remote one,
# watch `sh -c`.
SHELL_LAUNCHERS = frozenset({"su", "runuser", "ssh", "watch"})
FIND_EXEC = frozenset({"-exec", "-execdir", "-ok", "-okdir"})
# python*, perl, ruby, node and the like run an inline program after -c or -e.
INTERPRETER = re.compile(r"(python[0-9.]*|pypy[0-9.]*|perl[0-9.]*|ruby[0-9.]*|node|nodejs"
                         r"|php[0-9.]*|lua[0-9.]*|tclsh[0-9.]*|wish|awk|gawk|mawk|nawk)")
# The flags that take an inline program, and the options that take an argument (skipped).
_SH_ARGS = frozenset({"-o", "+o", "-O", "+O", "--rcfile", "--init-file"})
INLINE = {**{s: ("c", _SH_ARGS) for s in SHELL_BINS},
          "su": ("c", frozenset({"-s", "-g", "-G", "--shell", "--group"})),
          "runuser": ("c", frozenset({"-s", "-g", "-G", "-u", "--shell", "--group"}))}
LONG_INLINE = frozenset({"--command", "--eval", "--exec"})
SHELL_LOOKUPS = frozenset({"pipe", "lines"})
OVERRIDE = "#jinja2:"
REGEX_TESTS = frozenset({"match", "search", "regex_search"})


def _tokens(text: str, expression: bool) -> list[Any]:
    from jinja2 import Environment

    source = "{{ " + text + " }}" if expression else text
    return [t for t in Environment().lexer.tokenize(source) if t.type != "whitespace"]


def _shown(tokens: list[Any]) -> str:
    return " ".join(str(t.value) for t in tokens)


def _plugin(name: str) -> str:
    for prefix in ("ansible.builtin.", "ansible.legacy."):
        name = name.removeprefix(prefix)
    return name


def _closing(tokens: list[Any], i: int) -> int:
    """The index of the bracket closing the one at `i`, or the last index."""
    depth = 0
    for j in range(i, len(tokens)):
        if tokens[j].type in ("lbracket", "lparen", "lbrace"):
            depth += 1
        elif tokens[j].type in ("rbracket", "rparen", "rbrace"):
            depth -= 1
            if depth == 0:
                return j
    return len(tokens) - 1


def _block_targets(block: list[Any]) -> list[str]:
    """The magic names a `{% set/for/with/macro/call %}` statement assigns."""
    if not block or block[0].type != "name":
        return []
    head, rest = block[0].value, block[1:]
    if head in ("set", "for"):
        stop = "assign" if head == "set" else "in"
        region = []
        for tok in rest:
            if tok.type == stop or (tok.type == "name" and tok.value == stop):
                break
            region.append(tok)
    elif head == "with":
        region = [t for n, t in enumerate(rest)
                  if n + 1 < len(rest) and rest[n + 1].type == "assign"]
    elif head in ("macro", "call"):
        region = rest
    else:
        return []
    return [t.value for t in region if t.type == "name" and t.value in TARGETS]


def _inline(name: str, words: list[str]) -> bool:
    """`words` follow the program `name`: does it run an inline program?"""
    if name.endswith("awk"):  # its first operand is the program
        return True
    flag, takes_arg = INLINE[name] if name in INLINE else _interpreter(name)
    skip = False
    for word in words:
        if skip:
            skip = False
            continue
        if word == "--" or not word.startswith(("-", "+")):
            # a script or command word: for su, a later -c still counts
            if name in ("su", "runuser"):
                continue
            return False
        if word.startswith("--"):
            if word.split("=", 1)[0] in LONG_INLINE:
                return True
            skip = word in takes_arg
            continue
        if any(f in word[1:] for f in flag):
            return True
        skip = word in takes_arg
    return False


def _interpreter(name: str) -> tuple[str, frozenset[str]]:
    return "ceE", frozenset({"-m", "-W", "-X", "-I", "-r", "-M"})


def shell_argv(words: list[Any], wrapped: bool = False) -> bool:
    """An argv that runs a shell (with or without -c: a script on stdin, -s, /dev/stdin or
    a file is a shell too), su, runuser, ssh or watch (both hand their command to a
    shell), or an interpreter on an inline program, directly or behind any of the
    WRAPPERS, find's -exec, `uv run` or `uvx`; or whose first effective word is templated
    (a variable chooses the program)."""
    words = [str(w) for w in words]
    for i, word in enumerate(words):
        if i and len(word.split()) > 1 and shell_argv(word.split() + words[i + 1:], True):
            return True  # env -S 'sh -c ...' splits its string into an argv
        if _templated(word) and (i == 0 or wrapped):
            return True
        name = os.path.basename(word)
        if name in SHELL_BINS or name in SHELL_LAUNCHERS:
            return True
        if INTERPRETER.fullmatch(name):
            return _inline(name, words[i + 1:])
        if name == "find":
            rest = words[i + 1:]
            starts = [n for n, w in enumerate(rest) if w in FIND_EXEC]
            return any(shell_argv(rest[n + 1:]) for n in starts)
        if name == "uv" and "run" in words[i + 1:i + 2]:
            return shell_argv(words[i + 2:], True)
        if name == "uvx":
            return shell_argv(words[i + 1:], True)
        if name in WRAPPERS:
            wrapped = True
        elif not wrapped:
            return False
    return False


def form(value: Any) -> str:
    """The exception form of a construct: a string with its whitespace collapsed, a list as
    JSON."""
    if isinstance(value, str):
        return " ".join(value.split())
    return json.dumps(value)


def _list_literal(tokens: list[Any], i: int) -> list[str]:
    """The leading plain string elements of the list literal opening at `i`."""
    out, j = [], i + 1
    while j + 1 < len(tokens) and tokens[j].type == "string" \
            and tokens[j + 1].type in ("comma", "rbracket"):
        out.append(str(tokens[j].value))
        if tokens[j + 1].type == "rbracket":
            break
        j += 2
    return out


def jinja_hits(text: str, expression: bool = False) -> list[tuple[str, str]]:
    """(rule, token) for every hit in one string, lexed as an expression or a template."""
    from jinja2 import TemplateSyntaxError

    if OVERRIDE in text:
        return [("lex", OVERRIDE)]
    try:
        tokens = _tokens(text, expression)
    except TemplateSyntaxError as exc:
        return [("lex", str(exc).splitlines()[0])]
    kinds = [tok.type for tok in tokens]
    for begin, end in (("variable_begin", "variable_end"), ("block_begin", "block_end")):
        if kinds.count(begin) != kinds.count(end):  # the lexer ends an open region at EOF
            return [("lex", f"an unclosed {begin.split('_')[0]} region")]
    hits = []
    for i, tok in enumerate(tokens):
        before = tokens[i - 1].type if i else None
        after = tokens[i + 1:i + 4]
        if tok.type == "block_begin":
            end = next((j for j in range(i, len(tokens)) if tokens[j].type == "block_end"),
                       len(tokens))
            hits += [("target", name) for name in _block_targets(tokens[i + 1:end])]
        elif tok.type == "name":
            if tok.value == "hostvars":
                own = before != "dot" and [(t.type, t.value) for t in after] == [
                    ("lbracket", "["), ("name", "inventory_hostname"), ("rbracket", "]")]
                if not own:
                    hits.append(("hostvars", _shown(tokens[max(i - 1, 0):i + 4])))
            elif tok.value == "vars" and before != "dot":
                hits.append(("vars", _shown(tokens[i:i + 3])))
            elif tok.value in LOOKUPS and before != "dot" and after[:1] \
                    and after[0].type == "lparen":
                arg = after[1] if len(after) > 1 else None
                plain = arg is not None and arg.type == "string" and len(after) > 2 \
                    and after[2].type in ("comma", "rparen")
                if not plain:
                    hits.append(("lookup", _shown(tokens[i:i + 4])))
                elif _plugin(str(arg.value)) == "vars":
                    hits.append(("vars", f"{tok.value}('{arg.value}')"))
                elif _plugin(str(arg.value)) in SHELL_LOOKUPS:
                    hits.append(("shell", f"{tok.value}('{arg.value}')"))
            elif tok.value in ("format", "format_map"):
                hits.append(("format-call" if before == "dot" else "format-filter", tok.value))
            elif tok.value == "attr" and before != "dot":
                hits.append(("attr", tok.value))
            elif tok.value.startswith("__"):
                hits.append(("dunder", tok.value))
            elif tok.value in REGEX_TESTS and before != "dot":
                literal = next((t for t in after[:2] if t.type == "string"), None)
                if literal is not None and str(literal.value).endswith("$"):
                    hits.append(("regex-anchor", str(literal.value)))
        elif tok.type == "lbracket" and before not in ("name", "rbracket", "rparen", "string") \
                and shell_argv(_list_literal(tokens, i)):
            hits.append(("shell", form(text)))
        elif tok.type == "lbracket" and before in ("name", "rbracket", "rparen", "string"):
            close = _closing(tokens, i)
            inner = tokens[i + 1:close]
            plain = len(inner) == 1 and (inner[0].type in ("string", "integer") or (
                inner[0].type == "name" and inner[0].value == "inventory_hostname"))
            if not plain and close + 1 < len(tokens) and tokens[close + 1].type == "lparen":
                hits.append(("computed-call", _shown(tokens[i:close + 2])))
        elif tok.type == "string":
            value = str(tok.value)
            if value.startswith("__"):
                hits.append(("dunder", value))
            elif value == "hostvars":  # vars['hostvars'], a subscript key
                hits.append(("hostvars", value))
            elif value in ("format", "format_map"):
                hits.append(("format-call", value))
        elif tok.type == "mod":
            hits.append(("percent", "%"))
    return hits


def _walk(node: Any, path: tuple[Any, ...] = ()) -> Iterator[tuple[tuple[Any, ...], Any]]:
    """Every (key path, value) below `node`, keys yielded as values of their own."""
    yield path, node
    if isinstance(node, dict):
        for key, value in node.items():
            yield (*path, key, "<key>"), key
            yield from _walk(value, (*path, key))
    elif isinstance(node, list):
        for n, value in enumerate(node):
            yield from _walk(value, (*path, n))


def _expression(path: tuple[Any, ...]) -> bool:
    """A string under a conditional key, or an assert's `that`, is an expression."""
    keys = [k for k in path if isinstance(k, str)]
    if any(k in CONDITIONALS for k in keys):
        return True
    return any(k == "that" and i and keys[i - 1] in ASSERT for i, k in enumerate(keys))


def _action_words(arg: Any) -> list[str]:
    """[module, rest of the words] of an `action:`: its string, or a mapping's `module`, which
    Ansible splits the same way (`{module: "shell id"}` is `shell` with `id`)."""
    return str(arg.get("module", "") if isinstance(arg, dict) else arg).split(None, 1)


def action_module(arg: Any) -> str:
    """The module an `action:`/`local_action:` names, in its string or mapping form."""
    return next(iter(_action_words(arg)), "") if isinstance(arg, dict | str) else ""


def _kv(text: str) -> dict[str, str]:
    """The key=value words of a free-form module argument."""
    return {k: v.strip("'\"") for k, sep, v in (w.partition("=") for w in text.split()) if sep}


def _false(value: Any) -> bool:
    """Ansible's false spellings; a templated value is not one (it is computed)."""
    if value is None or isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value == 0
    return str(value).strip().lower() in ("", "no", "false", "0", "off", "n", "f")


def _call_args(mapping: dict, key: Any, arg: Any) -> tuple[str, dict[str, Any]]:
    """The module of one task key and every argument it gets: the mapping or the free-form
    k=v words, a nested `args:`, the task-level `args:`; `action:` names the module inside."""
    if key in ACTIONS:
        module = action_module(arg)
        args = {k: v for k, v in arg.items() if k != "module"} if isinstance(arg, dict) else {}
        args.update(_kv("".join(_action_words(arg)[1:])))
    else:
        module = str(key)
        args = dict(arg) if isinstance(arg, dict) else _kv(arg) if isinstance(arg, str) else {}
    for extra in (args.pop("args", None), mapping.get("args")):
        if isinstance(extra, dict):
            args.update(extra)
        elif isinstance(extra, str):
            args.update(_kv(extra))
    return module, args


def _apt_call(mapping: dict, key: Any, arg: Any) -> list[str]:
    """Why one apt, package or deb822_repository call skips a check, if it does. The
    package action copies every argument to apt, so it is judged as apt."""
    module, args = _call_args(mapping, key, arg)
    found = []
    if module in APT_MODULES:
        if not _false(args.get("force")):
            found.append(f"{module} force: {args.get('force')!r}")
        deb = args.get("deb")
        if deb is not None and ("://" in str(deb) or _templated(str(deb))):
            found.append(f"{module} deb: {deb!r}")
        options = args.get("dpkg_options")
        if options is not None:
            flags = [f.strip() for f in str(options).split(",")]
            if _templated(str(options)) or any(
                    f.startswith("force-") and f[6:] not in DPKG_CONF_FORCE for f in flags):
                found.append(f"{module} dpkg_options: {options!r}")
    if module in APT_KEY:
        url = args.get("url")
        if url is not None and ("://" in str(url) or _templated(str(url))):
            found.append(f"{module} url: {url!r}")
    if module in DEB822:
        if not _false(args.get("trusted")):
            found.append(f"{module} trusted: {args.get('trusted')!r}")
        until = args.get("check_valid_until")
        if until is not None and (_false(until) or _templated(str(until))):
            found.append(f"{module} check_valid_until: {until!r}")
        key_ref = args.get("signed_by")
        if key_ref is not None and ("://" in str(key_ref) or _templated(str(key_ref))):
            found.append(f"{module} signed_by: {key_ref!r}")
    return found


def _outside_apt(dest: Any) -> bool:
    """A literal absolute destination outside /etc/apt and /etc/dpkg once normalised, or a
    templated name under a literal directory that holds neither (`/etc/systemd/system/
    {{ unit }}.service`): the literal part alone decides, so `/etc/{{ x }}` is no such."""
    if not isinstance(dest, str) or not dest.startswith("/"):
        return False
    if not _templated(dest):
        norm = posixpath.normpath("/" + dest.lstrip("/"))
        return not any(norm == d or norm.startswith(d + "/") for d in APT_DIRS)
    literal = re.split(r"\{\{|\{%", dest, maxsplit=1)[0].rpartition("/")[0]
    if ".." in literal.split("/"):
        return False
    norm = posixpath.normpath("/" + literal.lstrip("/"))
    return not any(norm == d or norm.startswith(d + "/") or d.startswith(norm.rstrip("/") + "/")
                   for d in APT_DIRS)


# A computed argv whose program is a literal first word of a literal list: the arguments vary,
# the program does not, and no shell reparses them.
_LITERAL_HEAD = re.compile(r"\s*\{\{\s*\[\s*['\"]([\w./-]+)['\"]\s*,")


def _literal_program(arg: Any) -> bool:
    found = _LITERAL_HEAD.match(arg) if isinstance(arg, str) else None
    if found is None or arg.count("{{") != 1:
        return False
    name = os.path.basename(found[1])
    return not (name in SHELL_BINS or name in SHELL_LAUNCHERS or name in WRAPPERS
                or name in ("find", "uv", "uvx") or INTERPRETER.fullmatch(name))


def _templated(value: str) -> bool:
    return "{{" in value or "{%" in value


# Names whose value a dynamic loader, libc, an interpreter, a library or a shell takes code,
# a search path or options from: an environment: naming one runs what the value says in
# every program of the task (PATH picks the programs themselves, OPENSSL_CONF loads engines,
# GIT_* runs hooks, pagers and ssh commands).
ENV_REFUSED = re.compile(r"LD_.*|.*_PRELOAD|PYTHON.*|BASH_ENV|ENV|ZDOTDIR|SHELLOPTS|"
                         r"BASH_FUNC_.*|GCONV_PATH|NLSPATH|LOCPATH|GLIBC_TUNABLES|PATH|"
                         r"OPENSSL_.*|PERL5.*|PERLLIB|RUBYOPT|RUBYLIB|NODE_OPTIONS|NODE_PATH|"
                         r"GIT_.*|IFS|PS4|PROMPT_COMMAND|TMPDIR|HOSTALIASES|RES_OPTIONS|"
                         r"MALLOC_.*|SSL_CERT_.*|CURL_CA_BUNDLE|REQUESTS_CA_BUNDLE")


def _validate_refused(value: Any) -> bool:
    """A validate: is an argv in one string: literal words, an absolute program first, no
    shell."""
    if not isinstance(value, str) or _templated(value):
        return True
    words = value.split()
    return not words or not words[0].startswith("/") or shell_argv(words)


def _environment_refusals(arg: Any) -> list[str]:
    if not isinstance(arg, dict):
        return [f"not a literal mapping: {form(arg)}"]
    out = []
    for name in arg:
        if not isinstance(name, str) or _templated(name):
            out.append(f"templated name: {name!r}")
        elif ENV_REFUSED.fullmatch(name):
            out.append(f"refused name: {name}")
    return out


def include_target(key: Any, arg: Any) -> Any:
    """The file a task include names, in every form: its own key, or `action:` as a mapping
    or as words; None for any other key."""
    if key in TASK_INCLUDES:
        return include_file(arg)
    if key in ACTIONS and action_module(arg) in TASK_INCLUDES:
        words = _action_words(arg)[1:]
        return include_file(words[0] if words else arg)
    return None


def include_file(arg: Any) -> Any:
    if isinstance(arg, dict):
        return arg.get("file", arg.get("_raw_params"))
    if isinstance(arg, str):  # Ansible reads `file=...` words in the string form too
        words = _kv(arg)
        return words.get("file", words.get("_raw_params", arg))
    return arg


class _Scan:
    """The task-level rules over one parsed file; collects the files it includes."""

    def __init__(self, path: Path, role_dir: Path) -> None:
        self.path, self.role_dir = path, role_dir
        self.hits: list[tuple[str, str, tuple[Any, ...]]] = []
        self.includes: list[Path] = []
        self.at: tuple[Any, ...] = ()
        # (template source or None when computed, destination a literal outside APT_DIRS)
        self.writes: list[tuple[str | None, bool]] = []

    def hit(self, rule: str, detail: str) -> None:
        self.hits.append((rule, detail, self.at))

    def _include(self, key: str, value: Any) -> None:
        if not isinstance(value, str) or not value or _templated(value) \
                or "\n" in value or "\0" in value:
            self.hit("include", f"{key}: {value!r}")
            return
        inside = os.path.realpath(self.role_dir)
        candidates = [self.path.parent / value, self.role_dir / "tasks" / value]
        for candidate in candidates:
            real = os.path.realpath(candidate)
            if real != inside and not real.startswith(inside + os.sep):
                self.hit("include", f"{key}: {value!r} leaves the role")
                return
        found = next((c for c in candidates if c.is_file()), None)
        if found is not None:
            self.includes.append(found)

    def args_rules(self, data: Any, path: tuple[Any, ...] = ()) -> None:
        """The arguments of every task (block, play) in a task list: never a template or a
        string where Ansible resolves names, never a templated key."""
        if not isinstance(data, list):
            return
        for n, task in enumerate(data):
            if not isinstance(task, dict):
                continue
            self.at = (*path, n)
            for key, arg in task.items():
                module = key not in KEYWORDS and not str(key).startswith("with_")
                if (module or key in ACTIONS) and isinstance(arg, str) and _templated(arg):
                    self.hit("args", f"{key}: {form(arg)}")
                if key in ("args", "vars") and arg is not None and not isinstance(arg, dict):
                    self.hit("args", f"{key}: {form(arg)}")
                if (module or key in ("args", "vars")) and isinstance(arg, dict):
                    self.hits += [("args", f"{key} key: {k}", self.at) for k in arg
                                  if isinstance(k, str) and _templated(k)]
                if (module or key == "args") and isinstance(arg, dict) and "validate" in arg \
                        and _validate_refused(arg["validate"]):
                    self.hit("validate", f"{key} validate: {form(arg['validate'])}")
                if key == "environment":
                    for detail in _environment_refusals(arg):
                        self.hit("environment", detail)
                if module and key in APT_CALLS and isinstance(arg, str):
                    # k=v words: Ansible's quoting and spacing rules, not the scan's
                    self.hit("apt-insecure", f"{key}: free-form arguments {form(arg)!r}; "
                             "an apt module takes a mapping")
                called = action_module(arg) if key in ACTIONS else str(key) if module else ""
                if called in WRITERS or called in ROLE_INCLUDES:
                    name, args = _call_args(task, key, arg)
                    if called in WRITERS:
                        self._writer(name, args)
                    elif "public" in args and not _false(args["public"]):
                        self.hit("vars-file", f"{name} public: {args['public']!r}")
            for key in TASK_LISTS:
                self.args_rules(task.get(key), (*path, n, key))

    def _writer(self, module: str, args: dict) -> None:
        """A write whose destination is not a literal outside /etc/apt and /etc/dpkg is an
        apt write: its text arguments and its template are apt text. A computed
        destination (a variable, a built path, a set_fact) can name either."""
        safe = _outside_apt(args.get("dest", args.get("path")))
        if module in TEMPLATES:
            src = args.get("src")
            self.writes.append((src if isinstance(src, str) and not _templated(src)
                                else None, safe))
        if not safe:
            for key in WRITER_TEXT:
                if isinstance(args.get(key), str):
                    self.hits += [(r, d, self.at) for r, d in apt_text_hits(args[key])]

    def task_rules(self, data: Any) -> None:
        for path, value in _walk(data):
            if not isinstance(value, dict):
                continue
            self.at = path
            for key, arg in value.items():
                self._key(value, key, arg)

    def _key(self, mapping: dict, key: Any, arg: Any) -> None:
        if key in DELEGATES:
            self.hit("delegate", str(key))
        # The lookup of that name, in a loop: with_<name>, and the key Ansible rewrites it to.
        if key == "loop_with" or (isinstance(key, str) and key.startswith("with_")):
            plugin = _plugin(str(arg) if key == "loop_with" else key.removeprefix("with_"))
            if plugin == "vars":
                self.hit("vars", f"{key}: {plugin}")
            elif plugin in SHELL_LOOKUPS:
                self.hit("shell", f"{key}: {plugin}")
            elif key == "loop_with" and _templated(plugin):
                self.hit("lookup", f"{key}: {plugin}")
        if key in ACTIONS and action_module(arg) in SHELLS | COMMANDS:
            self.hit("shell", f"{key}: {action_module(arg)}")
        # `shell` beside create_home is the user module's login shell, no command (identity).
        if key in SHELLS and "create_home" not in mapping:
            self.hit("shell", str(key))
        elif key in COMMANDS and not (isinstance(arg, dict) and "argv" in arg) and not (
                isinstance(mapping.get("args"), dict) and "argv" in mapping["args"]):
            self.hit("shell", f"{key} without argv")
        if key == "argv":
            if not isinstance(arg, list):  # computed: a variable, a vars file, a Jinja list
                if not _literal_program(arg):
                    self.hit("shell", form(arg))
            elif shell_argv(arg):
                self.hit("shell", form(arg))
        if key in CONNECTION_KEYS:
            self.hit("connection", f"{key}: {arg!r}")
        if key in SET_FACT or key == "vars":
            names: Any = arg if isinstance(arg, dict) else {}
            if isinstance(arg, str):  # set_fact's key=value form
                names = {part.split("=", 1)[0]: None for part in arg.split() if "=" in part}
            self.hits += [("target", f"{key}: {n}", self.at) for n in names if n in TARGETS]
            self.hits += [("connection", f"{key}: {n}", self.at) for n in names
                          if isinstance(n, str) and n.startswith("ansible_")]
        if key in VARS_FILES or (key in ACTIONS and action_module(arg) in VARS_FILES):
            self.hit("vars-file", str(key) if key in VARS_FILES
                     else f"{key}: {action_module(arg)}")
        if key in APT_CALLS or (key in ACTIONS and action_module(arg) in APT_CALLS):
            for detail in _apt_call(mapping, key, arg):
                self.hit("apt-insecure", detail)
        if key == "loop_control" and isinstance(arg, dict):
            self.hits += [("target", f"{k}: {arg[k]}", self.at)
                          for k in ("loop_var", "index_var") if arg.get(k) in TARGETS]
        if key == "register" and isinstance(arg, str) and arg in TARGETS:
            self.hit("target", f"register: {arg}")
        if key in TASK_INCLUDES or (key in ACTIONS and action_module(arg) in TASK_INCLUDES):
            self._include(str(key), include_target(key, arg))
        if key in ROLE_INCLUDES:
            role = arg.get("name") if isinstance(arg, dict) else arg
            if not isinstance(role, str) or not role or _templated(role):
                self.hit("include", f"{key} name {role!r}")
        if key in ("vars_from", "vars_prompt"):  # a roles: entry, an include's, a play's
            self.hit("vars-file", f"{key}: {arg!r}")
        if key == "module_defaults":
            self.hit("args", f"module_defaults: {form(arg)}")
        if key in ROLE_INCLUDES and isinstance(arg, dict):
            for k in FROM_KEYS:
                if k in arg:
                    v = arg[k]
                    if not isinstance(v, str) or _templated(v) or v.startswith("/") \
                            or ".." in v.split("/"):
                        self.hit("include", f"{k}: {v!r}")


def _canon(node: Any) -> Any:
    """A JSON-ready copy: keys as strings (YAML admits numbers and booleans as keys)."""
    if isinstance(node, dict):
        return {str(k): _canon(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_canon(v) for v in node]
    return node if isinstance(node, (int, float, bool)) or node is None else str(node)


def task_digest(task: Any) -> str:
    """The digest of a whole task: canonical JSON of every key after YAML resolved its
    merge keys and aliases. An exception keyed on it dies with any change to the task,
    an added vars:, environment: or become_exe included."""
    text = json.dumps(_canon(task), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _task(data: Any, path: tuple[Any, ...], digests: dict[int, str]) -> tuple[str, str]:
    """(name, digest) of the innermost task or play on `path` (a mapping that is a list
    item), or ("", "") outside any; `digests` holds each task's once, by identity."""
    found: Any = None
    node = data
    for step in path:
        if step == "<key>":
            break
        try:
            node = node[step]
        except (KeyError, IndexError, TypeError):
            break
        if isinstance(node, dict) and isinstance(step, int):
            found = node
    if found is None:
        return "", ""
    name = found.get("name")
    if id(found) not in digests:
        digests[id(found)] = task_digest(found)
    return (name if isinstance(name, str) else ""), digests[id(found)]


def file_hits(path: Path, kind: str, role_dir: Path | None = None, *,
              apt_text: bool = False, writes: list[tuple[str | None, bool]] | None = None
              ) -> tuple[list[tuple[str, str, str, str]], list[Path]]:
    """Every (rule, detail, task name) in one file and the files it includes; `kind` is
    `tasks` (a task list), `vars` (defaults, vars: their top-level names are assignments),
    `yaml` (meta) or `template`. The task rules apply to every YAML kind. `apt_text`: a
    template not proven to be written outside /etc/apt and /etc/dpkg; `writes` collects
    the template writes of task files (apt_template)."""
    if kind == "file":  # shipped verbatim: only what it writes onto the host matters
        try:
            text = path.read_text(encoding="utf-8", errors="strict")
        except UnicodeDecodeError:
            return [], []  # a wheel or another binary carries no apt source
        if path.stat().st_size > MAX_TEXT:
            return [("size", f"{path.stat().st_size} bytes, over {MAX_TEXT}", "", "")], []
        return [(r, d, "", "") for r, d in apt_hits(text)], []
    if kind == "template":
        if path.stat().st_size > MAX_TEXT:
            return [("size", f"{path.stat().st_size} bytes, over {MAX_TEXT}", "", "")], []
        text = path.read_text(encoding="utf-8", errors="strict")
        apt_text = apt_text or path.suffix in (".sources", ".list") \
            or path.name.endswith((".sources.j2", ".list.j2"))
        return [(r, d, "", "") for r, d in jinja_hits(text) + apt_hits(text, apt_text)], []
    try:
        data = load_bounded(path, RoleLoader)
    except (yaml.YAMLError, ValueError) as exc:
        first = str(exc).splitlines()[0]
        return [("lex", f"does not parse as YAML: {first}", "", "")], []
    scan = _Scan(path, role_dir or path.parent)
    scan.task_rules(data)
    if kind == "tasks":
        scan.args_rules(data)
        if writes is not None:
            writes += scan.writes
    scan.at = ()
    if isinstance(data, dict):  # defaults, vars, meta: a templated name is no name
        scan.hits += [("args", f"key: {n}", ()) for n in data
                      if isinstance(n, str) and _templated(n)]
    if kind == "vars" and isinstance(data, dict):
        scan.hits += [("target", str(n), ()) for n in data if n in TARGETS]
        scan.hits += [("connection", str(n), ()) for n in data if n in CONNECTION_KEYS
                      or (isinstance(n, str) and n.startswith("ansible_"))]
    # By value: an alias is one string, read at every use.
    apt: dict[str, list[tuple[str, str]]] = {}
    jinja: dict[tuple[str, bool], list[tuple[str, str]]] = {}
    for where, value in _walk(data):
        if isinstance(value, str):  # an unsafe value is never rendered, but still written
            if value not in apt:
                apt[value] = apt_hits(value)
            scan.hits += [(r, d, where) for r, d in apt[value]]
        if isinstance(value, str) and not isinstance(value, UnsafeText):
            key = (value, _expression(where))
            if key not in jinja:
                jinja[key] = jinja_hits(*key)
            scan.hits += [(r, d, where) for r, d in jinja[key]]
    digests: dict[int, str] = {}
    return [(r, d, *_task(data, at, digests)) for r, d, at in scan.hits], scan.includes


def apt_template(source: str, writes: list[tuple[str | None, bool]]) -> bool:
    """Is the template `source` (its path under templates/) apt text: unless some task
    writes it and every write of it, and every write of a computed source, has a literal
    destination outside /etc/apt and /etc/dpkg."""
    mine = [safe for src, safe in writes if src == source]
    computed = [safe for src, safe in writes if src is None]
    return not (mine or computed) or not all(mine + computed)


def _computed_writers(writes: list[tuple[str | None, bool]], inner: str) -> str:
    """The cause of a template's apt reading, in words: its own computed write, or one of a
    computed source that could be it, or no write of it at all."""
    source = inner.removeprefix("templates/")
    if any(src == source and not safe for src, safe in writes):
        return "this template's own task"
    if any(src is None and not safe for src, safe in writes):
        return "a task with a computed `src`, which can be this template"
    return "no task writes it, so nothing rules that out"


def _files(role_dir: Path) -> Iterator[tuple[Path, str]]:
    for sub in YAML_DIRS:
        kind = "vars" if sub in VAR_DIRS else "tasks" if sub in ("tasks", "handlers") \
            else "yaml"
        for path in sorted((role_dir / sub).rglob("*")):
            if path.is_file() and path.suffix in YAML_SUFFIXES:
                yield path, kind
    for path in sorted((role_dir / "templates").rglob("*")):
        if path.is_file():
            yield path, "template"
    for path in sorted((role_dir / "files").rglob("*")):
        if path.is_file():
            yield path, "file"


def surface_problems(root: Path, target: Path, name: str | None) -> list[str]:
    """Every surface problem of a role (`target` its directory, `name` its FQCN) or of a
    playbook (`target` the file, `name` None), exceptions applied."""
    if name is None:
        owner = target.relative_to(root).as_posix()
        files, base = [(target, "tasks")], target.parent
    else:
        owner, files, base = name, list(_files(target)), target
    problems: list[str] = []
    used: set[tuple[str, str, str, str, str, str]] = set()
    writes: list[tuple[str | None, bool]] = []
    seen = {(p.resolve(), k) for p, k in files}
    # Every task file before any template: a template's apt context is where a task
    # writes it.
    queue = sorted(files, key=lambda f: f[1] in ("template", "file"))
    while queue:
        path, kind = queue.pop(0)
        inner = path.resolve().relative_to(base.resolve()).as_posix()
        apt_text = kind == "template" and apt_template(
            path.resolve().relative_to((base / "templates").resolve()).as_posix(), writes)
        try:
            hits, includes = file_hits(path, kind, base, apt_text=apt_text, writes=writes)
        except Deadline:
            raise Deadline(f"{owner}: {inner}") from None
        except (OSError, ValueError, RecursionError) as exc:
            problems.append(f"{owner}: {inner}: lex: unreadable ({exc})")
            continue
        for included in includes:
            if (included.resolve(), "tasks") not in seen:
                seen.add((included.resolve(), "tasks"))
                queue.insert(0, (included, "tasks"))
        for rule, detail, task, digest in hits:
            key = (owner, inner, rule, task, digest, detail)
            if key in EXCEPTIONS:
                used.add(key)
                continue
            if (owner, rule) in ROLE_EXCEPTIONS:
                continue
            where = f" (task {task!r}, digest {digest})" if digest else ""
            cause = RULES[rule]
            if apt_text and rule == "apt-insecure" and detail.startswith("templated"):
                cause = (f"read as apt text because a task writes a template to a computed "
                         f"`dest`, which can name /etc/apt ({_computed_writers(writes, inner)}); "
                         "write it to a literal path outside /etc/apt and /etc/dpkg, or template "
                         "plain values only")
            problems.append(f"{owner}: {inner}: {rule}: {detail!r}{where}; {cause}")
    problems += [f"{owner}: {inner}: {rule}: the surface exception for task {task!r} matches "
                 "nothing; delete it or restore the exempted form"
                 for (who, inner, rule, task, digest, form_) in sorted(EXCEPTIONS)
                 if who == owner and (who, inner, rule, task, digest, form_) not in used]
    return list(dict.fromkeys(problems))
