# Approvals

*Explanation.*

What the model says about the approval tools: the broker `page`, the services
that offer actions to agents (`player`, beside the root daemon `p-layer`, and
the command service `porter`), the approvals CA, the two files the broker
reads, and how a person's machine is set up. Queries and checks are `approvals.py`; the
person's field is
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
| `directory_max_age_seconds` | int, 259200 (three days) | on a site with a directory, the age past which the broker refuses [directory.json](#on-a-site-with-a-directory), from 60 to 31536000; not read on a local site |
| `release` | record, required, `role_only` | the archive: exactly one of `path` (on the controller) and `url` (https), and its `sha256` |
| `client_release` | record, empty | the release of `pledge` the site has pinned for its persons' machines: `tag`, the tag the source was built from, the one `pledge --version` names (`0.0.0 (release <tag>, built from <commit12>)`), such as `release-2026-11-30`: a letter or digit, then letters, digits, `.`, `_` or `-`, at most 64; never the name of the page the package is published under. `sha256`, the digest of what a person installs (today the darwin archive of that release), which the person compares by hand; `pledge` compares the tag only. `url`, where a person gets that file (https, optional, for the user guide alone). `reads_key_exchange` (default false): the release reads the bundle's `vpn.key_exchange`; a pledge that does not read a member refuses the whole bundle, so the member is written only where this is true ([findings.md](findings.md#finding-key-exchange-release)). `reads_tls_crl` (default false): the release reads the broker's list of revoked host certificates; the broker's setting `tls_crl` is written only where this is true ([findings.md](findings.md#finding-tls-crl-release)). Left out, nobody is invited |

Who administers it holds the entitlement `approval-broker-admin` the type contributes
([groups.md#entitlements](groups.md#entitlements)): the group `ent-approval-broker-admin`, or the
one the site maps it to. The broker reads it on its host, as one group: on a directory site no role
can [hold](groups.md#what-a-role-holds) it, nor `thread-scheduling-use`'s group.

Its TLS is the host's from the site CA ([below](#tls-from-the-site-ca)). The offboarding blocks
a leaver at it
([../operate/offboard-person.md#the-approval-broker](../operate/offboard-person.md#the-approval-broker)).

## A service for agents

A type flagged `agents: true` offers actions to agents. Its name is the
service's name on the wire (`<name>@<host>` in a call), so it matches
`[a-z][a-z0-9-]*`, checked when the catalogue loads, and a host provides at
most one service of each such type. The product has two: `player` here and
[`porter`](#porter-commands-of-a-host). `player` has the units
`p-layer.service` (the root daemon), `p-layer-agents.service` (the service
process) and `p-layer-agents-setup.timer` (its certificate's renewal),
endpoint `https` on 8444. Parameters:

| Param | Type | Meaning |
|---|---|---|
| `groups` | list, required | identity groups whose agents use it, never defaulted |
| `max_waiting` | int, 16 | calls rated, waiting or performed at once, the tool's default |
| `release` | record, required, `role_only` | as above |

The service's key, its used-identifier directory, the daemon's socket and
the host key it is certified with are the tool's defaults, not parameters.
Who may have the root daemon change the scheduling of their own threads is
no parameter either: the type contributes the entitlement `thread-scheduling-use`
(group `ent-thread-scheduling-use`, the right `thread-scheduling`), and the site states
its members, and on a local site the group's gid
([groups.md#entitlements](groups.md#entitlements)).

### porter: commands of a host

`porter` offers compiled catalogues of a host's commands, each run under its
catalogue's account, for one person: units `porter.service` and
`porter-setup.timer` (its certificate's renewal), endpoint `https` on 8445.
Its contract is the tools' `crates/p-orter/SPEC.md`. Parameters:

| Param | Type | Meaning |
|---|---|---|
| `groups` | list, required | as above |
| `person` | str, required | the one person of `persons.yml` it performs for; a call by another person's agent is refused by the service |
| `mail` | record, required | the catalogue `mail`, the mailbox of a Gas City: `account`, the local account that owns the city, never root; `home`, its home; `city`, the city's directory; `gc`, the path of gc (`/usr/local/bin/gc`). The one catalogue there is |
| `max_waiting` | int, 16 | as above |
| `release` | record, required, `role_only` | as above |

The site brings the city: the account's rows, gc at the stated path, what gc
runs (found in gc's directory, `/usr/local/bin`, `/usr/bin` or `/bin`, since
porter hands it no other environment than `HOME`, that `PATH` and gc's
switch for usage metrics) and the city's directory. The product installs none
of them and checks only the account and its home.

What a site states, beside the [broker](#the-broker) and the person's
[approval keys](people.md#approval-keys):

```yaml
# services.yml
citymail:
  type: porter
  provided_by: {host: city1}
  params:
    groups: [team]
    person: ada
    mail: {account: city, home: /srv/city, city: /srv/city/workspace}
    release: {url: "https://releases.example.org/tools.tar.gz", sha256: "<64 hex>"}

# policy.yml, under flows
agents-porter: {from: {segment: office}, to: {service: citymail}, action: allow}
```

- `city1` is a Debian host of the site with a DNS name, and its host key's
  public half is committed ([the order of runs](#the-order-of-runs)).
- The flow opens the service's port from wherever the person's agents run. The outbound TLS
  from the host to the broker (`approvals` here) is the derived flow `approval-city1-citymail`
  ([policy.md#the-kinds](policy.md#the-kinds)): a service for agents declares none, and the
  broker's host admits it.
- On a local site, `city` is an account of `identity.yml` with that home, in a
  group that `access` gives one of `city1`'s classes
  ([people.md#local-users](people.md#local-users)), and every person the
  service admits has an account there too, `ada` among them
  ([Checks](#checks)).

## TLS from the site CA

The broker and the services for agents listen with the host's TLS pair from the site CA, which every site has
([../adr/every-site-has-its-own-ca.md](../adr/every-site-has-its-own-ca.md)). Their provider
holds the certificate `fundament.linux.host_tls` makes for its DNS name, the name a person's
machine and a service dial (`bind_host_tls`; a provider without a DNS name is refused it,
[../linux.md#host_tls](../linux.md#host_tls)). The key, `/etc/fundament/tls/host.key`, stays
root's. A drop-in `tls.conf` of the listening unit (`page.service`, `p-layer-agents.service`,
`porter.service`)
hands it over with systemd's `LoadCredential=tls.key:/etc/fundament/tls/host.key`: at each start
systemd, as root, copies it into the unit's credentials directory for the unit's user alone, and
the settings name that copy, `/run/credentials/<unit>/tls.key`, as `tls_key`. The certificate,
`/etc/fundament/tls/host.pem`, and the root a service verifies the broker by,
`/etc/fundament/tls/ca.pem` (`broker.tls_root`), are read in place. That the copy passes the
tools' secret rule (a regular file owned by the account or root, no bit for group or others) is
hand check [H10](#hand-check-h10).

The copy is made only at the unit's start, so a new pair needs a restart; a renewed certificate
for the same key reaches the service by that restart too. Who restarts:

- The unit's own role, never `host_tls`. The role compares the time of the unit's
  copy of the key, which is the unit's start, with the files the unit reads (`host.key` and
  `host.pem`; the service's role `ca.pem` too). Where one is newer it notifies its handler
  chain: the tool's `check` first, then one restart. A check that fails leaves the unit on what
  it read at its last start and fails the run; the next converge finds the pair still newer and
  checks again.

A file of the pair dated ahead of the host's clock restarts the unit at every converge until the
clock passes it.

A unit's credentials exist only while it runs, so the check before a restart runs the tool's
`check` in a transient unit given the same credential (`systemd-run`, `page-check.service` or
`player-check.service`, `porter-check.service`, as the account), on settings that differ from
the unit's only in the key's path (`/etc/page/check.json`, `/etc/player/check.json`,
`/etc/porter/check.json`). The hand-made TLS files of
earlier releases (`/etc/page/tls`, `/etc/player/tls`) are no longer read.

## Before the archive exists

A site may bind any of these types without `release` (`role_only`: the model reads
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
start. It has no change the socket carries out; from `0904641` on the daemon
serves `POST /act` on it and answers every other path with `not_built`. The
`player` role refuses an archive whose `BUILD-INFO` does not list `player` with
the feature `service`, or that lacks the service's units. The archive's
`BUILD-INFO` and the binaries' `page --version` and `player --version`
(`... (built from <commit12>)`) show that commit. The roles decide by the archive's sha256 alone, so the operator checks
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

A release that carries `porter` is built from the tools' commit `6d62937` or
later with `porter` named to their `ci/package`, which leaves it out of its
default set for Linux; such an archive serves the broker and `player` too
where it was built with them. porter's `BUILD-INFO` states no keys, so the
`porter` role cannot tell an older archive's settings apart: `porter check` in
the handler chain is the refusal.

### The public half of the host key

From the tools' commit `8e88a2d` on, each service's daily `setup --if-due` reads the host key
by its public half, `<host key>.pub` beside the key, and the renewal timer's unit fails without
it. `fundament.linux.ssh_host_key` lays that file (root, 0644, the committed half) and the
`player` and `porter` roles compare it with the committed half before the service is written;
the broker runs no `setup` and has no host key of its own to certify with.

### The floor for a site that pins pledge or lists its services

A site that states `client_release`, or whose services for agents enter themselves in the
broker's list (`url` and `host_cert` in `/etc/player.json`, [below](#the-player-role)), runs a
release built from the tools' commit `06cd3b1` or later (the first site's release is cut at
`8a674dd`, which changes nothing the roles write). Before it, both readers refuse every member
they do not know: at `cdf9039`, the floor above, and at `d387f0b` alike, `page.json` with
`client_release` and `player.json` with `url` or `host_cert` do not load (`unknown field`). What
each role does about it:

- `player`: the archive states its keys (`keys: player /etc/player.json ...`), so the role tells
  by name before it writes. A release whose line lacks `url` and `host_cert` is refused before
  `/etc/player.json` is written, naming the two keys and `06cd3b1`.
- `approval_broker`: `page` states no keys, and an archive's name, its `BUILD-INFO` and
  `page --version` name a commit, not an order, so the role cannot tell an older archive from a
  newer one. The tools' own check is the refusal: `page check` in the handler chain fails on the
  unknown field `client_release` before the restart, and the broker keeps running on what it
  read at its last start. `/etc/page.json` is written by then, so a later start of the unit (a
  reboot) fails too: state a release at `06cd3b1` or later, or take `client_release` out, and
  converge again.

The roll-out order, as the tools' install document (section 2) has it:

1. Every person's `pledge` is at `06cd3b1` or later. An older one ends its connection at a
   standing that names a pinned release and at a service's entry, again at every sign-in.
2. The broker runs that release before a service enters itself; an older broker answers the
   entry with `malformed-line`, a line in the service's journal and nothing else.
3. Only then is `client_release` stated and do the services converge with their entries: the
   last step of a cutover, after the persons.

With entries, the keys in `hosts` of a person's `config.json` must be the hosts' current ones,
or that host's requests are refused and `pledge status` shows it; so a replaced host or a
rotated host key is something a person sees. Going back to an older `pledge` after it has seen a
pin is a hand step on the person's machine, in the tools' install document, section 2 ("The
person's Mac").

## The slots

While a broker is bound its type derives two slots, and each person one
(the third):

- `site/ca/approvals`, the approvals CA: an Ed25519 key from the `ssh-key`
  generator, `pinned` (services and persons' machines trust its public half,
  so a replace in one step is refused). It derives from the binding and is no
  part of the site CA; no host's scope holds it; `fundament.core.site_ca_sign`
  kind `ssh_user` signs with it in the controller. Its public half
  `public/site/ca/approvals.pub` is a bare key line, read at load into
  `Site.approval_ca_public`.
- `service/<broker>/signing-key`, the broker's own key, Ed25519, in the
  broker's host scope; its public half, read into `Site.broker_key_public`,
  is what the CA certifies under `broker`.
- `person/<login>/setup-code` (`slots.yml`, gate `mint`, not required): while
  the person has an open invitation, its one-time code and what it was made
  for, a `record` of `code`, `site`, `person`, `invite`, `bundle` (the hash of
  the bundle's document), `expires`, and `vpn` and `backup` (whether the bundle had them). `fundament person` alone writes and
  deletes it. No gate asks for it and no host's scope holds it, whatever a
  site role declares.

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
into the slot instead (`fundament secret put host/<h>/ssh-host-key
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
hosted site the file comes from the directory ([below](#on-a-site-with-a-directory)).

How the time reaches the binding: the runner reads the committer time of the
commit its boundary pinned (`boundary.commit_time`, UTC to the second) and
writes it as `as_of` into the run's inventory source; the inventory plugin
loads the site with it, `load_site(site_dir, as_of=...)`, and it is
`Site.as_of`. Outside a converge it is `None` and the binding gives the role
an empty map and no time, which the role refuses: no stand-in time is ever written.

### On a site with a directory

On a directory (FreeIPA) or hosted-ldap site the role writes no `directory.json`. The kit
program `fundament-approval-directory` on the broker's host writes it, with the `source`
`freeipa` or `hosted-ldap`, `as_of` the time the run began to ask, and the same `v`, `active`
and `members`; the members of a role that [holds](groups.md#what-a-role-holds) a named group count
as its members. It is a job of the model, `approval-directory`, which the model adds on the
broker's host: a run every 300 s, its outcome in `fundament_job_last_run` and
`fundament_job_last_success`, its unit among the monitored ones; a declared job of that name
does not load. The running broker takes a changed file within a minute, without a restart, and
refuses it once it is older than `directory_max_age_seconds`, which the role states in the
broker's settings: then nobody gets a standing or a clearance (`page status`:
`directory-stale`, exit 5). Stopping someone at once is `page block`
([../operate/offboard-person.md#the-approval-broker](../operate/offboard-person.md#the-approval-broker)).

**Watched** by the monitoring's general means. The sync is a job, so the `jobs` rule pack
alerts a run that fails or stops. The age the broker sees is the `approval-broker` type's: on
the broker's host the collector `approval-directory` (`fundament-approval-directory-age`, fast
tier) reads the line `directory age seconds:` of `page status` and publishes
`fundament_approval_directory_as_of_seconds` and, where the broker states a limit,
`fundament_approval_directory_max_age_seconds`. The rule pack `approval-directory`:

| Alert (warning) | When |
|---|---|
| `ApprovalDirectoryOld` | the file has been older than 600 s, twice the sync's interval, for 5 minutes. With the default limit that is days before the broker refuses it; a `directory_max_age_seconds` under 900 can pass before the warning |
| `ApprovalDirectoryAgeMissing` | on a directory site, the broker's host is scraped and has published no limit for an hour: no answer from `page status`, no file held, or no collector |

A local site's file ages from the pinned commit and its broker states no limit: no alert.

**The release.** `directory_max_age_seconds` and the reread of a changed file need the
approval tools' commit `e65dd17` or later. An older release refuses the setting: `page check`
fails in the handler chain before the restart.

The sync asks for the persons of the site file and the groups its services name, nothing else:

| | `freeipa` | `hosted-ldap` |
|---|---|---|
| bound as | the host's own principal `host/<realm name>@<REALM>`, a ticket from `/etc/krb5.keytab`, GSSAPI over LDAPS, the server verified by `/etc/ipa/ca.crt` | the host's LDAP client certificate and key, the files `ldap_client` writes; the server verified by the system's CA bundle |
| asked | the realm's directory servers; users under `cn=users,cn=accounts`, groups under `cn=groups,cn=accounts` of the realm domain's DN | the provider's `uri`, `users` and `groups` |
| `active` | found, and not locked (`nsAccountLock`); an expiry date or a password lockout is not read | found as a member of at least one of the groups; no suspended state is read ([../adr/hosted-directory-access-ends-by-membership-and-key.md](../adr/hosted-directory-access-ends-by-membership-and-key.md)) |
| `members` | per group, the active persons whose `memberOf` names it, nested membership included | per group, the active persons whose `memberOf` names it |

The broker's host is a realm member on a directory site (a class that joins the realm,
`directory-client`); one that is not is a finding and does not converge. Realm members reach
the directory's `ldaps` by the derived `directory` flows. On a hosted site the host is a managed
one, whose LDAP client in the provider's console needs "read user information" and "read group
information", and it reaches the provider as `ldap_client` does.

**Nothing changes** unless every question was answered whole. A directory that does not answer,
an answer cut short by a size or time limit, a reference to another server, text that is no
LDIF, two entries for one name, or a group of the site file the search does not find (renamed,
deleted or unreadable) leave the standing file and fail the run; the journal of
`approval-directory.service` says which. A group found without members is an empty list. A
person the search does not find is not active.

The role installs `ldap-utils` (freeipa also `krb5-user` and
`libsasl2-modules-gssapi-mit`), links the program, writes
`/etc/fundament/approval-directory.json` (names and paths, no secret) and, where the program's
link or those settings changed or no `directory.json` is there, runs the sync once before the
broker starts, so a reader the directory refuses fails the converge. The timer is
`monitored_job`'s, later in the same converge.

<a id="hand-check-directory"></a>
### Hand check: a leaver leaves directory.json

The tests meet a stand-in for `ldapsearch`, no directory: not shown are the bind of either
identity, what it may read, and the form of a real answer. The operator runs this once per
backend a site has, **before anyone relies on it**, with a throwaway person who holds approval
keys and is in one of the groups, after the broker's host has converged. Record the property
`approval_directory_drops_a_leaver`, the date, the site commit and the product commit, the
backend and each result. Valid for that commit only.

1. On the broker's host: `sudo systemctl start approval-directory.service; echo "exit $?"`:
   `exit 0`. `sudo cat /etc/page/directory.json`: `source` the backend's, the throwaway in
   `active` and in `members` of its group.
2. `sudo page status`: `directory: source <freeipa or hosted-ldap>, as of <now>`, and
   `directory age seconds:` with `directory_max_age_seconds: 259200` or the site's value.
   Then `sudo systemctl start node-exporter-collectors@fast.service;
   grep ^fundament /var/lib/node_exporter/textfile/approval-directory.prom` (the kit's textfile
   directory, here its default): `..._as_of_seconds`, the Unix time of that `as of`, and
   `..._max_age_seconds` with the same limit.
3. Take the person out of the directory's access. **freeipa:** on the directory server,
   `kinit admin`, then `ipa user-disable <throwaway>`. **hosted-ldap:** at the provider, remove
   the throwaway from every group the broker's services name (a suspension alone is not read).
4. On the broker's host: `sudo systemctl start approval-directory.service; echo "exit $?"`:
   `exit 0`, and `sudo cat /etc/page/directory.json`: the throwaway is in neither `active` nor
   any list of `members`. A name still there fails the check: on freeipa the host's principal
   may not read `nsAccountLock`, on a hosted directory a removed membership may take longer to
   show (record how long, with the timer left running).
5. Give the access back (`ipa user-enable <throwaway>`, or the memberships at the provider),
   run step 4's start again: the name is back.

## A person's machine

<!-- docs-lint: ignore doc/approval-formats.md -- a path in the approval tools' repository, not in this one -->

A person's four approval keys are made on their machine by `pledge` and stay
there. One invitation carries the site's anchors to the machine and the public
halves back: a bundle, a one-time code by another channel, an enrolment
request. Their forms are the approval tools' document `doc/approval-formats.md`
(sections 2 and 10 to 12, and 14 for the VPN certificate), checked against their commit
`06cd3b1` (and `8a674dd`, the first site's release, which changes none of them) and, for the
`vpn` member, `vpn_request` and the VPN certificate's document, `b2a3ce4`, and for the `backup`
member their accepted record `a-mac-gets-its-backup-target-from-the-site-bundle`; the code is
`fundament_cli.enrolment`. Both commands are the operator's: an agent session
(`CLAUDECODE=1`) is refused before the site loads and before the store opens.

`fundament person invite [--site DIR] LOGIN [--days N] [--out DIR]`:

- refuses a stdout that is no terminal, a login that is no enabled person of
  `persons.yml` or that the tools refuse as a name, and a site that has no
  bundle yet (`setup_members`: no broker, no DNS name of its host, no
  `client_release`, a missing public half, two anchors that are one key);
- makes a code of 80 random bits from the system's random source and stores it
  with what it is for in `person/<login>/setup-code`. An invitation made before
  is void from then on;
- writes the bundle `<login>-<site>.pledge` into `DIR` (the working directory):
  the site, the person, the invitation's id, `expires` (`N` days, 1 to 30, 7 by
  default), the broker's address and name, the site CA's certificate, the
  approvals CA's line, the site's own SSH CA as one line,
  the pinned release's tag and digest, and where the site has persons' VPN certificates a `vpn`
  member: the server's name and the identity it authenticates as, the VPN CA's certificate, the
  domain of the segments' identities and the online signer's URL
  ([../network.md](../network.md#a-persons-vpn-certificate-at-enrolment)), and for a person whose
  row has `mac_backup` a `backup` member: where their Mac backs up (`host`, `port`, `user`,
  `path`), the provider's host key as one line, and the two freshness limits
  ([storage.md#a-persons-mac-backup](storage.md#a-persons-mac-backup)). The member is refused
  where `host_key` is the key of one of the bundle's anchors, and left out, never `null`, for
  every other person. It holds no secret and no key of the person; its tag under the code is
  what makes it good. A `pledge` that does not read `backup` refuses the whole bundle (an
  unknown member), and `enrol` refuses the request of one that does not send `backup_key` back.
  fundament cannot tell either of the pinned release, so it writes the
  member and refuses nothing here: the invite names the pinned tag and both needs,
  `fundament check` lists the same
  ([findings.md#finding-mac-backup-release](findings.md#finding-mac-backup-release)), and the
  invitation's record (`person/<login>/setup-code`) says whether the bundle had `vpn` and
  `backup`. An invitation made before the record had `backup` is refused by `enrol`: invite the
  person again;
- shows the code, as the last line and on stdout alone. Shown again, while it is
  open: `fundament secret get person/<login>/setup-code --print`.

Whoever holds bundle and code can enrol keys of their own as the person, so the
two travel by different ways.

`fundament person enrol [--site DIR] FILE [--out DIR] [--in-person]` takes the file
`<login>-<site>.enrolment` the machine sends back. It comes from outside: a
regular file of at most 16 KiB, no link followed, strict JSON (no member twice,
none unknown), and a refusal never repeats a value of it. In this order:

1. The tag, in constant time, against the open invitations of the site. Nothing
   of the document is read before one verifies.
2. The document: its form, and four different keys. A `backup_key`, the public half of the
   bound key a Mac made for its backup, is one `ecdsa-sha2-nistp256 <base64>` line, none of the
   four keys and not the key of `vpn_request`. The tag and the signature cover it as the rest of
   the document.
3. Its signature by the connection key in it (`ssh-keygen -Y verify`, the plain
   key, so a signature that carries a certificate is refused).
4. `site`, `person`, `invite` and `bundle` are those the code was made for.
5. `expires` is ahead, by the controller's clock.
6. The person is in `persons.yml` and enabled.
7. `backup_key` is there exactly when the bundle had `backup` and the person's row states
   `mac_backup`; a `mac_backup.key` the row states is the same key
   ([A Mac's backup key](#a-macs-backup-key)).
8. Where the request has a `vpn_request` (exactly when the bundle had a `vpn`): the holder of the
   memberships is asked, the signer signs, the answer is checked, and `<login>-<site>.vpn` is
   written into `--out` (the working directory). A person no segment admits gets no file; no
   answer or a failed signature refuses the run, keeps the code and writes nothing
   ([../network.md](../network.md#a-persons-vpn-certificate-at-enrolment)).
9. The four rows of `approval_keys` are written, a `backup_key` as `mac_backup.key` of
   the same row, comments and order kept, and
   `fundament check` runs. A site that does not load with them (a key the site
   holds already) gets the file back as it was, and the code is kept. Findings
   do not stop it.
10. The code is deleted, so a second request finds none.

A refusal changes nothing. `--in-person` writes today as `verified_on` beside
each of the four keys, the date it was compared with its owner. Without it a key
line that is the one the row holds keeps its `verified_on`, and a changed one
loses it. The lines compare exactly: the tools write a key one way only,
`<type> <base64>`. A repeated enrolment (after a full expiry the machine names
the same four keys) where no key and no date changes writes nothing:
`persons.yml` stays byte for byte, no check runs, and the last line says that
nothing changed and that the broker's converge is still what makes new
certificates. The command prints the four fingerprints to compare, and a fifth,
`mac_backup.key`, for a request with `backup_key`, in every case, and never commits.

### A Mac's backup key

`enrol` is the one way a Mac's backup key enters the model: it writes `backup_key` into a
`mac_backup` that states no `key`, under the checks above, and nobody types or sends a key line.
The key has the assurance of the four: it comes from whoever holds bundle and code, and
`--in-person` is the comparison of its fingerprint with what the person's machine shows. No date
is recorded for it, and nothing the site can check says the key is in the Mac's key hardware. As
an approval key is no other key of the site, a site where one is also a `mac_backup.key` does not
load. What is refused, each changing nothing and keeping the code:

| Case | `person enrol` says |
|---|---|
| the bundle had `backup`, the request has no `backup_key`: a `pledge` that does not send it | `the request has no backup_key, and the bundle it answers has a backup member` |
| the request has a `backup_key`, the bundle had no `backup` | `the request has a backup_key, and the bundle it answers has no backup member` |
| the row states `mac_backup` since the invitation was made | `<login>'s row states mac_backup, and the request has no backup_key` |
| the row no longer states `mac_backup` | `the request has a backup_key, and <login>'s row states no mac_backup` |
| the row's `key` is another key (compared as keys, not as lines) | `<login>'s mac_backup.key (<its fingerprint>) is another key than the request's backup_key, and is not replaced` |

A new Mac, another backup account and another host key of the provider each make a new bound key.
The operator then takes `key` out of the row (`mac_backup: {}`), runs `enrol` with the same file
again and replaces the line in the account at the provider. A `key` that is the request's stays as
it is spelled.

Then the operator commits `persons.yml` and converges the broker
(`--limit <broker host> --no-hubs`): the approvals CA certifies `confirmed` and
`automatic` (the broker's role, step 7), and all four reach the site file.

What an agent reaches a service by is `agent_url`: `https://<the provider's DNS
name>:<its https port>/mcp`, the path part of the URL, since the agent's client
posts to it as given and the service answers only there. The user guide names
it, and the service sends it in its entry in the broker's list (`url` in
`/etc/player.json`, [below](#the-player-role)), from which `pledge` learns of
the service. The broker's settings carry the pin (`client_release`: the tag and
the digest as `sha256:<hex>`, the bundle's two values, no url), and the broker
names it to every `pledge`, which tells its person when its own tag is another.
Both need the floor
[above](#the-floor-for-a-site-that-pins-pledge-or-lists-its-services).

## Names

A person's name is the login in both files and in the certificates. The
login grammar is the tools' rule for a person's name
(`[a-z_][a-z0-9_-]{0,31}`), so no login is narrowed further. The tools refuse
`broker` and `hosts` as a person's name: a person with `approval_keys` under
either login is refused on a site that binds a broker or a service for agents.
The tools' service accounts `page-svc`, `player-svc` and `porter-svc` are product
accounts no person takes (`catalogue/system-accounts.yml`).

## Checks

On a site that binds a broker or a service for agents, refused at load:

- two brokers, or a broker without exactly one provider host;
- a service for agents with no broker on the site, an empty `groups`, or a
  group that is no identity group; a broker that states `administrators_group`, which
  `approval-broker-admin` replaced;
- two services of one `agents` type on one host, or such a service on a host
  the product does not converge;
- a `porter` whose `person` is no row of `persons.yml`, or that leaves out
  `person` or `mail`;
- a `release` with both or neither of `path` and `url`, a `path` that is no
  canonical absolute path, a `sha256` that is not 64 lowercase hex digits;
- a `client_release` with a part stated and a `tag` outside its grammar or a
  `sha256` that is not 64 lowercase hex digits;
- a `directory_max_age_seconds` outside 60 to 31536000; a job of `jobs.yml`
  named `approval-directory` on a site with a directory and a broker;
- on a local site: a person a service for agents admits (enabled, with
  approval keys, in one of its groups) without an account on each of its
  hosts (`local_users`); a `porter` whose `mail.account` is no local user of
  its host.
- an effect of `thread-scheduling-use` on a provider where the role does not run (a
  provider not on Debian), or a second entitlement bringing
  `thread-scheduling` to it ([groups.md#entitlements](groups.md#entitlements)).

On a directory or hosted site the memberships are the directory's: the model
cannot say who of a group or which account is on a host, and checks none of
these. The `porter` role refuses its host where `mail.account` is missing or
has another home, and where it is root.

## Findings

A broker that would admit nobody (`approvals.approvals_serve_nobody`,
[findings.md#finding-approvals-serve-nobody](findings.md#finding-approvals-serve-nobody)):
no enabled person in `persons.yml` holds approval keys; no service for agents is
bound, so nothing asks the broker; on a local site, a service for agents none of
whose groups holds an enabled person with approval keys, one line per service.
A `porter` whose `person` is disabled or holds no approval keys, or, on a local
site, is in none of the service's groups, performs for nobody: one line per
such service. On a directory site the memberships are the directory's, so what
the groups hold is not checked. A site without a broker gets none of these,
persons with keys or not.

A provider of a binding without `release` ([above](#before-the-archive-exists)).
A host that runs a service for agents and whose host key's public half the
store has not written is left out of the site file, and the load says so,
naming `fundament secret init host/<h>/ssh-host-key` and the commit.
`bind_player` refuses
the service's input with the same line, so the host is refused its converge
and the load shows it once. The binding also refuses the host while
`public/site/ca/approvals.pub` is missing, and while the broker's host has no
DNS name. On a local site, a provider where no local user is in the group of
`thread-scheduling-use` is a finding: the right admits nobody there. So is a broker's host
where none is in the group of `approval-broker-admin`; the broker is then given no
administrators' group, since the host has none.
On a directory site, a broker's host that is no realm member (or has no realm name) is refused
the broker's input `approval_broker_directory_sync`; on a site with a directory, so is one the
product does not converge ([above](#on-a-site-with-a-directory)).

## Queries

`approval_broker(site)` the broker's binding; `agent_services(site)` per
type and host the binding and its groups; `approval_groups(site)` the groups
of the site file; `approval_hosts(site)` the hosts with their keys;
`approval_signers(site)` what the CA certifies per person;
`broker_endpoint(site)` the DNS name and port the broker is dialled at;
`agent_url(site, agent)` the URL an agent reaches a service by;
`client_release(site)` the pinned release of `pledge`; `setup_members(site)`
what a site bundle says of the site, or every reason there is none yet;
`approval_directory(site, as_of)` a local site's `directory.json`,
`approval_reader(site)` what the sync asks a directory for, `approval_jobs(site)`
the sync's job.

## The broker's role

`fundament.identity.approval_broker` runs on the broker's provider in phase
`service`, on Debian, bound by `bind_approval_broker`. Its order of work is
the tools' install document's (section 9):

1. Refuses, before it makes anything: a release without exactly one of path
   and https url, a malformed sha256 or archive name; a `client_release` that is
   neither empty nor exactly a tag and a `sha256:<64 hex>`; a run without the site
   commit's time (outside a converge); a host whose clock is more than
   `approval_broker_clock_slack` (5) seconds behind it, since the broker
   would refuse a `directory.json` of that time and admit nobody.
2. Installs `sudo` (Ansible's way to run a command as the account; the
   baseline installs it only for a grant) and `openssh-client`, and refuses a
   host whose `/usr/bin/ssh-keygen` is not an executable file (the broker runs
   it by that path, never from PATH), makes the group and account
   `page-svc`.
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
5. The settings `/etc/page.json` (paths, the TLS pair as
   [above](#tls-from-the-site-ca), the listener from the `https` endpoint on
   `0.0.0.0`, `"log": "stderr"`, the limits, the administrators' group where
   set, `client_release` where the site pins `pledge`: `tag` and `sha256` as
   `sha256:<hex>`, no url; `tls_crl` only where `reads_tls_crl` is true; on a site with a
   directory `directory_max_age_seconds`), the
   check's `/etc/page/check.json`, `site.json`, `directory.json` (a local site)
   and `site-ca.pub`, all root 0644. Where `reads_tls_crl` is true the role also signs the site
   CA's list of revoked host certificates on the controller and installs it as
   `/etc/page/tls-crl.pem` before the settings, which name it; the broker rereads it within a minute.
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
8. `page.service.d/tls.conf` with `LoadCredential=`, and
   `page.service.d/administrators.conf` with `SupplementaryGroups=` where the
   binding gives an administrators' group, removed where it does not.
9. `page init` as `page-svc` where `register.json` is absent (it reads the
   settings, so it comes after them); the unit enabled; on a site with a directory the
   sync set up and, where due, run ([above](#on-a-site-with-a-directory)). A broker that
   is not running is started through the chain.

Every write of 3, 5, 6 and 8 notifies one handler chain, in order: `page
check` as `page-svc` in a transient unit given the TLS key
([above](#tls-from-the-site-ca)); restart; `page status` until it no longer exits 3 (no
broker answers); then exit 0 and the line `directory: source <model, freeipa or
hosted-ldap>, as of` are asserted, and a failure prints the tool's lines (5 no valid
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
   default `ent-thread-scheduling-use`: its members, primary or supplementary, read from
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
7. The host key: the public half of `/etc/ssh/ssh_host_ed25519_key` (the
   `.pub` beside it, never the key) is compared by type and blob with the
   committed half the binding states. On a difference the host is refused
   with both SHA256 fingerprints (`ssh-keygen -l -E sha256`), that the
   committed half must be the key the host presents, and that
   `fundament.linux.ssh_host_key` installs it earlier in the same converge (a
   `--tags` run that skips that role refuses here).
8. `/etc/player`, `/var/lib/player` and the drop-in directory of
   `p-layer-agents.service` (root, 0755); `/var/lib/player/used` as
   `player-svc`, 0700, only where it is absent (serve sets 0700 itself and
   cannot make it under a root-owned parent).
9. `/etc/player/site-ca.pub` (the approvals CA's line) and `/etc/player.json`,
   root 0644, with exactly the members of the tools' example: `host` (the
   model's host name), `service_key`, `used_dir`, `listen`
   (`0.0.0.0:<https port>`), `tls_cert`, `tls_key` (the TLS pair as
   [above](#tls-from-the-site-ca)), `max_waiting`, `broker` (`address` the
   broker host's DNS name and its https port, `server_name` that DNS name,
   `tls_root` the site root, `site_ca`), `daemon_socket`, `host_key`, and
   `url` and `host_cert`, both or neither, its keys checked against the release
   first. `url` is `agent_url`; `host_cert` is
   `/etc/ssh/ssh_host_ed25519_key-cert.pub`, the certificate of the host key
   that `fundament.linux.ssh_host_cert` has the site's SSH CA sign, with the
   model's host name as a principal (root, 0644). Both are written only where
   the host has a DNS name and that certificate is there, certifies the live
   key (`ssh-keygen -L` against `ssh-keygen -l`) and is valid now; otherwise a
   line says which of these fails, and the service enters itself nowhere: no
   person's `pledge` learns of it from the broker, so it is missing from what
   `pledge status` lists and from what an agent is given. A certificate the
   service's check refuses would fail the handlers before phase `harden`
   renews it, and the host would not converge again; so it is left out. On a
   host's first converge the certificate comes later in the same run (phase
   `harden`), and the next converge enters the service. Beside it the check's
   `/etc/player/check.json`, and the drop-in
   `p-layer-agents.service.d/tls.conf` with `LoadCredential=`. No `validate:`:
   check needs the key setup makes, and setup reads this file.
10. `player service setup --if-due --config /etc/player.json` as root: the
    key and a certificate of 30 days as `player@<host>` on the first run, a
    renewal at 10 or fewer days left; it reports a change unless it prints
    `Not due`. Then the key (0600) and its certificate (0644) are given to
    `player-svc`; setup makes both root's, and a renewal gives the
    certificate to the key's owner, so this holds afterwards.
11. `p-layer-agents.service`, `p-layer-agents-setup.service` and
    `p-layer-agents-setup.timer` from the release unchanged, by content; the
    timer enabled and started, the service's unit enabled. The two hardening
    drop-ins are not installed. A service not running is started through its
    chain.

The settings, the drop-in, the CA file, the binary, the service's unit and a
new key (the ownership task changes exactly then) notify the service's chain,
in order: `player service check` as `player-svc` in a transient unit given the
TLS key ([above](#tls-from-the-site-ca)); restart; `player service status` as
`player-svc` until exit 0, else the host fails with the tool's lines (exit 3
names the first thing not ready). A renewal of the service's certificate
notifies nothing: the service reads it at every signature. Handlers run in
file order, so on a new binary the daemon restarts first; the service's unit
is `After=` the daemon's.

The converge forces handlers. A run that stops at the host key has installed
and started the daemon (its chain runs although the play stops), made the
account and the change socket's group and written the settings again with the
change socket's keys; the service's chain is skipped, since no file of it was
written. A release whose `BUILD-INFO` has no keys line (built before
`cdf9039`) is refused by the keys check before the first write of
`/etc/p-layer.toml`.

A dry run on a fresh host announces the archive, the units, the account, the
service's files and the setup, and needs no binary; `validate:` does not run
in check mode.

## The porter role

`fundament.identity.porter` runs on the provider of a `porter` binding in phase
`service`, on Debian, bound by `bind_porter`. It follows the tools'
`crates/p-orter/SPEC.md` and the unit files of `contrib/p-orter`:

1. Refuses, before it installs anything: a malformed release; inputs the
   service cannot run on (a host name or `person` outside the tools' rules, a
   catalogue account that is root, a broker address that is no `host:port`, a
   malformed CA or host key line); a host without `mail.account` or where its
   home is not `mail.home`.
2. Installs `openssh-client` and refuses a live host key that is not the
   committed half (compared as for [`player`](#the-player-role), step 7). Then
   `sudo`, which the service reaches the catalogue's account by, and the group
   and account `porter-svc` (system, no shell, no home).
3. The release through `fundament.linux.release_archive`: `bin/porter` to
   `/usr/local/bin/porter` and `porter.service`, `porter-setup.service` and
   `porter-setup.timer` from `contrib/p-orter` unchanged.
4. `/etc/porter`, `/var/lib/porter` and the unit's drop-in directory;
   `/var/lib/porter/used` as `porter-svc`, 0700, only where it is absent.
5. `/etc/sudoers.d/porter` (root, 0440, checked by `visudo`), the one rule:
   `porter-svc ALL=(<mail.account>) NOPASSWD: /usr/local/bin/porter run mail *`.
6. `/etc/porter/site-ca.pub`, `/etc/porter.json` (root, 0644: the runner reads
   it under the catalogue's account too; no secret in it), the check's
   `/etc/porter/check.json` and the drop-in `porter.service.d/tls.conf`
   ([above](#tls-from-the-site-ca)). The members: `host`, `person`,
   `service_key`, `used_dir`, `listen` (`0.0.0.0:<https port>`), `tls_cert`,
   `tls_key`, `max_waiting`, `broker` as for `player`, `host_key`, `sudo`,
   `runner`, `catalogues.mail`, and `url` and `host_cert`, both or neither, on
   the same conditions as [`player`'s](#the-player-role) (step 9).
7. `porter --config /etc/porter.json setup --if-due` as root, then the key
   (0600) and its certificate (0644) given to `porter-svc`.
8. The renewal timer enabled and started, the service enabled. A service not
   running is started through the chain.

The settings, the drop-in, the CA file, the binary, the service's unit, a new
key and a newer TLS pair notify one chain: `porter check` as `porter-svc` in a
transient unit given the TLS key; restart; the process the restart started
holds the listener on its port and the unit is active, else the host fails with
the unit's last journal lines. The sudo rule notifies nothing: sudo reads it at
each call.

`porter check` runs neither sudo nor anything under the catalogue's account,
and does not bind the port or reach the broker: the
[hand check](#hand-check-porter) does. The unit must not set `NoNewPrivileges`,
nor anything that implies it: sudo would stop, and the role installs no
hardening drop-in.

A dry run on a fresh host announces the archive, the files and the setup, and
needs no binary.

## sudo's log holds a mail's text

porter reaches the city by `sudo ... porter run mail <verb> <parameter>...`, and
sudo logs the command line: the recipient, subject and body of every mail sent
or replied stand in the porter host's log under the account `porter-svc`, and
the process list shows them to every account of the host while the call runs.

The product does nothing about this log in either direction: it neither
suppresses sudo's lines nor holds them back from forwarding.

- The lines are in the host's journal, and in `/var/log/auth.log` where rsyslog
  writes one, for as long as the host keeps them. A backup or snapshot of the
  host's system disk carries them with it.
- **They leave the host where the site forwards logs**: on a site with a
  `syslog` service that receives by push on another host,
  `fundament.observability.syslog_client` sends them there, in both of its
  modes (`security`, the workstation class's, includes `authpriv` and `sudo`),
  over plain TCP. The sink archives what it receives
  (`retention.archive_days`, 90 by default,
  [observability.md](../observability.md)) and, where a log store is bound,
  ships it there under the store's retention.
- Without such a service, or where the porter host is the sink itself, no role
  sends them off the host.

No parameter excludes one host or sudo's lines from forwarding: where they are
forwarded, whoever reads the sink or the log store reads the mails sent through
porter.

## The order of runs

The site file's `hosts` holds the service guests with their host keys, which
the guest's converge installs from the slot; the TLS pairs come from the site
CA in each guest's own converge. So the runs go in this order:

1. The site CA's halves, `public/site/ca/x509.pub` and `ssh.pub`, are
   committed ([secrets.md#the-site-ca](secrets.md#the-site-ca)).
   `fundament secret init site/ca/approvals` and
   `fundament secret init service/<broker>/signing-key`; commit both public
   halves (both bindings refuse their host without the approvals CA's).
2. Make the service guest's host key (`fundament secret init
   host/<h>/ssh-host-key`) and commit the half, before the node's run that
   creates the guest: a container guest is then born with its slot key
   (`bind_player` refuses the host without the half, and the node's run never
   makes it). No import.
3. The node's run that creates the guests.
4. State the one release on both bindings (built from `cdf9039` or later;
   `06cd3b1` or later where the site pins `pledge` or its services enter
   themselves, [above](#the-floor-for-a-site-that-pins-pledge-or-lists-its-services)).
5. Converge the service guest. A container guest born in step 3 presents its
   half, and its first contact reads `half`: no refusal, no `--rekey`. A
   guest that already exists with its own key (created before its half was
   committed) is refused by the probe at this first contact: check its
   fingerprint on the console, add `--rekey <h>`, and the run installs the
   slot key. The converge makes the host's TLS pair (`host_tls`, phase
   `identity`), installs and starts the root daemon, writes the service's
   files, runs setup, installs the units and starts the service.
6. Converge the broker guest: its TLS pair, then the broker with `site.json`
   listing the service guest, started. On a site with a directory the guest
   resolves the group of `approval-broker-admin` before this run: the directory
   server's converge creates it, on a hosted directory the site makes it at the
   provider.
7. Once every person's `pledge` is at `06cd3b1` or later: state
   `client_release` and converge the broker guest, then converge the service
   guest again. Its host certificate, which phase `harden` of step 5 wrote, is
   in place now, so `/etc/player.json` gains `url` and `host_cert` and the
   service enters itself in the broker's list.

A `porter` host goes through the same steps as the service guest: the same
release floor [above](#which-commit-a-release-names), its host key's half
committed before its converge, the broker converged after it so that
`site.json` lists it, and a second converge of it to enter itself. A host that
already runs with a key of its own meets the probe as in step 5. The
catalogue's account and the city are in place before its converge.

The broker may also be converged first with an empty `hosts` list, and again
after the half is committed; the service does not reach the broker before a
call, so its readiness does not wait on the broker either. A service guest
whose live host key differs from the committed half stops before its files
are written, naming both fingerprints. Hand check [H10](#hand-check-h10)
follows the first converge of each guest.

## A hand check

Prepared for the operator, not run by any agent. It is valid for the one
commit it is run on; record property, date, commit, environment and result.
On the broker guest, as root, after the first converge of the broker:

1. `systemctl status page.service --no-pager`: `active (running)`.
2. `/usr/local/bin/page status; echo "exit $?"` (as an administrator, or as
   root): `exit 0`, a line `administrators: group <the group> (gid N)` where
   one is set, a line `directory: source model, as of <the pinned commit's
   time>` (a site with a directory: [its own check](#hand-check-directory)), the broker's
   certificate with its days left, and no line saying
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
   or `(release <tag>, built from <commit12>)` for a release, the tools' commit
   the release was built from (`cdf9039` or later; `06cd3b1` or later where the
   site pins `pledge` or its services enter themselves).
8. Where the site pins `pledge`: `grep -A3 client_release /etc/page.json`: the
   tag `pledge --version` names on the persons' machines and `sha256:` with the
   digest the user guide gives, no url.

On the service guest, as root, after its converge (step 5 of
[The order of runs](#the-order-of-runs)):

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
   ...` and `exit 0`; after step 7 of [the order of runs](#the-order-of-runs),
   a second line that the service is in the broker's list.
   `grep -E '"(url|host_cert)"' /etc/player.json`: both lines then, the URL
   the user guide names and `/etc/ssh/ssh_host_ed25519_key-cert.pub`, whose
   `ssh-keygen -L -f` shows `host certificate`, the model's host name among
   `Principals:` and a validity that includes now.
7. `ssh-keygen -L -f /etc/player/service-key-cert.pub`: `Type:
   ssh-ed25519-cert-v01@openssh.com user certificate`, `Principals:` with
   exactly `player@<host>` (the model's host name), `Critical Options:
   (none)`, `Extensions: (none)`, a validity of 30 days.
8. `ls -l /etc/player/service-key /etc/player/service-key-cert.pub
   /etc/fundament/tls/host.key`: the key `-rw------- player-svc player-svc`,
   the certificate `-rw-r--r-- player-svc player-svc`, the TLS key
   `-rw-r----- root fundament-tls` (the unit gets its copy, H10).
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

<a id="hand-check-porter"></a>
### Hand check: porter

Property: `porter_reaches_the_city_by_its_one_rule`. On the porter host, as
root, after its converge. `<account>` and `<city>` are the binding's
`mail.account` and `mail.city`.

1. `systemctl status porter.service --no-pager`: `active (running)`.
2. `systemctl show porter.service -p NoNewPrivileges`: `NoNewPrivileges=no`.
3. `sudo -l -U porter-svc`: one command,
   `(<account>) NOPASSWD: /usr/local/bin/porter run mail *`, and nothing else
   but the `Defaults` lines of the host.
4. `sudo -u porter-svc sudo -n -u <account> -- /usr/local/bin/porter run mail
   inbox; echo "exit $?"`: the city's inbox as records, one JSON object per
   line, and `exit 0`. Anything gc needs and does not find on the `PATH`
   porter gives it shows here.
5. `sudo -u porter-svc sudo -n -u <account> -- /usr/bin/id; echo "exit $?"`:
   sudo refuses to run it, and the exit is not 0.
6. `journalctl -t sudo -o cat --no-pager -n 5`: the line of step 4 with its
   command ([sudo's log](#sudos-log-holds-a-mails-text)).
7. `ls -ld /etc/porter.json /etc/porter/service-key /var/lib/porter/used`:
   `-rw-r--r-- root root`, `-rw------- porter-svc porter-svc` and
   `drwx------ porter-svc porter-svc`.
8. `systemctl list-timers porter-setup.timer --no-pager`: listed with its next
   run within a day.
9. After the second converge: `grep -E '"(url|host_cert)"' /etc/porter.json`:
   both lines.
10. A second `fundament converge --site <site> --limit <porter host> --no-hubs`
    from the same commit: the role reports no change and no handler runs.
11. [H10](#hand-check-h10) with `porter.service`, the account `porter-svc` and
    in step 6 `/usr/local/bin/porter --config /etc/porter/check.json check`
    in the unit `porter-check.service`.

One call by the person's agent against `https://<the host's DNS name>:8445/mcp`,
confirmed in `pledge`, shows the way through the broker.

<a id="hand-check-h10"></a>
### Hand check H10: the TLS key systemd hands a service passes the tools' secret rule

Property: `approval_tls_key_passes_the_secret_rule`. The key a unit gets by
`LoadCredential=` with `User=` is a regular file owned by the unit's account or
root with no permission bit for group or others, the rule the approval tools
apply to a TLS key (`check_secret_owner_and_mode` in their `p-ermit` crate);
and it lies where the settings name it, `/run/credentials/<unit>/tls.key`.
Whether systemd delivers it owned by the account at 0400 or root-owned with an
access list for the account (which shows as a group bit) depends on its version
and on the guest, so it is seen, not assumed.

Who and when: the operator, by hand, on the service guest and on the broker
guest of the site, after the first converge of each at the commit that renders
the `tls.conf` drop-ins (the repin to the release where every site has its own
CA), and before persons rely on approvals over TLS from the site CA. Valid for
that commit and that guest only; again after a release upgrade of the guest's
Debian. Record: the property, the date, the site commit and the product commit
the converge ran from, the environment (the guest, `systemd-detect-virt`, the
first line of `systemctl --version`, `/etc/debian_version`) and each result.

On the service guest, as root:

1. `systemd-detect-virt; systemctl --version | head -1; cat /etc/debian_version`:
   record the three lines (`lxc` for a container guest, `systemd 257` or later
   on Debian 13).
2. `systemctl cat p-layer-agents.service | grep LoadCredential`: the line
   `LoadCredential=tls.key:/etc/fundament/tls/host.key`.
3. `stat -c '%U %G %a' /etc/fundament/tls/host.key`: `root fundament-tls 640`.
4. The copy a unit of the account gets:
   ```
   systemd-run --wait --pipe --collect --quiet --unit=h10-check.service \
     --uid=player-svc --gid=player-svc \
     --property=LoadCredential=tls.key:/etc/fundament/tls/host.key \
     /usr/bin/stat -c '%n %U %G %a' /run/credentials/h10-check.service/tls.key
   ```
   It passes with `/run/credentials/h10-check.service/tls.key player-svc player-svc 400`
   (or `root root 400`). It fails with a group or other bit in the mode (`440`:
   an access list for the account), and with `No such file`: the directory lies
   elsewhere; then run the same with `/usr/bin/printenv CREDENTIALS_DIRECTORY`
   in place of the `stat` and record the path it prints.
5. Where the package `acl` is installed (`dpkg -s acl`), the same command with
   `/usr/bin/getfacl -p /run/credentials/h10-check.service/tls.key` in place of
   the `stat`: record the entries; a `user:player-svc:r--` line means the
   access-list form.
6. The tools' own verdict, the converge's check run by hand:
   ```
   systemd-run --wait --pipe --collect --quiet --unit=player-check.service \
     --uid=player-svc --gid=player-svc --working-directory=/ \
     --property=LoadCredential=tls.key:/etc/fundament/tls/host.key \
     /usr/local/bin/player service check --config /etc/player/check.json; echo "exit $?"
   ```
   The line ``player service check: `player service serve` would start with
   /etc/player/check.json``, the line `player service check: not checked: ...`
   and `exit 0`. A line naming `tls_key` and a nonzero exit is the rule
   refusing the copy: H10 fails.
7. `systemctl status p-layer-agents.service --no-pager`: `active (running)`;
   `journalctl -u p-layer-agents.service -o cat --no-pager -n 20` holds no line
   `Failed to set up credentials` (a guest that cannot make the credentials
   directory: H10 fails).
8. From the broker guest, the service's listener under the site root:
   ```
   openssl s_client -connect <service DNS name>:8444 -servername <service DNS name> \
     -CAfile /etc/fundament/tls/ca.pem -verify_return_error -brief </dev/null
   ```
   `Protocol version: TLSv1.3` and `Verification: OK`.

On the broker guest, as root: steps 1 to 5 with `page.service` and `page-svc` in
place of the service's names; then `systemctl status page.service --no-pager`:
`active (running)`, and `/usr/local/bin/page status; echo "exit $?"`: `exit 0`;
and from the service guest step 8 against `<broker DNS name>:8443`. The broker
applies no owner or mode rule to its key today, so step 6 has no broker form.

A failure is recorded, not worked around. The second choice, should the copy
fail the rule, is a per-service copy of the key made by the service's role at
converge and at host_tls's renewal hook; the tools' rule is not widened. That
choice is the operator's.
