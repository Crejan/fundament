"""`fundament-booking`: a socket client, and nothing else.

It holds no Verda credential and reads no service state from disk. Every answer
comes from the service over the Unix socket, which learns who is asking from
`SO_PEERCRED`.
"""

from __future__ import annotations

import contextlib
import contextvars
import getpass
import json
import os
import socket
import sys
import textwrap
import time
import tomllib

import typer
from typer.completion import completion_init
from typer.core import TyperGroup

# add_completion=False keeps --install-completion out of --help, but it also
# skips registering the shell completer classes - and then the deployed
# /etc/bash_completion.d hook gets "Shell bash not supported." back. Register
# them explicitly; the runtime env-var path works independently of the flag.
completion_init()
from rich import box
from rich.console import Console
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from . import __version__, views
from .errors import RequestError
from .model import JobView
from .request import request_skeleton
from .wire import HardwareRow, VerdaVolume

# Reused so `fundament-booking help` matches the look of Typer's own --help screens
# (same console factory -> same width/color detection, same panel border and
# first-column styling) without hardcoding a second copy of those choices.
# Typer's rich support is itself optional and these names have moved before,
# so fall back to plain equivalents if the import ever breaks upstream.
try:
    from typer.rich_utils import (
        ALIGN_COMMANDS_PANEL,
        STYLE_COMMANDS_PANEL_BORDER,
        STYLE_COMMANDS_TABLE_FIRST_COLUMN,
        _get_rich_console,
    )
except ImportError:
    def _get_rich_console(stderr: bool = False) -> Console:
        return Console(stderr=stderr)
    ALIGN_COMMANDS_PANEL = "left"
    STYLE_COMMANDS_PANEL_BORDER = "dim"
    STYLE_COMMANDS_TABLE_FIRST_COLUMN = "bold cyan"

SOCKET_PATH = os.environ.get("FUNDAMENT_BOOKING_SOCKET",
                             "/run/fundament-booking/booking.sock")

# A client that waits forever for a server that never answers is indisting-
# uishable from a hang. Most handlers answer from memory; mkvol/mkshare wait
# on one live API call, which is what the read timeout has to cover.
CONNECT_TIMEOUT = 5.0
READ_TIMEOUT = 60.0

# sudo on the journalctl line: a lab user is in neither adm nor systemd-journal,
# so the unprivileged form prints nothing and does not say why.
_LOOK_AT = ("The booking service is not answering. Look at:\n"
            "  systemctl status cloud-booking\n"
            "  sudo journalctl -u cloud-booking -n 50")

class _AliasGroup(TyperGroup):
    """`hw` for `hardware`, and any unambiguous prefix (`res`, `inst`)."""

    ALIASES = {"hw": "hardware", "volumes": "vol", "vols": "vol",
               "shares": "share", "sh": "share", "instances": "instance",
               "inst": "instance", "jobs": "job", "remove": "rm",
               "move": "mv", "copy": "cp", "list": "ls"}

    def get_command(self, ctx, name):
        name = self.ALIASES.get(name, name)
        command = super().get_command(ctx, name)
        if command is not None:
            return command
        matches = [c for c in self.list_commands(ctx) if c.startswith(name)]
        if len(matches) == 1:
            return super().get_command(ctx, matches[0])
        if matches:
            ctx.fail(f"{name!r} is ambiguous: " + ", ".join(sorted(matches)))
        return None


# The nouns get their own rich_help_panel so `--help` does not read as one
# undifferentiated command list: nouns are groups you drill into with
# `fundament-booking <noun> --help`, everything else is a direct command.
_NOUN_PANEL = "Nouns (run `fundament-booking <noun> --help` for their verbs)"
_COMMAND_PANEL = "Commands"

app = typer.Typer(add_completion=False, no_args_is_help=True, cls=_AliasGroup,
                  context_settings={"help_option_names": ["-h", "--help"]},
                  help="Book Verda GPU instances through the lab booking queue.",
                  epilog="Run `fundament-booking help` for a quick-start guide.")


def _console(stream, **kw) -> Console:
    """A pipe gets plain text at full width. Rich would otherwise crop to 80
    columns and still emit styling when FORCE_COLOR is set in the environment."""
    tty = stream.isatty()
    return Console(highlight=False, force_terminal=None if tty else False,
                   no_color=not tty, width=None if tty else 200, **kw)


_out = _console(sys.stdout)
_err = _console(sys.stderr, stderr=True)


