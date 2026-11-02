"""IPA access exporter: FreeIPA access state as Prometheus metrics.

Runs on the FreeIPA primary and answers GET /metrics from a read-only LDAP
bind at scrape time. No timer and no textfile drop, so there is no window in
which the exported state and the directory disagree.

Exported families:
  ipa_group_member{group,user}            effective membership (memberof)
  ipa_group_nested{group,member}          group nested inside a watched group
  ipa_group_present{group}                watched group exists in IPA
  ipa_user_enabled{user}                  1 unless nsaccountlock is TRUE
  ipa_certificate_not_after_seconds{holder,kind,serial,status}
  ipa_ca_up                               the CA answered its HTTP endpoint
  ipa_ca_probe_http_code                  what it answered with, 0 if nothing
  ipa_crl_this_update_seconds             published CRL, thisUpdate
  ipa_crl_next_update_seconds             published CRL, nextUpdate
  ipa_access_exporter_source_success{source}
  ipa_access_exporter_scrape_duration_seconds
  ipa_access_exporter_generated_timestamp_seconds

Membership is read from each user's `memberof`, so it is EFFECTIVE membership:
a user who holds a watched group only through a nested group is reported as a member.
ipa_group_nested exposes the nesting itself so the path is visible too.

Failure semantics matter more here than in most exporters. The consumer is a
drift rule of the shape "member now, not a member yesterday", and an empty but
successful scrape would read as everyone being removed at once. So an LDAP
failure fails the whole request with HTTP 500: Prometheus records up=0 and
ingests nothing. Only the two optional file sources (CRL, CA chain) degrade
softly, and each reports its own state in ipa_access_exporter_source_success.
The CA probe degrades softly too, but its failure is the metric rather than a
degradation: ipa_ca_up is the point of it.

It runs on the host kit's interpreter, which sees no distribution packages, so
the directory is asked through `ldapsearch` and certificates through `openssl`.
"""

import base64
import calendar
import http.server
import os
import re
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from fundament_host import CommandFailed, env, journal, metric, render_metrics, tool

log = journal("fundament-ipa-access-exporter")

LISTEN_ADDR = env("IPA_EXPORTER_LISTEN_ADDR", "0.0.0.0")
LISTEN_PORT = env("IPA_EXPORTER_LISTEN_PORT", 9105)
LDAP_URI = env("IPA_EXPORTER_LDAP_URI", "ldaps://localhost:636")
BASE_DN = env("IPA_EXPORTER_BASE_DN")
BIND_DN = env("IPA_EXPORTER_BIND_DN")
BIND_PASSWORD_FILE = env("IPA_EXPORTER_BIND_PASSWORD_FILE")
CA_BUNDLE = env("IPA_EXPORTER_LDAP_CA_CERT", "/etc/ipa/ca.crt")
TIMEOUT = env("IPA_EXPORTER_LDAP_TIMEOUT_SEC", 10.0)
CRL_PATH = env("IPA_EXPORTER_CRL_PATH", "")
CA_CERT_PATH = env("IPA_EXPORTER_CA_CERT_PATH", "/etc/ipa/ca.crt")
CA_PROBE_URL = env("IPA_EXPORTER_CA_PROBE_URL", "")
CA_PROBE_TIMEOUT = env("IPA_EXPORTER_CA_PROBE_TIMEOUT_SEC", 5.0)
CA_PROBE_INTERVAL = env("IPA_EXPORTER_CA_PROBE_INTERVAL_SEC", 60.0)
GROUPS = env("IPA_EXPORTER_GROUPS", [])
# The child's own deadline is the LDAP one; the kill comes a little later, so
# a slow directory is reported by ldapsearch in its words rather than by ours.
LDAPSEARCH = tool(env("IPA_EXPORTER_LDAPSEARCH", "/usr/bin/ldapsearch"), timeout=TIMEOUT + 5)
OPENSSL = tool(env("IPA_EXPORTER_OPENSSL", "/usr/bin/openssl"), timeout=TIMEOUT)

USERS_RDN = "cn=users,cn=accounts"
GROUPS_RDN = "cn=groups,cn=accounts"
HOSTS_RDN = "cn=computers,cn=accounts"
NO_SUCH_OBJECT = 32  # ldapsearch exits with the LDAP result code

