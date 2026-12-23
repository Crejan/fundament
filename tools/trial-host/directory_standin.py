#!/usr/bin/env python3
"""The hosted directory's stand-in for a trial: what a site's hosts and its controller ask of a
provider's directory, answered from a small description of people and groups.

Two faces, one description:

- `serve` is the provider's REST API as `fundament person enrol` asks it through the people
  plays (`network.vpn_groups`): the OAuth token endpoint, `users.get`, `groups.get` and
  `members.hasMember` of the Admin SDK Directory API, over TLS with a certificate of the trial's
  own CA. The product's Google client resolves names through the process, not through a proxy
  (httplib2 has none here), so `env` gives the one command that asks a `sitecustomize` that
  resolves the two API names to this server and refuses every other name of the provider: a
  call can never reach the real provider from that command.
- `ldif` renders the same description as the tree Secure LDAP serves (the users under `ou=Users`,
  the groups under `ou=Groups`, as the model derives the bases), for a slapd of the machine that
  answers as the provider's server name, plus the schema subset the product's client reads.

Nothing here talks to the provider, and nothing of a real site is in the description: the trial
states its own people. Standard library and openssl only (key material is openssl's).
"""

from __future__ import annotations

import argparse
import json
import os
import ssl
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

API = "admin.googleapis.com"
TOKEN = "oauth2.googleapis.com"
LDAP = "ldap.google.com"
NAMES = (API, TOKEN, LDAP)
PREFIX = "/admin/directory/v1/"


def say(text: str) -> None:
    print(f"directory-standin: {text}", file=sys.stderr, flush=True)


def openssl(*args: str, data: str | None = None) -> str:
    done = subprocess.run(["openssl", *args], input=data, capture_output=True, text=True)
    if done.returncode != 0:
        reason = done.stderr.strip()[:300]
        raise SystemExit(f"directory-standin: openssl {args[0]} failed: {reason}")
    return done.stdout


def make(state: Path, describe: Path) -> None:
    """The trial's CA, one certificate for the three provider names, and a service account key
    in the form the provider's console gives (the slot the people plays read), all under STATE
    and none of them printed."""
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    description = json.loads(describe.read_text())
    (state / "directory.json").write_text(json.dumps(description, indent=2) + "\n")
    if not (state / "ca.pem").exists():
        openssl("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
                "-days", "3", "-subj", "/CN=trial directory CA",
                "-addext", "basicConstraints=critical,CA:TRUE",
                "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                "-addext", "subjectKeyIdentifier=hash", "-keyout", str(state / "ca.key"),
                "-out", str(state / "ca.pem"))
        san = ",".join(f"DNS:{name}" for name in NAMES)
        openssl("req", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
                "-subj", f"/CN={LDAP}", "-keyout", str(state / "leaf.key"),
                "-out", str(state / "leaf.csr"))
        (state / "leaf.ext").write_text(
            f"subjectAltName={san}\nbasicConstraints=critical,CA:FALSE\n"
            "keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n"
            "authorityKeyIdentifier=keyid\nsubjectKeyIdentifier=hash\n")
        openssl("x509", "-req", "-in", str(state / "leaf.csr"), "-CA", str(state / "ca.pem"),
                "-CAkey", str(state / "ca.key"), "-CAcreateserial", "-days", "3",
                "-extfile", str(state / "leaf.ext"), "-out", str(state / "leaf.pem"))
    if not (state / "service-account.json").exists():
        key = openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048")
        account = {"type": "service_account", "project_id": "trial", "private_key_id": "trial",
                   "private_key": key, "client_email": "trial@trial.iam.example.org",
                   "client_id": "1", "token_uri": f"https://{TOKEN}/token"}
        target = state / "service-account.json"
        target.write_text(json.dumps(account))
        target.chmod(0o600)
    for name in state.iterdir():
        if name.name.endswith(".key"):
            name.chmod(0o600)
    say(f"state in {state}: ca.pem, leaf.pem, leaf.key, service-account.json (0600)")