def _print_version(value: bool) -> None:
    if value:
        _out.print(f"fundament-booking {__version__}")
        raise typer.Exit()


@app.callback()
def _root(version: bool = typer.Option(False, "--version", "-V",
                                       callback=_print_version, is_eager=True,
                                       help="print the version and exit")) -> None:
    pass


# Set while the chat frontend runs these very commands inside the service
# process. It cannot use the socket: peercred would report the service's own
# uid, not the asking user's, so the caller supplies a handler bound to that
# user instead. A ContextVar rather than a global because the poll thread runs
# alongside and must keep its own (absent) value.
_HANDLER: contextvars.ContextVar = contextvars.ContextVar("handler",
                                                          default=None)
# The asking user, for what the CLI decides WITHOUT the service (`job toml`
# writes /home/<you> for a home volume). Over the socket that is the login
# user; in-process the chat frontend says who is asking.
_USER: contextvars.ContextVar = contextvars.ContextVar("user", default="")


def _current_user() -> str:
    return _USER.get() or getpass.getuser()


@contextlib.contextmanager
def in_process(handler, width: int = 88, user: str = ""):
    """Run the CLI against `handler` instead of the socket, at `width`, as
    `user`.

    The narrower console is the point of the width argument: a chat message is
    not a 200-column pipe. Everything else - parsing, flags, help, errors,
    tables - is the CLI's, which is what keeps the two frontends one tool.
    """
    global _out, _err
    saved_out, saved_err = _out, _err
    _out = Console(highlight=False, force_terminal=False, no_color=True,
                   width=width)
    _err = Console(highlight=False, force_terminal=False, no_color=True,
                   width=width, stderr=True)
    token = _HANDLER.set(handler)
    user_token = _USER.set(user)
    try:
        yield
    finally:
        _USER.reset(user_token)
        _HANDLER.reset(token)
        _out, _err = saved_out, saved_err


def ask(op: str, **payload) -> dict:
    """One round trip. A transport failure still exits - the service being
    unreachable is not a per-target outcome - but a refusal comes back as the
    reply, so a caller working through several targets can report and carry on."""
    handler = _HANDLER.get()
    if handler is not None:
        return handler({"op": op, **payload})
    request = json.dumps({"op": op, **payload}).encode() + b"\n"
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(CONNECT_TIMEOUT)
            conn.connect(SOCKET_PATH)
            conn.settimeout(READ_TIMEOUT)
            conn.sendall(request)
            chunks = []
            while not (chunks and chunks[-1].endswith(b"\n")):
                chunk = conn.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        response = json.loads(b"".join(chunks).decode())
    except TimeoutError as exc:
        _err.print(f"timed out after {READ_TIMEOUT:.0f}s talking to "
                   f"{SOCKET_PATH}.\n{_LOOK_AT}")
        raise typer.Exit(1) from exc
    except FileNotFoundError as exc:
        _err.print(f"no booking socket at {SOCKET_PATH}, so the service is not "
                   f"running.\n{_LOOK_AT}")
        raise typer.Exit(1) from exc
    except OSError as exc:
        _err.print(f"cannot reach the booking service on {SOCKET_PATH}: "
                   f"{exc}\n{_LOOK_AT}")
        raise typer.Exit(1) from exc
    except ValueError as exc:
        _err.print(f"the booking service sent something unreadable: {exc}")
        raise typer.Exit(1) from exc
    return response


def call(op: str, **payload) -> dict:
    response = ask(op, **payload)
    if not response.get("ok"):
        _err.print(response.get("error") or "the request was refused")
        raise typer.Exit(1)
    return response


def fanout(op: str, refs: list[str], **payload) -> None:
    """Run `op` over every named booking. Every target is attempted, each
    answer is printed under its ref, and one refusal makes the exit status
    non-zero - a partially applied `rm` must not look like a clean one."""
    failed = []
    for ref in dict.fromkeys(refs):
        reply = ask(op, job_id=ref, **payload)
        if reply.get("ok"):
            _out.print(f"{ref}: {reply['note']}")
        else:
            failed.append(ref)
            _err.print(f"{ref}: {reply.get('error') or 'the request was refused'}")
    if failed:
        raise typer.Exit(1)


def table(headers: list[str], rows: list[list], empty: str = "nothing to show") -> None:
    if not rows:
        if empty:  # "" = the listing has more below and the table just goes
            _out.print(empty)
        return
    grid = Table(box=box.SIMPLE_HEAD, pad_edge=False, show_edge=False)
    for header in headers:
        grid.add_column(header, overflow="fold")
    for row in rows:
        grid.add_row(*["" if c is None else str(c) for c in row])
    _out.print(grid)


