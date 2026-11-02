# The ca_trust role

`fundament.linux.ca_trust` makes the realm CA a trust anchor on a host
outside the realm that talks TLS to the directory (today the IdP's
provider, which reads it over LDAPS), and restarts what reads the store
when the trust changes. A row of the `base` profile, phase `identity`,
predicate `realm_ca_consumer`
([../model/roles.md#predicates](../model/roles.md#predicates)). Realm
members get the same certificates from the join, pinned to the same file
([identity_client.md#the-join](identity_client.md#the-join)).

Inputs: `meta/argument_specs.yml`; the bound set: `meta/fundament.yml`.
Constants (`vars/main.yml`): the base64 and unit patterns, the anchor
directory per OS family, the anchors' file name stem. The pending marker
is `/var/lib/fundament/ca-trust.pending`.

## What the binding emits

`bind_ca_trust`:

| Option | From |
|---|---|
| `ca_trust_certificates` | `people.realm_ca(site)`, one base64 string per certificate; a `Refusal` without the file ([../model/index.md#the-realm-cas-public-file](../model/index.md#the-realm-cas-public-file)) |
| `ca_trust_restart_units` | the `realm_ca.restart` units of the types of the services the host provides, in service-table order, each once ([../model/catalogue.md#blocks-and-the-active-rule](../model/catalogue.md#blocks-and-the-active-rule)) |

The file comes from the snapshot: no export from the directory at run
time, no delegation.

## Order of a converge

1. **Guard**: an OS family the role knows (Debian, RedHat), at least one
   certificate, each base64, each unit a systemd unit name.
2. `/var/lib/fundament`, the product's state directory.
3. **Anchors** through `fundament.linux.ca_anchors`: before any change it
   creates the pending marker (a regular root file, no link followed),
   then one file per
   certificate, `<stem>-<n>.crt` in the family's anchor directory, PEM
   rebuilt at 64 columns, files beyond the count removed, written
   atomically, a link in place refused. One certificate per file because
   `c_rehash` skips a bundle; a module because a computed template `dest`
   is apt text under the role surface
   ([../model/roles.md#apt-insecure](../model/roles.md#apt-insecure)).
4. On a change or while the marker exists: the store rebuilt,
   `update-ca-certificates --fresh` on Debian, `update-ca-trust extract`
   on RedHat.
5. On the same condition: each listed unit present on the host restarted,
   inline; a unit the host lacks is skipped.
6. Last, the marker removed.

The marker is why a run interrupted between the anchors and the rebuild
does not leave a store that the next run, seeing unchanged anchors,
would never rebuild: the next run rebuilds and restarts while the marker
exists. Inline restarts with a marker, not handlers: an interrupted
connection loses queued handlers too. A leftover marker on a host means
the last run did not finish; the next one does.

The RedHat path is tested on RedHat facts and has not run on a host
([../decisions/2026-10-29-identity-client.md#open](../decisions/2026-10-29-identity-client.md#open)).
