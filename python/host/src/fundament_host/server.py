"""A small threaded HTTP server with a whole-connection deadline and a connection cap.

One thread and descriptor per connection until accept() fails lets silent peers keep
callers out; a per-operation socket timeout lets a dripping peer hold a thread as long
as it likes. Here a timer cuts every connection at `deadline`, a request cut while its
headers were arriving is never dispatched, and at most `max_requests` connections are in
flight: a newcomer replaces the oldest connection still sending, or gets a bare 503 when
every slot is busy working.
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_log = logging.getLogger(__name__)
_WARN_EVERY_SEC = 30
_503 = b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"


def _shut(sock: socket.socket) -> None:
    try:
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except OSError:
        pass


class Handler(BaseHTTPRequestHandler):
    """Subclass and define `do_GET`/`do_POST`; use `body()` and `reply()`."""

    timeout = 30  # idle: one socket operation
    deadline = 60  # the whole connection
    max_body = 2**20

    def setup(self) -> None:
        super().setup()
        self._cut = False
        self._timer = threading.Timer(self.deadline, self._expire)
        self._timer.daemon = True
        self._timer.start()

    def _expire(self) -> None:
        self._cut = True
        _shut(self.connection)

    def finish(self) -> None:
        self._timer.cancel()
        try:
            super().finish()
        except OSError:
            pass

    def _state(self, state: str) -> None:
        mark = getattr(self.server, "mark", None)
        if mark is not None:
            mark(self.connection, state)

    def handle_one_request(self) -> None:
        try:
            self._state("reading")
            self.raw_requestline = self.rfile.readline(65537)
            if len(self.raw_requestline) > 65536:
                self.requestline = ""
                self.request_version = ""
                self.command = ""
                self.send_error(414)
                return
            if not self.raw_requestline:
                self.close_connection = True
                return
            if not self.parse_request():
                return
            if self._cut:
                # http.server takes the end of the connection as the end of the headers.
                self.close_connection = True
                return
            name = "do_" + self.command
            if not hasattr(self, name):
                self.send_error(501, f"Unsupported method ({self.command!r})")
                return
            self._state("working")
            getattr(self, name)()
            self.wfile.flush()
        except TimeoutError as exc:
            self.log_error("Request timed out: %r", exc)
            self.close_connection = True

    def body(self) -> bytes | None:
        """The request body; None after answering 400/413 or when the peer stopped short."""
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            # Unread chunk bytes would become the next request on a kept-alive connection.
            self.send_error(411, "Length Required")
            self.close_connection = True
            return None
        length = self.headers.get("Content-Length")
        if length is None:
            return b""
        try:
            size = int(length)
        except ValueError:
            size = -1
        if size < 0:
            self.send_error(400, "Bad Content-Length")
            self.close_connection = True
            return None
        if size > self.max_body:
            self.send_error(413)
            self.close_connection = True
            return None
        data = self.rfile.read(size)
        if len(data) < size:
            _log.debug("%s: body short: %d of %d bytes", self.address_string(), len(data), size)
            self.close_connection = True
            return None
        return data

    def reply(self, status: int, body: bytes | str = b"",
              content_type: str = "text/plain; charset=utf-8") -> None:
        payload = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: object) -> None:
        _log.debug("%s %s", self.address_string(), format % args)


class _Server(ThreadingHTTPServer):
    daemon_threads = True  # a request in flight never holds a restart
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], handler: type[Handler], max_requests: int,
                 bind: bool = True):
        self.max_requests = max_requests
        self._lock = threading.Lock()
        self._connections: dict[socket.socket, str] = {}
        self._warned = 0.0
        super().__init__(address, handler, bind_and_activate=bind)

    def mark(self, connection: socket.socket, state: str) -> None:
        with self._lock:
            if connection in self._connections:
                self._connections[connection] = state

    def in_flight(self) -> int:
        with self._lock:
            return len(self._connections)

    def process_request(self, request: socket.socket, client_address) -> None:
        victim = None
        with self._lock:
            if len(self._connections) >= self.max_requests:
                victim = next((sock for sock, state in self._connections.items()
                               if state == "reading"), None)
                if victim is None:
                    now = time.monotonic()
                    if now - self._warned >= _WARN_EVERY_SEC:
                        self._warned = now
                        _log.warning("%d connections in flight, refusing %s",
                                     self.max_requests, client_address)
                    refused = True
                else:
                    del self._connections[victim]
                    refused = False
            else:
                refused = False
            if not refused:
                self._connections[request] = "reading"
        # Outside the lock: shutdown_request takes it again.
        if refused:
            try:
                request.sendall(_503)
            except OSError:
                pass
            self.shutdown_request(request)
            return
        if victim is not None:
            _shut(victim)
        super().process_request(request, client_address)

    def shutdown_request(self, request) -> None:
        with self._lock:
            self._connections.pop(request, None)
        super().shutdown_request(request)

    def handle_error(self, request, client_address) -> None:
        _log.error("request from %s failed", client_address, exc_info=True)


def _server(handler: type[Handler], port: int, host: str, max_requests: int) -> _Server:
    return _Server((host, port), handler, max_requests)


def serve(handler: type[Handler], port: int, *, host: str = "127.0.0.1",
          max_requests: int = 64) -> None:
    """Bind (an unbindable port raises before serving), log the address, serve forever."""
    server = _server(handler, port, host, max_requests)
    _log.info("listening on %s:%d", *server.server_address[:2])
    server.serve_forever()