def show(listing: views.Listing) -> None:
    """Render what views decided. The only thing this frontend adds is rich."""
    table(listing.headers, listing.rows, empty=listing.empty)
    # Notes sit apart from the table. soft_wrap: a note may be a command to
    # paste; the terminal may wrap it visually, rich must not break it.
    if listing.notes:
        _out.print()
    for note in listing.notes:
        _out.print(note, soft_wrap=True)


def _warn_stale(reply: dict) -> None:
    """Quiet when fresh; the cache age is only worth ink when it is a symptom."""
    if reply.get("stale"):
        _err.print(f"STALE: this answer is {int(reply['age'])}s old and the "
                   "service is not reaching Verda. Look at:"
                   "\n  sudo journalctl -u cloud-booking -n 50")


def _when(stamp: float | None) -> str:
    if not stamp:
        return ""
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(stamp))


# Hidden: a one-off opt-in, run once per user and never again, so it would
# cost a line of every help screen to be useful on one day. Still callable,
# and the greeting it posts explains the chat side from there.
@app.command(rich_help_panel=_COMMAND_PANEL, hidden=True)
def zulip(user: str = typer.Argument(
        "", metavar="[user]",
        help="set up another user's channels (root only)")) -> None:
    """Set up your Zulip channels, once: booking notifications, and the
    fundament-booking command channel that speaks this CLI's grammar."""
    _out.print(call("zulip_setup", user=user)["note"])


@app.command(rich_help_panel=_COMMAND_PANEL)
def hardware(free: bool = typer.Option(False, "--free", "-f",
                                       help="only types free right now")) -> None:
    """List Verda instance types and where they are free right now."""
    reply = call("hardware", free=free)
    show(views.hardware(reply))
    _warn_stale(reply)


# Noun-verb: `fundament-booking job create`, `vol ls`, `share rm`. A bare noun lists.
job_app = typer.Typer(cls=_AliasGroup,
                      help="Bookings: ls, create, toml, rm, pause, resume. "
                           "A bare `job` lists yours.")
vol_app = typer.Typer(cls=_AliasGroup,
                      help="Block volumes: ls, create, rm, mv, cp. "
                           "A bare `vol` lists them.")
share_app = typer.Typer(cls=_AliasGroup,
                        help="NFS shares: ls, create, rm, mv, cp. "
                             "A bare `share` lists them.")
instance_app = typer.Typer(cls=_AliasGroup,
                           help="Instances the lab account holds: ls. "
                                "A bare `instance` lists them.")
notify_app = typer.Typer(cls=_AliasGroup,
                         help="Which notifications reach you: show, set. "
                              "A bare `notify` shows yours.")
app.add_typer(job_app, name="job", rich_help_panel=_NOUN_PANEL)
app.add_typer(vol_app, name="vol", rich_help_panel=_NOUN_PANEL)
app.add_typer(share_app, name="share", rich_help_panel=_NOUN_PANEL)
app.add_typer(instance_app, name="instance", rich_help_panel=_NOUN_PANEL)
app.add_typer(notify_app, name="notify", rich_help_panel=_NOUN_PANEL)


def _quiet_call(op: str, **payload) -> dict:
    """call() for completion callbacks: short deadline, and silent on every
    failure - anything printed here lands in the middle of the prompt."""
    request = json.dumps({"op": op, **payload}).encode() + b"\n"
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(2.0)
            conn.connect(SOCKET_PATH)
            conn.sendall(request)
            chunks = []
            while not (chunks and chunks[-1].endswith(b"\n")):
                chunk = conn.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        reply = json.loads(b"".join(chunks).decode())
        if not reply.get("ok") and os.environ.get("FUNDAMENT_BOOKING_COMPLETE_DEBUG"):
            print(f"completion: {reply.get('error')}", file=sys.stderr)
        return reply if reply.get("ok") else {}
    except Exception as exc:
        if os.environ.get("FUNDAMENT_BOOKING_COMPLETE_DEBUG"):
            print(f"completion: {exc!r}", file=sys.stderr)
        return {}


# Storage completion offers what the verb accepts: every volume in the account
# except the service's own `_` objects, not only the caller's `<you>-` ones,
# which is what `ls` shows without -a.
def _complete_volumes(incomplete: str) -> list[str]:
    vols = (VerdaVolume.model_validate(v)
            for v in _quiet_call("volumes", all=True).get("volumes", []))
    return [v.name for v in vols
            if v.name.startswith(incomplete) and not v.name.startswith("_")]


