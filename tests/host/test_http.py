"""`http.http_request`: every outcome returned, a whole-exchange deadline, no reroute.

The peers are threads over socketpairs routed through `socket.create_connection`, so the
deadline and body traps run where the sandbox refuses binding a port; one test binds an
ephemeral port and skips when it cannot.
"""

from __future__ import annotations

import socket
import threading
import time

import pytest

from fundament_host import http as http_module
from fundament_host.http import HttpResponse, http_request


def _read_request(sock: socket.socket) -> bytes:
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(4096)
        if not chunk:
            return data
        data += chunk
    head, body = data.split(b"\r\n\r\n", 1)
    for line in head.split(b"\r\n"):
        if line.lower().startswith(b"content-length:"):
            wanted = int(line.split(b":", 1)[1])
            while len(body) < wanted:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                body += chunk
    return data if not body else head + b"\r\n\r\n" + body


class _Unix(socket.socket):
    """A socketpair end that ignores TCP options http.client sets on a connected socket."""

    def setsockopt(self, *args):
        pass


@pytest.fixture
def peers(monkeypatch):
    """Install server functions, one per connection in order; each gets the peer socket.

    The request is read for the server (and recorded) unless `raw=True`: a TLS peer must
    see the ClientHello itself.
    """
    def install(*servers, raw: bool = False):
        requests: list[bytes] = []
        queue = list(servers)

        def connect(address, timeout=None, source_address=None):
            pair, theirs = socket.socketpair()
            ours = _Unix(fileno=pair.detach())
            ours.settimeout(timeout)
            serve = queue.pop(0)

            def work():
                try:
                    if not raw:
                        requests.append(_read_request(theirs))
                    serve(theirs)
                except OSError:
                    pass
                finally:
                    theirs.close()

            threading.Thread(target=work, daemon=True).start()
            return ours

        monkeypatch.setattr(socket, "create_connection", connect)
        return requests

    return install


def _reply(body: bytes, status: int = 200, extra: str = "", length: int | None = None):
    def serve(sock):
        size = len(body) if length is None else length
        head = f"HTTP/1.1 {status} X\r\nContent-Length: {size}\r\n{extra}\r\n".encode()
        sock.sendall(head + body)
    return serve


def test_file_scheme_is_refused_without_raising():
    response = http_request("file:///etc/hostname", timeout=1)
    assert response == HttpResponse(0, b"", "unsupported scheme 'file'", False)
    assert not response.answered and not response.ok


def test_answer_with_body_and_json(peers):
    peers(_reply(b'{"a": 1}'))
    response = http_request("http://example.org/path?q=1", timeout=5)
    assert response.ok and response.status == 200 and response.json() == {"a": 1}
    assert response.text == '{"a": 1}'
    assert HttpResponse(200, b"x", "", False).json(default=None) is None
    with pytest.raises(ValueError):
        HttpResponse(200, b"x", "", False).json()


def test_non_2xx_is_an_answer_with_its_body(peers):
    peers(_reply(b"gone", 404))
    response = http_request("http://example.org/", timeout=5)
    assert response.answered and not response.ok and response.status == 404
    assert response.body == b"gone"


def test_dripping_peer_is_cut_at_the_deadline(peers):
    def drip(sock):
        sock.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n")
        while True:
            sock.sendall(b"x")
            time.sleep(0.1)

    peers(drip)
    started = time.monotonic()
    response = http_request("http://example.org/", timeout=0.5)
    assert time.monotonic() - started < 2
    assert not response.answered and response.error == "timed out after 0.5 s"


def test_short_body_is_no_answer(peers):
    peers(_reply(b"abc", length=10))
    response = http_request("http://example.org/", timeout=2)
    assert not response.answered and response.error.startswith("short body")


def test_body_over_the_cap_is_truncated(peers):
    peers(_reply(b"x" * 100))
    response = http_request("http://example.org/", timeout=5, max_bytes=10)
    assert response.status == 200 and response.truncated and len(response.body) == 10
    assert not response.ok


def test_redirects_are_answers_unless_asked(peers):
    peers(_reply(b"", 302, "Location: /other\r\n"))
    response = http_request("http://example.org/", timeout=5)
    assert response.status == 302
    requests = peers(_reply(b"", 302, "Location: /other\r\n"), _reply(b"there"))
    response = http_request("http://example.org/", timeout=5, method="POST", data=b"d",
                            follow_redirects=True)
    assert response.ok and response.body == b"there"
    assert requests[1].startswith(b"GET /other HTTP/1.1")


