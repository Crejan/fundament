"""The kit self-test: prove the environment this interpreter runs in, not the code.

Run with the environment's own interpreter before it becomes live. Lazy loading means
`import fundament_host` proves nothing, so the first case imports every module and
resolves every export; the rest are the traps the library closes, exercised once each.
`--check` proves without writing; `--metric PATH` publishes the build-info family only
when its text differs, so the file's mtime dates the last environment change.
"""

from __future__ import annotations

import argparse
import importlib
import logging
import os
import platform
import socket
import stat
import sys
import tempfile
from collections.abc import Callable
from importlib import resources

from . import _EXPORTS, __version__
from .names import METRIC_PREFIX

BUILD_INFO = METRIC_PREFIX + "host_kit_build_info"
BUILD_INFO_HELP = "The interpreter, core library and build this host's kit runs"
_SLEEP_TIMEOUT_SEC = 0.5


class Failure(Exception):
    pass


def _case_imports() -> None:
    package = importlib.import_module(__package__)
    for name, module in _EXPORTS.items():
        importlib.import_module(f"{__package__}.{module or name}")
        getattr(package, name)


def _case_run() -> None:
    from .process import TIMED_OUT, run
    result = run(["sh", "-c", "echo out; echo err >&2"], timeout=10)
    if not result.ok or result.stdout != "out\n" or result.stderr != "err\n":
        raise Failure(f"run: {result}")
    result = run(["sh", "-c", "sleep 5"], timeout=_SLEEP_TIMEOUT_SEC)
    if not result.timed_out or result.returncode != TIMED_OUT or result.abandoned:
        raise Failure(f"run: a sleeping child was not killed: {result}")


def _case_atomic_write() -> None:
    from .files import atomic_write
    old = os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory() as directory:
            target = os.path.join(directory, "file.prom")
            atomic_write(target, "content\n")
            mode = stat.S_IMODE(os.stat(target).st_mode)
            with open(target, encoding="utf-8") as handle:
                text = handle.read()
            if mode != 0o644 or text != "content\n":
                raise Failure(f"atomic_write: mode {mode:o}, content {text!r}")
            atomic_write(target, b"\x00\x01", mode=0o600)
            mode = stat.S_IMODE(os.stat(target).st_mode)
            with open(target, "rb") as handle:
                data = handle.read()
            if mode != 0o600 or data != b"\x00\x01":
                raise Failure(f"atomic_write: bytes at mode {mode:o}, content {data!r}")
            leftovers = [name for name in os.listdir(directory) if name != "file.prom"]
            if leftovers:
                raise Failure(f"atomic_write: left {leftovers}")
    finally:
        os.umask(old)


def _case_settings() -> None:
    from .settings import load_settings
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, "settings.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('{"limit": 2}\n')
        loaded = load_settings(path, {"limit": (int, 1), "name": (str, "default")})
    if loaded != {"limit": 2, "name": "default"}:
        raise Failure(f"load_settings: {loaded}")


def _case_tool() -> None:
    from .query import CommandFailed, tool
    sh = tool("sh", timeout=10)
    lines = sh.lines("-c", "printf ' a \\n\\n b\\n'")
    if lines != ["a", "b"]:
        raise Failure(f"Tool.lines: {lines}")
    slow = tool("sh", timeout=_SLEEP_TIMEOUT_SEC)
    try:
        slow.lines("-c", "sleep 5", default=[])
    except CommandFailed:
        return
    raise Failure("Tool.lines: a timeout was absorbed into a default")


def _case_which_and_input() -> None:
    from .process import run, which
    sh = which("sh")
    if sh is None or not os.path.isabs(sh):
        raise Failure(f"which('sh') = {sh!r}")
    result = run([sh, "-c", "cat"], timeout=10, input="through stdin\n")
    if not result.ok or result.stdout != "through stdin\n":
        raise Failure(f"run(input=): {result}")


def _case_x509() -> None:
    from .x509 import certificate, pem_certificates
    pem = resources.files(__package__).joinpath("selftest.pem").read_bytes()
    cert = certificate(pem_certificates(pem)[0])
    if cert.subject.values("2.5.4.3") != ["selftest.example.org"]:
        raise Failure(f"x509: subject {cert.subject.rfc4514()!r}")
    if not cert.not_before < cert.not_after:
        raise Failure("x509: validity out of order")


def _case_http() -> None:
    from .http import http_request
    response = http_request("file:///etc/hostname", timeout=5)
    if response.answered or "scheme" not in response.error:
        raise Failure(f"http_request: file:// gave {response}")


class _Stub:
    pass


def _case_server() -> None:
    from .server import Handler, serve

    class Echo(Handler):
        def do_POST(self) -> None:
            data = self.body()
            if data is not None:
                self.reply(200, data)

    if not callable(serve):
        raise Failure("serve is not callable")
    client, peer = socket.socketpair()
    try:
        client.sendall(b"POST /echo HTTP/1.0\r\nContent-Length: 5\r\n\r\nhello")
        handler = Echo(peer, ("local", 0), _Stub())
        if handler.connection.gettimeout() is None:
            raise Failure("Handler: no socket timeout")
        peer.close()
        chunks = []
        while chunk := client.recv(4096):
            chunks.append(chunk)
    finally:
        client.close()
    answer = b"".join(chunks)
    if not answer.startswith(b"HTTP/1.0 200") or not answer.endswith(b"\r\n\r\nhello"):
        raise Failure(f"Handler: {answer!r}")


