from __future__ import annotations

DOCUMENTATION = r"""
name: compact
author: fundament
type: stdout
short_description: The converge's console output
description:
  - A task that changes nothing is one coloured mark on a terminal, one line elsewhere; a task
    that changes, fails or is unreachable, and a C(debug) task that runs, shows as
    C(ansible.builtin.default) shows it, with its diff. The log (C(log_path)) gets every line
    the default callback writes.
  - The changed, failed and C(debug) tasks of a site role's inner run show indented under the
    outer task, which carries the variable C(fundament_inner_run). No C(debug) task of a role
    that takes a secret, which its inner play's line says.
extends_documentation_fragment:
  - ansible.builtin.default_callback
  - ansible.builtin.result_format_callback
requirements:
  - set as the stdout callback in configuration
"""

import contextlib  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402

from ansible import constants as C  # noqa: E402
from ansible.plugins.callback.default import CallbackModule as Default  # noqa: E402
from ansible.utils import color as colors  # noqa: E402
from ansible.utils.display import Display  # noqa: E402

SKIPPED, OK, CHANGED, FAILED, UNREACHABLE = range(5)
WORDS = ("skipped", "ok", "changed", "failed", "unreachable")
BOX = "■"
PLAIN = ("-", ".", "C", "F", "U")  # a mark where there is no colour to tell the boxes apart

INDENT = "    "
_HEAD = re.compile(r"(?:TASK|RUNNING HANDLER) \[")
_SHOWN = ("changed: [", "fatal: [", "failed: [")
_QUIET = ("ok: [", "skipping: [")
_VALUE = " => {"  # a result line the default follows with the result's value, up to a "}" line
# In the inner play's line (site_role's play.yml.j2): no task of the role was held to no_log.
_SECRETS = "since it takes secrets"
# A site role is root on its host: nothing it prints may drive the operator's terminal.
_CONTROL = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f]")


def _results(lines: list[str]):
    """Of a task's lines, each result's together with its value, every other line alone."""
    rest = iter(lines)
    for line in rest:
        chunk = [line]
        if line.startswith(_SHOWN + _QUIET) and line.endswith(_VALUE):
            for more in rest:
                chunk.append(more)
                if more == "}":
                    break
        if line:
            yield chunk


def _is_debug(result: list[str]) -> bool:
    """An inner run names no task's action. Of ansible.builtin's, the default writes an ok
    result's value for debug and assert alone, and assert's value holds `changed`."""
    return (result[0].startswith("ok: [") and result[0].endswith(_VALUE)
            and not any(line.startswith('    "changed": ') for line in result))


def inner_shown(stdout: str) -> list[str]:
    """Of an inner run's default output, its changed and failed tasks with their diffs and its
    debug tasks that ran, under the play's line."""
    play: list[str] = []
    blocks: list[list[str]] = []
    block = None
    for line in stdout.splitlines():
        if _HEAD.match(line):
            block = [line]
            blocks.append(block)
        elif line.startswith("PLAY ["):
            play, block = [line], None
        elif line.startswith("PLAY RECAP"):
            block = None
        elif block is not None:
            block.append(line)
    debugs = not any(_SECRETS in line for line in play)
    shown: list[str] = []
    for head, *lines in blocks:
        kept = [r for r in _results(lines)
                if not r[0].startswith(_QUIET) or debugs and _is_debug(r)]
        # A diff alone shows no task; a result that is kept does.
        if any(r[0].startswith(_SHOWN + _QUIET) for r in kept):
            shown += [head, *(line for r in kept for line in r)]
    return [_CONTROL.sub(lambda m: f"\\x{ord(m.group(0)):02x}", line)
            for line in (play + shown if shown else [])]


def _inner_color(line: str) -> str | None:
    for prefixes, color in ((("ok: [",), C.COLOR_OK),
                            (("changed: [",), C.COLOR_CHANGED),
                            (("fatal: [", "failed: ["), C.COLOR_ERROR),
                            (("+",), C.COLOR_DIFF_ADD), (("-",), C.COLOR_DIFF_REMOVE),
                            (("@@",), C.COLOR_DIFF_LINES)):
        if line.startswith(prefixes):
            return color
    return None


