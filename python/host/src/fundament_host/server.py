"""One way to answer HTTP on a host: a webhook receiver, an exporter.

    class Hook(Handler):
        def do_POST(self):
            body = self.body()
            if body is None:
                return
            self.reply(200, "OK")

    serve(Hook, port)

Six things http.server leaves to every program, made here once:

  a silent peer    a connection that sends nothing holds its thread for ever,
                   and on a single-threaded server holds the service; the
                   socket has a timeout
  a slow peer      that timeout is per socket operation, so a request sent a
                   byte at a time keeps its thread as long as the peer likes;
                   the connection is shut `deadline` seconds after it opened,
                   whatever it is doing
  many peers       one thread and one descriptor per connection, without end,
                   until accept() itself fails; at most `max_requests` are in
                   flight. At that limit a new connection takes the place of
                   the oldest one that has not finished sending its request,
                   so connections that say nothing or drip cannot keep a
                   caller out; when every one of them is a request being
                   worked on, the newcomer is answered 503
  the body         Content-Length is the peer's claim; it is parsed, bounded,
                   and refused with 400 or 413 instead of read, and a body
                   that ends short of it is not handed on as if it were whole
  a crash          socketserver prints a handler's traceback to stderr bare,
                   so journald files it at info; it is logged at error
  the bind         loopback unless the caller names another address

Threaded, daemon threads: a request in flight never holds a restart.
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger("fundament_host")


class Handler(BaseHTTPRequestHandler):
    timeout = 30  # seconds a peer may say nothing, on connect and between requests
    deadline = 60  # seconds a connection may last in all; a handler that needs longer for its own work says so
    max_body = 1 << 20

    def setup(self):
        super().setup()
        self.cut = False
        self._waiting(True)
        self._late = threading.Timer(self.deadline, self._cut)
        self._late.daemon = True
        self._late.start()

    def finish(self):
        self._late.cancel()
        self._waiting(False)
        super().finish()

    def _waiting(self, still: bool) -> None:
        """Tell the server whether this connection is still sending its
        request: only such a one gives its place up at the limit."""
        told = getattr(getattr(self, "server", None), "waiting", None)  # a handler may be driven without a server
        if told is not None:
            told(self, still)

    def _cut(self):
        """The deadline: a read or a write the peer is stretching returns."""
        self.cut = True
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  # the request ended as the timer fired

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except OSError:
            if not self.cut:
                raise
            self.close_connection = True  # a write into the connection this shut is not the handler's crash

    def parse_request(self) -> bool:
        """http.server takes the end of the connection for the end of the
        headers, so a request cut at the deadline would be dispatched with
        whatever headers had arrived - and without its Content-Length."""
        if not super().parse_request() or self.cut:
            self.close_connection = True
            return False
        if not self.headers.get("Content-Length"):
            self._waiting(False)  # nothing more to come from the peer: from here on it is this side's work
        return True

    def body(self) -> bytes | None:
        """The request body, or None when there is none to act on: a length
        that is no number or more than `max_body`, refused and answered here,
        or a peer that stopped short of the length it announced, to whom
        nothing can be said."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            self.reply(400, "bad Content-Length\n")
            return None
        if length > self.max_body:
            self.reply(413, "body too large\n")
            return None
        sent = self.rfile.read(length)
        self._waiting(False)
        if len(sent) != length:
            self.close_connection = True
            log.debug("%s sent %d of the %d bytes it announced", self.address_string(), len(sent), length)
            return None
        return sent

    def reply(self, status: int, body: str | bytes = "", content_type: str = "text/plain; charset=utf-8") -> None:
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        """Debug, so off by default: a line per scrape is the journal's noise."""
        log.debug("%s %s", self.address_string(), fmt % args)


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, handler, bind_and_activate=True, *, max_requests: int = 64):
        super().__init__(address, handler, bind_and_activate)
        self.max_requests = int(max_requests)
        self._lock = threading.Lock()
        self._in_flight = 0
        self._sending: dict = {}  # handlers whose request has not all arrived, oldest first
        self._said = float("-inf")

    def waiting(self, handler, still: bool) -> None:
        with self._lock:
            if still:
                self._sending[handler] = None
            else:
                self._sending.pop(handler, None)

    def process_request(self, request, client_address):
        with self._lock:
            full = self._in_flight >= self.max_requests
            oldest = next(iter(self._sending), None) if full else None
            if oldest is not None:
                del self._sending[oldest]
            if not full or oldest is not None:
                self._in_flight += 1
        if full:
            self._say()
            if oldest is None:  # every place is a request being worked on
                _unavailable(request)
                self.shutdown_request(request)
                return
            oldest._cut()  # its read returns and its thread ends; the newcomer does not wait for that
        try:
            super().process_request(request, client_address)
        except BaseException:
            with self._lock:
                self._in_flight -= 1  # no thread was started to give the place back
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self._lock:
                self._in_flight -= 1

    def _say(self) -> None:
        if time.monotonic() - self._said > _SAY_AGAIN:
            self._said = time.monotonic()
            log.warning("%d requests in flight, the limit: the oldest connection still sending its request "
                        "gives way to each new one", self.max_requests)

    def handle_error(self, request, client_address):
        log.error("request from %s failed", client_address[0], exc_info=True)


_SAY_AGAIN = 30  # seconds between two warnings about the limit: it is reached by someone trying to


def _unavailable(request) -> None:
    """One line to a caller there is no place for, so its log says why."""
    try:
        request.settimeout(1)
        request.sendall(b"HTTP/1.0 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
    except OSError:
        pass


def serve(handler, port: int, *, host: str = "127.0.0.1", max_requests: int = 64) -> None:
    """Bind and answer until the process is stopped. A port that cannot be
    bound raises OSError before anything is served. `max_requests` is how
    many connections are held at once, each with a thread and a descriptor
    for at most the handler's `deadline`; what happens at that number is said
    at the top of this file."""
    with _Server((host, int(port)), handler, max_requests=max_requests) as server:
        log.info("listening on %s:%d", host, int(port))
        server.serve_forever()
