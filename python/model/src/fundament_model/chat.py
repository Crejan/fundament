"""The site's chat server and the bots it writes: which receiver's bot the converge of
which chat service makes, and where the slot stays the operator's import."""

from __future__ import annotations

from .entities import Receiver, Site
from .people import converged
from .query import providers

# The one chat server the product runs, a service type, and the receivers it can hold a bot of.
CHAT_TYPE = "zulip"
CHAT_RECEIVER = ("chat", "zulip")
NO_SERVER = "none"


def chat_services(site: Site) -> list[str]:
    """The site's chat services some converged host provides."""
    return sorted(s.name for s in site.services.values()
                  if s.type == CHAT_TYPE and any(converged(site, h)
                                                 for h in providers(site, s.name)))


def bot_server(site: Site, receiver: Receiver | None) -> str | None:
    """The chat service of the site whose converge writes the bots of the receiver: the one
    its `server` names, else the site's one chat service; None where the slot is imported."""
    if receiver is None or (receiver.kind, receiver.driver) != CHAT_RECEIVER:
        return None
    found = chat_services(site)
    if receiver.server is None:
        return found[0] if len(found) == 1 else None
    return receiver.server if receiver.server in found else None


def server_problems(site: Site) -> list[str]:
    """What refuses a load over a receiver's chat server. A part takes its site's receivers
    whole, so a server it does not carry is no mistake there."""
    out = []
    found = chat_services(site)
    for rec in site.observability.receivers.values():
        at = f"receiver {rec.name}"
        if (rec.kind, rec.driver) != CHAT_RECEIVER:
            if rec.server is not None:
                out.append(f"{at}: server belongs to a receiver of kind chat with driver zulip")
            continue
        if site.part is not None:
            continue
        if rec.server is None:
            if len(found) > 1:
                out.append(f"{at}: the site has the chat services {', '.join(found)}; server "
                           f"names the one that holds its bot, or {NO_SERVER}")
        elif rec.server != NO_SERVER and rec.server not in found and "." not in rec.server:
            out.append(f"{at}: server {rec.server} is no chat service of the site; one outside "
                       f"it is named by its host name, or {NO_SERVER}")
    for name in found:
        hosts = providers(site, name)
        if len(hosts) != 1:
            out.append(f"service {name}: the chat server's converge writes bot slots, so it "
                       f"has one provider, not {', '.join(hosts)}")
    return out