# First RDN value of a DN, unescaped enough for IPA's uid/cn/fqdn values.
RDN_RE = re.compile(r"^\s*(?P<attr>[A-Za-z]+)=(?P<value>(?:[^,\\]|\\.)*)")

# The contract: names, types and HELP text are what the rules, the dashboard
# and the access runbooks read. Declared in this order, rendered in this order.
FAMILIES = {
    "ipa_group_member": "Effective membership of a watched IPA group.",
    "ipa_group_nested": "Group nested inside a watched IPA group.",
    "ipa_group_present": "Watched IPA group exists in the directory.",
    "ipa_user_enabled": "IPA account is not disabled (nsaccountlock).",
    "ipa_certificate_not_after_seconds": (
        "Certificate expiry as a unix timestamp, by holder, kind and status."
    ),
    "ipa_ca_up": "The Dogtag CA answered its HTTP endpoint.",
    "ipa_ca_probe_http_code": (
        "HTTP status the CA probe received; 0 when there was no answer at all."
    ),
    "ipa_crl_this_update_seconds": "thisUpdate of the published CRL, as a unix timestamp.",
    "ipa_crl_next_update_seconds": "nextUpdate of the published CRL, as a unix timestamp.",
    "ipa_access_exporter_source_success": "Optional metric source was readable on this scrape.",
    "ipa_access_exporter_scrape_duration_seconds": (
        "Wall-clock time this scrape spent querying the directory."
    ),
    "ipa_access_exporter_generated_timestamp_seconds": (
        "Unix time at which this response was produced."
    ),
}


@dataclass(frozen=True)
class Certificate:
    serial: int
    not_after: int
    subject: str
    issuer: str


PEM = re.compile(rb"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", re.DOTALL)
PARSED = {}  # blob -> Certificate: a child per certificate per scrape would cost the scrape


def _when(text):
    return calendar.timegm(time.strptime(text.strip(), "%b %d %H:%M:%S %Y %Z"))


def read_certificate(blob, form="DER"):
    """One certificate, read by openssl; ValueError for one it cannot read."""
    if blob not in PARSED:
        result = OPENSSL.run(
            "x509",
            "-inform",
            form,
            "-noout",
            "-serial",
            "-enddate",
            "-subject",
            "-issuer",
            "-nameopt",
            "RFC2253",
            input=blob,
        )
        if not result.ok:
            raise ValueError(f"openssl refuses it: {result.stderr.strip()}")
        fields = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
        PARSED[blob] = Certificate(
            int(fields["serial"], 16),
            _when(fields["notAfter"]),
            fields["subject"].strip(),
            fields["issuer"].strip(),
        )
    return PARSED[blob]


def read_crl(path):
    """The revoked serials and the (thisUpdate, nextUpdate) window of a DER CRL."""
    result = OPENSSL.run("crl", "-inform", "DER", "-in", path, "-noout", "-text")
    if not result.ok:
        raise ValueError(f"openssl refuses it: {result.stderr.strip()}")
    text = result.stdout
    revoked = frozenset(int(s, 16) for s in re.findall(r"Serial Number:\s*([0-9A-Fa-f]+)", text))
    return revoked, (
        _when(re.search(r"Last Update:\s*(.+)", text)[1]),
        _when(re.search(r"Next Update:\s*(.+)", text)[1]),
    )


def sample(name, value, labels=None):
    return metric(name, FAMILIES[name], value, labels)


def rdn_value(dn, attr):
    """Return the first RDN value of `dn` when its attribute is `attr`."""
    m = RDN_RE.match(dn)
    if not m or m.group("attr").lower() != attr:
        return None
    return re.sub(r"\\(.)", r"\1", m.group("value"))


