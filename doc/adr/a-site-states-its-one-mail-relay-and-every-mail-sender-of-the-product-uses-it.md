---
id: a-site-states-its-one-mail-relay-and-every-mail-sender-of-the-product-uses-it
title: A site states its one mail relay and every mail sender of the product uses it
date: 2026-12-22
status: proposed
---

# A site states its one mail relay and every mail sender of the product uses it

## Context

The one relay word was `alerting.relay` of `observability.yml`, `host:port`, read for the alert
manager alone. The chat server's role set no mail: Zulip 12.1 then selects Django's dummy back end
and discards every mail without an error, so a person not looking at the chat learns of nothing
(missed-message mail), the new-login notice is lost, and so are the error reports to the
administrator. Joining is not affected: a pending invitation or an invitation link lets an address
sign up through the issuer.

The operator decided on 2026-12-22 that a site's chat sends mail through a provider's SMTP relay with
a login. That is the first relay login a role reads. Until then the rule of
[doc/model/secrets.md](../model/secrets.md) was that a mail sender uses no login, and the slot for a
relay login did not exist because no reader did.

## Decision

1. A site states its mail relay once, as an `smtp-relay` provider in `site.yml`:
   `{host, port, tls: starttls|implicit|none, user?}`, at most one per site. `alerting.relay` is
   refused at load with a message that names the row to write.
2. The alert manager and the chat server both send through it; without one neither sends mail. Their
   sender is the base domain's (`alerts@`, `noreply@`, `noreply-{token}@`), so one domain's SPF, DKIM and
   DMARC cover every sender of the site; those rows are the site's, in `dns-records.yml`, since they are
   the relay's.
3. A relay outside the site is reached with a login over TLS. A relay of the site's own is reached over
   the tunnel and trusts the tunnel address, which only the holder of the host's WireGuard key can use,
   without a login. A relay that trusts a public address the provider assigned is not a form of the
   product.
4. A relay with a login has the imported slot `site/provider/<name>/password`, never generated. A role
   writes it only into a secrets file of its own (`email_password` in `zulip-secrets.conf`, a password
   file that only the alert manager reads), never into a settings file, a configuration or the run's
   record. A row with a `user` and `tls: none` is refused at load, and both roles refuse it again.
5. The product's mail leaves from the base domain. A host sends mail where it provides a chat server,
   or provides the alert manager and that has a mail to send (a digest receiver with an addressed
   person, or the per-person home warning with an addressed person; chat receivers send none). Only
   such a host gets the implicit flow to the relay's host and port, which a fenced host opens exactly
   (by address; a relay stated as a name has no host-side form, which the load says). The alert
   manager says its host's name in EHLO, since the program says `localhost` otherwise, which a relay
   may refuse.

The chat server's mail settings are state the role makes: they come after the restore point with its
other settings, so a restored `/etc/zulip` never keeps an earlier server's relay.

## Consequences

- A site with `alerting.relay` moves one line at the repin to a provider row.
- The alert manager's template no longer holds `smtp_require_tls: false`; it follows the row. The
  alert manager takes port 465 for implicit TLS and every other port for plain TCP then STARTTLS (and
  with a required STARTTLS it would refuse a 465 server that offers none after the handshake), so
  where the alert manager sends mail the load refuses implicit TLS on another port and STARTTLS or
  none on 465. A site whose only sender is the chat server is not bound by it: that server takes its
  own TLS setting, not the port.
- The load does not refuse a relay without a `user` that is outside the site, since no site's load
  is to break at a repin; `fundament check` lists it as a finding (a relay without a login outside
  the site's networks), which names this decision.
- The chat server's mail is the first sender whose login is a secret of the site; the existing scan of
  the run's record (`a_runs_record_holds_no_value_of_the_store`) covers it.

### Options not taken

- The chat server reads `alerting.relay`: ties the chat's mail to the alerting file, and a site with a
  chat server and no alerting would state its relay under alerting. A format freeze would make the later
  move a second one for every site.
- A relay that trusts the public address the provider assigned: the address changes on a rebuild, and a
  released one can go to another tenant, who could then send through the site's relay as the site's
  domain. That is trust in the provider's assignment, not in the site. A site asked for exactly this
  form on 2026-12-22 and dropped it for this reason: the address is not guaranteed to stay.
- The password in `settings.py`: the block's diff reaches the run's record, as the issuer's client id
  did once; the secrets file is the place Zulip reads `email_password` from.

### Not verified

- A mail that leaves, and a login at a real relay: no real relay and no real password were used.
- Alertmanager 0.28.1 against a real server: the 465 behaviour is read from its source, not run.
