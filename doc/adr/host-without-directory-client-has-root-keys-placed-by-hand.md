---
id: host-without-directory-client-has-root-keys-placed-by-hand
title: On a host without the directory client, root's ssh keys are placed by hand and the product keeps no list of holders
date: 2026-12-04
status: accepted
---

# On a host without the directory client, root's ssh keys are placed by hand and the product keeps no list of holders

## Context

A development host outside the internal network of a site with a hosted directory: root there
means login with one's own ssh key. No directory access is needed on such a host, no directory
secret belongs on it, and it and its class run without the directory client and hold no client
certificate.

The product had no such host. On a hosted directory every managed host got `ldap_client` and the
slot of its client certificate from `managed` itself; on the site's own directory a class that
implies `directory-client` (workstation, realtime) brought the client, and no class could take it
away.

Who holds root on such a host is a membership, and on a hosted directory memberships live at the
provider, which the host must not ask. The draft of this record asked the operator who holds the
list instead, whether `fundament person offboard` ends it, and which module signing key (MOK) such
a host may hold.

## Decision

The operator, 2026-12-04:

> on these hosts the root ssh keys are rolled out by hand. So neither a, b nor c: the product keeps
> no list of who holds root there, and fundament person offboard does not reach them. The docs say
> so: the site's admin places and removes those keys by hand, offboarding included.

> these hosts get a MOK other than the fleet's; it need not differ per host, one MOK may serve all
> such hosts of a site. No load refusal for a shared fleet MOK

(a, b and c were the draft's answers to its first question: the list in the site's model, at the
provider and pushed to the host, at the provider and read at each converge.)

### What is built

- **The class property.** A class may state `directory_client: none`. A host that has such a
  class, implications included, runs without the directory client whatever another of its classes
  implies: no `ldap_client`, `identity_client`, `login_gate` or `ticket_sync`, no realm
  membership, no `ldap-client` slot and no `join-password`, `sssd.service` not watched, no
  directory flow. A local site has no client to leave out, and the load refuses the property
  there.
- **Refused at load** on such a host, since it needs the client: the site's directory service, a
  type with `infopipe_readers` (the booking service), the approval broker, a Kerberos share it
  serves or mounts; and, since no member of a group logs in there, an `access` entry or a group's
  grant naming a class that states the property.
- **Refused by the role:** `admin_keys` stops on a host still set up with a client.
- **No holder of the product's making.** No person account, no key file, no sudo grant of a
  group. `admin_keys` writes root's key file with the site's automation key (and a cluster
  member's cluster keys), without the keys of `root: true` persons; a command account's grant is
  written as on any host outside a realm.
- **Where root's keys go.** sshd reads `/root/.ssh/authorized_keys` beside the product's file,
  and no role writes it: the site's administrator places and removes keys there. The converge
  logs in with the automation key; a host the product installs has it from the start, on any
  other the administrator places its public half once.
- **The leaver check says so.** `fundament person status`, and `offboard`, which ends with it,
  name each such host as `not asked` with the hand step, for every person.
- **The MOK.** A site class may state `shared_slots`, slot key to `site/` ref, which its hosts
  take in place of the site's: one pair and one enrolment password for all such hosts of a site.
  Nothing refuses a fleet pair that reaches such a host; the pages state the rule.

The tasks, the hand steps included:
[../operate/host-without-directory-client.md](../operate/host-without-directory-client.md).

### Considered

- **The holders in the site's model** (a person row with the right's group; the product makes the
  account, the key file and a sudo grant without a password, and locks the account at removal),
  **read from the provider at each converge**, **a committed file refreshed from the provider**,
  or **a push from a host that has the client**: each gives the product a list of holders to keep
  true on a host outside the internal network. Not taken.
- **The holders' keys in the product's root key file**, per class: a list in the model again.
- **A MOK per host, enforced by a load refusal; no module signing there; the fleet's pair
  accepted.** One pair for the hosts of the class, a rule on a page.

## Consequences

- Removing a person ends nothing on such a host until the administrator removes the key, and
  nothing in the product says whether that was done. `person status` never exits 0 while a site
  has such a host.
- Root persists: what a holder left as root (another key, an account, a unit) stays. In doubt,
  the host is installed anew.
- [hosted-directory-access-ends-by-membership-and-key](hosted-directory-access-ends-by-membership-and-key.md)
  stands for every host with the client; these have none.
- The rules that ask who has root on a host do not see keys placed by hand: a `sec: sys` share
  inside `mtls` mounted on such a host loads, and the page tells the site not to.
- A host that ran the client before is installed anew, or the client is removed by hand, its
  certificate revoked and its slot removed. No product step does it.

Not verified: nothing was run on a host or a provider.