def _complete_shares(incomplete: str) -> list[str]:
    shares = (VerdaVolume.model_validate(v)
              for v in _quiet_call("shares", all=True).get("shares", []))
    return [v.name for v in shares
            if v.name.startswith(incomplete) and not v.name.startswith("_")]


def _complete_jobs(incomplete: str) -> list[str]:
    out = []
    for j in _quiet_call("jobs").get("jobs", []):
        view = JobView.model_validate(j)
        out += [view.job_id, view.name]
    return [x for x in out if x and x.startswith(incomplete)]


def _complete_regions(incomplete: str) -> list[str]:
    return [r for r in _quiet_call("hardware", free=False).get("locations", [])
            if r.startswith(incomplete)]


def _complete_types(incomplete: str) -> list[str]:
    rows = (HardwareRow.model_validate(r)
            for r in _quiet_call("hardware", free=False).get("hardware", []))
    return [r.instance_type for r in rows
            if r.instance_type.startswith(incomplete)]


def _ref_arg(complete):
    return typer.Argument(..., help="a name or volume id from `ls`",
                          autocompletion=complete)


def _region_opt(required: bool):
    return typer.Option(... if required else "", "--region", "-r",
                        metavar="<region>",
                        help="Verda region (datacenter), e.g. FIN-01",
                        autocompletion=_complete_regions)


def _size_arg():
    """`size-in-GB`, not `size`: the quick start's `<gb>` read as an id."""
    return typer.Argument(..., metavar="size-in-GB", help="size in GB")


# --- job ------------------------------------------------------------------
def _job_ls(all_: bool, finished: bool) -> None:
    reply = call("jobs", all=all_, finished=finished)
    show(views.jobs(reply, all_, finished))


@job_app.callback(invoke_without_command=True)
def _job_default(ctx: typer.Context,
                 all_: bool = typer.Option(False, "-a", "--all",
                                           help="everyone's bookings"),
                 finished: bool = typer.Option(False, "--finished", "-f",
                                               help="finished instead of open"),
                 ) -> None:
    if ctx.invoked_subcommand is None:
        _job_ls(all_, finished)


@job_app.command("ls")
def job_ls(
    all_: bool = typer.Option(False, "-a", "--all", help="everyone's bookings"),
    finished: bool = typer.Option(False, "--finished", "-f",
                                  help="finished bookings instead of open ones"),
) -> None:
    """List bookings."""
    _job_ls(all_, finished)


def _resolve_script_file(text: str) -> str:
    """Inline `startup.script_file` before submission, reading it AS THE
    CALLER. The service refuses the field outright: it must never open a
    caller-named path, since it can read its own credentials."""
    try:
        data = tomllib.loads(text)
    except Exception:
        return text  # the service's parser reports the syntax error better
    startup = data.get("startup")
    if not isinstance(startup, dict) or not startup.get("script_file"):
        return text
    if startup.get("script"):
        _err.print("give startup.script or startup.script_file, not both")
        raise typer.Exit(1)
    path = os.path.expanduser(str(startup["script_file"]))
    try:
        body = open(path).read()
    except OSError as exc:
        _err.print(f"cannot read startup.script_file {path}: {exc}")
        raise typer.Exit(1) from exc
    if "'" * 3 in body:
        _err.print(f"{path} contains ''' and cannot be embedded literally")
        raise typer.Exit(1)
    lines = text.splitlines()
    hits = [i for i, line in enumerate(lines)
            if line.split("#")[0].strip().startswith("script_file")]
    if len(hits) != 1:
        _err.print("cannot locate the script_file line to replace; "
                   "inline the script instead")
        raise typer.Exit(1)
    lines[hits[0]] = ("script = " + "'" * 3 + "\n"
                      + body.rstrip("\n") + "\n" + "'" * 3)
    return "\n".join(lines) + "\n"


def _name_in(text: str) -> str:
    """The request file's own `name`, the default `--name` overrides. A parse
    failure is left to the service, whose TOML message is the better one."""
    try:
        value = tomllib.loads(text).get("name", "")
    except Exception:
        return ""
    return value if isinstance(value, str) else ""


