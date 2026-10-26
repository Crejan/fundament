"""An HTTP request with a whole-exchange deadline; every outcome is returned, never raised.

Socket timeouts are per operation, so a peer dripping a byte a second holds a client as
long as it likes; here a timer shuts every socket of the exchange at the deadline. No
redirect unless asked and no proxy from the environment: a loopback-validated URL must
not be rerouted. http and https only.
"""

from __future__ import annotations

import http.client
import json
import socket
import ssl
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

from ._missing import NO_DEFAULT

_CHUNK = 64 * 1024
_MAX_REDIRECTS = 5
_REDIRECTS = {301, 302, 303, 307, 308}
# Headers that belong to the origin the caller named, never to a host a redirect picked.
_CREDENTIALS = ("authorization", "cookie")


@dataclass(frozen=True)
class HttpResponse:
    status: int
    body: bytes
    error: str
    truncated: bool

    @property
    def answered(self) -> bool:
        return self.status != 0

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and not self.truncated

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self, default: Any = NO_DEFAULT) -> Any:
        """The body as JSON; the one raising method, unless a default is named."""
        try:
            return json.loads(self.body)
        except ValueError:
            if default is NO_DEFAULT:
                raise
            return default


def _shut(sock: socket.socket) -> None:
    # The plain socket's shutdown even for TLS: SSLSocket.shutdown drops its TLS object
    # while the reader may still be using it.
    try:
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except OSError:
        pass


class _Exchange:
    """The sockets of one exchange; shut together at the deadline, or at once if it passed."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sockets: list[socket.socket] = []
        self.expired = False

    def register(self, sock: socket.socket) -> None:
        with self._lock:
            self._sockets.append(sock)
            if self.expired:
                _shut(sock)

    def expire(self) -> None:
        with self._lock:
            self.expired = True
            for sock in self._sockets:
                _shut(sock)


class _Connection(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, *, timeout: float, exchange: _Exchange,
                 context: ssl.SSLContext | None = None, server_hostname: str | None = None):
        super().__init__(host, port, timeout=timeout)
        self._exchange = exchange
        self._tls = context
        self._server_hostname = server_hostname

    def connect(self) -> None:
        super().connect()
        self._exchange.register(self.sock)
        if self._tls is not None:
            self.sock = self._tls.wrap_socket(self.sock, server_hostname=self._server_hostname,
                                              do_handshake_on_connect=False)
            self._exchange.register(self.sock)
            self.sock.do_handshake()


def _connection(parts, proxy: str | None, timeout: float, exchange: _Exchange,
                context: ssl.SSLContext | None) -> tuple[_Connection, str]:
    secure = parts.scheme == "https"
    port = parts.port or (443 if secure else 80)
    tls = (context or ssl.create_default_context()) if secure else None
    path = urlunsplit(("", "", parts.path or "/", parts.query, ""))
    if proxy is None:
        return _Connection(parts.hostname, port, timeout=timeout, exchange=exchange,
                           context=tls, server_hostname=parts.hostname), path
    via = urlsplit(proxy)
    if via.scheme != "http" or not via.hostname:
        raise ValueError(f"proxy {proxy!r} is not an http://host:port URL")
    conn = _Connection(via.hostname, via.port or 8080, timeout=timeout, exchange=exchange,
                       context=tls, server_hostname=parts.hostname)
    if secure:
        conn.set_tunnel(parts.hostname, port)
        return conn, path
    return conn, urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))


def _origin(url: str) -> tuple[str, str | None, int | None]:
    parts = urlsplit(url)
    return parts.scheme, parts.hostname, parts.port


def _read_body(response: http.client.HTTPResponse, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while size <= max_bytes:
        chunk = response.read(min(_CHUNK, max_bytes + 1 - size))
        if not chunk:
            break
        chunks.append(chunk)
        size += len(chunk)
    return b"".join(chunks)


def _exchange(url: str, method: str, data: bytes | None, headers: Mapping[str, str],
              timeout: float, max_bytes: int, follow_redirects: bool, proxy: str | None,
              context: ssl.SSLContext | None, exchange: _Exchange) -> HttpResponse:
    for _hop in range(_MAX_REDIRECTS + 1):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            return HttpResponse(0, b"", f"unsupported scheme {parts.scheme!r}", False)
        if not parts.hostname:
            return HttpResponse(0, b"", f"no host in {url!r}", False)
        try:
            conn, path = _connection(parts, proxy, timeout, exchange, context)
        except ValueError as exc:
            return HttpResponse(0, b"", str(exc), False)
        try:
            conn.request(method, path, body=data, headers=dict(headers))
            response = conn.getresponse()
            body = _read_body(response, max_bytes)
            truncated = len(body) > max_bytes
            body = body[:max_bytes]
            if exchange.expired:
                return HttpResponse(0, b"", f"timed out after {timeout:g} s", False)
            announced = response.getheader("Content-Length")
            if announced is not None and not truncated and int(announced) > len(body):
                return HttpResponse(0, b"", f"short body: {len(body)} of {announced} bytes",
                                    False)
            location = response.getheader("Location")
            if follow_redirects and response.status in _REDIRECTS and location:
                target = urljoin(url, location)
                if _origin(target) != _origin(url):
                    headers = {key: value for key, value in headers.items()
                               if key.lower() not in _CREDENTIALS}
                url = target
                if response.status in (301, 302, 303) and method != "HEAD":
                    method, data = "GET", None
                continue
            return HttpResponse(response.status, body, "", truncated)
        except (OSError, http.client.HTTPException, ValueError) as exc:
            # A per-step socket timeout (connect, handshake) is the same outcome as the
            # deadline; one text for both.
            if exchange.expired or isinstance(exc, TimeoutError):
                return HttpResponse(0, b"", f"timed out after {timeout:g} s", False)
            return HttpResponse(0, b"", f"{type(exc).__name__}: {exc}", False)
        finally:
            conn.close()
    return HttpResponse(0, b"", f"more than {_MAX_REDIRECTS} redirects", False)


def http_request(url: str, *, timeout: float, method: str = "GET", data: bytes | None = None,
                 headers: Mapping[str, str] | None = None, max_bytes: int = 2**20,
                 follow_redirects: bool = False, proxy: str | None = None,
                 context: ssl.SSLContext | None = None) -> HttpResponse:
    """Perform one request within `timeout` seconds overall; nothing a peer does raises.

    A non-2xx is an answer with its body; a 3xx is an answer unless `follow_redirects`.
    The body is read up to `max_bytes` and `truncated` says when there was more. A body
    shorter than its Content-Length, or a deadline passed during the read, is no answer.
    A process that may start no thread gets "not asked" instead of an unbounded call.
    """
    timeout = float(timeout)
    exchange = _Exchange()
    timer = threading.Timer(timeout, exchange.expire)
    timer.daemon = True
    try:
        timer.start()
    except RuntimeError as exc:
        return HttpResponse(0, b"", f"not asked: cannot start the deadline thread ({exc})",
                            False)
    try:
        return _exchange(url, method, data, headers or {}, timeout, max_bytes,
                         follow_redirects, proxy, context, exchange)
    finally:
        timer.cancel()
