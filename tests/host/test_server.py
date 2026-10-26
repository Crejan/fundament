"""`server`: body caps, the connection deadline, the in-flight cap with eviction and 503.

The server is driven through `process_request` over socketpairs, so the cap logic runs
where the sandbox refuses binding; one test binds an ephemeral port and skips when it cannot.
"""

from __future__ import annotations

import logging
import socket
import threading
import time

import pytest

from fundament_host.server import Handler, _Server, serve


class Echo(Handler):
    deadline = 2
    seen: list[str] = []

    def do_POST(self) -> None:
        data = self.body()
        if data is not None:
            self.reply(200, data)

    def do_GET(self) -> None:
        Echo.seen.append(self.path)
        if self.path == "/crash":
            raise RuntimeError("handler crashed")
        self.reply(200, "ok")


def _server(handler=Echo, max_requests=4) -> _Server:
    return _Server(("127.0.0.1", 0), handler, max_requests, bind=False)


def _client(server: _Server) -> socket.socket:
    ours, theirs = socket.socketpair()
    ours.settimeout(5)
    server.process_request(theirs, ("peer", 0))
    return ours


def _recv_all(sock: socket.socket) -> bytes:
    data = b""
    try:
        while chunk := sock.recv(4096):
            data += chunk
    except OSError:
        pass
    return data


@pytest.fixture
def server():
    srv = _server()
    yield srv
    srv.server_close()


def test_post_body_is_answered(server):
    client = _client(server)
    client.sendall(b"POST / HTTP/1.0\r\nContent-Length: 5\r\n\r\nhello")
    answer = _recv_all(client)
    assert answer.startswith(b"HTTP/1.0 200") and answer.endswith(b"\r\n\r\nhello")


def test_bad_length_400_over_cap_413_short_body_closed(server):
    client = _client(server)
    client.sendall(b"POST / HTTP/1.0\r\nContent-Length: -1\r\n\r\n")
    assert _recv_all(client).startswith(b"HTTP/1.0 400")
    client = _client(server)
    client.sendall(f"POST / HTTP/1.0\r\nContent-Length: {2**20 + 1}\r\n\r\n".encode())
    assert _recv_all(client).startswith(b"HTTP/1.0 413")
    client = _client(server)
    client.sendall(b"POST / HTTP/1.0\r\nContent-Length: 10\r\n\r\nabc")
    client.shutdown(socket.SHUT_WR)
    assert _recv_all(client) == b""


def test_chunked_body_is_refused_with_411_and_closed(server):
    client = _client(server)
    client.sendall(b"POST / HTTP/1.1\r\nHost: x\r\nTransfer-Encoding: chunked\r\n\r\n"
                   b"5\r\nhello\r\n0\r\n\r\nGET /x HTTP/1.1\r\nHost: x\r\n\r\n")
    answer = _recv_all(client)
    assert answer.split(b"\r\n", 1)[0].endswith(b" 411 Length Required")
    assert answer.count(b"HTTP/1.") == 1


def test_connection_cut_at_the_deadline_is_not_dispatched():
    class Slow(Echo):
        deadline = 0.4

    server = _server(Slow)
    try:
        Echo.seen.clear()
        client = _client(server)
        client.sendall(b"GET /partial HTTP/1.0\r\nX-Half: ")
        started = time.monotonic()
        assert _recv_all(client) == b""
        assert time.monotonic() - started < 3
        time.sleep(0.1)
        assert Echo.seen == []
    finally:
        server.server_close()


def test_newcomer_evicts_the_oldest_connection_still_sending():
    server = _server(max_requests=1)
    try:
        silent = _client(server)
        time.sleep(0.1)
        assert server.in_flight() == 1
        second = _client(server)
        assert _recv_all(silent) == b""
        second.sendall(b"GET /x HTTP/1.0\r\n\r\n")
        assert _recv_all(second).startswith(b"HTTP/1.0 200")
    finally:
        server.server_close()


def test_every_slot_working_means_a_bare_503(caplog):
    gate = threading.Event()

    class Blocking(Echo):
        def do_GET(self) -> None:
            gate.wait(5)
            self.reply(200, "late")

    server = _server(Blocking, max_requests=1)
    try:
        first = _client(server)
        first.sendall(b"GET /x HTTP/1.0\r\n\r\n")
        time.sleep(0.2)
        with caplog.at_level(logging.WARNING):
            second = _client(server)
            answer = _recv_all(second)
        assert answer == (b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\n"
                          b"Connection: close\r\n\r\n")
        assert "refusing" in caplog.text
        gate.set()
        assert _recv_all(first).endswith(b"late")
    finally:
        gate.set()
        server.server_close()


def test_handler_crash_is_logged_at_error_with_traceback(server, caplog):
    with caplog.at_level(logging.ERROR):
        client = _client(server)
        client.sendall(b"GET /crash HTTP/1.0\r\n\r\n")
        _recv_all(client)
        time.sleep(0.1)
    record = next(r for r in caplog.records if r.levelno == logging.ERROR)
    assert "handler crashed" in caplog.text and record.exc_info is not None


def test_serve_binds_before_serving(loopback):
    host, port = loopback.getsockname()
    with pytest.raises(OSError):
        serve(Echo, port, host=host)