@job_app.command("create")
def job_create(file: str = typer.Argument("-",
                                          help="the request file; default "
                                               "stdin, so `job toml ... | "
                                               "job create` works"),
               name: str = typer.Option("", "--name", metavar="<name>",
                                        help="name this booking, overriding "
                                             "the file's `name`; 1-24 of "
                                             "A-Z a-z 0-9 _ -"),
               dry_run: bool = typer.Option(False, "--dry-run", "-n",
                                            help="validate only; queue "
                                                 "nothing")) -> None:
    """Submit a request. --name overrides the file's own `name`, so the same
    file books a second machine. The service validates and answers at once."""
    if file == "-" and sys.stdin.isatty():
        _err.print("give a request file, or pipe one in: "
                   "fundament-booking job toml --name ... | fundament-booking job create")
        raise typer.Exit(1)
    try:
        text = sys.stdin.read() if file == "-" else open(file).read()
    except OSError as exc:
        _err.print(f"cannot read {file}: {exc}")
        raise typer.Exit(1) from exc
    reply = call("put", name=name or _name_in(text),
                 toml=_resolve_script_file(text), dry_run=dry_run)
    if dry_run:
        _out.print("valid; nothing queued")
    else:
        _out.print(f"queued as {reply['job_id']}, "
                   f"giving up at {_when(reply['deadline'])}")
    table(["would accept"], [[c] for c in reply["candidates"]])


@job_app.command("toml")
def job_toml(
    hw: list[str] = typer.Option([], "--hw", metavar="TYPE",
                                 help="a hardware alternative, in preference "
                                      "order; default CPU.4V.16G",
                                 autocompletion=_complete_types),
    vol: list[str] = typer.Option([], "--vol", metavar="NAME[:MOUNT]",
                                  help="attach this volume; mount point "
                                       "derived from the name unless given",
                                  autocompletion=_complete_volumes),
    share: list[str] = typer.Option([], "--share", metavar="NAME[:MOUNT]",
                                    help="mount this share; same rules",
                                    autocompletion=_complete_shares),
    region: list[str] = typer.Option([], "--region", "-r",
                                     help="restrict to these regions",
                                     autocompletion=_complete_regions),
    max_wait: str = typer.Option("8h", "--max-wait", "-w",
                                 help="give up after this long"),
    script: str = typer.Option("", "--script", metavar="FILE",
                               help="embed this file as the [startup] script "
                                    "(- for stdin)"),
    name: str = typer.Option("", "--name",
                             help="write this as the file's default name"),
) -> None:
    """Print a starter request file. Redirect it, edit it, then `job create`
    it. Its `name` is only a default: `job create --name` overrides it, so one
    file books as many machines as you like."""
    body = ""
    if script:
        try:
            body = sys.stdin.read() if script == "-" else open(script).read()
        except OSError as exc:
            _err.print(f"cannot read {script}: {exc}")
            raise typer.Exit(1) from exc
    try:
        text = request_skeleton(hw=hw, vol=vol, share=share, region=region,
                                max_wait=max_wait, name=name, script_body=body,
                                owner=_current_user())
    except RequestError as exc:
        _err.print(str(exc))
        raise typer.Exit(1) from exc
    sys.stdout.write(text)


def _jobs_arg():
    return typer.Argument(..., metavar="id-or-name...",
                          help="one or more booking ids or names",
                          autocompletion=_complete_jobs)


@job_app.command("rm")
def job_rm(job_id: list[str] = _jobs_arg()) -> None:
    """End one or more bookings: cancel while queued, otherwise the service
    deletes the instance and its OS volume. Volumes named in the request are
    never touched."""
    fanout("rm", job_id)


@job_app.command("update")
def job_update(
    job_id: list[str] = _jobs_arg(),
    startup: bool = typer.Option(
        False, "--startup",
        help="also re-run the startup script (it may be long or not repeatable)"),
) -> None:
    """Push this booking's data to its running node again: the login database
    (so a rotated SSH key reaches a node already running) and the volume and
    startup plan. The baked image and the licensing tunnel are left alone."""
    fanout("update", job_id, startup=startup)


@job_app.command("pause")
def job_pause(job_id: list[str] = _jobs_arg()) -> None:
    """Stop one or more ready bookings' instances. The reservation and its
    billing continue - pause powers the machine down, it does not save money."""
    fanout("pause", job_id)


@job_app.command("resume")
def job_resume(job_id: list[str] = _jobs_arg()) -> None:
    """Start one or more paused bookings' instances again."""
    fanout("resume", job_id)


# --- vol ------------------------------------------------------------------
def _vol_ls(all_: bool) -> None:
    reply = call("volumes", all=all_)
    show(views.storage(reply, "vol", all_))
    _warn_stale(reply)


