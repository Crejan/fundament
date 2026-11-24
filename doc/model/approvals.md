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

How the time reaches the binding: the runner reads the committer time of the
commit its boundary pinned (`boundary.commit_time`, UTC to the second) and
writes it as `as_of` into the run's inventory source; the inventory plugin
loads the site with it, `load_site(site_dir, as_of=...)`, and it is
`Site.as_of`. Outside a converge it is `None` and the binding gives the role
an empty map, which the role refuses: no stand-in time is ever written.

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

## The broker's role

`fundament.identity.approval_broker` runs on the broker's provider in phase
`service`, on Debian, bound by `bind_approval_broker`. Its order of work is
the tools' install document's (section 9):

1. Refuses, before it makes anything: a release without exactly one of path
   and https url, a malformed sha256 or archive name; a run without `as_of`
   (outside a converge); a host whose clock is more than
   `approval_broker_clock_slack` (5) seconds behind `as_of`, since the broker
   would refuse `directory.json` and admit nobody.
2. Installs `sudo` (Ansible's way to run a command as the account; the
   baseline installs it only for a grant) and `openssh-client`, and refuses a
   host whose `/usr/bin/ssh-keygen` is not an executable file (the broker runs
   it by that path, never from PATH), makes the group and account
   `page-svc`, then stops before anything else is fetched, installed, written
   or started until the three TLS files are in place: each a regular file,
   the key owned by `page-svc` with no bit for group or others (0600), each
   readable by `page-svc` (`test -r` as the account). The tools' own rule
   also accepts a root-owned key, but `page-svc` cannot open a root-owned
   0600 key, so the product requires the account as owner. The one message
   names the three paths, what is needed, and what it found per file
   (missing, not a regular file, or owner and mode, and whether `page-svc`
   can read it), and ends "Place them, then converge this host again". It
   reads the files' metadata only, never the key's content.
3. The release: a `path` is copied from the controller, a `url` fetched on
   the host, both to `/usr/local/lib/page/<archive>` and checked against the
   sha256 there; unpacked beside it into the directory the archive names
   (`BUILD-INFO` stays there); `bin/page` copied to `/usr/local/bin/page` and
   `contrib/p-age/page.service` to `/etc/systemd/system/` unchanged, each by
   content, so either notifies the chain exactly when its bytes differ.
4. `/etc/page`, `/etc/page/certificates` (root, 0755), `/etc/page/private`
   (`page-svc`, 0700), the drop-in directory; `/var/lib/page` as `page-svc`,
   0700, only where it is absent, and never stated again.
5. The settings `/etc/page.json` (paths, the listener from the `https`
   endpoint on `0.0.0.0`, `"log": "stderr"`, the limits, the administrators'
   group where set), `site.json`, `directory.json` and `site-ca.pub`, all
   root 0644.
6. The broker's key from `service/<broker>/signing-key` (`page-svc`, 0600,
   `secret_file`, no_log), its public half beside it and its certificate
   `broker-cert.pub`: principal and key id `broker`, 90 days, renewed under 60
   left, the held one kept while it is valid for that key.
7. Per person of `approval_signers`, `<login>-confirmed-cert.pub` and
   `<login>-automatic-cert.pub` in `/etc/page/certificates` (root 0644),
   principals `<login>:confirmed` and `<login>:automatic`, key id
   `<login>-<purpose>`; a certificate of a person no longer certified is
   removed. The broker holds them and carries them to the person's pledge;
   nothing is written to the person's machine. The running broker reads them
   again within a minute, so they notify nothing.
8. `page.service.d/administrators.conf` with `SupplementaryGroups=` where the
   binding sets `administrators_group`, removed where it does not.
9. `page init` as `page-svc` where `register.json` is absent (it reads the
   settings, so it comes after them); the unit enabled. A broker that is not
   running is started through the chain.

Every write of 3, 5, 6 and 8 notifies one handler chain, in order: `page
check` as `page-svc`; restart; `page status` until it no longer exits 3 (no
broker answers); then exit 0 and the line `directory: source model, as of`
are asserted, and a failure prints the tool's lines (5 no valid
`directory.json` or register, 6 a person without a valid certificate, 7 no
valid certificate of its own). Handlers, because the converge forces them: a
failed check ends the chain for that host before a restart puts the broker
onto files it refuses.

A dry run on a fresh host announces the archive, the files, the register and
the unit, and writes none of them; it needs no binary.

## Two converges

The TLS key must be owned by `page-svc`, which the broker's first converge
makes; and the site file's `hosts` holds the service guests with their host
keys, which each guest's first converge makes, and the broker reads it at
start. So the runs go in this order:

1. `fundament secret init site/ca/approvals` and
   `fundament secret init service/<broker>/signing-key`; commit both public
   halves (the binding refuses the host without them).
2. Converge the broker guest. It installs `sudo` and `openssh-client`, makes
   the group and account `page-svc`, and stops at the TLS files, naming the
   three paths. That is the expected end of this run: the host then holds
   the account, its group and the two packages, nothing else of the role.
3. Place the hand-made TLS files on the broker guest: the key owned by
   `page-svc`, 0600; the certificate and the root root-owned, 0644.
4. Converge the broker guest again: it goes through, with an empty `hosts`
   list.
5. Converge the service guest; commit the host key public half its converge
   reports.
6. Converge the broker guest again: it rewrites `site.json` and restarts.

## A hand check

Prepared for the operator, not run by any agent. It is valid for the one
commit it is run on; record property, date, commit, environment and result.
On the broker guest, as root, after the first converge of the broker:

1. `systemctl status page.service --no-pager`: `active (running)`.
2. `/usr/local/bin/page status; echo "exit $?"` (as an administrator, or as
   root): `exit 0`, a line `administrators: group <the group> (gid N)` where
   one is set, a line `directory: source model, as of <the pinned commit's
   time>`, the broker's certificate with its days left, and no line saying
   `ssh-keygen-unusable`.
3. `journalctl -u page.service -o cat --no-pager -n 50`: the line
   `page: ready: the administrators' socket and the listeners are up`; every
   other line either a JSON entry starting with `{` or an operator line
   starting with `page`.
4. `ssh-keygen -L -f /etc/page/private/broker-cert.pub`: `Type:
   ssh-ed25519-cert-v01@openssh.com user certificate`, `Principals:` with
   exactly `broker`, `Critical Options: (none)`, `Extensions: (none)`. The
   same for each file in `/etc/page/certificates`, with the one principal
   `<login>:confirmed` or `<login>:automatic`.
5. `ls -ld /var/lib/page`: `page-svc`, mode `drwx--x---` with the
   administrators' group where one is set, else `drwx------`.
6. A second `fundament converge --limit <broker> --no-hubs` from the same
   commit: the role reports no change and no handler runs.
