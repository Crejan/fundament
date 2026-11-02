"""One way to ask an HTTP endpoint. Every outcome of the exchange is returned,
as with `run`: an answer with its status and body whatever the status says, or
no answer and the reason. Nothing a server or a network does raises here.

    answer = http_request(url, timeout=20, max_bytes=4 << 20)
    if not answer.answered: ...      # no connection, a timeout, a URL that is not http
    if answer.status != 200: ...     # the body is still there: Prometheus explains a 400 in it

The traps this codifies, each of which urllib's defaults walk into:

  no deadline    `timeout` has no default. urllib's own is per socket
                 operation, so a server that drips a byte a second holds a
                 caller for as long as it likes; here the connection is shut
                 at the deadline, whatever is arriving - status line, headers
                 or body. What comes before a connection stands is not under
                 that clock: the name lookup has no timeout in Python at all,
                 and connecting and the TLS handshake are each bounded by
                 `timeout` per step and per address tried.
  no cap         the body is read up to `max_bytes` and `truncated` says so; an
                 endpoint that answers a gigabyte is not read into memory
  a 4xx raised   HTTPError is an answer here, with its body
  a short body   a peer that closes before the length it announced has not
                 answered; http.client says so only for an unsized read
  file://        urlopen opens it; only http and https are asked
  the proxy      the route never comes from http_proxy in the environment,
                 which for a program a caller enters is the caller's
  a redirect     not followed unless asked: a caller that checked where it is
                 asking has not checked where a 302 sends it, and a redirected
                 POST arrives as a GET
"""

from __future__ import annotations

import http.client
import json
import socket
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

from ._missing import NO_DEFAULT


class HttpResponse(NamedTuple):
    status: int  # 0 when no answer arrived
    body: bytes
    error: str  # why no answer arrived, else ""
    truncated: bool  # the body is longer than max_bytes; what is here is its head

    @property
    def answered(self) -> bool:
        return self.status != 0

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and not self.truncated

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", "replace")

    def json(self, default=NO_DEFAULT):
        """The body as JSON. This is the caller's parse of an answer that did
        arrive, and the one thing here that raises: ValueError for a body that
        is no JSON, as json.loads would, unless a default is named."""
        try:
            return json.loads(self.text)
        except ValueError:
            if default is NO_DEFAULT:
                raise
            return default


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kw):
        return None  # urllib then raises the 3xx as an HTTPError, which is an answer here


class _Deadline:
    """Shuts the exchange's connection when the time is up. A blocked read
    then returns, which no per-operation timeout makes a dripping peer do."""

    def __init__(self, seconds: float):
        self.late = False
        self._sockets: list[socket.socket] = []
        self._lock = threading.Lock()
        self._timer = threading.Timer(seconds, self._expire)
        self._timer.daemon = True

    def start(self) -> None:
        self._timer.start()  # RuntimeError when the process may start no thread: http_request answers that

    def cancel(self) -> None:
        self._timer.cancel()

    def watch(self, sock) -> None:
        with self._lock:
            self._sockets.append(sock)
            late = self.late
        if late:
            self._shut(sock)  # connected after the deadline: nothing more is exchanged on it

    def _expire(self) -> None:
        with self._lock:
            self.late = True
            sockets = list(self._sockets)
        for sock in sockets:
            self._shut(sock)

    @staticmethod
    def _shut(sock) -> None:
        try:
            # The plain socket's shutdown, also for a TLS one: SSLSocket's own
            # first drops its TLS object, which the reading thread may be
            # between checking and using - an AttributeError no caller expects.
            socket.socket.shutdown(sock, socket.SHUT_RDWR)
        except OSError:
            pass  # already closed by its owner


def _watched(connection_class, deadline: _Deadline):
    """The connection class urllib asks for, reporting its socket once it stands."""
    def connection(host, **kw):
        made = connection_class(host, **kw)
        connect = made.connect

        def connect_and_report():
            connect()
            deadline.watch(made.sock)

        made.connect = connect_and_report
        return made
    return connection


class _Http(urllib.request.HTTPHandler):
    def __init__(self, deadline: _Deadline):
        super().__init__()
        self._deadline = deadline

    def http_open(self, request):
        return self.do_open(_watched(http.client.HTTPConnection, self._deadline), request)


class _Https(urllib.request.HTTPSHandler):
    def __init__(self, deadline: _Deadline, context):
        super().__init__(context=context)
        self._deadline, self._asked_context = deadline, context

    def https_open(self, request):
        return self.do_open(_watched(http.client.HTTPSConnection, self._deadline), request,
                            context=self._asked_context)  # None: http.client builds the verifying default


def http_request(url: str, *, timeout: float, method: str = "GET", data: bytes | None = None,
                 headers: dict | None = None, max_bytes: int = 1 << 20, follow_redirects: bool = False,
                 proxy: str | None = None, context=None) -> HttpResponse:
    """`timeout` is seconds and has no default; what it bounds is said at the
    top of this file. `proxy` is the one proxy URL to use, or none at all;
    `context` an ssl.SSLContext where the default verification is not the one
    wanted."""
    if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
        return HttpResponse(0, b"", f"{url!r} is not an http or https URL", False)
    deadline = _Deadline(timeout)
    try:
        deadline.start()
    except RuntimeError as refused:  # a unit at its TasksMax: without the watchdog the deadline is not kept
        return HttpResponse(0, b"", f"not asked, no thread for the deadline: {refused}", False)
    try:
        return _exchange(deadline, url, timeout, method, data, headers, max_bytes, follow_redirects, proxy, context)
    finally:
        deadline.cancel()


def _exchange(deadline: _Deadline, url, timeout, method, data, headers, max_bytes, follow_redirects, proxy,
              context) -> HttpResponse:
    handlers = [urllib.request.ProxyHandler({"http": proxy, "https": proxy} if proxy else {}),
                _Http(deadline), _Https(deadline, context)]
    if not follow_redirects:
        handlers.append(_NoRedirect())
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(url, data=data, headers=dict(headers or {}), method=method)
    try:
        try:
            answer = opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as refused:  # a status outside 2xx, with a body worth reading
            answer = refused
        with answer:
            body = answer.read(max_bytes + 1)
            status = answer.status
            missing = getattr(answer, "length", None) if len(body) <= max_bytes else None
    except (OSError, ValueError, http.client.HTTPException) as failed:
        # URLError and socket.timeout are OSErrors; HTTPException is not, and is
        # what a server that closes mid-answer produces.
        if deadline.late:
            return HttpResponse(0, b"", f"no complete answer within {timeout}s", False)
        reason = getattr(failed, "reason", None) or failed
        return HttpResponse(0, b"", f"{type(failed).__name__}: {reason}", False)
    if deadline.late:
        # Asked after the read, not instead of it: a body without a length
        # ends where the connection does, and a connection this shut would
        # otherwise pass for a complete answer.
        return HttpResponse(0, b"", f"no complete answer within {timeout}s", False)
    if missing:
        # http.client raises IncompleteRead only for a read without a size;
        # with one, a peer that closes early hands over a short body and no
        # complaint, which would pass for the answer.
        return HttpResponse(0, b"", f"the peer closed {missing} bytes short of the length it announced", False)
    return HttpResponse(status, body[:max_bytes], "", len(body) > max_bytes)