_VOL_ALL = "everyone's volumes, and the internal _ ones"


@vol_app.callback(invoke_without_command=True)
def _vol_default(ctx: typer.Context,
                 all_: bool = typer.Option(False, "-a", "--all",
                                           help=_VOL_ALL),
                 ) -> None:
    if ctx.invoked_subcommand is None:
        _vol_ls(all_)


@vol_app.command("ls")
def vol_ls(all_: bool = typer.Option(False, "-a", "--all",
                                     help=_VOL_ALL)) -> None:
    """List your block volumes - those named `<you>-...` and those attached to
    a booking of yours. `-a` lists every volume the lab account holds."""
    _vol_ls(all_)


_PLAIN_NAME = ("the name means a plain-name volume (no <you>- prefix): the "
               "lab's shared storage, which only an admin creates, renames "
               "or removes; without -p a name means your <you>-<name>")


def _plain_opt():
    return typer.Option(False, "--plain-name", "-p", help=_PLAIN_NAME)


@vol_app.command("create")
def vol_create(name: str = typer.Argument(..., help="volume name, unique"),
               size: int = _size_arg(),
               region: str = _region_opt(required=True),
               plain: bool = _plain_opt()) -> None:
    """Create a block volume as `<you>-<name>`. Reference it as `name` or
    `<you>-<name>` under \\[\\[volumes]] in a request; it must be in the region
    the booking lands in."""
    v = VerdaVolume.model_validate(
        call("vol_create", name=name, size=size, region=region,
             plain_name=plain)["volume"])
    _out.print(f"created volume {v.name} ({v.size} GB, {v.region}): {v.id}")


_FORCE_RM = ("delete for good instead of moving it to the Verda trash; "
             "also purges a volume that is already in the trash")


@vol_app.command("rm")
def vol_rm(ref: str = _ref_arg(_complete_volumes),
           force: bool = typer.Option(False, "--force", "-f", help=_FORCE_RM),
           plain: bool = _plain_opt()) -> None:
    """Delete a detached block volume - to the Verda trash, or for good with -f."""
    _out.print(call("vol_rm", ref=ref, permanent=force, plain_name=plain)["note"])


@vol_app.command("mv")
def vol_mv(ref: str = _ref_arg(_complete_volumes),
           name: str = typer.Argument("", help="the new name (optional with -r)"),
           region: str = _region_opt(required=False),
           plain: bool = _plain_opt()) -> None:
    """Rename a block volume, or move it: with -r the volume is copied into
    the target region and the source deleted once the copy completes."""
    _out.print(call("vol_mv", ref=ref, name=name, region=region,
                    plain_name=plain)["note"])


@vol_app.command("cp")
def vol_cp(ref: str = _ref_arg(_complete_volumes),
           name: str = typer.Argument(..., help="name for the copy (yours: <you>-<name>)"),
           region: str = _region_opt(required=False),
           plain: bool = _plain_opt()) -> None:
    """Copy a block volume, optionally into another region. -p names the
    source: a lab dataset copies into a volume of your own."""
    v = VerdaVolume.model_validate(
        call("vol_cp", ref=ref, name=name, region=region,
             plain_name=plain)["volume"])
    _out.print(f"copying to {v.name} ({v.region}): {v.id} - "
               f"status {v.status}")


# --- share ----------------------------------------------------------------
def _share_ls(all_: bool) -> None:
    reply = call("shares", all=all_)
    show(views.storage(reply, "share", all_))
    _warn_stale(reply)


_SHARE_ALL = "everyone's shares, and the internal _ ones"


@share_app.callback(invoke_without_command=True)
def _share_default(ctx: typer.Context,
                   all_: bool = typer.Option(False, "-a", "--all",
                                             help=_SHARE_ALL),
                   ) -> None:
    if ctx.invoked_subcommand is None:
        _share_ls(all_)


@share_app.command("ls")
def share_ls(all_: bool = typer.Option(False, "-a", "--all",
                                       help=_SHARE_ALL)) -> None:
    """List your NFS shares with their Verda status. `-a` lists every share
    the lab account holds."""
    _share_ls(all_)


