---
id: chat-server-writes-its-bots-credentials
title: The chat server's converge writes its bots' credentials, and a writer converges before its readers
date: 2026-12-03
status: proposed
---

# The chat server's converge writes its bots' credentials, and a writer converges before its readers

## Context

A site with a chat receiver derives `site/alerting/<receiver>/bot`, and one with a booking
estate `site/estate/<estate>/notifier`: both a bot's zuliprc, both stop gate and required.
`run_slots` gates every `site/` ref in every converge, whatever its hosts
([../model/secrets.md](../model/secrets.md#the-slots-of-a-run)). Where the chat server is the
site's own, the values exist only once it runs, so no converge of a new site passes, the chat
server's own included.

The alerting provider reads the first, the booking host the second. The alerting provider is of
the `hub` tier; the booking host and the chat server are both of the `shared` tier, one play.
A bot belongs to a Zulip organisation, and the first one is created by hand.

The operator's direction: the chat server's converge creates the bots and writes their keys into
the store, the order of a run follows who writes a slot and who reads it, and nothing is built
beyond that. No agent generates a secret; the product, run by the operator, does.

## Decision

Proposed, not decided.

- The converge of the site's chat server creates the alert bridge's bot and the booking
  service's bot in Zulip, one per slot, and writes each zuliprc into its slot (gate `mint`).
  Zulip makes the key.
- It writes an empty slot only. A filled slot is left as it is and no bot is made for it; for
  an empty slot whose bot exists, that bot's key is written and no second bot made.
- A slot a run writes before it is read is not asked before the run. A run that reads it
  without converging its writer asks for it as for any missing value, naming the writer. A run
  that neither writes nor reads it does not ask.
- The writer's host converges before every host that reads the slot. One host that writes and
  reads runs the writing role first.
- Hosts that each need at converge a value only another of them writes are a cycle: the load
  refuses the site, naming them.
- A chat server that is not the site's writes nothing: the slot stays the operator's import.
- No other slot changes.

Open, for the operator. The text assumes the first answer of each.

- The organisation. It stays by hand: on a server without one the converge writes no bot and
  says so. Or the converge creates it too, from an organisation name and an owner the site
  states.
- The writer. A chat receiver names the site's chat service that holds its bot, and an estate's
  notifier follows the receiver the estate notifies over. Or every chat receiver of a site with
  a chat service is taken to be on it.
- A reader in an earlier tier than its writer. The load refuses it, naming both hosts, and the
  order of the tiers stays. Or the writer's host moves into the reader's tier.

## Consequences

- With the organisation by hand, a new site converges up to its chat server by `--limit` and
  `--no-hubs`, leaving the readers out; the operator creates the organisation, converges the chat
  server again, then the rest.
- Within a tier a converge gains an order between hosts.
- Only the two bot slots name a writer, so a cycle takes two chat servers whose hosts each read
  a bot of the other.
- A writer that fails, or is in the run as a hub only, leaves its readers without the value, and
  they fail.
- A check run writes no bot, so before the first real run of the chat server it has no value for
  a reader.
- A chat server rebuilt without its dump leaves keys in the store that no bot has: the operator
  removes the two values and converges it. A key renewed in Zulip reaches the store the same way.
- Rejected, both slots not required, their feature off while empty: a declared receiver would
  deliver nothing, also after a value was removed by mistake.
- Rejected, the two slots asked only of the runs that read them, the bots made by hand: the
  product can make them itself.
- Rejected, a stand-in value replaced later: the gate checks only that a value is there, so the
  store would hold a false credential that no check can tell from a real one.
