# Rotate a secret

*Task.*

Replace a stored value and get the new one to its consumers. The store holds the value; a slot
of the model says its kind and gate; the consuming role decides whether a converge delivers a new
value. An agent never runs these commands: it writes them out for the operator, complete, and
says which run delivers the value.

## Files

None in the model. A slot with a pair generator (`public=` in `fundament secret SITE slots`)
writes its public half to `public/<ref>.pub`, which the operator commits. Store rules:
[../secret-store/index.md#slots-and-gates](../secret-store/index.md#slots-and-gates),
[../secret-store/cli.md#rules](../secret-store/cli.md#rules).

## By gate

| Gate | What rotation is | Commands (operator) |
|---|---|---|
| `generate` | remove the value; the secret gate of the next converge makes a new one | `fundament secret SITE rm <ref>`, then `fundament converge SITE --limit <host>`; commit `public/` for a pair |
| `stop` | import the new value over the old one | `fundament secret SITE put <ref> --from-file <file> --replace`, then the run that reads it |
| `mint` | remove it; the play that mints it writes a new one back | `fundament secret SITE rm <ref>`, then that play or converge; a slot with `replace: true` is re-minted by its play without `rm` |
| any, `pinned` | `--replace` is refused; the slot's own procedure | below |

`rm` and every `--replace` ask for the ref typed back on a terminal. `put --replace` into a slot
with a pair generator swaps both halves. A limited converge gates only its own hosts' slots
([../model/secrets.md#the-slots-of-a-run](../model/secrets.md#the-slots-of-a-run)).

Whether the new value reaches the host is the consumer's. What the product states:

| Value | Rotation |
|---|---|
| `site/automation-key` (pinned) | [../linux.md#rotating-the-automation-key](../linux.md#rotating-the-automation-key): the new public key into `/etc/ssh/admin_keys/root` on every host by hand, `rm` and `put --from-file`, commit `public/`, converge |
| a person's password, local site | `rm`, then a converge of the hosts that admit the person: the gate makes a new value and `local_accounts` sets it on each; hand it over as on onboarding ([add-person.md#who-does-what](add-person.md#who-does-what)) |
| an SMB password (`smb-password/<service>`) | `rm` and a converge make a new value; no product role reads the slot, so no host changes unless a site role reads it |
| a directory account's password | set on create only: `ipa passwd` for the account, then the slot (`put --replace`), then for the IdP's bind one converge of the IdP host with its param `fundament.identity.keycloak.keycloak_federation_force_bind_push: true` in `hosts/<host>.yml`, removed after ([../identity.md#what-a-site-does-by-hand](../identity.md#what-a-site-does-by-hand)) |
| a service account's keytab (mint) | `rm`, converge the directory: it mints only while the slot is empty |
| a person's certificate (mint, replace) | `fundament play SITE identity.rotate_certificate -e host=<directory server> -e person=<login>` |
| the online signer's intermediate (mint, replace) | `fundament play SITE identity.ca_intermediate` |
| a shared account with `known_by` | the model lists the accounts an offboard marks (`people.known_by`); no run reads that list |
| a disk passphrase, a LUKS volume key, a ZFS pool key | the product has no rotation: no role replaces a key slot from a changed value, and `zfs change-key` is not ported ([../storage.md](../storage.md)) |
| a play target's host key (`stop`, the host's public lines) | after checking the fingerprint out of band: `put <ref> --from-file <file> --replace` ([../converge/index.md#host-keys](../converge/index.md#host-keys)) |
| a managed host's host key | the product installs no generated private half on a host; the converge accepts the key it carried for the host. No rotation |
| any other `stop` slot (provider tokens, receiver credentials, imported certificates) | `put --replace`, then the converge or play of its consumer; the product names no per-slot step |

A host key replaced on a host that runs a service for agents is something the persons see: a
`pledge` whose settings list the host with the old key refuses its requests and `pledge status`
shows it
([../model/approvals.md#the-floor-for-a-site-that-pins-pledge-or-lists-its-services](../model/approvals.md#the-floor-for-a-site-that-pins-pledge-or-lists-its-services)).

## Commands the agent runs

| Command | Expect |
|---|---|
| `fundament secret SITE slots` | the ref, kind, gate, generator and public file of the slot to rotate |
| `fundament doc SITE` | the host page of the consumer: which role reads it, in which phase |

## Concept page

[../secret-store/index.md#slots-and-gates](../secret-store/index.md#slots-and-gates); where a
slot derives: [../model/secrets.md](../model/secrets.md).

## Not needed

Providers, routes and the store's transaction; the generators' parameters.
