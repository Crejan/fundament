"""Zulip inbound: the fundament-booking noun-verb interface, in chat.

The grammar is the CLI's - `job ls`, `job rm <ref> ...`, `vol create <name>
<size> -r <region>`, `hardware -f` - so nobody learns a second tool. Commands
live in the `fundament-booking` TOPIC of the user's own private notification channel,
`bookings/<user>`; `job create` takes the request TOML in the same message.
Every other topic there is notification-only, and a message in one is passed
over in silence - the bot sees the whole channel now, so anything else would
answer a notification.

The trust chain: Zulip authenticates every sender through Keycloak against
the directory; the channel is private with exactly the bot and its user
subscribed, and the bot additionally requires the sender to BE the channel's
user - resolved through the same directory-fed email map the outbound side
uses. Anybody else is ignored, never acted for. Every command runs through the
same `handle()` the socket uses, with that account's uid - identical
authorization, identical answers.

The listener long-polls the events API from the booking host - outbound
only, the cloud never reaches into the lab.
"""

from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import re
import shlex
import tempfile

import requests

# Typer 0.27 vendors click; there is no top-level `click` to import.
from typer._click import exceptions as click_exc

from . import cli
from .accounts import USERS, username_for
from .notify import ZulipNotifier

log = logging.getLogger("fundament-booking")

NOUNS = ("job", "vol", "share", "hardware", "instance", "notify",
         "help", "?")
# A request TOML rides in a message; Zulip caps messages well below this.
MAX_COMMAND_BYTES = 64 * 1024
RETRY_SECONDS = 15
# Longer than Zulip's heartbeat interval, so a quiet queue is not an error.
POLL_READ_TIMEOUT = 90

_FENCE_RE = re.compile(r"(?:```|~~~)[^\n]*\n(.*?)\n(?:```|~~~)", re.DOTALL)

# The help IS the CLI's help. A second hand-written copy of the grammar in this
# file is the thing that silently drifts from the tool it describes, and the
# chat interface is meant to feel like the CLI - so it renders the very same
# text, from the very same Typer commands.
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_HELP_WIDTH = 88

# In this topic only: what the shell gives the CLI for free.
BOT_EXTRA = (
    "Leave `fundament-booking` off here - this topic *is* the CLI, so write `job ls`, "
    "not `fundament-booking job ls`. You can also chain stages with `|`, or write one "
    "command per line, and put a request TOML in the same message under "
    "`job create`."
)

# Typed out of habit, and harmless: strip it, run what was meant, and say so -
# once per message, so the reminder lands without becoming noise.
PROGRAM_RE = re.compile(r"^\s*fundament-booking\b\s*", re.IGNORECASE)
PROGRAM_HINT = ("_(no need for `fundament-booking` here - this topic is the CLI; "
                "`job ls` is enough.)_")


def _trim(text: str) -> str:
    """Rich pads every line to the console width - invisible in a terminal,
    ragged in a chat message."""
    return "\n".join(line.rstrip() for line in text.splitlines()).strip("\n")


def quickstart() -> str:
    """What `fundament-booking help` PRINTS - the guide itself, not its usage screen -
    plus the one thing only this topic can do."""
    from . import cli as _cli

    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        _cli.help()
    text = _trim(_ANSI_RE.sub("", buffer.getvalue()))
    return f"```\n{text}\n```\n{BOT_EXTRA}"


def _split_pipes(line: str) -> list[str]:
    """Top-level ` | ` splits; a `|` inside quotes stays put."""
    parts, depth, cur = [], None, []
    for ch in line:
        if ch in "\"'" and depth in (None, ch):
            depth = None if depth == ch else ch
        if ch == "|" and depth is None:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return [p.strip() for p in parts]


def _pipeline(content: str) -> list[tuple[str, str]]:
    """The message as ordered (command, body) stages.

    A new stage starts at a line whose first token is a command noun, or
    across a top-level `|`; every other line attaches to the current stage as
    its body (an inline request TOML). Lines inside a ``` fence never start a
    stage, so a fenced startup script cannot be misread as a command."""
    stages: list[list[str]] = []
    fenced = False
    for line in content.split("\n"):
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            fenced = not fenced
            if stages:
                stages[-1][1] += line + "\n"
            continue
        first = stripped.split(None, 1)[0].lower() if stripped else ""
        if not fenced and first in NOUNS:
            for seg in _split_pipes(line):
                if seg:
                    stages.append([seg, ""])
        elif stages:
            stages[-1][1] += line + "\n"
        elif stripped:
            raise ValueError(f"start with a command - `help` lists them "
                             f"(got {stripped.split(None, 1)[0]!r})")
    return [(head, body) for head, body in stages]


