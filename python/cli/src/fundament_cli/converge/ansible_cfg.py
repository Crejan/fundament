"""Hermetic Ansible: the configuration file the runner writes and the child's environment
(runner design note 4; the analogue of the store's hermetic git, decision 40).

Nothing from outside the installed release and the site checkout loads into the process
that holds the store: no `ansible.cfg` of the working directory, the home or the system,
no `ANSIBLE_*` or `PYTHON*` of the caller, no plugin, collection or role under the
operator's home, beside ansible-core on `sys.path` or in the run directory. Every path
setting names a file the runner wrote or `<run>/none`, which never exists; no setting is
written empty, since an empty list is `['']` and an empty path is the file's directory.
The one exception is `vars_plugins_enabled`, whose `['']` enables no vars plugin.
"""

from __future__ import annotations

import shlex
import sys
from collections.abc import Mapping
from importlib.resources import files
from pathlib import Path

from ..utf8 import utf8_env
from .settings import AGENT, socket_dir

CONFIG = "ansible.cfg"
NONE = "none"  # <run>/none: the path every search path setting names, never created
PLAYBOOK = "fundament.core.converge"
# The console output: ansible-core's for a lifecycle playbook, whose answers are its tasks'
# lines; the product's compact one for the converge.
DEFAULT_OUTPUT = "ansible.builtin.default"
COMPACT_OUTPUT = "fundament.core.compact"
INVENTORY = "site.fundament.yml"
PLUGIN_FILTERS = "plugin_filters.yml"
RUN_VARS = "run.yml"
PLAY_VARS = "play.yml"
LIMIT = "limit"
SSH_CONFIG = "ssh_config"
PLAY_REPORT = "play.json"
LOG = "ansible.log"

# Variables the child never inherits: Ansible's own (both prefixes; `_ANSIBLE_*` are the
# env-only settings), Python's (the interpreter runs with -I, but modules Ansible runs on
# the controller start without it), the caller's agent and askpass, and the two programs
# Ansible's settings take from unprefixed variables (EDITOR, PAGER). NO_COLOR, the third
# unprefixed setting, runs nothing and stays.
# The shell's startup inputs go too: ssh runs a ProxyCommand as `$SHELL -c`, and bash (also
# as /bin/sh on macOS) reads BASH_ENV, ENV, SHELLOPTS, BASHOPTS and exported functions,
# zsh reads ZDOTDIR's startup files, each with the run's agent socket in reach.
DROPPED_PREFIXES = ("ANSIBLE_", "_ANSIBLE_", "PYTHON", "SSH_ASKPASS", "BASH_FUNC_")
DROPPED = frozenset({"SSH_AUTH_SOCK", "SSH_AGENT_PID", "EDITOR", "PAGER", "BASH_ENV", "ENV",
                     "ZDOTDIR", "SHELLOPTS", "BASHOPTS", "CDPATH"})
# The shell ssh runs a ProxyCommand with: POSIX sh, never the operator's login shell.
SHELL = "/bin/sh"
# No ANSIBLE_* variable passes (runner brief B1): the file holds every setting.
ALLOWED: frozenset[str] = frozenset()

PLUGIN_TYPES = ("action", "become", "cache", "callback", "cliconf", "connection", "filter",
                "httpapi", "inventory", "lookup", "netconf", "strategy", "terminal", "test",
                "vars", "doc_fragment")


