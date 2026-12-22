"""The site's one mail relay: a `site.yml` provider of type `smtp-relay`. Every sender of the
product (the alert manager, the chat server) sends through it; without one none sends mail."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Any

from .entities import Site
from .query import providers

SMTP_RELAY = "smtp-relay"
TLS_MODES = ("starttls", "implicit", "none")
IMPLICIT_PORT = 465
# The service types whose providers send mail through the relay.
MAIL_SENDERS = ("zulip", "alerting")
# A relay's login is a mail address or a plain account name: no space, no quote, no control
# character, so it reaches a settings file and a YAML file as it stands.
_USER = re.compile(r"[A-Za-z0-9._%+@-]+")
_LABEL = r"[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?"
_HOST = re.compile(rf"{_LABEL}(\.{_LABEL})*")


@dataclass(frozen=True)
class MailRelay:
    name: str  # the provider's name in site.yml
    host: str
    port: int
    tls: str  # starttls, implicit or none
    user: str | None  # None: the relay takes no login

    @property
    def password_ref(self) -> str | None:
        """The slot of the login's password; imported, never generated."""
        return f"site/provider/{self.name}/password" if self.user else None

    @property
    def smarthost(self) -> str:
        return f"{self.host}:{self.port}"


def mail_relay(site: Site) -> MailRelay | None:
    """The site's relay, if it states one (the load allows one)."""
    found = [(n, p) for n, p in site.info.providers.items() if p.get("type") == SMTP_RELAY]
    if not found:
        return None
    name, spec = found[0]
    return MailRelay(name, str(spec["host"]), int(spec["port"]), str(spec["tls"]),
                     spec.get("user") or None)


def mail_senders(site: Site) -> list[str]:
    """The hosts that send mail: those that provide a chat server or the alerting service and
    are not parked."""
    return list(dict.fromkeys(h for s in site.services.values() if s.type in MAIL_SENDERS
                              for h in providers(site, s.name) if not site.hosts[h].parked))


def is_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def relay_problems(site: Site) -> list[str]:
    """What the load refuses about the relay rows: a second one, a field that is no value, a
    login on a connection without TLS, and the earlier `alerting.relay`."""
    problems: list[str] = []
    rows = [(n, p) for n, p in site.info.providers.items() if p.get("type") == SMTP_RELAY]
    if len(rows) > 1:
        problems.append(f"site {site.info.name}: providers {', '.join(n for n, _ in rows)} are "
                        f"all {SMTP_RELAY}; a site states one mail relay")
    for name, spec in rows:
        where = f"site {site.info.name} provider {name}"
        host, port, tls, user = (spec.get(k) for k in ("host", "port", "tls", "user"))
        if not (isinstance(host, str) and (_HOST.fullmatch(host) or is_address(host))):
            problems.append(f"{where}: host {host!r} is a DNS name or an IP address")
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            problems.append(f"{where}: port {port!r} is an integer from 1 to 65535")
        if tls not in TLS_MODES:
            problems.append(f"{where}: tls {tls!r} is one of {', '.join(TLS_MODES)}")
        if user is not None and not (isinstance(user, str) and _USER.fullmatch(user)):
            problems.append(f"{where}: user {user!r} is a mail address or an account name")
        elif user is not None and tls == "none":
            problems.append(f"{where}: user with tls none would send the login in the clear; "
                            "state tls starttls or implicit, or no user")
        # The alert manager takes port 465 for implicit TLS and every other port for plain TCP
        # then STARTTLS: a row that says otherwise would send in the clear or never connect.
        if tls == "implicit" and port != IMPLICIT_PORT:
            problems.append(f"{where}: tls implicit is port {IMPLICIT_PORT}; the alert manager "
                            "reaches any other port in the clear before STARTTLS")
        if tls in ("starttls", "none") and port == IMPLICIT_PORT:
            problems.append(f"{where}: port {IMPLICIT_PORT} is implicit TLS for the alert "
                            f"manager; state tls implicit, or another port for {tls}")
    return problems


def moved_relay_problem(relay: Any) -> str:
    """The one line for `alerting.relay` of observability.yml, which the provider row replaced."""
    host, _, port = str(relay).rpartition(":")
    row = f"{{type: {SMTP_RELAY}, host: {host or relay}, port: {port or 25}, tls: none}}"
    return (f"alerting relay {relay!r} moved: state the relay once in site.yml providers, "
            f"for example `mail-relay: {row}`, and drop it here")