SITECUSTOMIZE = """\
import socket

_ours = ({names!r})
_real_info = socket.getaddrinfo
_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex


def _mine(host):
    name = host.decode() if isinstance(host, bytes) else host
    if name in _ours:
        return True
    if isinstance(name, str) and name.endswith(("googleapis.com", "google.com")):
        raise socket.gaierror(socket.EAI_NONAME, "the trial directory resolves its own names only")
    return False


def _getaddrinfo(host, port, *args, **kwargs):
    if _mine(host):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", {port}))]
    return _real_info(host, port, *args, **kwargs)


def _redirect(address):
    named = isinstance(address, tuple) and address and isinstance(address[0], (str, bytes))
    if named and _mine(address[0]):
        return ("127.0.0.1", {port})
    return address


socket.getaddrinfo = _getaddrinfo
socket.socket.connect = lambda self, address: _real_connect(self, _redirect(address))
socket.socket.connect_ex = lambda self, address: _real_connect_ex(self, _redirect(address))
"""


def env(state: Path, port: int) -> None:
    """The environment of one product command that asks this stand-in: the Google client reads
    the CA from it (httplib2 and requests), and a sitecustomize of the state resolves the two API
    names to this server and every other name of the provider to nothing."""
    ca = state / "ca.pem"
    site = state / "site"
    site.mkdir(exist_ok=True)
    (site / "sitecustomize.py").write_text(SITECUSTOMIZE.format(names=(API, TOKEN), port=port))
    path = os.environ.get("PYTHONPATH")
    pairs = {"PYTHONPATH": f"{site}:{path}" if path else str(site),
             "SSL_CERT_FILE": str(ca), "REQUESTS_CA_BUNDLE": str(ca),
             "HTTPLIB2_CA_CERTS": str(ca), "CURL_CA_BUNDLE": str(ca)}
    for key, value in pairs.items():
        print(f"{key}={value}")


class Directory:
    """The description, read once: users by address, groups by address, memberships by address."""

    def __init__(self, description: dict) -> None:
        self.domain = description["base_domain"]
        self.users = {u["mail"].lower(): u for u in description["users"]}
        # The legacy address the product also tries is <login>@<base domain>.
        self.users |= {f"{u['login']}@{self.domain}".lower(): u for u in description["users"]}
        self.groups = {f"{name}@{self.domain}".lower(): name for name in description["groups"]}
        self.members = {f"{name}@{self.domain}".lower(): {m.lower() for m in
                                                          description["groups"][name]["members"]}
                        for name in description["groups"]}