def settings(run: Path, out: Path, collections: Path, ssh: str,
             output: str = DEFAULT_OUTPUT) -> list[tuple[str, str, str, str]]:
    """(section, key, value, reason) for every fixed setting, 55 of them: 46 of
    ansible-core's base settings, 4 options of the ssh connection plugin, 4 of the paramiko
    connection a `pct` guest takes and the report callback's path. `out` is the run's output
    directory, `ssh` the absolute path of the ssh the runner resolved."""
    none = str(run / NONE)
    rows = [
        ("defaults", "home", str(run / "home"),
         "Ansible's home (~/.ansible) holds plugins, collections and caches it loads"),
        ("defaults", "local_tmp", str(run / "tmp"), "controller temp files stay in the run"),
        ("defaults", "collections_path", str(collections),
         "the release's own collections, never the environment or the site (B2)"),
        ("defaults", "collections_scan_sys_path", "False",
         "a collection installed beside ansible-core would load"),
        ("defaults", "collections_on_ansible_version_mismatch", "error",
         "a collection that does not support this ansible-core stops the run"),
        ("defaults", "roles_path", none, "roles come from the release's collections only"),
        ("defaults", "library", none, "modules come from the release's collections only"),
        ("defaults", "module_utils", none, "module_utils come from collections only"),
    ]
    rows += [("defaults", f"{t}_plugins", none,
              f"{t} plugins come from ansible-core and the release's collections only")
             for t in PLUGIN_TYPES]
    rows += [
        ("defaults", "plugin_filters_cfg", str(run / PLUGIN_FILTERS),
         "the default names a file under /etc"),
        ("defaults", "inventory", str(run / INVENTORY),
         "the one inventory source, the run's, read by fundament.core.site"),
        ("defaults", "vars_plugins_enabled", "",
         "no vars plugin: a host_vars/ or group_vars/ beside a source or playbook stays "
         "unread (the one setting written empty: ['']) enables nothing"),
        ("defaults", "stdout_callback", output,
         "the console output is ansible-core's or the release's, not a plugin found elsewhere"),
        ("defaults", "callbacks_enabled", "fundament.core.report",
         "the one extra callback writes the play's report"),
        ("defaults", "log_path", str(out / LOG), "the log goes with the run's outputs (B3)"),
        ("defaults", "retry_files_enabled", "False", "no retry file beside the playbook"),
        ("defaults", "debug", "False",
         "debug output prints module arguments and results regardless of no_log"),
        ("defaults", "enable_task_debugger", "False",
         "the debugger is an interactive prompt into task variables"),
        ("defaults", "keep_remote_files", "False", "no module source left on a host"),
        ("defaults", "nocows", "True", "with cows on, a cowsay on PATH runs"),
        ("defaults", "host_key_checking", "True", "the run's ssh_config decides per host"),
        ("defaults", "interpreter_python", "auto_silent",
         "the projection's interpreter default"),
        ("defaults", "force_handlers", "True",
         "a failed host still runs the handlers its changes notified"),
        ("defaults", "inject_facts_as_vars", "False",
         "a site role is root on its host and can forge a later task's ansible_facts; "
         "injected, a forged fact outranks an inventory variable (no product role reads one)"),
        ("inventory", "enable_plugins", "fundament.core.site",
         "the model is the one inventory; no second source joins"),
        ("inventory", "unparsed_is_failed", "True", "an unreadable source stops the run"),
        ("inventory", "any_unparsed_is_failed", "True", "every source must parse"),
        ("inventory", "host_pattern_mismatch", "error", "a limit that names no host stops"),
        ("connection", "ssh_agent", "none",
         "the runner's agent holds the key, never a variable of Ansible's own"),
        ("connection", "pipelining", "True",
         "secret_file streams content over stdin and needs it"),
        ("ssh_connection", "ssh_executable", ssh,
         "the ssh the runner resolved and reports"),
        ("ssh_connection", "transfer_method", "piped",
         "ssh is the only binary; no scp or sftp"),
        ("ssh_connection", "ssh_args",
         f"-F {shlex.quote(str(run / SSH_CONFIG))} -o ControlMaster=auto "
         "-o ControlPersist=60s",
         "the run's ssh_config, so neither the user's nor the system's applies"),
        ("ssh_connection", "control_path_dir", str(socket_dir(run) / "c"),
         "the default is ~/.ansible/cp"),
        ("persistent_connection", "control_path_dir", str(socket_dir(run) / "pc"),
         "persistent connection sockets stay in the run"),
        # A `pct` guest's connection is paramiko's, which reads ~/.ssh; these keep it on the
        # run's own trust. The hop runs under the run's ssh_config, strict for the node, so
        # the paramiko session inside it checks no key of its own and records none.
        ("paramiko_connection", "proxy_command",
         f"{shlex.quote(ssh)} -F {shlex.quote(str(run / SSH_CONFIG))} -l %r -W '[%h]:%p' %h",
         "a pct guest's node is reached through the run's ssh_config"),
        ("paramiko_connection", "host_key_checking", "False",
         "the hop above authenticated the node; the session is inside it"),
        ("paramiko_connection", "look_for_keys", "False",
         "the run's agent holds the one key; ~/.ssh is the operator's"),
        ("paramiko_connection", "record_host_keys", "False",
         "~/.ssh/known_hosts is the operator's"),
        ("callback_fundament_report", "path", str(out / PLAY_REPORT),
         "where the report callback writes the play's results"),
    ]
    return rows


