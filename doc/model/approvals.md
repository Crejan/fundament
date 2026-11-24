# Approvals

*Explanation.*

What the model says about the approval tools: the broker `page`, a service
that offers actions to agents (the root daemon `p-layer`, service name
`player`), the approvals CA, and the two files the broker reads. Queries and
checks are `approvals.py`; the person's field is
[people.md#approval-keys](people.md#approval-keys). The tools' own
reference is their install document and the example files the broker's
crate ships (`site.json`, `directory.json`, `page.json`).

## The broker

`approval-broker` is a product type: unit `page.service`, one endpoint
`https` on 8443 (a binding overrides the port by name). It authenticates its
callers itself (`own_auth`). Parameters:

| Param | Type | Meaning |
|---|---|---|
| `waiting_per_agent`, `max_connections`, `max_connections_per_address` | int, 5, 512, 64 | the tool's limits, its own defaults |
| `administrators_group` | str, empty | an identity group whose members administer the broker |
| `tls_key`, `tls_cert`, `tls_root` | path, `/etc/page/tls/host.key`, `host.pem`, `ca.pem` | the TLS files on the provider, the tool's own paths; the role reads the paths, never the key |
| `release` | record, required, `role_only` | the archive: exactly one of `path` (on the controller) and `url` (https), and its `sha256` |

Neither approval type implies the class `tls-host`, and nothing here needs
`site_ca`: until a site has a TLS authority the operator places the three
TLS files by hand, the key owned by the service account at 0600.

## A service for agents

A type flagged `agents: true` offers actions to agents. Its name is the
service's name on the wire (`<name>@<host>` in a call), so it matches
`[a-z][a-z0-9-]*`, checked when the catalogue loads, and a host provides at
most one service of each such type. The product's one is `player`: unit
`p-layer.service`, endpoint `https` on 8444, the required parameter
`groups` (identity groups whose agents use it, never defaulted) and
`release` as above. Its TLS parameters come with its service process.

## Before the archive exists

A site may bind either type without `release` (`role_only`: the model reads
nothing from it, only the later role). The site then loads, with its service
rows, flows, slots and views; each provider host carries the finding
`host <host>: service <service> (type <type>) leaves out param release,
required and read by its role only`, and the pre-flight refuses a converge
that targets that host with the same line. Other hosts converge. A `release`
that is stated is checked in full (below). `groups` is never left out: the
site file and `directory.json` derive from it.

## The slots

The broker's type derives two slots while it is bound:

- `site/ca/approvals`, the approvals CA: an Ed25519 key from the `ssh-key`
  generator, `pinned` (services and persons' machines trust its public half,
  so a replace in one step is refused). It derives from the binding, not from
  `site_ca`, and no host's scope holds it; `fundament.core.site_ca_sign`
  kind `ssh_user` signs with it in the controller. Its public half
  `public/site/ca/approvals.pub` is a bare key line, read at load into
  `Site.approval_ca_public`.
- `service/<broker>/signing-key`, the broker's own key, Ed25519, in the
  broker's host scope; its public half, read into `Site.broker_key_public`,
  is what the CA certifies under `broker`.

## The site file

`approval_view(site)` is the broker's site file in the form the built
broker reads: `v` (1), `persons` (per enabled person with `approval_keys`,
by login: `{name, keys}`, the four purposes each `{key, verified_on?}`, the
key as type and blob), `hosts` (`{name, key}` per host that runs a service
for agents: its model name and its SSH host key's public half) and `groups`
(the groups those services name). It holds no `enabled`, no `members`, no
certificate. Pure and byte-stable.

The host name in the `hosts` list is the model's host name; the later roles
write the same string as the service's own host setting and into the service
key certificate's principal, and the tools match it byte for byte,
independent of DNS and TLS names. The `hosts` list may be empty (the member
is always present), so a broker can be converged before the service guest's
host key public half is committed, and converged again after.

## directory.json

`approval_directory(site, as_of)` is the second file on a local site:
`v`, `source` `model`, `as_of`, `active` (the enabled persons the site file
lists, those with `approval_keys`) and `members` (per group of the site file,
its members among them); no other member exists, and no other person's name
reaches the broker's host. `as_of` is the
caller's: the time of the site commit the converge pins, so the file stays
while the model stays; the function reads no clock. On a directory or
hosted site the file comes from the directory, not from the model.

## Names

A person's name is the login in both files and in the certificates. The
login grammar lies inside the tools' name rule (`[A-Za-z0-9._-]`, at most
64), so no login is narrowed further. The tools refuse `broker` and `hosts`
as a person's name: a person with `approval_keys` under either login is
refused on a site that binds a broker or a service for agents. The tools'
service accounts `page-svc` and `player-svc` are product accounts no person
takes (`catalogue/system-accounts.yml`).

## Checks

On a site that binds a broker or a service for agents, refused at load:

- two brokers, or a broker without exactly one provider host;
- a service for agents with no broker on the site, an empty `groups`, or a
  group that is no identity group; an `administrators_group` likewise;
- two services of one `agents` type on one host, or such a service on a host
  the product does not converge;
- a `release` with both or neither of `path` and `url`, a `path` that is no
  canonical absolute path, a `sha256` that is not 64 lowercase hex digits;
- on a local site: a person a service for agents admits (enabled, with
  approval keys, in one of its groups) without an account on each of its
  hosts (`local_users`); an `administrators_group` no account on the
  broker's host carries, since the host then has no such group.

On a directory or hosted site the memberships are the directory's: the model
cannot say who of a group has an account on a host, and checks neither.

## Findings

A provider of a binding without `release` ([above](#before-the-archive-exists)).
A host that runs a service for agents and whose host key's public half the
store has not written is left out of the site file, and the load says so.

## Queries

`approval_broker(site)` the broker's binding; `agent_services(site)` per
type and host the binding and its groups; `approval_groups(site)` the groups
of the site file; `approval_hosts(site)` the hosts with their keys;
`approval_signers(site)` what the CA certifies per person.
