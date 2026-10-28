"""The role-surface check: a lexical check over a role's own code against the constructs
through which a site value reaches a second template language, a shell, the controller or
another host's variables (decisions 48 and 49).

A role option is untrusted data, never rendered; what a role's trusted expressions do with
it is the surface. `str.format`, `%` and `|format` are template languages of their own that
reach Python attributes; dunder names and `attr` reach them directly; a delegated task or a
`connection:` runs where an inventory host or the controller says; a shell reparses its
argument; `hostvars`, `vars` and the vars lookup reach another host's variables.
`rolespecs.collect` runs this over every role and every collection playbook, the product's
and a site's alike, and writes no `roles.yml` while one problem stands.

It is lexical: a name computed at run time and handed to a construct the rules do not name
is beyond it. It refuses the constructs that take computed names (a lookup by a computed
plugin name, a computed subscript that is called, the vars magic), and the standing review
item of every role theme stays the control.

Scanned: every file under `tasks/`, `handlers/`, `defaults/`, `vars/` and `meta/` that
Ansible loads (`.yml`, `.yaml`, `.json`, no suffix), every file an include names inside
the role (as a task file), and every `templates/` file whole; `files/` ships verbatim
unless a task file includes it, and is scanned for the apt-insecure rule only. Keys are
scanned, `!unsafe` values skipped (but for apt-insecure). A string under a conditional key
is lexed as an expression, every other one as a template.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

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
_HOST_KIT = "fundament.core.host_kit"
_CONVERGE = "ansible_collections/fundament/core/playbooks/converge.yml"
EXCEPTIONS: dict[tuple[str, str, str, str, str, str], str] = {
    (_HOST_KIT, "tasks/env.yml", "shell",
     "Sync the {{ host_kit_env_name }} environment from its lock", "aef6c0bb2f5cc5f7",
     "{{ ['sh', '-c', 'umask 022 && exec \"$0\" \"$@\"', host_kit_uv_bin, 'sync', "
     "'--locked', '--no-dev', '--python', host_kit_python_version, '--project', "
     "host_kit_env_build] + host_kit_uv_extra_args }}"): _UMASK,
    (_HOST_KIT, "tasks/env.yml", "shell",
     "Install the wheels of the {{ host_kit_env_name }} environment without resolving",
     "7f252c718f1cf496",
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
    **{(_CONVERGE, "converge.yml", "include", "Apply the roles of the host", digest,
        "ansible.builtin.include_role name '{{ item.role }}'"):
        "the runner's fundament_run rows, each a collection role name of the release "
        "(release.role_refusals, ROLE fullmatch), checked before the play starts"
       # one per tier play, in the playbook's order
       for digest in ("0a88045a62ac73cc", "3fe485b737a907f3", "580144065f43ef89",
                      "650939f2b10ef9e0", "6b950dcf3995ae61", "817c28e364068347",
                      "efcd7afc14d6a6fa")},
}

RULES = {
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
    "vars": "the vars magic or the vars lookup: a variable named by a computed string, "
            "another host's hostvars included",
    "target": "a magic name (inventory_hostname, hostvars, vars, groups, ...) assigned by "
              "set, for, with, macro, loop_var, register, vars or set_fact",
    "shell": "shell, raw, script, a command without argv, an action naming one, an argv that "
             "is not a literal list or whose program is templated, an argv that runs a "
             "shell (with or without -c), su, runuser, ssh, watch or an interpreter on an "
             "inline program (behind sudo, env, nice, timeout, find -exec, uv run, uvx and "
             "the other wrappers too), or the pipe or lines lookup: a shell reparses its "
             "argument",
    "include": "an include whose path is templated or leaves the role, or a role included "
               "by a templated or non-literal name",
    "regex-anchor": "a match or search pattern ending in $, which admits a trailing newline; "
                    "end it with \\Z",
    "apt-insecure": "an apt source or option that skips the signature check (trusted=yes, "
                    "allow-insecure, allow-weak, allow-downgrade-to-insecure, force-yes, the "
                    "apt module's force, their apt.conf and module spellings) or the "
                    "metadata's expiry (check-valid-until off): an http mirror is admitted "
                    "only because apt verifies what it fetches (decision 51)",
}
# Every spelling of an apt switch that turns the signature check off: the source option
# (one-line and deb822), the apt.conf key and the apt module's parameter.
# force-yes is apt-get's old switch past an unauthenticated package; Check-Valid-Until off
# lets a man in the middle replay old signed metadata from an http mirror (review M2).
APT_INSECURE = re.compile(
    r"trusted\s*[=:]\s*(yes|true|1)|allow[-_]?insecure|allow[-_]?weak|"
    r"allow[-_]?downgrade[-_]?to[-_]?insecure|allow[-_]?unauthenticated|force[-_]?yes|"
    r"check[-_]?valid[-_]?until[\"']?\s*[=:]?\s*[\"']?(no|false|0|off)\b",
    re.IGNORECASE)
# The apt module's `force` "implies allow_unauthenticated" (ansible-core modules/apt.py).
APT_MODULES = frozenset({"apt", "ansible.builtin.apt", "ansible.legacy.apt"})
_FALSE = (False, None, "no", "false", "False", "0", 0)


def apt_hits(text: str) -> list[tuple[str, str]]:
    """(rule, match) for every apt switch in one string that skips the signature check."""
    return [("apt-insecure", m.group(0)) for m in APT_INSECURE.finditer(text)]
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


class _Unsafe(str):
    """A `!unsafe` value: Ansible never renders it, so it is not scanned."""


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_constructor("!unsafe", lambda loader, node: _Unsafe(loader.construct_scalar(node))
                        if isinstance(node, yaml.ScalarNode) else _Unsafe(""))
_Loader.add_constructor("!vault", lambda loader, node: str(loader.construct_scalar(node)))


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


def _action_module(arg: Any) -> str:
    """The module an `action:`/`local_action:` names, in its string or mapping form."""
    if isinstance(arg, dict):
        return str(arg.get("module", ""))
    return str(arg).split(None, 1)[0] if isinstance(arg, str) and arg.strip() else ""


def _templated(value: str) -> bool:
    return "{{" in value or "{%" in value


def _include_file(arg: Any) -> Any:
    if isinstance(arg, dict):
        return arg.get("file", arg.get("_raw_params"))
    return arg


class _Scan:
    """The task-level rules over one parsed file; collects the files it includes."""

    def __init__(self, path: Path, role_dir: Path) -> None:
        self.path, self.role_dir = path, role_dir
        self.hits: list[tuple[str, str, tuple[Any, ...]]] = []
        self.includes: list[Path] = []
        self.at: tuple[Any, ...] = ()

    def hit(self, rule: str, detail: str) -> None:
        self.hits.append((rule, detail, self.at))

    def _include(self, key: str, value: Any) -> None:
        if not isinstance(value, str) or not value or _templated(value):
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
        if key in ACTIONS and _action_module(arg) in SHELLS | COMMANDS:
            self.hit("shell", f"{key}: {_action_module(arg)}")
        if key in SHELLS:
            self.hit("shell", str(key))
        elif key in COMMANDS and not (isinstance(arg, dict) and "argv" in arg) and not (
                isinstance(mapping.get("args"), dict) and "argv" in mapping["args"]):
            self.hit("shell", f"{key} without argv")
        if key == "argv":
            if not isinstance(arg, list):  # computed: a variable, a vars file, a Jinja list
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
        if key in APT_MODULES and isinstance(arg, dict) and arg.get("force") not in _FALSE:
            self.hit("apt-insecure", f"{key} force: {arg.get('force')!r}")
        if key == "loop_control" and isinstance(arg, dict):
            self.hits += [("target", f"{k}: {arg[k]}", self.at)
                          for k in ("loop_var", "index_var") if arg.get(k) in TARGETS]
        if key == "register" and isinstance(arg, str) and arg in TARGETS:
            self.hit("target", f"register: {arg}")
        if key in TASK_INCLUDES:
            self._include(str(key), _include_file(arg))
        if key in ROLE_INCLUDES:
            role = arg.get("name") if isinstance(arg, dict) else arg
            if not isinstance(role, str) or not role or _templated(role):
                self.hit("include", f"{key} name {role!r}")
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


def _task(data: Any, path: tuple[Any, ...]) -> tuple[str, str]:
    """(name, digest) of the innermost task or play on `path` (a mapping that is a list
    item), or ("", "") outside any."""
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
    return (name if isinstance(name, str) else ""), task_digest(found)


def file_hits(path: Path, kind: str, role_dir: Path | None = None
              ) -> tuple[list[tuple[str, str, str, str]], list[Path]]:
    """Every (rule, detail, task name) in one file and the files it includes; `kind` is
    `tasks` (a task list), `vars` (defaults, vars: their top-level names are assignments),
    `yaml` (meta) or `template`. The task rules apply to every YAML kind."""
    if kind == "file":  # shipped verbatim: only what it writes onto the host matters
        try:
            text = path.read_text(encoding="utf-8", errors="strict")
        except UnicodeDecodeError:
            return [], []  # a wheel or another binary carries no apt source
        return [(r, d, "", "") for r, d in apt_hits(text)], []
    text = path.read_text(encoding="utf-8", errors="strict")
    if kind == "template":
        return [(r, d, "", "") for r, d in jinja_hits(text) + apt_hits(text)], []
    try:
        data = yaml.load(text, Loader=_Loader)  # noqa: S506 - a SafeLoader subclass
    except yaml.YAMLError as exc:
        first = str(exc).splitlines()[0]
        return [("lex", f"does not parse as YAML: {first}", "", "")], []
    scan = _Scan(path, role_dir or path.parent)
    scan.task_rules(data)
    scan.at = ()
    if kind == "vars" and isinstance(data, dict):
        scan.hits += [("target", str(n), ()) for n in data if n in TARGETS]
        scan.hits += [("connection", str(n), ()) for n in data if n in CONNECTION_KEYS
                      or (isinstance(n, str) and n.startswith("ansible_"))]
    for where, value in _walk(data):
        if isinstance(value, str):  # an unsafe value is never rendered, but still written
            scan.hits += [(r, d, where) for r, d in apt_hits(value)]
        if isinstance(value, str) and not isinstance(value, _Unsafe):
            scan.hits += [(r, d, where) for r, d in jinja_hits(value, _expression(where))]
    return [(r, d, *_task(data, at)) for r, d, at in scan.hits], scan.includes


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
    seen = {(p.resolve(), k) for p, k in files}
    queue = list(files)
    while queue:
        path, kind = queue.pop(0)
        inner = path.resolve().relative_to(base.resolve()).as_posix()
        try:
            hits, includes = file_hits(path, kind, base)
        except (OSError, UnicodeDecodeError) as exc:
            problems.append(f"{owner}: {inner}: lex: unreadable ({exc})")
            continue
        for included in includes:
            if (included.resolve(), "tasks") not in seen:
                seen.add((included.resolve(), "tasks"))
                queue.append((included, "tasks"))
        for rule, detail, task, digest in hits:
            key = (owner, inner, rule, task, digest, detail)
            if key in EXCEPTIONS:
                used.add(key)
                continue
            where = f" (task {task!r}, digest {digest})" if digest else ""
            problems.append(f"{owner}: {inner}: {rule}: {detail!r}{where}; {RULES[rule]}")
    problems += [f"{owner}: {inner}: {rule}: the surface exception for task {task!r} matches "
                 "nothing; delete it or restore the exempted form"
                 for (who, inner, rule, task, digest, form_) in sorted(EXCEPTIONS)
                 if who == owner and (who, inner, rule, task, digest, form_) not in used]
    return sorted(set(problems), key=problems.index)
