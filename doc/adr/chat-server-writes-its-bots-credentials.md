---
id: chat-server-writes-its-bots-credentials
title: The chat server's converge writes its bots' credentials, and a writer converges before its readers
date: 2026-12-03
status: accepted
---

# The chat server's converge writes its bots' credentials, and a writer converges before its readers

## Context

A site with a chat receiver derives `site/alerting/<receiver>/bot`, and one with a booking
estate `site/estate/<estate>/notifier`: both a bot's zuliprc, both stop gate and required, and
`run_slots` gated every `site/` ref in every converge, whatever its hosts. Where the chat server
is the site's own, the values exist only once it runs, so no converge of a new site passed, the
chat server's own included.

The alerting provider reads the first, the booking host the second. The alerting provider is of
the `hub` tier; the booking host and the chat server are both of the `shared` tier, one play.

The operator's direction, 2026-12-03: the chat server's converge creates the bots and writes
their keys into the store, the order of a run follows who writes a slot and who reads it, a true
cycle is refused at load naming the hosts, and nothing is built beyond that. No agent generates a
secret; the product, run by the operator, does.

The operator's answers, 2026-12-03:

- The organisation: the converge creates the first one too, through Zulip's shell where no
  documented command exists; its name and owner come from the site. The Zulip version is pinned,
  so the step is checked again at each version bump.
- The writer: by convention a site with a chat service writes the bots of its chat receivers; a
  receiver may name another chat server, or none, and then the slot stays the operator's import.
- A reader in an earlier tier than its writer: the load refuses the site and names both hosts.

Read in the source of the pinned release, 12.1: `manage.py create_realm` makes an organisation
with an owner; no command makes a bot, `do_create_user` with a `bot_type` in `manage.py shell`
does, and the key is that user's `api_key`.

## Decision

- The converge of the site's chat server makes, where the server has no organisation, the first
  one by `create_realm`, with the site's name and owner and no password; and the alert bridge's
  bot and each estate's notifier bot in `manage.py shell`, one per slot, each zuliprc into its
  slot (gate `mint`). Zulip makes the key.
- It writes an empty slot only. A filled slot is left as it is and no bot is made for it; for an
  empty slot whose bot exists, that bot's key is written and no second bot made.
- A chat receiver's bot is on the site's chat service. The receiver's `server` names another chat
  service of the site (needed where there are several), a host outside the site, or `none`. An
  estate's notifier follows the receiver the estate notifies. A slot no chat service of the site
  holds stays the operator's import.
- A slot a run writes before it is read is not asked before the run. A run that reads it without
  converging its writer asks for it as for any missing value, naming the writer. A run that
  neither writes nor reads it does not ask.
- The writer applies its roles before every reader: it is of an earlier tier, or of the same one
  and goes first. On one host the profile table runs the writing role first.
- The load refuses a reader in an earlier tier than its writer, naming both hosts, and hosts that
  each need at converge a value only another of them writes, naming them.
- The step that makes the organisation and the bots calls into Zulip's code and is checked again
  at each bump of the pinned version.
- No other slot changes.

## Consequences

- A new site converges up to its chat server by a limit that names no reader, then the rest
  ([../operate/first-install.md](../operate/first-install.md#the-chat-servers-bots)).
- A site states two more inputs for its chat server, the organisation's name and owner, also one
  whose server already has an organisation.
- Within a tier a converge gains an order between hosts.
- Only the two bot slots name a writer, so a cycle takes two chat servers whose hosts each read
  a bot of the other.
- A writer that fails leaves its readers without the value, and they fail.
- A check run writes no bot, so before the first real converge of the chat server a check run
  that includes a reader fails at the reader.
- The owner has no password: on a site without a sign-in at an issuer the operator sets one.
- The bots belong to the organisation's first owner and are deactivated with that account.
- A chat server rebuilt without its dump leaves keys in the store that no bot has: the operator
  removes the two values and converges it. A key renewed in Zulip reaches the store the same way.
- Rejected, both slots not required, their feature off while empty: a declared receiver would
  deliver nothing, also after a value was removed by mistake.
- Rejected, the two slots asked only of the runs that read them, the bots made by hand: the
  product can make them itself.
- Rejected, a stand-in value replaced later: the gate checks only that a value is there, so the
  store would hold a false credential that no check can tell from a real one.
- Rejected, the writer's host moved into an earlier reader's tier: the tiers' order stays.