@share_app.command("create")
def share_create(name: str = typer.Argument(..., help="share name, unique"),
                 size: int = _size_arg(),
                 region: str = _region_opt(required=True),
                 plain: bool = _plain_opt()) -> None:
    """Create an NFS share as `<you>-<name>`. Reference it as `name` or
    `<you>-<name>` under \\[\\[shares]]."""
    v = VerdaVolume.model_validate(
        call("share_create", name=name, size=size, region=region,
             plain_name=plain)["volume"])
    _out.print(f"created share {v.name} ({v.size} GB, {v.region}): "
               f"{v.id} - status {v.status}")


@share_app.command("rm")
def share_rm(ref: str = _ref_arg(_complete_shares),
             force: bool = typer.Option(False, "--force", "-f", help=_FORCE_RM),
             plain: bool = _plain_opt()) -> None:
    """Delete an NFS share - to the Verda trash, or for good with -f."""
    _out.print(call("share_rm", ref=ref, permanent=force, plain_name=plain)["note"])


@share_app.command("mv")
def share_mv(ref: str = _ref_arg(_complete_shares),
             name: str = typer.Argument("", help="the new name (optional with -r)"),
             region: str = _region_opt(required=False),
             plain: bool = _plain_opt()) -> None:
    """Rename an NFS share, or move it: with -r the share is copied into the
    target region and the source deleted once the copy completes."""
    _out.print(call("share_mv", ref=ref, name=name, region=region,
                    plain_name=plain)["note"])


@share_app.command("cp")
def share_cp(ref: str = _ref_arg(_complete_shares),
             name: str = typer.Argument(..., help="name for the copy (yours: <you>-<name>)"),
             region: str = _region_opt(required=False),
             plain: bool = _plain_opt()) -> None:
    """Copy a share, optionally into another region. -p names the source: a
    lab dataset copies into a share of your own."""
    v = VerdaVolume.model_validate(
        call("share_cp", ref=ref, name=name, region=region,
             plain_name=plain)["volume"])
    _out.print(f"copying to {v.name} ({v.region}): {v.id} - "
               f"status {v.status}")


# --- instance -------------------------------------------------------------
def _instance_ls(all_: bool) -> None:
    reply = call("instances", all=all_)
    show(views.instances(reply, all_))
    _warn_stale(reply)


_INST_ALL = "everyone's instances"


@instance_app.callback(invoke_without_command=True)
def _instance_default(ctx: typer.Context,
                      all_: bool = typer.Option(False, "-a", "--all",
                                                help=_INST_ALL),
                      ) -> None:
    if ctx.invoked_subcommand is None:
        _instance_ls(all_)


@instance_app.command("ls")
def instance_ls(all_: bool = typer.Option(False, "-a", "--all",
                                          help=_INST_ALL)) -> None:
    """List your Verda instances. `-a` lists every instance the lab account
    holds, including any this service did not create."""
    _instance_ls(all_)


# --- notify ---------------------------------------------------------------
def _notify_show(user: str = "") -> None:
    show(views.notify_prefs(call("notify_prefs", user=user)))


@notify_app.callback(invoke_without_command=True)
def _notify_default(ctx: typer.Context) -> None:
    if ctx.invoked_subcommand is None:
        _notify_show()


@notify_app.command("show")
def notify_show(user: str = typer.Argument(
        "", metavar="[user]", help="somebody else's (root only)")) -> None:
    """Show which notifications reach you, and which you could turn on."""
    _notify_show(user)


@notify_app.command("set")
def notify_set(
    states: str = typer.Option("", "--states", metavar="LIST",
                               help="comma-separated job states that notify; "
                                    "`notify show` lists what you may pick"),
    heartbeat: str = typer.Option("", "--heartbeat", metavar="EVERY",
                                  help="reminder while bookings are queued, "
                                       "e.g. 60m, or off"),
    digest: str = typer.Option("", "--digest", metavar="EVERY",
                               help="digest of your open bookings, e.g. 24h, "
                                    "or off"),
    expiry: str = typer.Option("", "--expiry-warn", metavar="PERCENT",
                               help="warn a queued booking this far into its "
                                    "max_wait, e.g. 80, or off"),
    stall: str = typer.Option("", "--stall", metavar="AFTER",
                              help="warn once when preparing takes this long, "
                                   "e.g. 20m, or off"),
    reset: bool = typer.Option(False, "--reset",
                               help="drop your settings and follow the "
                                    "service defaults again"),
    user: str = typer.Option("", "--user", metavar="USER",
                             help="change somebody else's (root only)"),
) -> None:
    """Change them. Options you leave out stay as they are. Failures and
    errors are always sent and cannot be turned off."""
    reply = call("notify_set", states=states, heartbeat=heartbeat,
                 digest=digest, expiry=expiry, stall=stall, reset=reset,
                 user=user)
    _out.print(reply["note"])
    show(views.notify_prefs(reply))