def test_credentials_stay_with_the_origin_across_redirects(peers):
    headers = {"Authorization": "Bearer t", "Cookie": "s=1", "X-Mark": "1"}
    requests = peers(_reply(b"", 302, "Location: http://other.example.org/x\r\n"), _reply(b"ok"))
    assert http_request("http://example.org/", timeout=5, headers=headers,
                        follow_redirects=True).ok
    assert b"X-Mark: 1" in requests[1]
    assert b"Authorization" not in requests[1] and b"Cookie" not in requests[1]
    requests = peers(_reply(b"", 307, "Location: /same-host\r\n"), _reply(b"ok"))
    http_request("http://example.org/", timeout=5, headers=headers, follow_redirects=True)
    assert b"Authorization: Bearer t" in requests[1] and b"Cookie: s=1" in requests[1]
    requests = peers(_reply(b"", 302, "Location: https://example.org/\r\n"))
    http_request("http://example.org/", timeout=5, headers=headers, follow_redirects=False)
    assert len(requests) == 1


def test_proxy_only_when_named_never_from_the_environment(peers, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    requests = peers(_reply(b"direct"))
    assert http_request("http://example.org/p", timeout=5).body == b"direct"
    assert requests[0].startswith(b"GET /p HTTP/1.1")
    requests = peers(_reply(b"via"))
    response = http_request("http://example.org/p", timeout=5,
                            proxy="http://proxy.example.org:3128")
    assert response.body == b"via" and requests[0].startswith(b"GET http://example.org/p ")


def test_no_thread_means_not_asked(monkeypatch):
    def refuse(self):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(http_module.threading.Timer, "start", refuse)
    response = http_request("http://example.org/", timeout=1)
    assert not response.answered and response.error.startswith("not asked")


def test_headers_and_method_are_sent(peers):
    requests = peers(_reply(b""))
    http_request("http://example.org/", timeout=5, method="POST", data=b"payload",
                 headers={"X-Mark": "1"})
    assert requests[0].startswith(b"POST / HTTP/1.1") and b"X-Mark: 1\r\n" in requests[0]


def test_dripping_tls_peer_is_cut_through_the_plain_shutdown(peers, tmp_path):
    """The deadline shuts an SSLSocket with socket.socket.shutdown; the TLS reader survives."""
    cryptography = pytest.importorskip("cryptography.x509")
    import ssl
    from datetime import UTC, datetime, timedelta

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = cryptography.Name([cryptography.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    cert = (cryptography.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(1).not_valid_before(now)
            .not_valid_after(now + timedelta(days=1))
            .add_extension(cryptography.SubjectAlternativeName(
                [cryptography.DNSName("localhost")]), critical=False)
            .sign(key, hashes.SHA256()))
    cert_pem = tmp_path / "cert.pem"
    cert_pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_pem = tmp_path / "key.pem"
    key_pem.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                          serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(str(cert_pem), str(key_pem))
    client_ctx = ssl.create_default_context(cafile=str(cert_pem))

    handshaken = threading.Event()

    def drip(sock):
        tls = server_ctx.wrap_socket(sock, server_side=True)
        handshaken.set()
        assert _read_request(tls).startswith(b"GET / HTTP/1.1")
        tls.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n")
        while True:
            tls.sendall(b"x")
            time.sleep(0.1)

    peers(drip, raw=True)
    started = time.monotonic()
    response = http_request("https://localhost/", timeout=0.5, context=client_ctx)
    assert time.monotonic() - started < 2
    assert handshaken.is_set()
    assert not response.answered and response.error == "timed out after 0.5 s"


def test_socket_timeout_during_the_handshake_is_the_timeout_outcome(peers):
    def silent(sock):
        time.sleep(3)

    peers(silent, raw=True)
    response = http_request("https://localhost/", timeout=0.3)
    assert not response.answered and response.error == "timed out after 0.3 s"


def test_dripping_server_on_an_ephemeral_port(loopback):
    def drip():
        conn, _ = loopback.accept()
        with conn:
            _read_request(conn)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n")
            try:
                while True:
                    conn.sendall(b"x")
                    time.sleep(0.1)
            except OSError:
                pass

    threading.Thread(target=drip, daemon=True).start()
    host, port = loopback.getsockname()
    started = time.monotonic()
    response = http_request(f"http://{host}:{port}/", timeout=0.5)
    assert time.monotonic() - started < 2 and not response.answered
    assert response.error == "timed out after 0.5 s"