def ansible_cfg(run: Path, out: Path, collections: Path, ssh: str,
                output: str = DEFAULT_OUTPUT) -> str:
    """The configuration text: every setting under its section with its reason."""
    sections: dict[str, list[str]] = {}
    for section, key, value, reason in settings(run, out, collections, ssh, output):
        if not value and key != "vars_plugins_enabled":
            raise ValueError(f"[{section}] {key} would be written empty")
        sections.setdefault(section, []).append(f"# {reason}\n{key} = {value}".rstrip())
    head = "# Written by fundament converge for one run; every setting is fixed.\n"
    return head + "".join(f"\n[{s}]\n" + "\n".join(lines) + "\n"
                          for s, lines in sections.items())


def write_config(run: Path, out: Path, collections: Path, ssh: str,
                 output: str = DEFAULT_OUTPUT) -> Path:
    """The configuration and the plugin filter file it names, into the run directory."""
    (run / PLUGIN_FILTERS).write_bytes(
        files("fundament_cli.converge").joinpath("data", PLUGIN_FILTERS).read_bytes())
    path = run / CONFIG
    path.write_text(ansible_cfg(run, out, collections, ssh, output), encoding="utf-8")
    return path


def tool_env(environ: Mapping[str, str], agent: Path) -> dict[str, str]:
    """The environment of every program the run starts (ansible-playbook, and the
    runner's own ssh, ssh-agent and ssh-add): the caller's without anything Ansible,
    Python, the caller's agent or a shell's startup read, with POSIX sh as the shell a
    ProxyCommand runs under and `agent` as the agent; HOME and PATH stay (the store
    anchors at the passwd home, ssh and git resolve on PATH)."""
    env = {k: v for k, v in environ.items()
           if k in ALLOWED or not (k.startswith(DROPPED_PREFIXES) or k in DROPPED)}
    env["SHELL"] = SHELL
    env["SSH_AUTH_SOCK"] = str(agent)
    return env


def child_env(environ: Mapping[str, str], run: Path) -> dict[str, str]:
    """`tool_env` with the run's agent, plus the run's configuration, under a locale Ansible
    starts with. On macOS the workers Ansible forks die ("a worker was found in a dead state")
    in a task that makes HTTPS calls, because the Objective-C runtime aborts a forked process
    that initialises a class the parent was using; this variable turns that abort off. It is
    set for Ansible's runs only, and `no_proxy` is not: a site may reach its directory
    through a proxy."""
    env = utf8_env(tool_env(environ, socket_dir(run) / AGENT))
    env["ANSIBLE_CONFIG"] = str(run / CONFIG)
    if sys.platform == "darwin":
        env["OBJC_DISABLE_INITIALIZE_FORK_SAFETY"] = "YES"
    return env


def mode_flags(*, check: bool = False, diff: bool = False) -> list[str]:
    """`--check` and `--diff`: a dry run always shows the differences, a real run
    when asked. A task writing a secret carries no_log or diff: false."""
    return [*(["--check"] if check else []), *(["--diff"] if check or diff else [])]


def playbook_argv(run: Path, playbook: str, *, check: bool = False,
                  diff: bool = False) -> list[str]:
    """A lifecycle playbook of the release: its hosts are the playbook's, its variables the
    run's file (`fundament play`)."""
    return [sys.executable, "-I", "-m", "ansible", "playbook", playbook,
            "-e", f"@{run / PLAY_VARS}", *mode_flags(check=check, diff=diff)]


def child_argv(run: Path, *, check: bool = False, tags: str | None = None) -> list[str]:
    """ansible-playbook in this interpreter, isolated (-I: no user site, no PYTHON*, no
    script directory on sys.path), with the runner's own files only. Always with --diff: the
    compact output shows what each changed task changes."""
    argv = [sys.executable, "-I", "-m", "ansible", "playbook", PLAYBOOK,
            "-e", f"@{run / RUN_VARS}", "--limit", f"@{run / LIMIT}",
            *mode_flags(check=check, diff=True)]
    if tags:
        argv.append(f"--tags={tags}")  # one word: a value is never read as an option
    return argv