def parse_ldif(text):
    """Entries of `ldapsearch -LLL -o ldif-wrap=no` as (dn, {attribute: [bytes]}),
    attribute names lowercased and without their options (`;binary`). Strict:
    a line that is not LDIF raises, because a half-read answer is a scrape
    that drops members."""
    entries, entry = [], None
    for line in text.splitlines():
        if not line.strip():
            entry = None
            continue
        if line.startswith("#"):
            continue
        name, marker, rest = line.partition(":")
        if not marker or line[0] == " " or rest.startswith("<"):
            raise ValueError(f"not an LDIF line: {line[:60]!r}")
        # `attr:: base64`, for a certificate and for any value that is not plain ASCII.
        if rest.startswith(":"):
            value = base64.b64decode(rest[1:].strip(), validate=True)
        else:
            value = rest.strip().encode("utf-8")
        key = name.lower().split(";")[0]
        if key == "dn":
            entry = {}
            entries.append((value.decode("utf-8", "replace"), entry))
        elif entry is not None:
            entry.setdefault(key, []).append(value)
        elif key != "ref":  # a search reference stands alone and names another server
            raise ValueError(f"an LDIF attribute outside an entry: {line[:60]!r}")
    return entries


def search(password, rdn, filterstr, attrs):
    """One subtree search under BASE_DN. The password goes to the child on
    stdin: `-y` takes the whole file as the password, trailing newline
    included, and argv is readable by every user on the host. The child's
    environment is only what is named here, so no LDAPRC or KRB5CCNAME of the
    service's reaches it and TLS verification cannot be configured away."""
    args = (
        "-x",
        "-LLL",
        "-o",
        "ldif-wrap=no",
        "-o",
        f"nettimeout={max(1, int(TIMEOUT))}",
        "-l",
        max(1, int(TIMEOUT)),
        "-H",
        LDAP_URI,
        "-D",
        BIND_DN,
        "-y",
        "/dev/stdin",
        "-b",
        f"{rdn},{BASE_DN}",
        "-s",
        "sub",
        filterstr,
        *attrs,
    )
    result = LDAPSEARCH.run(
        *args,
        input=password,
        env={"LDAPTLS_CACERT": CA_BUNDLE, "LDAPTLS_REQCERT": "demand", "LC_ALL": "C"},
    )
    if result.started and not result.timed_out and result.returncode == NO_SUCH_OBJECT:
        return []
    if not result.ok:
        raise CommandFailed(
            [LDAPSEARCH.binary, *map(str, args)], result=result, timeout=LDAPSEARCH.timeout
        )
    return parse_ldif(result.stdout)


def text(value):
    return value.decode("utf-8", "replace")


def escape_filter(value):
    """RFC 4515: the five characters a filter value may not carry bare."""
    return "".join(f"\\{ord(char):02x}" if char in "\\*()\0" else char for char in value)


class CrlCache:
    """The published CRL, re-parsed only on mtime change.

    Two readings of the same file. The serials answer "is this certificate
    revoked"; the validity window answers "is this document still a CRL at
    all" - it stops moving the moment the CA stops publishing, and past
    nextUpdate every relying party is checking revocation against something
    expired.
    """

    def __init__(self, path):
        self.path = path
        self._mtime = None
        self._serials = frozenset()
        self._window = (None, None)

    def load(self):
        if not self.path:
            raise RuntimeError("no CRL path configured")
        mtime = os.stat(self.path).st_mtime
        if mtime != self._mtime:
            self._serials, self._window = read_crl(self.path)
            self._mtime = mtime
        return self._serials, self._window


class CaProbe:
    """Does the CA answer? Asked over HTTP, because the unit cannot tell.

    An erratum once undeployed the `ca` webapp inside a running
    pki-tomcatd: the unit stayed active and java kept its listener, while every
    request for the CA got a 404 from httpd for ten hours.

    The probed path is the one the IPA framework itself uses to reach Dogtag
    through httpd, verified against the same /etc/ipa/ca.crt the framework
    verifies against, so the probe fails when issuance does and not before.
    Down is 404, 5xx or no answer at all; a deployed webapp refusing an
    unauthenticated caller is a CA that is working. An endpoint a healthy CA
    does not serve therefore reads 404 on the first scrape after deployment,
    rather than going quietly wrong months later.

    One result is reused for `interval` seconds: this is asked on every scrape,
    and Dogtag should not field a request four times a minute to answer it.
    """

    def __init__(self, url, timeout, interval):
        self.url = url
        self.timeout = timeout
        self.interval = interval
        self._context = None
        self._checked = None
        self._result = (0, 0)

    def result(self):
        now = time.time()
        if self._checked is None or now - self._checked >= self.interval:
            self._result = self._probe()
            self._checked = now
        return self._result

    def _probe(self):
        try:
            if self._context is None:
                self._context = ssl.create_default_context(cafile=CA_CERT_PATH)
        except (OSError, ssl.SSLError) as unreadable:
            log.warning(
                "CA probe %s failed: trust bundle %s: %s", self.url, CA_CERT_PATH, unreadable
            )
            return 0, 0
        try:
            with urllib.request.urlopen(
                self.url, timeout=self.timeout, context=self._context
            ) as answer:
                status = answer.status
        except urllib.error.HTTPError as answer:
            status = answer.code
        except OSError as unreachable:  # every transport failure is "down"
            log.warning("CA probe %s failed: %s", self.url, unreachable)
            return 0, 0
        return (0 if status == 404 or status >= 500 else 1), status