_QUICKSTART_INTRO = "fundament-booking books Verda instances through the lab's booking queue."

# (note, [command lines]) per section. The note is rendered ABOVE its commands
# as a shell comment, never beside them: a command line carries nothing but the
# command, so selecting one - or a whole section - and pasting it into a shell
# works. Every string goes through Text() rather than a markup string so a
# literal `--force` or `[[volumes]]` prints as written instead of being parsed
# as a (bogus) rich style tag.
_QUICKSTART_SECTIONS = [
    ("Help", [
        ("Every noun (job, vol, share, instance) has its own usage help",
         ["fundament-booking <noun> --help"]),
        ("Every action (ls, create, rm, ...) has its own usage help",
         ["fundament-booking <noun> <action> --help"]),
        ("-h is --help everywhere; the installed version",
         ["fundament-booking --version"]),
    ]),
    ("Typical flow", [
        ("See which instance types exist",
         ["fundament-booking hardware"]),
        ("See which instance types are free right now",
         ["fundament-booking hardware --free"]),
        ("Write a starter request file, then edit it",
         ["fundament-booking job toml --hw <type> --name <name> > my_job.toml"]),
        ("Validate and queue it; --dry-run validates and queues nothing. "
         "Zulip tells you as soon as the booking is ready (or failed).",
         ["fundament-booking job create my_job.toml"]),
        ("--name overrides the file's own name, so one file books a second "
         "machine without being edited",
         ["fundament-booking job create my_job.toml --name second-run"]),
        ("Watch your bookings",
         ["fundament-booking job"]),
        ("End one or more bookings: a queued one is cancelled, a running "
         "one's instance and OS volume are deleted. rm, pause and resume "
         "all take several at once.",
         ["fundament-booking job rm <id-or-name> <id-or-name>"]),
    ]),
    ("Notifications", [
        ("Zulip tells you when a booking becomes ready, fails or ends. This "
         "shows what reaches you and what you could add; failures are always "
         "sent.",
         ["fundament-booking notify"]),
        ("Turn a digest of your open bookings on - the thing that catches a "
         "booking you forgot, since a booking runs until you end it",
         ["fundament-booking notify set --digest 24h"]),
    ]),
    ("Volumes and shares", [
        ("Create a block volume, then reference it by name (or id) under "
         "[[volumes]] in your request file",
         ["fundament-booking vol create <name> <size-in-GB> --region <region>"]),
        ("Create an NFS share, referenced the same way under [[shares]]",
         ["fundament-booking share create <name> <size-in-GB> --region <region>"]),
    ]),
]


def _quickstart_section(console: Console, title: str,
                        entries: list[tuple[str, list[str]]]) -> None:
    """One quick-start section: a titled rule, then note-above-command blocks.
    No frame - a left border character lands in the clipboard as a `|`."""
    console.print(Rule(Text(title), align=ALIGN_COMMANDS_PANEL,
                       style=STYLE_COMMANDS_PANEL_BORDER))
    for note, commands in entries:
        # Wrapped by hand so a continuation line keeps the comment marker and
        # a pasted block stays a valid shell block.
        for line in textwrap.wrap(note, width=max(40, console.width - 4),
                                  initial_indent="  # ",
                                  subsequent_indent="  # "):
            console.print(Text(line, style=STYLE_COMMANDS_PANEL_BORDER))
        for command in commands:
            console.print(Text("  " + command,
                               style=STYLE_COMMANDS_TABLE_FIRST_COLUMN),
                          no_wrap=True, crop=False)
        console.print()


@app.command(rich_help_panel=_COMMAND_PANEL)
def help() -> None:
    """Print a quick-start guide: what this tool does and the typical flow."""
    # Typer's own console factory, so width/color/NO_COLOR detection and
    # non-tty behaviour match the --help screens exactly.
    console = _get_rich_console()
    console.print(Text(_QUICKSTART_INTRO))
    console.print()
    for title, entries in _QUICKSTART_SECTIONS:
        _quickstart_section(console, title, entries)


@app.command("notify-test", hidden=True)
def notify_test(user: str = typer.Argument("",
                                           help="lab username; default you")) -> None:
    """(debug) Send a Zulip test message through the service."""
    _out.print(call("notify_test", user=user)["note"])


def main() -> None:
    app(prog_name="fundament-booking")


if __name__ == "__main__":
    main()
