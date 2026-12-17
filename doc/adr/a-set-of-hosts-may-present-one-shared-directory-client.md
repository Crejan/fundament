---
id: a-set-of-hosts-may-present-one-shared-directory-client
title: A set of hosts of a hosted-directory site may present one named Secure LDAP client together
date: 2026-12-17
status: accepted
---

# A set of hosts of a hosted-directory site may present one named Secure LDAP client together

Accepted by the mayor on 2026-12-17; it works out the operator's decision of that day quoted
below (one shared Secure LDAP client for the user machines, the cost accepted).

## Context

A host of a hosted-directory site reads the directory with a client certificate of its own: the slot
`host/<host>/ldap-client` ([../model/people.md](../model/people.md#a-hosted-directory)), issued in
the provider's console, one client per host. The provider documents no API for creating Secure LDAP
clients, so every client is made by hand in the admin console: a site with dozens of user machines
makes dozens of them, and again at every rotation.

The operator decided on 2026-12-17 (relayed, verbatim): "ja. das geht nicht. ich kann nicht jedes mal
zertifikate und clients durchklicken. eins für alle user clients (ws und rt rechner etc) wenn das
kompromitiert wird muessen halt alle rechner ein neues bekommen". It changes the earlier decision
of a client certificate per host, for the machines persons sit at; the accepted cost is that a
compromise means a new certificate on every one of them. Hosts that are not user machines keep one
client each.

## Decision

- The hosted-ldap provider entry of `site.yml` may state `shared_clients: {<name>: {hosts: [<host>,
  ...]}}`. Each name is one client at the provider, presented by exactly the hosts listed for it. A
  host stated on two clients is refused; a host that has no client slot of its own to give up (not
  converged, parked, or without the directory client) is refused.
- The slot is site-wide, one per name: `site/ldap-client/<name>`, a record `{certificate, key}`,
  gate `stop`, the form of a host's. A host on a shared client has no slot `host/<host>/ldap-client`:
  it points at the shared one through the pointer mechanism of
  [../model/secrets.md](../model/secrets.md#pointers), so `ldap_client` reads it unchanged. A value
  stored under the host's own ref is a leftover that `fundament secret check` names for removal.
- The set is stated by host names, never by class: no host lands on a shared client by accident, and
  the site decides which machines it calls user machines. The product refuses no host by its class.

### Why a list at the provider

The candidates were a param of the host's class binding, a field of the host, and a list at the
provider. A class param puts every host of the class on the client at once, including one added
later. A field on each host spreads one decision over as many files as hosts, lets a name drift
between them and cannot see that a host is stated twice. The list sits where the client lives (the
provider entry), names every member in one place, and is the one spot a reader looks to see who
shares what. For the reader of one host, the host's page in the generated docs says which client it
presents.

## Consequences

- One certificate on N hosts: a host that leaks it exposes the directory read and the credential
  check for all N, and the remedy is a new certificate on all N
  ([../operate/rotate-shared-ldap-client.md](../operate/rotate-shared-ldap-client.md)).
- Rotation is one console step, one import (`secret put --replace`) and one converge of the hosts on
  the client; nothing is done per host.
- A site moves hosts onto a shared client in a repin note's steps
  ([../operate/repin.md](../operate/repin.md)); the slots they had are removed.
- Nothing ran against the provider; what the provider does with a second connection under one
  client is its own and was not seen.