def _case_syslog() -> None:
    from .syslogger import _SyslogHandler, syslog_journal
    root = logging.getLogger()
    before = len(root.handlers)
    logger = syslog_journal("fundament-host-selftest")
    added = [handler for handler in root.handlers if isinstance(handler, _SyslogHandler)]
    try:
        if logger.name != "fundament-host-selftest" or len(root.handlers) != before + 1:
            raise Failure("syslog_journal: logger or handler count wrong")
    finally:
        for handler in added:
            root.removeHandler(handler)


def _case_lock_and_ledger() -> None:
    from .backup import ledger
    from .locks import LockBusy, lock
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, "selftest.lock")
        held = lock(path, wait_sec=0)
        try:
            try:
                lock(path, wait_sec=0)
            except LockBusy as busy:
                if f"pid {os.getpid()}" not in busy.holder:
                    raise Failure(f"lock: holder {busy.holder!r}") from None
            else:
                raise Failure("lock: taken twice")
        finally:
            held.release()
        lock(path, wait_sec=0).release()
        book = os.path.join(directory, "ledger.prom")
        first = ledger(book)
        first.succeeded("home", "offsite", 100.0, 5)
        first.write()
        second = ledger(book)
        second.failed("mail", "offsite", 200.0)
        second.write()
        third = ledger(book)
        if third.success != {("home", "offsite"): (100.0, 5)} or \
                third.first_attempt != {("mail", "offsite"): 200.0}:
            raise Failure(f"ledger: {third.success} {third.first_attempt}")


def _build_metric() -> str:
    from .metrics import metric, render_metrics
    labels = {"python": platform.python_version(), "core": __version__, "build": build_id()}
    return render_metrics([metric(BUILD_INFO, BUILD_INFO_HELP, 1, labels)])


def _case_metric() -> None:
    text = _build_metric()
    if f"{BUILD_INFO}{{" not in text:
        raise Failure(f"metric: {text!r}")


def tls_anchors() -> int:
    """Loaded CA count plus hashed entries of the CA directory: evidence anchors exist."""
    import ssl
    count = ssl.create_default_context().cert_store_stats().get("x509_ca", 0)
    capath = ssl.get_default_verify_paths().capath
    if capath and os.path.isdir(capath):
        # OpenSSL reads a hashed directory lazily, so the loaded count is 0 on a layout
        # whose HTTPS works; the hashed names count as anchors.
        count += sum(1 for name in os.listdir(capath)
                     if len(name) > 9 and name[8] == "." and name[9:].isdigit())
    return count


def build_id() -> str:
    """The build id from the interpreter's real prefix (`<prefix>/builds/<id>/venv`)."""
    prefix = os.path.realpath(sys.prefix)
    build = os.path.dirname(prefix)
    if os.path.basename(os.path.dirname(build)) == "builds":
        return os.path.basename(build)
    return "unknown"


CASES: list[tuple[str, Callable[[], None]]] = [
    ("imports", _case_imports),
    ("run", _case_run),
    ("atomic_write", _case_atomic_write),
    ("settings", _case_settings),
    ("tool", _case_tool),
    ("which_and_input", _case_which_and_input),
    ("x509", _case_x509),
    ("http", _case_http),
    ("server", _case_server),
    ("syslog", _case_syslog),
    ("lock_and_ledger", _case_lock_and_ledger),
    ("metric", _case_metric),
]


def _publish(path: str) -> str:
    from .files import atomic_write
    text = _build_metric()
    try:
        with open(path, encoding="utf-8") as handle:
            if handle.read() == text:
                return "unchanged"
    except OSError:
        pass
    atomic_write(path, text, mode=0o644)
    return "wrote"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-host-selftest", description=__doc__)
    parser.add_argument("--check", action="store_true", help="prove without writing")
    parser.add_argument("--metric", metavar="PATH", help="publish the build-info family here")
    parser.add_argument("--require-tls-trust", action="store_true",
                        help="fail when the interpreter finds no trust anchors")
    args = parser.parse_args(argv)
    for number, (name, case) in enumerate(CASES, 1):
        try:
            case()
        except Exception as exc:
            print(f"case {number} {name}: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
    anchors = tls_anchors()
    if anchors == 0:
        if args.require_tls_trust:
            print("case 13 tls: no trust anchors found", file=sys.stderr)
            return 1
        print("warning: no trust anchors found", file=sys.stderr)
    verdict = "checked"
    if args.metric and not args.check:
        verdict = _publish(args.metric)
    print(f"{verdict} python={platform.python_version()} core={__version__} "
          f"build={build_id()} tls_ca={anchors}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