class ZulipBot:
    """One long-poll loop; every action funnels through service.handle()."""

    def __init__(self, service, notifier: ZulipNotifier) -> None:
        self.service = service
        self.notifier = notifier
        self.site = notifier.site
        self.auth = notifier.auth
        self.timeouts = notifier.timeouts
        self._me = 0  # the bot's own user id; set at register time

    # --- transport --------------------------------------------------------
    def _get(self, path: str, *, read_timeout: float | None = None,
             **params) -> dict:
        response = requests.get(
            f"{self.site}/api/v1/{path}", params=params, auth=self.auth,
            timeout=(self.timeouts[0], read_timeout or self.timeouts[1]))
        data = response.json()
        if response.status_code >= 300 or data.get("result") != "success":
            raise RuntimeError(f"{path}: {data.get('code') or ''} "
                               f"{data.get('msg') or response.status_code}")
        return data

    def _post(self, path: str, **data) -> dict:
        response = requests.post(f"{self.site}/api/v1/{path}", data=data,
                                 auth=self.auth, timeout=self.timeouts)
        payload = response.json()
        if response.status_code >= 300 or payload.get("result") != "success":
            raise RuntimeError(f"{path}: {payload.get('code') or ''} "
                               f"{payload.get('msg') or response.status_code}")
        return payload

    def _register(self) -> tuple[str, int]:
        self._me = self._get("users/me")["user_id"]
        data = self._post("register", event_types=json.dumps(["message"]))
        return data["queue_id"], data["last_event_id"]

    # --- the loop ---------------------------------------------------------
    def run_forever(self) -> None:
        """The bot thread. No failure here may end the loop or touch a booking."""
        queue_id = ""
        last_id = -1
        stop = self.service._stop
        while not stop.is_set():
            try:
                if not queue_id:
                    queue_id, last_id = self._register()
                    log.info("event=bot-registered queue=%s", queue_id)
                data = self._get("events", read_timeout=POLL_READ_TIMEOUT,
                                 queue_id=queue_id, last_event_id=last_id)
            except requests.exceptions.ReadTimeout:
                continue  # a quiet long-poll; poll again
            except requests.exceptions.ConnectTimeout as exc:
                # NOT a heartbeat: the host is unreachable. Log and back off,
                # or a blackholed Zulip retries silently every few seconds.
                log.warning("event=bot-connect-timeout error=%s", exc)
                stop.wait(RETRY_SECONDS)
                continue
            except Exception as exc:
                if "BAD_EVENT_QUEUE_ID" in str(exc):
                    queue_id = ""
                    continue
                log.warning("event=bot-poll-failed error=%s", exc)
                stop.wait(RETRY_SECONDS)
                continue
            for event in data.get("events", []):
                last_id = max(last_id, event.get("id", last_id))
                if event.get("type") != "message":
                    continue
                try:
                    self.handle_message(event.get("message") or {})
                except Exception as exc:
                    log.error("event=bot-message-failed error=%s", exc)

    # --- authorization ----------------------------------------------------
    def _channel_user(self, stream: str, topic: str) -> str | None:
        """The user whose command TOPIC this message sits in, else None.

        Both halves must match: the bot is subscribed to the whole
        notification channel, so routing on the channel alone would make it
        answer its own booking topics."""
        if topic != self.service.config.zulip_command_topic:
            return None
        # bookings/{user} -> bookings/([a-z]{1,32})
        pattern = re.escape(self.notifier.channel_template).replace(
            re.escape("{user}"), r"([a-z]{1,32})")
        m = re.fullmatch(pattern, stream)
        return m.group(1) if m else None

    def handle_message(self, msg: dict) -> None:
        if msg.get("sender_id") == self._me or msg.get("type") != "stream":
            return
        user = self._channel_user(str(msg.get("display_recipient") or ""),
                                  str(msg.get("subject") or ""))
        if user is None:
            # A booking topic, `general`, or a channel that is not ours.
            # Silence, not a log line: these are the notifications the bot
            # itself put there.
            return
        # The sender must BE the channel's user. Anybody else who found
        # their way into the channel is ignored, not answered.
        try:
            expected = self.notifier._recipient_for(user)
        except Exception as exc:
            log.warning("event=bot-no-recipient user=%s error=%s", user, exc)
            return
        if msg.get("sender_id") != expected:
            log.warning("event=bot-foreign-sender stream=%s sender=%s",
                        msg.get("display_recipient"), msg.get("sender_id"))
            return
        content = str(msg.get("content") or "")
        if len(content.encode()) > MAX_COMMAND_BYTES:
            self._reply(msg, "message too large for a command")
            return
        # The name came off the wire (a channel title): require it in the
        # authoritative table, never resolve it through NSS - a system account
        # name must not map a chat sender to a system uid.
        record = USERS.get(user)
        uid = record.uid if record else 0
        if not uid:
            self._reply(msg, f"no lab account for {user!r}; ask an admin")
            return
        reply = self.command(uid, content)
        if reply:
            self._reply(msg, reply)

    def _reply(self, msg: dict, content: str) -> None:
        try:
            self._post("messages", type="stream",
                       to=str(msg.get("display_recipient")),
                       topic=str(msg.get("subject") or self.service.config.zulip_command_topic),
                       content=content)
        except Exception as exc:
            log.warning("event=bot-reply-failed error=%s", exc)

    # --- the grammar ------------------------------------------------------
    def command(self, uid: int, content: str) -> str:
        """A message is one command, or a pipeline of them: `a | b` on a line,
        or one command per line. Each stage's output is the next stage's body
        (its stdin), so `job toml ... | job create` composes exactly as it
        does in a shell. A lone command keeps its trailing lines as body - an
        inline request TOML under `job create`."""
        try:
            stages = _pipeline(content)
        except ValueError as exc:
            return f":cross_mark: {exc}"
        if not stages:
            return ""
        if len(stages) == 1:
            head, body = stages[0]
            return self.dispatch(uid, head, body)
        carry = ""
        reply = ""
        for i, (head, body) in enumerate(stages):
            reply, carry = self.dispatch(uid, head, carry or body, piped=True)
            # A failing stage stops the pipeline and surfaces ITS error,
            # instead of the next stage complaining about the empty input.
            if i < len(stages) - 1 and reply.startswith(":cross_mark:"):
                return reply
        return reply

    def dispatch(self, uid: int, head: str, body: str,
                 piped: bool = False):
        """Run one stage, minus a `fundament-booking` somebody typed out of habit.

        The reminder rides on the REPLY only, never on the carry: a stripped
        `fundament-booking job toml | job create` must still hand raw TOML to the next
        stage.
        """
        stripped = PROGRAM_RE.sub("", head, count=1)
        if stripped == head:
            return self._dispatch(uid, head, body, piped)
        if not stripped.strip():        # a bare `fundament-booking`
            out = f"{PROGRAM_HINT}\n{quickstart()}"
            return (out, "") if piped else out
        result = self._dispatch(uid, stripped, body, piped)
        reply, carry = result if piped else (result, "")
        reply = f"{PROGRAM_HINT}\n{reply}" if reply else PROGRAM_HINT
        return (reply, carry) if piped else reply

    def _dispatch(self, uid: int, head: str, body: str,
                  piped: bool = False):
        """Run one stage as the CLI itself, and return what it printed.

        The bot no longer knows any nouns, verbs or flags: it hands the tokens
        to the CLI's own click command tree, which parses them, resolves the
        aliases, applies the defaults and writes its tables - and the output is
        captured instead of reaching a terminal. Everything a user sees here is
        therefore what they would see in a shell, and there is no second
        grammar to keep in step.

        Returns the reply, or (reply, carry) when `piped` - carry is the raw
        text handed to the next stage.
        """
        try:
            words = shlex.split(head)
        except ValueError as exc:
            out = f":cross_mark: {exc}"
            return (out, "") if piped else out
        if not words:
            return ("", "") if piped else ""
        if words[0].lower() in ("help", "?"):
            out = quickstart()
            return (out, "") if piped else out

        # `job create` takes a FILE; here the request rides in the message. A
        # temp file keeps the CLI path intact, --name and validation included.
        cleanup = None
        if words[:2] == ["job", "create"] and body.strip():
            toml_text = self._request_toml(body)
            if not toml_text:
                out = ("give me the request TOML in the same message - "
                       "`job toml` prints a skeleton")
                return (out, "") if piped else out
            handle, path = tempfile.mkstemp(suffix=".toml")
            with os.fdopen(handle, "w") as fh:
                fh.write(toml_text + "\n")
            words.insert(2, path)
            cleanup = path

        try:
            text = self._run_cli(uid, words)
        finally:
            if cleanup:
                os.unlink(cleanup)

        # `job toml` is the one stage that produces pipeable text: raw TOML
        # forward, a fenced block when it is what the user sees.
        if words[:2] == ["job", "toml"]:
            return (text, text) if piped else f"```toml\n{text}\n```"
        out = f"```\n{text}\n```" if text.strip() else "(no output)"
        return (out, "") if piped else out

    def _request_toml(self, body: str) -> str:
        """The request TOML: a fenced block if there is one, else the text."""
        m = _FENCE_RE.search(body)
        return (m.group(1) if m else body).strip()

    def _run_cli(self, uid: int, words: list[str]) -> str:
        """Invoke the CLI in this process, as this user, and capture it.

        standalone_mode=False so click raises instead of calling sys.exit; a
        usage error is then just more captured text rather than a dead worker.
        """
        import typer.main

        cmd = typer.main.get_command(cli.app)
        buffer = io.StringIO()
        try:
            with cli.in_process(lambda req: self.service.handle(uid, req),
                                width=_HELP_WIDTH, user=username_for(uid)), \
                    contextlib.redirect_stdout(buffer), \
                    contextlib.redirect_stderr(buffer):
                cmd.main(args=words, prog_name="fundament-booking",
                         standalone_mode=False)
        except click_exc.ClickException as exc:
            # UsageError included: a mistyped flag is more captured
            # text, not a dead worker.
            buffer.write(f"\n{exc.format_message()}")
        except (click_exc.Exit, click_exc.Abort, SystemExit):
            pass
        except Exception as exc:  # noqa: BLE001 - a bug must not kill the loop
            log.exception("event=bot-command-failed user=%s", uid)
            buffer.write(f"\n{type(exc).__name__}: {exc}")
        return _trim(_ANSI_RE.sub("", buffer.getvalue()))
