---
id: a-vendors-terms-are-agreed-only-by-one-site-value-that-names-both
title: The product accepts a vendor's terms, or registers a site with a vendor, only through one site value whose name states both
date: 2026-12-22
status: accepted
---

# The product accepts a vendor's terms, or registers a site with a vendor, only through one site value whose name states both

## Context

A converge acts in the site's name. Where its step accepts a vendor's terms or registers the site
with a vendor, that is a binding act of the site, and the product used to perform it with no site
word: the chat server's role ran its installer with the flags that accept the terms and register the
server ([the chat server's ADR](a-chat-server-registers-at-the-vendors-push-service-only-where-the-site-states-it.md)),
and the ACME client registers an account at the site's CA and agrees to the CA's terms on its first
issue (`acme.sh` 3.1.7, commit `5567d7fe`, `acme.sh:4684` builds `termsOfServiceAgreed: true`, called
from `issue()` at `acme.sh:5686-5692` where the saved account is missing). RFC 8555 section 7.3
says of the same act: "Clients SHOULD NOT automatically agree to terms by default. Rather, they
SHOULD require some user interaction for agreement to terms."

The operator set the form on 2026-12-22 and asked for it everywhere, in these words as the mayor
recorded them: "ONE site value whose name states both [...] true: the role accepts [the vendor's]
terms and registers [...]. false: install without [it] and without accepting anything. not set: the
step stops before the installer, with one line that names the value and links [the vendor's] terms.
No silent default either way." and "give them the same form unless one cannot work".

The operator's reason, as the chat server's ADR records it: fundament accepting the terms is what
makes the install automatable, the user sets the value to true on purpose, and where it is not set
the step stops and points at the value and the terms.

## Decision

Accepted by the operator on 2026-12-22, both boundaries included. The rule:

1. The product accepts a vendor's terms, or registers a site with a vendor, only through one site
   value whose name states both. Its states are `true`, `false` and not set, and it has no default
   either way. `true` accepts and registers. `false` installs without the vendor's service and
   accepts and registers nothing. Not set stops the step before anything changes on the host, on
   every converge and in check mode, with one line that names the value and links, or says where to
   find, the vendor's terms.
2. Where `false` cannot mean anything, the value has two states: `true`, and not set. `false` is
   refused at load with one line that says what the site does instead (drops what needs the vendor).
3. The mechanism is the repository's own for a value only the site can state: a required option
   without a default. A value the site states directly is declared `unstated: {option: line}` in the
   role's `meta/fundament.yml`; the host is a refused input, `fundament check` lists the line as a
   `finding:`, and the pre-flight, the first action of phase 0, refuses a converge that targets the
   host before any task ([the findings page](../model/findings.md#finding-refused-input)). A value
   that a binding derives from the model (the site states it on an entity such as a provider) is the
   same refusal returned by the binding. The role refuses its own input as well. Not set is a finding
   on the one host, never a load problem, so the site's other hosts converge.
4. The name states both acts, in the operator's form: `<what is registered>_and_agree_to_terms`,
   or the shorter `register_account_and_agree_to_terms` where the registration is an account.
5. Two boundaries, **the designer's and awaiting the operator**, so they are not argued at each role:
   - (a) An act the operator performed at the vendor (a purchase, a sign-up), carried by a credential
     the operator made, is the operator's statement and needs no second value. Without the credential
     nothing reaches the vendor and nothing is accepted, so `false` and not set would be one state.
   - (b) Vendor contact that accepts nothing (usage reporting, update checks) is off in the product,
     and only a site value turns it on.

### The cases

- **The chat server's push service**: `fundament.edge.zulip.zulip_enable_push_and_agree_to_terms`,
  a host or class value (accepted with its own ADR).
- **The ACME issuer**: `register_account_and_agree_to_terms` on the `acme` provider entry of
  `site.yml`, bound to `acme_issuer_register_account_and_agree_to_terms`. `true`: the issuer
  registers an account at the provider's directory, or keeps the one it has, agreeing to that CA's
  terms with the contact address. Two states: a site that does not agree to its CA's terms has no
  reason for the provider, so `false` is refused at load. Not set: a finding on the issuer's host
  that names the provider, its directory and `meta.termsOfService` of the directory document (where
  a CA publishes its terms, RFC 8555 section 7.1.1 and 9.7.6); the pre-flight refuses a converge of
  that host. The line carries no terms URL read from the directory: the load reads no network and
  the product keeps no list of CAs. An issuer that already holds an account stops at its next
  converge until the site states `true`; its certificates and its own renewal unit stay, because
  the unit runs outside the converge. With `true` nothing new is sent, because acme.sh registers
  only where it holds no saved account for the directory or the saved account key's hash differs
  (`acme.sh:5686-5692`, in `issue()`; the dns-persist command does the same at `4992-4999`).

### The check

The property `vendor_terms_are_agreed_only_by_a_site_value`, confirmed as durable by the mayor as
working out the operator's decision. Its check is one test per place, not a scan: the role is
bound with the value not set, and the pre-flight refuses the host's converge with the value's name
in the line, while a host that states it, and the site's other hosts, are not refused:

- `acme_account_is_not_registered_without_the_sites_agreement` (`tests/model/test_model_edge.py`)
- `chat_push_is_not_registered_without_the_sites_agreement` (`tests/model/test_model_chat.py`)

That the pre-flight comes before every task of every host is held by
`test_phase_0_runs_first_always_and_stops_every_host`. A new place of class A or C below adds its own
test of this name. A scan for `agree`, `accept` or `--yes` would be at most a tripwire: it would
have caught the chat server's flag, not acme.sh, whose agreement is in the vendor's code with no
flag in the repository, nor an API body that agrees, nor a new installer version whose default
starts to agree. What catches those is reading the vendor's installer at each pin.

### What was read

The designer's survey of 2026-12-22, read at fundament `agent/main` 08b3f8f0 and procession
`agent/main` 25766baa; vendor sources fetched to read only, never run.

| # | Place | What is accepted or registered | Class |
|---|---|---|---|
| 1 | the chat server's role | The vendor's push service: its terms and a server registration, in the name of the administrator address | A, the case above |
| 2 | the ACME issuer's role | An account at the site's CA with the CA's terms agreed (`acme.sh:4684`, `5692`); the contact address; with ZeroSSL's directory also the address posted to its key endpoint (`acme.sh:4620-4652`) | C, two states, the case above |
| 3 | the Proxmox node's subscription task | `pvesubscription set`: the operator's purchased key bound to the node | C, first kind: the site states the key's slot |
| 4 | the firewall appliance's business-edition key | The operator's purchased key in the firmware settings | C, first kind: the stated mirror is the site's word |
| 5 | the mesh peer's enrolment | The host enrolled in the site's mesh account with the operator's setup key | C, first kind: the credential is the statement |
| 6 | cloud, DNS and sign-in accounts | Acts in an account the operator opened, with the operator's token | C, first kind |
| 7 | procession's notarisation and release steps | The operator's developer and GitHub accounts, on the Mac | C, first kind: the operator's own step |
| 8 | the GPU driver installer | `--silent` only; at this version the licence binds by use and no act of acceptance exists (installer source at tag 580.178.04) | B |
| 9 | the remote desktop server and its licence server | Packages installed; the agreement is the one the operator enters with the vendor when buying | B |
| 10 | vendor apt repositories | Use under a licence; apt asks nothing | B |
| 11 | downloads without identity | None | B |

Vendor contact without acceptance, the second boundary: Grafana's usage reporting and update checks
(on by default, switched off in the product by its own change), Loki's usage reporting (off), the
chat server's usage statistics (off, a second value that needs the first), the Ubuntu autoinstall's
geolocation (off in the product by its own change), crash reporting and firmware services (purged),
the dynamic MOTD scripts (disabled; a separate news timer not verified), Grype's update check and
npm's audit and fund requests (off). Left to the operator: snapd's store contact where it is not
removed (the distribution's default), and Homebrew's analytics on the Mac.

Searched and not found (`agree`, `accept`, `eula`, `licen[cs]e`, `tos`, `terms`, `register`,
`enrol`, `activate`, `subscription`, `attach`, `telemetry`, `statistics`, `analytics`, `reporting`,
opt-in and opt-out, `debconf` and `set-selections`, `--accept`, `curl | sh`, in `collections/`,
`python/`, `tools/` and procession's `crates/`, `ci/`, `mac/`): no debconf answer that accepts a
licence, no Ubuntu Pro attach, no second ACME client, no container registry login, no device or CI
runner registration with a vendor.

#### Not read, or not verified

- acme.sh: read `_regAccount`, its calls in `issue()` and `registeraccount`, the account check
  before `issue`, and `--deactivate-account`. Nothing else of it.
- The GPU driver: read the installer's source at tag 580.178.04, not the pinned `.run`; that the
  `.run` carries an installer built from that tag is not verified.
- The remote desktop server: the 26.04 bundle checked against the role's pin and its package's
  control scripts, `dcv.conf` and copyright read, not its binaries; whether the server contacts the
  vendor off the vendor's cloud is not verified.
- Proxmox, the firewall appliance and the mesh client: what `pvesubscription` and its daily check
  send, what the business mirror receives and what the mesh client and management send were not
  read; only the roles' comments were.
- Grafana: defaults read on upstream's main branch, not on the version a host installs. Promtail's
  reporting: not checked.
- Ubuntu: whether the images carry a popularity counter, an insights service or a news timer that
  still runs was not checked on a host.
- procession: searched by grep over `ci/`, `crates/` and `mac/`; its runtime programs contact only
  the site's own services in what was found.
- The chat installer was read by the chat server's ADR, not by the survey.

## Consequences

- Every site with an `acme` provider states `true` on it before its first converge on the release
  that carries this (the repin note). A site that does not agree drops the provider.
- A role that accepts or registers adds one required input and one test of the property; nothing
  else of the rule is code.
- Places 3 to 7 stay as they are: the operator's act at the vendor is the credential.
- The two boundaries are accepted with the rule. No role is built on either beyond what the survey
  found.