CRL = CrlCache(CRL_PATH)
CA_PROBE = CaProbe(CA_PROBE_URL, CA_PROBE_TIMEOUT, CA_PROBE_INTERVAL)
# Certificates already complained about: one bad blob is one line, not one per scrape.
UNREADABLE = set()


def collect_groups(password, out):
    """Group presence and nesting for the watched groups."""
    if not GROUPS:
        return
    clauses = "".join(f"(cn={escape_filter(name)})" for name in GROUPS)
    entries = search(
        password, GROUPS_RDN, f"(&(objectClass=ipausergroup)(|{clauses}))", ["cn", "member"]
    )
    seen = set()
    for _, entry in entries:
        name = text(entry["cn"][0])
        seen.add(name)
        for member_dn in map(text, entry.get("member", [])):
            nested = rdn_value(member_dn, "cn")
            if nested and GROUPS_RDN in member_dn:
                out.append(sample("ipa_group_nested", 1, {"group": name, "member": nested}))
    for name in GROUPS:
        out.append(sample("ipa_group_present", 1 if name in seen else 0, {"group": name}))


def collect_users(password, out, revoked, now, issuers):
    """Account state, effective membership and user certificates."""
    watched = set(GROUPS)
    entries = search(
        password,
        USERS_RDN,
        "(objectClass=posixaccount)",
        # Both spellings: 389-DS returns the ;binary subtype, other directories
        # the bare attribute. parse_ldif files either under the bare name.
        ["uid", "nsaccountlock", "memberof", "usercertificate", "usercertificate;binary"],
    )
    for _, entry in entries:
        uid = text(entry["uid"][0])
        locked = text(entry.get("nsaccountlock", [b"FALSE"])[0]).upper() == "TRUE"
        out.append(sample("ipa_user_enabled", 0 if locked else 1, {"user": uid}))
        for group_dn in map(text, entry.get("memberof", [])):
            if GROUPS_RDN not in group_dn:
                continue
            group = rdn_value(group_dn, "cn")
            if group in watched:
                out.append(sample("ipa_group_member", 1, {"group": group, "user": uid}))
        add_certificates(out, entry.get("usercertificate", []), uid, "user", revoked, now, issuers)


def collect_hosts(password, out, revoked, now, issuers):
    """Service certificates parked on IPA host entries."""
    entries = search(
        password,
        HOSTS_RDN,
        "(objectClass=ipahost)",
        ["fqdn", "usercertificate", "usercertificate;binary"],
    )
    for _, entry in entries:
        blobs = entry.get("usercertificate", [])
        if blobs:
            add_certificates(out, blobs, text(entry["fqdn"][0]), "host", revoked, now, issuers)


def add_certificates(out, blobs, holder, kind, revoked, now, issuers):
    for blob in blobs:
        # The sample too: str() of a serial past 4300 digits is a ValueError, and one entry must
        # not cost the scrape.
        try:
            cert = read_certificate(blob)
            made = certificate_sample(cert, holder, kind, revoked, now)
        except ValueError as unreadable:
            if blob not in UNREADABLE:
                UNREADABLE.add(blob)
                log.warning("a certificate of %s %s is not exported: %s", kind, holder, unreadable)
            continue
        out.append(made)
        # Every user/host cert here was issued by Dogtag, so its issuer name
        # is the Dogtag CA's subject - collect_ca uses this set to tell the
        # CA apart from third-party trust anchors in the same bundle.
        issuers.add(cert.issuer)