class Handler(BaseHTTPRequestHandler):
    server_version = "trial-directory"
    protocol_version = "HTTP/1.1"
    directory: Directory
    log: Path
    lock = threading.Lock()

    def note(self, host: str, status: int, what: str) -> None:
        line = json.dumps({"at": time.strftime("%H:%M:%S"), "host": host, "method": self.command,
                           "what": what, "status": status})
        with self.lock, self.log.open("a") as out:
            out.write(line + "\n")

    def log_message(self, *_: object) -> None:
        pass

    def reply(self, host: str, status: int, body: dict | None, what: str) -> None:
        raw = json.dumps(body if body is not None else {}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=UTF-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
        self.note(host, status, what)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        if self.path.split("?")[0] == "/token":
            self.reply(TOKEN, 200, {"access_token": "trial-token", "expires_in": 3599,
                                    "token_type": "Bearer"}, "token")
        else:
            self.reply("?", 404, {"error": {"code": 404, "message": "not found"}}, self.path)

    def do_GET(self) -> None:
        directory = self.directory
        path = unquote(urlsplit(self.path).path)
        missing = {"error": {"code": 404, "message": "Resource Not Found: userKey",
                             "errors": [{"reason": "notFound"}]}}
        if not path.startswith(PREFIX):
            return self.reply(API, 404, missing, path)
        parts = path[len(PREFIX):].split("/")
        if len(parts) == 2 and parts[0] == "users":
            user = directory.users.get(parts[1].lower())
            if user is None:
                return self.reply(API, 404, missing, f"users.get {parts[1]}")
            return self.reply(API, 200, {"kind": "admin#directory#user", "id": user["login"],
                                         "primaryEmail": user["mail"]}, f"users.get {parts[1]}")
        if len(parts) == 2 and parts[0] == "groups":
            if parts[1].lower() not in directory.groups:
                return self.reply(API, 404, missing, f"groups.get {parts[1]}")
            return self.reply(API, 200, {"kind": "admin#directory#group", "email": parts[1]},
                              f"groups.get {parts[1]}")
        if len(parts) == 4 and parts[0] == "groups" and parts[2] == "hasMember":
            group, member = parts[1].lower(), parts[3].lower()
            what = f"members.hasMember {parts[1]} {parts[3]}"
            if group not in directory.groups:
                return self.reply(API, 404, missing, what)
            return self.reply(API, 200, {"kind": "admin#directory#members",
                                         "isMember": member in directory.members[group]}, what)
        self.reply(API, 404, missing, path)


def serve(state: Path, port: int) -> None:
    Handler.directory = Directory(json.loads((state / "directory.json").read_text()))
    Handler.log = state / "requests.log"
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(state / "leaf.pem", state / "leaf.key")
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    say(f"listening on 127.0.0.1:{port}; requests are logged to {Handler.log}")
    server.serve_forever()


# The attributes the product's client reads (the role's sssd.conf: posixUid as the login,
# sshPublicKey, entryUUID; rfc2307bis groups with `member`), as a schema subset slapd loads. The
# provider's own schema is larger; this is only what a host asks.
SCHEMA = """\
attributetype ( 1.3.6.1.4.1.99999.1.1 NAME 'posixUid'
  EQUALITY caseExactIA5Match SUBSTR caseExactIA5SubstringsMatch
  SYNTAX 1.3.6.1.4.1.1466.115.121.1.26 SINGLE-VALUE )
attributetype ( 1.3.6.1.4.1.99999.1.2 NAME 'sshPublicKey'
  EQUALITY octetStringMatch SYNTAX 1.3.6.1.4.1.1466.115.121.1.40 )
objectclass ( 1.3.6.1.4.1.99999.2.1 NAME 'trialDirectoryUser' AUXILIARY
  MAY ( posixUid $ sshPublicKey ) )
objectclass ( 1.3.6.1.4.1.99999.2.2 NAME 'trialDirectoryGroup' AUXILIARY
  MAY ( member ) )
"""


def ldif(state: Path) -> None:
    """The tree: `ou=Users` and `ou=Groups` under the base DN, as the model derives them."""
    description = json.loads((state / "directory.json").read_text())
    base = ",".join(f"dc={part}" for part in description["base_domain"].split("."))
    out = [f"dn: {base}\nobjectClass: top\nobjectClass: dcObject\nobjectClass: organization\n"
           f"o: trial\ndc: {description['base_domain'].split('.')[0]}\n",
           f"dn: ou=Users,{base}\nobjectClass: organizationalUnit\nou: Users\n",
           f"dn: ou=Groups,{base}\nobjectClass: organizationalUnit\nou: Groups\n"]
    for user in description["users"]:
        local = user["mail"].split("@")[0]
        out.append(
            f"dn: uid={local},ou=Users,{base}\n"
            "objectClass: inetOrgPerson\nobjectClass: posixAccount\n"
            "objectClass: trialDirectoryUser\n"
            f"uid: {local}\nposixUid: {user['login']}\ncn: {user['given']} {user['family']}\n"
            f"sn: {user['family']}\ngivenName: {user['given']}\nmail: {user['mail']}\n"
            f"uidNumber: {user['uid']}\ngidNumber: {user['uid']}\n"
            f"homeDirectory: /home/{user['login']}\nloginShell: /bin/bash\n")
    for name, group in description["groups"].items():
        members = "".join(
            f"member: uid={m.split('@')[0]},ou=Users,{base}\n" for m in group["members"])
        out.append(f"dn: cn={name},ou=Groups,{base}\nobjectClass: posixGroup\n"
                   f"objectClass: trialDirectoryGroup\ncn: {name}\ngidNumber: {group['gid']}\n"
                   f"{members}")
    (state / "tree.ldif").write_text("\n".join(out))
    (state / "trial.schema").write_text(SCHEMA)
    say(f"tree.ldif and trial.schema in {state}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="verb", required=True)
    one = sub.add_parser("make", help="the CA, the certificate, the service account key")
    one.add_argument("state", type=Path)
    one.add_argument("describe", type=Path, help="JSON: base_domain, users, groups")
    for name in ("serve", "env"):
        two = sub.add_parser(name)
        two.add_argument("state", type=Path)
        two.add_argument("--port", type=int, default=8443)
    sub.add_parser("ldif", help="the LDAP tree and schema").add_argument("state", type=Path)
    args = parser.parse_args()
    if args.verb == "make":
        make(args.state, args.describe)
    elif args.verb == "serve":
        serve(args.state, args.port)
    elif args.verb == "env":
        env(args.state, args.port)
    else:
        ldif(args.state)


if __name__ == "__main__":
    main()