class _Display:
    """The display the default callback writes to. Every line goes to the log as before; to
    the screen at once, or into the list `held` for the caller to decide."""

    def __init__(self, real):
        self.real = real
        self.logged = True
        self.sink: list | None = None
        self.column = 0  # marks on the open line
        self._write = real.display
        self._row = threading.RLock()  # ansible-core's results thread writes as well
        # A worker's lines, replayed, and the controller's outside a result pass by this wrapper.
        real.display = self.write

    def __getattr__(self, name):
        return getattr(self.real, name)

    def display(self, msg, color=None, stderr=False, screen_only=False, log_only=False,
                newline=True, caplevel=None):
        if self.logged and not screen_only:
            self._write(msg, color=color, stderr=stderr, log_only=True, caplevel=caplevel)
        if log_only:
            return
        line = {"msg": msg, "color": color, "stderr": stderr, "newline": newline}
        if self.sink is None:
            self.screen(**line)
        else:
            self.sink.append(line)

    def banner(self, msg, color=None, cows=True):
        Display.banner(self, msg, color=color, cows=False)

    # A result's warnings and errors come through `display` too, so they can be held back.
    def _error(self, error, stderr):
        Display._error(self, error, stderr=stderr)

    def _warning(self, warning):
        Display._warning(self, warning)

    def _deprecated(self, warning):
        Display._deprecated(self, warning)

    def screen(self, msg, color=None, stderr=False, newline=True):
        self.write(msg, color=color, stderr=stderr, screen_only=True, newline=newline)

    def write(self, msg, color=None, stderr=False, screen_only=False, log_only=False,
              newline=True, caplevel=None):
        """Stands in for the real display's `display`: a line on the screen ends a row of
        marks first."""
        line = {"color": color, "stderr": stderr, "screen_only": screen_only,
                "log_only": log_only, "newline": newline, "caplevel": caplevel}
        # A forked worker only queues its line, and may have inherited the lock held.
        if log_only or self.real._final_q:
            self._write(msg, **line)
            return
        with self._row:
            self.end_marks()
            self._write(msg, **line)

    def mark(self, msg, color=None):
        with self._row:
            if self.column >= self.real.columns:
                self.end_marks()
            self._write(msg, color=color, screen_only=True, newline=False)
            sys.stdout.flush()
            self.column += 1

    def end_marks(self):
        with self._row:
            if self.column:
                self.column = 0
                self._write("", screen_only=True)

    @contextlib.contextmanager
    def held(self):
        before, self.sink = self.sink, []
        try:
            yield self.sink
        finally:
            self.sink = before

    @contextlib.contextmanager
    def shown(self):
        before, self.sink = self.sink, None
        try:
            yield
        finally:
            self.sink = before

    @contextlib.contextmanager
    def unlogged(self):
        before, self.logged = self.logged, False
        try:
            yield
        finally:
            self.logged = before