def certificate_sample(cert, holder, kind, revoked, now):
    if revoked is not None and cert.serial in revoked:
        status = "revoked"
    elif cert.not_after <= now:
        status = "expired"
    else:
        status = "valid"
    return sample(
        "ipa_certificate_not_after_seconds",
        cert.not_after,
        {"holder": holder, "kind": kind, "serial": str(cert.serial), "status": status},
    )


def collect_ca(out, revoked, now, issuers):
    """Bundle members at IPA_EXPORTER_CA_CERT_PATH: the Dogtag root plus
    whatever third-party trust anchors the ACME install has added there so
    IPA-internal clients can verify the web certificate.

    The Dogtag CA is told apart without hardcoding its subject: it is
    self-signed AND its subject is the issuer of the user/host certs
    collect_users/collect_hosts just gathered (Dogtag issues all of those,
    the third-party anchors issue none of them). Everything else self-signed
    or not - kind="trust". If `issuers` is empty (no user/host certs on this
    scrape) nothing here matches "ca"; that scrape under-reports rather than
    guessing.
    """
    with open(CA_CERT_PATH, "rb") as handle:
        chain = handle.read()
    found = []
    for pem in PEM.findall(chain):
        cert = read_certificate(pem, "PEM")
        subject = cert.subject
        kind = "ca" if subject == cert.issuer and subject in issuers else "trust"
        found.append(certificate_sample(cert, subject, kind, revoked, now))
    # All of the bundle or none of it: ca_cert is one source with one success flag.
    out.extend(found)


def collect():
    started = time.time()
    out = [metric(name, help_text, None) for name, help_text in FAMILIES.items()]

    try:
        revoked, crl_window = CRL.load()
        crl_ok = 1
    except Exception:  # noqa: BLE001 - degraded, not fatal: expiry still exports
        log.exception("the CRL at %r is not readable", CRL_PATH)
        revoked, crl_window, crl_ok = None, (None, None), 0
    if crl_window[0] is not None:
        out.append(sample("ipa_crl_this_update_seconds", crl_window[0]))
    if crl_window[1] is not None:
        out.append(sample("ipa_crl_next_update_seconds", crl_window[1]))

    if CA_PROBE_URL:
        ca_up, ca_code = CA_PROBE.result()
        out.append(sample("ipa_ca_up", ca_up))
        out.append(sample("ipa_ca_probe_http_code", ca_code))

    now = time.time()
    issuers = set()
    with open(BIND_PASSWORD_FILE, encoding="utf-8") as handle:
        password = handle.read().strip()
    collect_groups(password, out)
    collect_users(password, out, revoked, now, issuers)
    collect_hosts(password, out, revoked, now, issuers)

    try:
        collect_ca(out, revoked, now, issuers)
        ca_ok = 1
    except Exception:  # noqa: BLE001
        log.exception("the CA bundle at %s is not readable", CA_CERT_PATH)
        ca_ok = 0

    out.append(sample("ipa_access_exporter_source_success", crl_ok, {"source": "crl"}))
    out.append(sample("ipa_access_exporter_source_success", ca_ok, {"source": "ca_cert"}))
    out.append(sample("ipa_access_exporter_scrape_duration_seconds", time.time() - started))
    out.append(sample("ipa_access_exporter_generated_timestamp_seconds", time.time()))
    return render_metrics(out)


class Exporter(http.server.BaseHTTPRequestHandler):
    server_version = "fundament-ipa-access-exporter"

    def reply(self, status, text):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):  # a scrape every few seconds is no journal line
        pass

    def do_GET(self):  # noqa: N802 - http.server API
        path = self.path.split("?", 1)[0]
        if path == "/healthz":
            self.reply(200, "ok\n")
        elif path != "/metrics":
            self.reply(404, "not found\n")
        else:
            try:
                body = collect()
            except Exception as failed:  # noqa: BLE001
                # Fail the scrape rather than serve a partial view: a short answer
                # would read as a mass membership removal in the drift rules.
                log.error(
                    "collection failed: %s", failed, exc_info=not isinstance(failed, CommandFailed)
                )
                self.reply(500, f"collection failed: {failed}\n")
            else:
                self.reply(200, body)


if __name__ == "__main__":  # the tests import this file; only the unit runs it
    log.info("ldap=%s, groups=%d", LDAP_URI, len(GROUPS))
    http.server.ThreadingHTTPServer((LISTEN_ADDR, LISTEN_PORT), Exporter).serve_forever()
