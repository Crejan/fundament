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
most one service of each such type. The product's one is `player`: units
`p-layer.service` (the root daemon), `p-layer-agents.service` (the service
process) and `p-layer-agents-setup.timer` (its certificate's renewal),
endpoint `https` on 8444. Parameters:

| Param | Type | Meaning |
|---|---|---|
| `groups` | list, required | identity groups whose agents use it, never defaulted |
| `tls_key`, `tls_cert`, `tls_root` | path, `/etc/player/tls/host.key`, `host.pem`, `ca.pem` | the service process's TLS files, the tool's own paths; `tls_root` is the root the broker's certificate is verified with |
| `max_waiting` | int, 16 | calls rated, waiting or performed at once, the tool's default |
| `release` | record, required, `role_only` | as above |

The service's key, its used-identifier directory, the daemon's socket and
the host key it is certified with are the tool's defaults, not parameters.
Who may have the root daemon change the scheduling of their own threads is
no parameter either: the type contributes the entitlement `rt-tuning`
(group `ent-rt-tuning`, the right `thread-scheduling`), and the site states
its members, and on a local site the group's gid
([groups.md#entitlements](groups.md#entitlements)).

## Before the archive exists

A site may bind either type without `release` (`role_only`: the model reads
nothing from it, only the later role). The site then loads, with its service
rows, flows, slots and views; each provider host carries the finding
`host <host>: service <service> (type <type>) leaves out param release,
required and read by its role only`, and the pre-flight refuses a converge
that targets that host with the same line. Other hosts converge. A `release`
that is stated is checked in full (below). `groups` is never left out: the
site file and `directory.json` derive from it.

## Which commit a release names

The archive is built from the approval tools' commit the site pins: `cdf9039`
or later, the floor the `player` role enforces. Its daemon knows every
settings key the role writes (`user_group`, `change_socket_account`,
`change_socket_group`), and its `BUILD-INFO` states the keys it accepts
(below); it carries the service process (`player` built with the feature
`service`, its units in `contrib/p-layer`) and the name rule for persons from
`ccc563d` that the product's load checks enforce too. What a release at
`cdf9039` has, as far as the role is concerned: the change socket exists and
answers every request with `not_built`; `player check` prints one line about
`user_group` (absent, empty or naming no group: no person may change
anything) and exits 0; a malformed non-empty group name refuses the daemon's
start. It has no change the socket carries out. The `player` role refuses an
archive whose `BUILD-INFO` does not list `player` with the feature `service`,
or that lacks the service's units. The archive's `BUILD-INFO` and the binaries' `page
--version` and `player --version` (`... (built from <commit12>)`) show that
commit. The roles decide by the archive's sha256 alone, so the operator checks
the commit once, when building the archive and stating `release` with its
digest; the hand check reads it again on each guest.

Before it writes `/etc/p-layer.toml` or `/etc/player.json`, the role checks
the file's keys against the release. A release built from `cdf9039` or later
carries in `BUILD-INFO` one line per settings file, `keys: player <path>
<key> ...`, which the archive's own `player keys` printed when it was
packaged (a key of a nested table as `table.key`). A release without the
line for the file is refused before the write, with one sentence naming the
file and the floor. Every top-level key the role writes into the file must
be one of the line's words; else the role refuses, naming the file, the key
and the line. The line cannot show a changed meaning of a key.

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
independent of DNS and TLS names. The service certifies itself with the key
the host presents, and the host presents its slot's: `host/<h>/ssh-host-key`
is generated, its public half committed, and the host's converge installs
the key (`fundament.linux.ssh_host_key`, phase `access`) before the service's
certificate is made; a container guest whose half is committed before its
node creates it is born with that key. A site that wants to keep a guest's live key adopts it
into the slot instead (`fundament secret <site> put host/<h>/ssh-host-key
--from-file <key file>`); the converge then finds it in place. The
`hosts` list may be empty (the member is always present), so a broker can be
converged before the half is committed, and converged again after.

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

## A person's machine

<!-- docs-lint: ignore doc/a-persons-approval-keys.md -- a path in the approval tools' repository, not in this one -->

How a person makes the four approval keys with `pledge`, what each is for,
and the whole `config.json` of `pledge` are the approval tools' document
`doc/a-persons-approval-keys.md` in their repository, checked against their
commit `4e7d0e7`; this page does not repeat it. What the site states for it:

- The four public lines of each person, one per purpose, as the person's
  `approval_keys` ([people.md#approval-keys](people.md#approval-keys)). The
  broker's converge reads them, has the approvals CA certify `confirmed` and
  `automatic` (the broker's role, step 7) and writes all four into the site
  file.
- What the person's `config.json` takes from the site, which the site's
  operator hands over; the product writes none of that file. `person` is the
  login. `hosts` holds, per host of the site file's `hosts`, its name and
  key. `services` holds one entry per service for agents, `{host: <the
  provider's model name>, name: player, url: https://<the provider's DNS
  name>:<its https port>/mcp}`: the path `/mcp` is part of the URL, since the
  agent's client posts to it as given and the service answers only there.
  `broker.address` is the broker's DNS name and https port (`host:port`, no
  path), `broker.server_name` that name, `broker.site_ca` the line of
  `public/site/ca/approvals.pub`. `tls_root` and `broker.tls_root` are the
  root the hand-made TLS files are issued from, as PEM text.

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
- an effect of `rt-tuning` on a provider where the role does not run (a
  provider not on Debian), or a second entitlement bringing
  `thread-scheduling` to it ([groups.md#entitlements](groups.md#entitlements)).

On a directory or hosted site the memberships are the directory's: the model
cannot say who of a group has an account on a host, and checks neither.

## Findings

A broker that would admit nobody (`approvals.approvals_serve_nobody`,
[findings.md#finding-approvals-serve-nobody](findings.md#finding-approvals-serve-nobody)):
no enabled person in `persons.yml` holds approval keys; no service for agents is
bound, so nothing asks the broker; on a local site, a service for agents none of
whose groups holds an enabled person with approval keys, one line per service.
On a directory site the memberships are the directory's, so the last is not
checked. A site without a broker gets none of these, persons with keys or not.

A provider of a binding without `release` ([above](#before-the-archive-exists)).
A host that runs a service for agents and whose host key's public half the
store has not written is left out of the site file, and the load says so,
naming `fundament secret <site> init host/<h>/ssh-host-key` and the commit.
`bind_player` refuses
the service's input with the same line, so the host is refused its converge
and the load shows it once. The binding also refuses the host while
`public/site/ca/approvals.pub` is missing, and while the broker's host has no
DNS name. On a local site, a provider where no local user is in the group of
`rt-tuning` is a finding: the right admits nobody there.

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
3. The release, through `fundament.linux.release_archive` (its shape is
   refused at the start, in step 1): a `path` is copied from the controller, a
   `url` fetched on the host, both to `/usr/local/lib/releases/<archive>` and
   checked against the sha256 there; unpacked beside it into the directory the
   archive names (`BUILD-INFO` stays there and marks it unpacked); a host that
   also runs the root daemon of p-layer from the same archive keeps one copy
   and one unpack; `bin/page` copied to `/usr/local/bin/page` and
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

## The player role

`fundament.workstation.player` runs on the provider of a `player` binding in
phase `service`, on Debian, bound by `bind_player`. It installs the root
daemon and, beside it, the service process `player service serve`.
Its order of work is the tools' install document's (section 10):

1. Refuses inputs the service cannot run on (a host name outside the tools'
   rule, a broker address that is no `host:port`, a malformed CA or host key
   line, a `user_group` that is neither empty nor a group name). The release through `fundament.linux.release_archive`: a malformed
   one is refused before anything is installed; then copied or fetched to
   `/usr/local/lib/releases/<archive>`, the sha256 checked there, unpacked
   once, refused unless it holds `bin/player`, `BUILD-INFO` and the four
   units. On a host that also runs the broker from the same archive the
   second role finds it in place. Then a `player` built without the service
   is refused, read from `BUILD-INFO` (`binary: player (package p-layer,
   features: service)`), so no binary runs before it is checked.
2. `bin/player` to `/usr/local/bin/player` and
   `contrib/p-layer/p-layer.service` to `/etc/systemd/system/` unchanged, by
   content.
3. `/etc/p-layer.toml` (root, 0644) with `socket`, `sample_interval` and
   `user_group` (left out when empty, which the daemon reads alike), its keys
   checked against the release ([above](#which-commit-a-release-names)),
   written through `validate:` with `player check --config`:
   the file stands alone and root runs the check, so a refused file never
   replaces the old one. `user_group` is the group of the entitlement that
   brings `thread-scheduling` on the host (`entitlements.right_group`), by
   default `ent-rt-tuning`: its members, primary or supplementary, read from
   the account database at every act, may have the daemon change the
   scheduling of their own threads. Empty, or a group the host does not
   have, admits nobody; the group alone decides, root and the service
   account included. No key of the service process; `listen` is left out on
   purpose so no TCP listener opens. `change_socket_account` (`player-svc`)
   and `change_socket_group` (`player-change`) only where both exist on the
   host (`getent`): the daemon resolves them at start and refuses an unknown
   one, as `player check` does. Step 6 makes them and writes the file again.
4. No directory: the unit's `RuntimeDirectory=` makes `/run/p-layer`, and the
   daemon its view socket at mode 0666; the role states neither. The
   optional hardening drop-in is not installed.
5. The unit enabled; a daemon not running is started through the handlers.

A changed binary, unit or settings file notifies the daemon's chain: restart,
then `GET /api/host` on `/run/p-layer/p-layer.sock` (Host `localhost`, which
the daemon requires), retried until it answers 200; otherwise the host fails
with the unit's last journal lines. The journal line `serving on` comes before
the bind, so only the answer says the daemon serves. The persons the daemon
acts for have their accounts through `local_accounts` and `access`; the role
checks nothing about them.

Then the service, in the order of the install document's section 10, step 4:

6. `sudo` (Ansible's way to run a command as the account) and
   `openssh-client`; a host whose `/usr/bin/ssh-keygen` is not an executable
   file is refused (the service signs and setup certifies by that path). The
   group and account `player-svc`: system, no shell, no home; the system
   group `player-change` with `player-svc` as its member (appended). Then
   `/etc/p-layer.toml` again, now with the change socket's two keys, which
   notifies the daemon's chain: the daemon binds `/run/p-layer/change.sock`,
   root's, group `player-change`, 0660, and admits exactly `player-svc`'s uid.
   Every request on it is answered 404 `not_built` at `cdf9039`; the service
   process names no change socket in its settings.
7. The TLS stop, before anything of the service is written: the three bound
   paths exist as regular files, the key is owned by `player-svc` with no bit
   for group or others (0600), and `player-svc` can read all three (`test -r`
   as the account). One message names the three paths, what is needed, what
   it found per file, that the role never writes them, and ends "Place them,
   then converge this host again". Only metadata is read, never the key.
8. The host key: the public half of `/etc/ssh/ssh_host_ed25519_key` (the
   `.pub` beside it, never the key) is compared by type and blob with the
   committed half the binding states. On a difference the host is refused
   with both SHA256 fingerprints (`ssh-keygen -l -E sha256`), that the
   committed half must be the key the host presents, and that
   `fundament.linux.ssh_host_key` installs it earlier in the same converge (a
   `--tags` run that skips that role refuses here).
9. `/etc/player` and `/var/lib/player` (root, 0755); `/var/lib/player/used`
   as `player-svc`, 0700, only where it is absent (serve sets 0700 itself and
   cannot make it under a root-owned parent).
10. `/etc/player/site-ca.pub` (the approvals CA's line) and `/etc/player.json`,
    root 0644, with exactly the members of the tools' example: `host` (the
    model's host name), `service_key`, `used_dir`, `listen`
    (`0.0.0.0:<https port>`), `tls_cert`, `tls_key`, `max_waiting`, `broker`
    (`address` the broker host's DNS name and its https port, `server_name`
    that DNS name, `tls_root`, `site_ca`), `daemon_socket`, `host_key`, its
    keys checked against the release first. No `validate:`: check needs the
    key setup makes, and setup reads this file.
11. `player service setup --if-due --config /etc/player.json` as root: the
    key and a certificate of 30 days as `player@<host>` on the first run, a
    renewal at 10 or fewer days left; it reports a change unless it prints
    `Not due`. Then the key (0600) and its certificate (0644) are given to
    `player-svc`; setup makes both root's, and a renewal gives the
    certificate to the key's owner, so this holds afterwards.
12. `p-layer-agents.service`, `p-layer-agents-setup.service` and
    `p-layer-agents-setup.timer` from the release unchanged, by content; the
    timer enabled and started, the service's unit enabled. The two hardening
    drop-ins are not installed. A service not running is started through its
    chain.

The settings, the CA file, the binary, the service's unit and a new key
(the ownership task changes exactly then) notify the service's chain, in
order: `player service check` as `player-svc`; restart; `player service
status` as `player-svc` until exit 0, else the host fails with the tool's
lines (exit 3 names the first thing not ready). A renewal notifies nothing:
the service reads its certificate at every signature. Handlers run in file
order, so on a new binary the daemon restarts first; the service's unit is
`After=` the daemon's.

The converge forces handlers. A fresh guest's first converge installs and
starts the daemon (its chain runs although the play stops), makes the account
and the change socket's group, writes the settings again with the change
socket's keys and stops at the TLS files; the daemon's chain restarts it onto
both sockets, the service's chain is skipped, since no file of it was written.
The host then holds the release, the daemon running with its settings and the
change socket, `sudo`, `openssh-client`, the account and group `player-svc`,
the group `player-change`, and nothing of the service. A release whose
`BUILD-INFO` has no keys line (built before `cdf9039`) is refused by the
keys check before the first write of `/etc/p-layer.toml`.

A dry run on a fresh host announces the archive, the units, the account, the
service's files and the setup, and needs no binary; `validate:` does not run
in check mode. On a host stopped at the TLS files it announces the same and
stops again at the TLS check.

## Two converges

Each guest's TLS key must be owned by its service account (`page-svc`,
`player-svc`), which that guest's first converge makes; and the site file's
`hosts` holds the service guests with their host keys, which the guest's
converge installs from the slot. So the runs go in this order:

1. `fundament secret init site/ca/approvals` and
   `fundament secret init service/<broker>/signing-key`; commit both public
   halves (both bindings refuse their host without the CA's).
2. Make the service guest's host key (`fundament secret <site> init
   host/<h>/ssh-host-key`) and commit the half, before the node's run that
   creates the guest: a container guest is then born with its slot key
   (`bind_player` refuses the host without the half, and the node's run never
   makes it). No import.
3. The node's run that creates the guests.
4. State the one release on both bindings (built from `cdf9039` or later).
5. Converge the service guest. A container guest born in step 3 presents its
   half, and its first contact reads `half`: no refusal, no `--rekey`. A
   guest that already exists with its own key (created before its half was
   committed) is refused by the probe at this first contact: check its
   fingerprint on the console, add `--rekey <h>`, and the run installs the
   slot key. The converge installs and starts the root daemon, makes
   the group and account `player-svc` and the group `player-change`, restarts
   the daemon onto its change socket, and stops at the TLS files, naming the
   three paths: the expected end of this run.
6. Converge the broker guest. It installs `sudo` and `openssh-client`, makes
   the group and account `page-svc`, and stops at the TLS files, naming the
   three paths. That is the expected end of this run: the host then holds
   the account, its group and the two packages, nothing else of the role.
7. Place the hand-made TLS files on the broker guest: the key owned by
   `page-svc`, 0600; the certificate and the root root-owned, 0644
   ([../converge/index.md#fundament-cp](../converge/index.md#fundament-cp)):
   ```
   fundament ssh SITE <broker> -- install -d -m 0755 /etc/page/tls
   fundament cp SITE host.key <broker>:/etc/page/tls/host.key --owner page-svc:page-svc --mode 0600
   fundament cp SITE host.pem <broker>:/etc/page/tls/host.pem --mode 0644
   fundament cp SITE ca.pem <broker>:/etc/page/tls/ca.pem --mode 0644
   ```
8. Converge the broker guest again: it writes `site.json` with the service
   guest and starts.
9. Place the hand-made TLS files on the service guest under `/etc/player/tls`:
   `host.key` owned by `player-svc`, 0600; `host.pem` (naming the guest's DNS
   name, the one a person's machine dials) and `ca.pem` (the same root as the
   broker's) root-owned, 0644:
   ```
   fundament ssh SITE <service> -- install -d -m 0755 /etc/player/tls
   fundament cp SITE host.key <service>:/etc/player/tls/host.key --owner player-svc:player-svc --mode 0600
   fundament cp SITE host.pem <service>:/etc/player/tls/host.pem --mode 0644
   fundament cp SITE ca.pem <service>:/etc/player/tls/ca.pem --mode 0644
   ```
10. Converge the service guest again: it compares its live host key with the
    committed half, writes the service's files, runs setup, installs the
    units and starts the service.

The broker may also be converged first with an empty `hosts` list, and again
after the half is committed; the service does not reach the broker before a
call, so its readiness does not wait on the broker either. A service guest
whose live host key differs from the committed half stops before its files
are written, naming both fingerprints.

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
7. `/usr/local/bin/page --version`: `page 0.0.0 (built from <commit12>)`,
   the tools' commit the release was built from (`ccc563d` or later).

On the service guest, as root, after its second converge (step 10 above):

1. `systemctl status p-layer.service --no-pager`: `active (running)`.
2. `curl --unix-socket /run/p-layer/p-layer.sock http://localhost/api/host`:
   one JSON object with `schema_version` and `cpus`.
3. `ls -ld /run/p-layer /run/p-layer/p-layer.sock /run/p-layer/change.sock`:
   `drwxr-xr-x root root`, `srw-rw-rw- root root` and
   `srw-rw---- root player-change`.
4. `/usr/local/bin/player check; echo "exit $?"`: the line
   ``player check: `player serve` would start with /etc/p-layer.toml or the
   defaults``, the line `player check: the change socket
   /run/p-layer/change.sock would admit uid <uid of player-svc> only, group
   <gid of player-change> 0660`, the line `player check: not checked: ...`,
   and `exit 0`.
5. `systemctl status p-layer-agents.service --no-pager`: `active (running)`.
6. `sudo -u player-svc /usr/local/bin/player service status --config
   /etc/player.json; echo "exit $?"`: a line `player service status: ready:
   ...` and `exit 0`.
7. `ssh-keygen -L -f /etc/player/service-key-cert.pub`: `Type:
   ssh-ed25519-cert-v01@openssh.com user certificate`, `Principals:` with
   exactly `player@<host>` (the model's host name), `Critical Options:
   (none)`, `Extensions: (none)`, a validity of 30 days.
8. `ls -l /etc/player/service-key /etc/player/service-key-cert.pub
   /etc/player/tls/host.key`: the key `-rw------- player-svc player-svc`, the
   certificate `-rw-r--r-- player-svc player-svc`, the TLS key
   `-rw------- player-svc`.
9. `ssh-keygen -l -f /etc/ssh/ssh_host_ed25519_key.pub` and the same on the
   committed `public/host/<host>/ssh-host-key.pub` in the site: one
   fingerprint.
10. `systemctl list-timers p-layer-agents-setup.timer --no-pager`: the timer
    listed with its next run within a day.
11. A second `fundament converge --limit <service guest> --no-hubs` from the
    same commit: the role reports no change and no handler runs.
12. `/usr/local/bin/player --version`: `player 0.0.0 (built from
    <commit12>)`, the tools' commit the release was built from (`cdf9039` or
    later); `grep '^binary: player' /usr/local/lib/releases/<archive less
    .tar.gz>/BUILD-INFO` shows `features: service`.