class CallbackModule(Default):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "stdout"
    CALLBACK_NAME = "fundament.core.compact"

    def __init__(self):
        super().__init__()
        self._display = _Display(self._display)
        self._terminal = sys.stdout.isatty()
        self._open = None  # the running task, the strongest of its results, shown in full
        self._rank: int | None = None
        self._full = False
        self._heading: list = []  # the play's banner, shown with its first task

    def _quietly(self, call) -> None:
        with self._display.held():
            call()

    def _adopt(self, task) -> None:
        if self._open is None or self._open._uuid != task._uuid:
            self._finish()
            self._open, self._rank, self._full = task, None, False

    def _name(self, task) -> tuple[str, str]:
        return (self._task_type_cache.get(task._uuid, "TASK"),
                self._last_task_name or task.get_name().strip())

    def _mark(self, rank: int) -> tuple[str, str | None]:
        """A task's mark and its colour."""
        if not colors.ANSIBLE_COLOR:
            return PLAIN[rank], None
        return BOX, (C.COLOR_SKIP, C.COLOR_OK, C.COLOR_CHANGED, C.COLOR_ERROR,
                     C.COLOR_UNREACHABLE)[rank]

    def _finish(self) -> None:
        """The mark or line of a task that never showed in full."""
        if self._open is not None and not self._full and self._rank is not None:
            if self._terminal:
                self._display.mark(*self._mark(self._rank))
            else:
                prefix, name = self._name(self._open)
                self._display.screen(f"{prefix} [{name}] {WORDS[self._rank]}")
        self._open = None

    def _show_full(self, rank: int) -> None:
        if self._full:
            return
        self._full = True
        # The log has the banner since the task began.
        with self._display.unlogged(), self._display.held() as banner:
            self._print_task_banner(self._open)
        if self._terminal:  # the task's mark heads its lines, two of the stars giving way
            mark, color = self._mark(rank)
            text = banner[0]["msg"].lstrip("\n").removesuffix("**")
            banner[0]["msg"] = f"\n{colors.stringc(mark, color) if color else mark} {text}"
        for line in banner:
            self._display.screen(**line)

    def _result(self, result, rank: int, call) -> None:
        self._adopt(result.task)
        self._rank = rank if self._rank is None else max(self._rank, rank)
        inner = (inner_shown(result.result.get("stdout") or "")
                 if result.task.vars.get("fundament_inner_run") else [])
        # What a debug task that ran says is its point: a note of check mode, a warning.
        says = rank == OK and result.task.action in C._ACTION_DEBUG
        if rank < CHANGED and not says and not inner:
            self._quietly(call)
            return
        self._show_full(rank)
        for line in inner:
            self._display.display(INDENT + line, color=_inner_color(line))
        call()

    def _handle_warnings_and_exception(self, result) -> None:
        """A result's warnings and error show whatever its task's mark. Not of a no_log task:
        ansible-core censors the result and keeps the error, which quotes the module's
        message; the log has it as before."""
        censored = result.task.no_log or result.result.get("_ansible_no_log")
        with self._display.held() if censored else self._display.shown():
            super()._handle_warnings_and_exception(result)

    def v2_runner_on_ok(self, result):
        rank = CHANGED if result.result.get("changed") else OK
        self._result(result, rank, lambda: Default.v2_runner_on_ok(self, result))

    def v2_runner_on_failed(self, result, ignore_errors=False):
        self._result(result, FAILED,
                     lambda: Default.v2_runner_on_failed(self, result, ignore_errors))

    def v2_runner_on_unreachable(self, result):
        self._result(result, UNREACHABLE,
                     lambda: Default.v2_runner_on_unreachable(self, result))

    def v2_runner_on_skipped(self, result):
        self._result(result, SKIPPED, lambda: Default.v2_runner_on_skipped(self, result))

    def v2_runner_item_on_ok(self, result):
        rank = CHANGED if result.result.get("changed") else OK
        self._result(result, rank, lambda: Default.v2_runner_item_on_ok(self, result))

    def v2_runner_item_on_failed(self, result):
        self._result(result, FAILED, lambda: Default.v2_runner_item_on_failed(self, result))

    def v2_runner_item_on_skipped(self, result):
        self._result(result, SKIPPED, lambda: Default.v2_runner_item_on_skipped(self, result))

    def v2_on_file_diff(self, result):
        with self._display.held() as lines:
            super().v2_on_file_diff(result)
        if lines:
            self._adopt(result.task)
            self._show_full(CHANGED)
            for line in lines:
                self._display.screen(**line)

    def v2_playbook_on_task_start(self, task, is_conditional):
        self._begin(task, lambda: Default.v2_playbook_on_task_start(self, task, is_conditional))

    def v2_playbook_on_handler_task_start(self, task):
        self._begin(task, lambda: Default.v2_playbook_on_handler_task_start(self, task))

    def _begin(self, task, call) -> None:
        self._finish()
        for line in self._heading:
            self._display.screen(**line)
        self._heading = []
        self._quietly(call)
        self._adopt(task)

    def v2_playbook_on_play_start(self, play):
        self._finish()
        with self._display.held() as lines:
            super().v2_playbook_on_play_start(play)
        self._heading = lines

    def v2_playbook_on_include(self, included_file):
        self._quietly(lambda: Default.v2_playbook_on_include(self, included_file))

    def v2_playbook_on_no_hosts_matched(self):
        self._quietly(lambda: Default.v2_playbook_on_no_hosts_matched(self))

    def v2_playbook_on_no_hosts_remaining(self):
        self._finish()
        super().v2_playbook_on_no_hosts_remaining()

    def v2_runner_retry(self, result):
        self._quietly(lambda: Default.v2_runner_retry(self, result))

    def v2_runner_on_async_poll(self, result):
        self._quietly(lambda: Default.v2_runner_on_async_poll(self, result))

    def v2_runner_on_async_ok(self, result):
        self._quietly(lambda: Default.v2_runner_on_async_ok(self, result))

    def v2_playbook_on_stats(self, stats):
        self._finish()
        self._display.end_marks()
        super().v2_playbook_on_stats(stats)
