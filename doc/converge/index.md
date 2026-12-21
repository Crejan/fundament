# The converge: operator's guide

*Explanation.*

## A run from start to end

A converge is two processes on the controller. The **runner** is the `fundament converge`
process: it pins one commit of the site, plans the run and starts the **child**, an
`ansible-playbook` process, whose plays alone run the roles on the hosts. Both load the
model from the same read-only snapshot of that commit. The numbered steps with every
refusal are under [The command](#the-command); the codes under [Exit codes](#exit-codes).

```mermaid
sequenceDiagram
  participant O as operator
  participant R as runner
  participant S as secret store
  participant C as child, ansible-playbook
  participant H as hosts
  O->>R: fundament converge
  R->>R: boundary pins the commit, release pin, run lock, run directory
  R->>R: snapshot, load_site, targets, tier role orders
  R->>S: open and refresh
  R->>H: probe the host keys
  R->>C: configuration and run files, start
  C->>C: inventory plugin loads the snapshot
  C->>S: phase 0, pre-flight and secret gate
  loop one play per tier
    C->>H: OS gate, then the roles
  end
  C-->>R: play.json
  R->>R: teardown
  R->>S: end-of-run check for unpushed commits
  R-->>O: report and exit code
```

[`fundament play`](#fundament-play) runs the same way for one playbook, without the tier
plan and without phase 0.

### Phases and tiers

A **tier** is one play over some of the run's hosts, in a fixed order
([../model/roles.md#tiers](../model/roles.md#tiers)). "Phase" is something else, and means
two things in a converge:

| Sense | What it is | Where |
|---|---|---|
| phase 0 | the first play, on every host of the run and without facts: the pre-flight and the secret gate. A failure there stops the run before any role | [converge.yml](#convergeyml) |
| a role's phase | one of seven names a profile row gives its role, in this order: `os`, `access`, `identity`, `storage`, `service`, `observe`, `harden`. A host's role list is sorted by it, so it orders roles inside a tier play, never across tiers; `--tags` can select one | [../model/roles.md#the-profile-table](../model/roles.md#the-profile-table) |

The `timing` field of a [fundament ssh](#fundament-ssh) or [fundament cp](#fundament-cp)
record also calls the stretches of a session phases; they have nothing to do with either.

## The commands

The `fundament` command is a site's interface: one program
([every command](../operate/index.md#the-commands)); each takes the site as the option
`--site DIR`, and none takes it as a positional. A site's `Makefile` is the release's fixed text, each
target one of these commands
([../operate/site-pages.md#the-site-makefile](../operate/site-pages.md#the-site-makefile));
what the sites' own Makefiles used to glue together is `fundament check`. Where a command
takes the site, `--site SITE_DIR/<part>` names a part of it
([../model/part.md#the-commands](../model/part.md#the-commands)): `check` answers for the site
and its parts, a run (`converge`, `play`, `ssh`, `cp`) takes the site or one part.

```
fundament check [--site DIR] [--roles-out FILE] [--acknowledge-template]
fundament secret [--site DIR] <op> ...
fundament converge [--site DIR] [--limit NAME]... [--tags T[,T]] [--check] [--diff] [--no-hubs]
                   [--rekey HOST] [--at HOST=ADDRESS]...
fundament play [--site DIR] <collection>.<playbook> [-e key=value]... [--check] [--diff]
               [--at HOST=ADDRESS]...
fundament doc [--site DIR] [--out DIR] [--build | --serve [--port N]]
fundament doc [--site DIR] --audience users [--out DIR] [--build | --serve [--port N]]
fundament doc [--site DIR] --ssh-config PROFILE FILE
fundament doc --reference-only [--out DIR] [--build | --serve [--port N]]
fundament overview [--site DIR] [--runs DIR] [--out FILE]
fundament query [--site DIR] domain | realm | host HOST | service SERVICE
fundament controller [--site DIR] check
fundament controller [--site DIR] import-known-hosts FILE
fundament controller [--site DIR] rename-site [--from-domain OLD] [--check]
fundament ssh [--site DIR] HOST [-t] [--at HOST=ADDRESS]... [--rekey HOST] [-- CMD...]
fundament ssh-config [--site DIR]
fundament cp [--site DIR] SRC DST [--owner USER[:GROUP]] [--mode MODE] [--delete]
             [--at HOST=ADDRESS]...
```

The site is the option `--site DIR`, the same for every command, taken before or after a
sub-verb (`fundament secret --site X list` and `fundament secret list --site X`). Omitted
(`fundament_secrets.site.site_directory`), it is the nearest directory at or
above the working directory that holds `site.yml`, so a command run from inside the
checkout names nothing; given, a relative path is resolved against the working
directory. A site given as a positional is a usage error (exit 2). Every rule a verb has for the path (the boundary's real-path rule, the
characters ssh cannot carry) then runs on the resolved absolute path, and a refusal
names that path. Nothing at or above the working directory is a refusal (exit 2).

Every verb that opens the store or reaches a host compares the site's
[release pin](#the-release-pin) with its own build. The command is installed as a tool
from the built wheels ([Installing the CLI](#installing-the-cli)); `fundament --version`
names the release and the product commit its wheel was built from,
`fundament <version> (release v<version>, built from <commit>)` or, for a build that is no
release, `fundament <version> (not a release: <why>; built from <commit>)`, and `fundament check`
prints the same line first on stderr.

## fundament check

What a site runs before it commits, over the working tree (no boundary, no snapshot: the
converge checks the commit). Code: `fundament_cli.check`. In order:

1. `load_site`: every model problem at once, one `model:` line each on stderr, exit 2.
2. The load's findings ([../model/findings.md](../model/findings.md)), one `finding:` line
   each on stdout, and one for each entry of `vulnerabilities.yml` past its `until`. A
   converge's pre-flight refuses on two kinds of them alone, an unreachable host and a
   refused input ([../model/findings.md#the-three-outcomes](../model/findings.md#the-three-outcomes)).
3. The site's `policy.lock` ([../model/policy.md#policylock](../model/policy.md#policylock)):
   one `finding:` line while it differs from the rule set the model gives (`policy.lock: N
   rules added, M removed, K sources changed; ...`), and one where the site has none; one
   while `policy.proposed.yml` lacks a row the model proposes or holds one it no longer
   does ([../model/policy.md#proposed-rows](../model/policy.md#proposed-rows)). No
   converge refuses on them; the load reads neither file.
4. The site's own roles: the tree check and the declaration and surface check the
   converge runs ([../model/site-roles.md#check-before-merging](../model/site-roles.md#check-before-merging)),
   over `<site>/collections` or the shared `site_roles` directory, one `role:` line each.
   `--roles-out FILE` writes the site roles' catalogue there when they pass, as
   `fundament-catalogue-roles --site --out` does; that program stays for the product's
   own checks.
5. The release pin, a `release:` line when it differs.
6. The site's hand-written pages against their fixed layout
   ([../operate/site-pages.md#the-fixed-layout](../operate/site-pages.md#the-fixed-layout)),
   one `layout:` line each.

A site with parts is answered for itself and then for each part: the part's load, its
findings, its lock (`parts/<part>.lock`) and whether the part is fresh (a `finding:` line for
what its file names and no pack sent, and for an outdated directory archive, read from this
controller's run state), every line behind `part <part>: `, a closing line
`check <site>/<part>: ...` per part, the exit status the worst of all. A part's path as
`--site` answers for that part alone, without the prefix; the roles, the release pin and
the pages are the site's and checked with it. A part's line is acknowledged in the site's
`acknowledged.yml`, by an entry with `part: <part>`.

A line the site's `acknowledged.yml` names prints as `acknowledged: <line> (reason: ...)`,
before the new lines; an entry no line matches is a new line; `--acknowledge-template` prints
the new lines as entries to fill in instead
([../model/findings.md#acknowledged-findings](../model/findings.md#acknowledged-findings)).
The first line on stderr is `fundament --version`'s, the release and the commit it was built
from; the last line, on stderr, is `check <site>: ok`, `N finding(s)` (`N new, M acknowledged`
where lines are acknowledged) or `refused`. Exit 0 with nothing to report, 1 with findings,
acknowledged or not, 2 refused (the model, usage, no such directory, a malformed
`acknowledged.yml`). A
finding is not a refusal: the site loads. Which lines stop a later run:
[../model/findings.md#the-three-outcomes](../model/findings.md#the-three-outcomes).

## fundament doc

The site's documentation from its model, so it cannot drift from what the converge does.
Code: `fundament_cli.doc`. It loads the site (a model problem is exit 2, as for `check`) and
writes into `--out` (default `.cache/doc` of the working directory; keep it out of the
site's tracked files):

```
DIR/zensical.toml         the navigation, generated
DIR/docs/index.md         the handbook: what the site is (realm, domain, account backend,
                          pin), hosts by converge tier, services, people, findings, the
                          site's hand-written pages (missing ones named), the task pages
DIR/docs/where.md         every published name as the URL a client types, the service, its
                          provider and who may pass; the services addressed by name and
                          port (ssh entry, VPN, consoles, directory) and the shares; each
                          host's names
DIR/docs/reach.md         how an administrator gets in: the controller's place and how each
                          run reaches its hosts, what the rules admit from there and from
                          each VPN pool (by class and port), forwards and exposures, the
                          appliance's console, and a line for each path the model lacks
DIR/docs/secrets.md       every slot by gate: kind, generator, required, the public half
                          and whether git tracks it, the hosts that read it, a stop slot's
                          source from the site's secrets-sources.md; the store is not
                          opened
DIR/docs/operations.md    per host its converge command and the hubs it refreshes; the
                          appliance's play, play targets, guests started on demand, the
                          lifecycle playbooks of the collections the site runs, the pin,
                          the state of policy.lock
DIR/docs/network/         segments with prefixes, VLANs and their router; tunnels and cloud;
                          per segment its plan, the hosts on it, the flows that name it (or
                          a source group it is in), the forwards and exposures entered on it
DIR/docs/flows/           one page and diagram per flow category, the index of every flow,
                          the source groups
DIR/docs/hosts/<host>.md  kind, classes, hardware, placement, interfaces, addresses, names,
                          roles in converge order, services, flows in and out, mounts, backups
DIR/docs/firewall/        per appliance its converge plan; per host its inbound rule set
DIR/docs/storage.md       shares (diagram), pools, datasets, backups
DIR/docs/services.md      endpoints, publications and their auth
DIR/docs/people.md        identity groups, access, grants, root
DIR/docs/providers.md     the outside parties `site.yml` names under providers, none of their
                          secrets (only where it names any)
DIR/docs/site-catalogue.md  what the site's `catalogue/` and site roles add to the product's,
                          each entry with the product entry it builds on
DIR/docs/findings.md      `fundament check`'s lines, grouped by what found them, each group
                          with the page that explains it
DIR/docs/site/            every Markdown file beside site.yml and the site's doc/, as they are;
                          <site>/doc/users/ goes to the user guide alone
DIR/docs/product/         the product's doc/, where a source checkout is at hand
DIR/docs/reference/       one page per product role (its argument specs, the profiles that
                          run it), the playbooks, the catalogue (catalogue/: classes, types,
                          profiles, predicates, bindings, flow kinds, slots, entitlements,
                          grants), and the drift of the "What a site provides" tables
```

A site with parts ([../model/part.md#the-commands](../model/part.md#the-commands)) has, under
`DIR/docs/parts/<part>/`, the same `network/`, `flows/`, `hosts/`, `firewall/`, `storage.md`,
`services.md` and `people.md` from each part's load, a section of the navigation per part, a
row of the start page and the part's `values` on the catalogue page. The other pages are the
site's alone; a part's path as `--site` is a usage error, and a part that does not load
refuses the handbook as the site would (`model: part <part>: ...`).

`--reference-only` reads no site: it writes `DIR/docs/index.md`, `DIR/docs/reference/` and
`DIR/docs/product/` (the release's own docs and the index of its ADRs) of the installed release
alone, so a site that does not load yet still has its catalogue and roles to look things up in. A `--site` or `--audience users` beside it is a usage error
(exit 2).

`--audience users` writes the site's user guide instead of the handbook (`--audience admins`,
the default): a tree of its own, default `.cache/doc-users`, with `--serve`
`<site>-users-<digest>` in the user's cache. None of the handbook's pages are in it, and no
flow, rule, address, secret slot or finding:

```
DIR/docs/index.md                 the profiles with their descriptions, the site's pages for
                                  its users, whom to ask
DIR/docs/profiles/<profile>.md    per person profile what its groups give: how you log in,
                                  where, what you may do there, your data, desktops and
                                  workstations, your accounts elsewhere, what your agents may
                                  do, web services, whom to ask
DIR/docs/ssh/<profile>.conf       the profile's ssh client config: the way the rules admit to
                                  each host it logs in on, through the site's entry or not;
                                  none of an administrator's (`access: all`), which
                                  `--ssh-config` writes to a path of its own
DIR/docs/site/                    <site>/doc/users/, as it is
```

Every sentence about what a type or a right gives a person is the catalogue's `user_text` or
`user_rights`; the rest are views over the model's queries. The handbook leaves
`<site>/doc/users/` out. The task:
[../operate/publish-user-guide.md](../operate/publish-user-guide.md).

- **Derived, not described.** The appliance page renders the items
  `bind_opnsense_converge` hands the role (rules in sequence, aliases, outbound and port
  forwards), a host's page the rule set of `policy.flows_to` that its firewall renders. A page
  differs from the box only where the box differs from the model.
- **Links.** Every mention of an entry that has a page is a relative link, so the tree reads
  offline: a host and a segment to their page, a service, a source group, a person and a flow
  to the row that carries its anchor (a flow's row on its category's page, a covered one's on
  the index), a product role to its reference page. A model entry's `note` shows on its page
  or row, its links to the site's `doc/` pointed at the copies under `site/`
  ([../model/index.md#notes-on-entries](../model/index.md#notes-on-entries)).
- **Navigation.** The model's pages are one section of the left menu, and in it segments,
  hosts, flows and firewalls fold away, hosts and firewalls by converge tier.
- **Diagrams** are Mermaid text: one per flow category (a flow's `category`, a derived flow's
  origin, else `general`), split per source where a category has more than 20 flows. A block
  is a dotted edge ending in a cross. Output is sorted with stable ids: diff two builds to see
  what a model change does.
- **Drift.** Only from a product checkout: a backticked word in a "What a site provides" row
  that starts with a role's name and is neither an input of a role, a model field nor an
  alert rule parameter. Reported, never rewritten.
- **The site's hand-written pages.** The handbook names the site's `README.md` and four files
  under its `doc/`: `handover.md`, `by-hand.md`, `decisions.md` and `secrets-sources.md`, each
  marked missing where it is absent
  ([../operate/site-pages.md#the-fixed-layout](../operate/site-pages.md#the-fixed-layout)). `secrets-sources.md` holds one Markdown table, its first two columns the
  ref and where the value comes from, never a value; further columns are free:

  ```
  | Ref | Source |
  |---|---|
  | `host/fw/root-password` | Chosen by the operator; a converge holds the appliance to it |
  ```

  A `stop` slot without a row reads "no source stated"; a row naming no slot is listed.
- `--build` runs `zensical build` over the tree into `DIR/site`; zensical is the `docs` extra,
  which `make install` installs with the CLI ([Installing the CLI](#installing-the-cli)).
  Without it the command says so (`install fundament-cli[docs]; make install does`) and exits
  2, before it reads the site.
- `--serve` writes the tree and runs `zensical serve` over it on localhost, at zensical's
  port 8000 or, when that is taken, one the system picks (`--port N` names one), until Ctrl-C
  ends it (exit 0). Without `--out` the tree goes to the user's cache,
  `$XDG_CACHE_HOME/fundament/doc/<site>-<digest>` (`~/.cache` without that variable), one per
  site checkout (`reference` with `--reference-only`): outside the site's files and every checkout, and regenerable, so it is cache,
  not converge state. `--build` and `--serve` exclude each other; `--out` composes with both.
  An agent sandbox that denies the user's cache or a local port refuses it; there
  `--out <dir>` and the Markdown under `<dir>/docs/` serve the same reading.

**Publishing.** A site with a `static-site` service on a portal host publishes the built tree
with the edge collection's playbook:

```
fundament doc --out .cache/doc --build
fundament play edge.publish_docs -e host=<portal> -e docs_publish_site=<site> \
    -e docs_publish_tree=$PWD/.cache/doc/site
```

([../edge.md](../edge.md)). Generated output of a site stays out of the product and out of the
site's commits; rebuild it, never edit it.

## The release pin

`site.yml` names the exact product release the site runs on:

```
release: "0.7.0"
release_sha256: "<the checksum the release's run printed>"
release_source: "https://<the release download address>"
```

The two lines under it say where a controller installs the release from and what it must find
there ([../operate/install-release.md](../operate/install-release.md)); they are optional for the
load and for a run, and a controller that installs the pinned release needs both. The value of
`release` is the version of a release, three numbers, quoted (`fundament --version` prints it);
the loader refuses another shape, a major.minor or an unquoted number among them, and says what
to write (and a `release_sha256` that is not 64 lower-case hex digits, a `release_source` that is
not an `https` address, or one with `user:token@` in it) ([../../model/README.md#siteyml](../../model/README.md#siteyml)). It states that the
site's files were written for, and last checked against, that release: another may read a
field differently, run other roles or need a value the site does not have. Every verb that
opens the store or reaches a host compares (`release.pin_refusal`) before it opens the store:
the installed tool must be exactly that release, the tag `v<version>` on the commit it was built
from with no changed files. `converge`, `play` and
the other verbs refuse another version, and the same version from a build that is no release,
with exit 2, naming the pin, the installed version and commit and the option that runs it all
the same; `check` lists the difference as its `release:` line and never refuses for it.

**Another fundament state, on purpose.** `fundament --other-release <command> ...` runs it
anyway, for an experiment with a build of a branch or a release other than the pin. The option
is of the run, never a field of the site, so nothing experimental stays committed; it changes
nothing else (the boundary on committed code of `main`, the store and the checks all hold).
The run warns: `warning: other fundament state than the site pins: site.yml release "0.7.0",
installed fundament <version> (<commit>): <why>` is its first line, a `warning:` line of its
report and `report.json`, the first line of its `ansible.log`, and its last line, so a run on
another state stays visible afterwards.

A site moves its pin by hand: install the release, read its changes, adapt the site,
run `fundament check`, then `fundament flows` to see what the new release changes in the
applied rules ([../model/policy.md#policylock](../model/policy.md#policylock)) and
`fundament flows --apply`, then edit the field to the new release and commit. Nothing
moves it for you.

## Installing the CLI

The controller runs the installed release, not a checkout. A release is installed from its
published wheels, checked against the checksum the site pins
([../operate/install-release.md](../operate/install-release.md#install-the-published-release)):

```
python3 tools/probe/install_release.py --release <release> --checksum <release_sha256> \
    --source <release_source>
```

A trial of a state that is no release, and the guest, build from a checkout instead; in the
product checkout:

```
make install
```

It builds the model, store, CLI (with every collection), iso and intake wheels into `dist/`
and installs the CLI with its `docs` extra (zensical, for `fundament doc --serve` and
`--build`) and the intake and iso commands as a uv tool into uv's own tool directory, its public
Python packages at the versions the commit's `uv.lock` names, so
`fundament` is on `PATH` outside any checkout; the wheel's own package data is the release
root ([What the release carries](#what-the-release-carries)). The command it
runs, the install on a controller without the checkout and the checks before a site session
work: [../operate/install-release.md](../operate/install-release.md#build-and-install).
Nothing else of the product's make is for a site; the site's own `Makefile` is the release's
text ([../operate/site-pages.md#the-site-makefile](../operate/site-pages.md#the-site-makefile)).

The boundary's rule on [the product checkout](#the-product-checkout), no
`.claude/worktrees` segment and `main` only, holds for a runner imported from a source
checkout; an installed wheel is no checkout (`release.product_checkout()` is None), and
the tool directory's own path is not checked, wherever uv puts it.

## fundament converge

`fundament converge` runs the product's `converge.yml` against a site, in an
`ansible-playbook` process that holds the secret store and into which nothing
loads from outside the installed release and the site checkout. Code:
`python/cli/src/fundament_cli/converge/`, plugins: [../core.md](../core.md).

## The command

```
fundament converge [--site DIR] [--limit NAME]... [--tags T[,T]] [--check] [--diff] [--no-hubs]
                   [--rekey HOST] [--at HOST=ADDRESS]...
```

`--at` states the address a cloud VM is dialled at ([The way to a cloud VM](#the-way-to-a-cloud-vm)).

The parser is closed: any other argument (`-e`, `-i`, a vault or connection flag)
is a usage error. `-e` outranks every projected variable, so a passthrough would
let the caller rewrite the model.

`--check` is a dry run. A converge always computes the differences, with or without
`--check`: templates, copies and line edits print what they change
([The output](#the-output)). `--diff` changes nothing but the report's `mode:` line. A
task that writes a secret (a `no_log` input, a secret lookup) carries `no_log` or
`diff: false`, and `fundament.core.secret_file` never returns a diff, so no secret reaches
the terminal or `ansible.log` as a difference; `tests/core/test_check_mode.py` holds every
product role to it. A site role's inner run: [../linux.md#site_role](../linux.md#site_role).

A dry run first refreshes the host's apt package lists where they are older than an hour
([The package lists](#the-package-lists)), the one thing it does to a host. On a fresh host it
then only announces what the run would install and write. What
depends on that is skipped in check mode, and a `debug` line says what the real run does
(in `ansible.log`, [The output](#the-output)): a unit the run installs or writes, a program
it installs, a package of a vendor source it adds, a download into a directory it makes, a
command as an account it creates, and a requirement on what an earlier role of the same run
sets (the admin keys path, the host's name and host key, the join, pool keys). On a
converged host nothing reports a change and those tasks (a restart handler too) show as they
would run. The same test holds every role to the guard
`not (ansible_check_mode and <register> is changed)` on services, on the programs a role
asks and on an install from a vendor source; the rest it does not see.

A first dry run can still stop where the real run would wait too: a secret slot with no
value, a host not reached, a DNS record a mount or a license server needs, a certificate the
issuer has not delivered (or, on the issuer, a consumer that does not answer), a ZFS pool the
operator has not created.

Ansible skips a `command` or `shell` task in check mode, so a dry run would hide every change
a role makes through a program (`pct set`, `pct reboot`, `ufw`, `netbird down`). Each such task
that changes state is announced by the task right before it: a `debug` in check mode on the
same condition (a YAML alias of it), with the values the real run sets, the live one beside
the wanted one where the role reads it, and `changed_when: true`, so the recap counts what the
real run changes. A handler needs none (it runs on a change the dry run already shows, and
the dry run prints it as notified); the few tasks a neighbour's announcement covers are listed
with the reason in `tests/core/test_check_mode.py` (`SILENT`), which holds every role to this.

`--tags` names a phase, a profile row's tag or a role of the site's tier role
orders. Ansible's special tags are refused by name: `always` and `never` would
change what a selection means.

In order, each step refusing before the next:

1. `--site` resolved ([The commands](#the-commands)), its own real path, without
   characters ssh or `ansible.cfg` cannot carry (`settings.path_refusal`).
2. The installed `ansible-core` at least `release.ANSIBLE_MIN`.
3. [The boundary](#the-boundary) on the site checkout, which pins the commit; on
   the [product checkout](#the-product-checkout) when running from source.
4. `site.yml`: the [release pin](#the-release-pin) and the key of what comes next, the
   [settings](#controller-settings). Then the ssh programs, the [run lock](#the-run-lock),
   stale runs cleared, the [run directory](#the-run-directory).
5. [The snapshot](#the-snapshot) of the pinned commit; every reader reads it.
6. `load_site`, its key and pin still those of step 4; targets, tier role orders, the
   tier plan.
7. Every role of every tier resolved in the release, the site's own roles checked
   ([Roles from the release](#roles-from-the-release)), `--tags` against the site,
   the run's slots.
8. The [configuration](#hermetic-ansible), the run files, the store and
   [its refresh](#the-store-refresh), the host-key files and `ssh_config`, the agent,
   [the way to each host with more than one](#the-way-to-a-cloud-vm), the scan and probe of
   hosts.
9. `ansible-playbook`, then the [report](#the-report) and
   [the end-of-run check](#the-end-of-run-check).

Teardown runs on every exit path, signals included: it stops the child (TERM, then
KILL), merges first contacts back into the carried known-hosts file, stops the
agent and removes the run directory. A runner killed with SIGKILL leaves its run
directory and, once the play started, its `ansible-playbook`, which keeps the run lock
until it ends; the next run is refused until then, then treats the directory as stale,
and the key lifetime bounds the agent.

[`fundament play`](#fundament-play) shares all of this but the plan.

### The output

The converge's console output is the callback `fundament.core.compact`: which tasks change
something, what, and what its `debug` tasks say. [`ansible.log`](#the-run-directory) holds every
line Ansible's own output has, so the compact output has no switch back.

A task that changes something, fails or leaves a host unreachable shows in full: its heading,
its differences and one line per host or loop item that changed or failed, as Ansible writes
them. The lines of its other hosts and items are left out. A `no_log` task shows no
difference, no value and no item; of a failed one the terminal leaves out Ansible's
`[ERROR]` text too, which quotes the module's message (`ansible.log` has it). Other warnings
and errors show as Ansible writes them.

A `debug` task that runs shows in full too, changed or not: a note of what the real run does or
a warning, as a pending reboot, users a binding leaves without a way in, a guest left out of the
run. Its heading, and for each host or item it ran on `ok: [<host>] => {`, the value and `}`, as
Ansible writes them. One skipped on every host is one mark. Under `no_log` it shows no message:
`ok: [<host>]` alone.

**Secrets are never logged.** That is a rule for the roles; the run checks it at its end. Every
read of a store value by the runner or a play names its ref in a file of the run, and the runner
looks in the run's output directory (`ansible.log`, `report.*`, `play.json`) for each value read:
the whole value and its base64, each of its lines of 16 characters or more, and each string field
of a record. The report ends with one line, `record: <n> ref(s) the run read looked for in its
record, none found`, or, for a hit, `record: <ref> is in <file> line <n>`: the ref, never the
value. A hit sets the run's files to mode 0600 and leaves the exit code alone. A value shorter
than 8 characters is not looked for whole, a certificate is public and not looked for, and a
secret a host makes for itself or derives from a value is not a store read, so the check does not
see it. The property is an invariant of the repository, with what the check covers and what
it does not: [a run's record holds no value of the store](../../invariants/a_runs_record_holds_no_value_of_the_store.md).
`no_log` does not keep the error text of a failed task out of `ansible.log`:
ansible-core 2.19 and later keep `[ERROR]: Task failed: ...` with the module's message, which
can quote what the task was given (measured: 2.19.11 and 2.21.5 quoted it, upstream 2.12.0,
2.14.18 and 2.16.3 did not); [`fundament play`](#fundament-play) shows that text on the
terminal too. So a task that handles a secret must not be able to quote it in an error, and
after a failed `no_log` task the run's `ansible.log` is treated like a secret. It is
`<output>/<run-id>/ansible.log` ([The run directory](#the-run-directory)). The runner makes
that directory 0700 and Ansible creates the file under the umask (0644 under 022), so it is
read by the controller user, every process of that user (an agent session included) and root.
Nothing removes it.

**On a terminal** every other task is one coloured box, a task over several hosts one box for
all, and a task shown in full has its box before its heading:

| Box | Without colour (`NO_COLOR`, a terminal without colours) | The task |
|---|---|---|
| green | `.` | ok on a host, changed on none |
| cyan | `-` | skipped on every host |
| yellow | `C` | changed |
| red | `F` | failed, an ignored or rescued failure too |
| bright red | `U` | a host unreachable |

The marks of a task appear when it ends; the running task is the last `TASK [` line of
`ansible.log`. The box before a heading has the colour of the result that first showed the task:
a change, a failure, or of a `debug` task its ok. Nothing moves the cursor.

**Where stdout is no terminal** there is no box and no colour. A script can rely on these
lines of stdout, each from the start of the line:

| Line | Says |
|---|---|
| `TASK [<role> : <name>] ok`, `... skipped` | a task that changed and failed nowhere, no `debug` task that ran: this one line (a handler: `RUNNING HANDLER [`) |
| `TASK [<role> : <name>] ****` | a task shown in full: its heading, differences before the line of their change |
| `ok: [<host>] => {`, `ok: [<host>] => (item=...) => {` | what a `debug` task says: the value on indented lines, up to a line `}` |
| `changed: [<host>]`, `changed: [<host>] => (item=...)` | a change |
| `fatal: [<host>]: FAILED! => ...`, `fatal: [<host>]: UNREACHABLE! => ...`, `failed: [<host>] (item=...) => ...`, `...ignoring` | a failure |
| `PLAY [<name>] ****`, `PLAY RECAP ****` and the recap lines | as Ansible's; a play that runs no task has no line |

Warnings and `[ERROR]` texts go to stderr, as does the [report](#the-report), whose lines
(the commit, targets, mode, recap, generated and commit lines) are the stable ones.

**A site role** runs in an inner Ansible on its host. Where it changed, failed or ran a `debug`
task, the outer task `Run the role` shows the inner run's changed, failed and `debug` tasks with
their differences, under the inner play's line, every line indented by four spaces, so no
pattern anchored at the start of a line takes them for the converge's own. Inner headings name
the role by its short name. These lines go to `ansible.log` too. An inner `debug` task under
`no_log` has no line. A role that takes a secret shows no inner difference and no inner `debug`
task, and its play line says so ([../linux.md#site_role](../linux.md#site_role)).

**Only in `ansible.log`:** the lines of skipped hosts and of ok hosts, a `debug` task's ok lines
excepted, `included:` lines, retries of a waiting task and plays without a host.

[`fundament play`](#fundament-play) keeps Ansible's own output: a playbook's answer is often
the message of a task that changes nothing.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | a host failed or was unreachable, the play failed, the model does not load, the agent holds another key, a signal ended the run, the merge-back failed, an unexpected error |
| 2 | usage, or refused: a path, the boundary, the snapshot, the settings, the site's release pin, a role outside the release, a tag, a site word the writer refuses, an unreadable public half, the pre-flight |
| 3 | missing: the automation key, a `stop` slot, a play target's host key; or a host key the probe refused |
| 4 | the store is locked, denied or unreachable, its [refresh](#the-store-refresh) was refused, another run holds the site's [run lock](#the-run-lock), or the [settings or the state](#controller-settings) lie under the bare site name or are another repository's |

The code comes first from phase 0, else from `ansible-playbook`.

## fundament play

```
fundament play [--site DIR] <collection>.<playbook> [-e key=value]... [--check] [--diff]
               [--at HOST=ADDRESS]...
fundament play --list
```

Runs a lifecycle playbook of a product collection: enrolling, the appliance, a restore, publishing,
the cloud's. One verb, no wrapper per playbook; `--list` names them with each file's first comment
line, and each collection's page says what it reads (`-e host=<name>`, `-e fundament_firewall=<host>`).
Code: `cli.run_playbook`, which the converge runs too, and `play.py`, a `Plan` of what differs.

The same as a converge, in the same order: the boundary, settings, the lock, the snapshot,
`load_site`, the release's dependencies, the store, the agent, the host-key files and `ssh_config`,
the report, the teardown, the exit codes. A playbook loads no site role, so neither role check runs,
but for `linux.site_roles`.

**A play target's site roles.** `fundament play linux.site_roles -e host=<play target>` runs the
target's site rows on its carrier, against the target over ssh
([../model/site-roles.md#on-a-play-target](../model/site-roles.md#on-a-play-target)). A `-e` value
naming such a target makes the plan (`play.site_role_plan`) run the site roles' tree check, refuse a
carrier without `public/host/<carrier>/carrier-key.pub`, write the target's params under
`<run>/site-params/<target>/` and add `fundament_play` to `<run>/play.yml`: the carrier, the target's
reach and its site rows, never a product row. A target with product rows only (an appliance) is
no such target. The play's hosts are the carrier; the target's host-key lines reach the carrier
from the seed file. `fundament_play` is the runner's: `-e fundament_play=...` is refused.

**A play that reaches no host.** A playbook whose every play runs on `localhost` and delegates
nothing (`play.reaches_no_host`, read from the file, never declared by a play) dials no host: a
host its `-e` values name is data, such as an instance's name at a provider, so it is neither
probed nor refused for its key, and the hosts a play reaches unnamed (a gateway, the signer) are not
probed either. Every other play keeps the probe of the hosts it names. A role a play includes is not
read: a delegation in one still connects, over the run's `ssh_config`, which is strict for a host with
a committed half or a play target's slot and refuses a changed key at the connection; what that play
lacks is only the refusal before it starts.

**The controller's slots.** Every play gets `fundament_play.controller_refs`, the provider slots
its tasks on the controller (the implicit localhost) read, from `fundament_model.controller_refs`:
the mesh inventory its mesh provider's management token, the cloud plays their accounts' tokens
and the public zone's, the deploy its deploy key, the people plays the hosted directory's admin
key. On the controller the secret lookup and the secret actions render a slot from that list
alone; a converge declares none
([../secret-store/ansible.md#lookup-secret](../secret-store/ansible.md#lookup-secret)). Every play
also gets `fundament_play.checkout`, as a converge gets `fundament_run.checkout`: the site
directory the snapshot was taken from, whose repository the store opens for
([../secret-store/index.md#whose-store-it-is](../secret-store/index.md#whose-store-it-is)).
Also `fundament_play.run`, the run's private directory, and `fundament_play.carried_hosts`, the
run's copy of the carried `known_hosts` file: a line a play writes there for a model host is
merged back at the run's end under the lock the run holds, as a first contact's is (the provision
of a short-lived cloud VM writes the key it made for the instance,
[../cloud.md](../cloud.md#a-host-born-with-a-key-of-the-controllers-own)). A play never calls
`fundament controller import-known-hosts`: it takes the lock its own run holds.

**The pack of a part.** `storage.pack_part`, started by `fundament part pack --site SITE/<part>`
([../operate/pack-part.md](../operate/pack-part.md)), is the one play whose run reaches hosts of
two loads: the part's, and one host of its site. The plan (`play.pack_binding`) reads both loads of
the snapshot and adds `fundament_play.pack` (what is sent; each end's address, login and the words a
message calls it; the ssh words a stream runs under) and two `ssh.End`: the site's host that is
read and the part's that is written, as `pack_source` and `pack_target`, which no model host is
called. Each gets a block of `ssh_config` ahead of the inventory's, keyed by its address, strict on
a file that holds the public half of its host key as its own load commits it and nothing else, and
offering its own load's automation key; the site's key is read through the site's view of the
store and joins the part's in the agent, which must then hold exactly the two. Refused in an agent
session, and for a site's path.

What it does not do:

- **No phase 0.** No pre-flight and no secret gate: a slot a playbook reads holds a value already, or
  the lookup fails naming it. Run a converge first where one is due.
- **No limit.** The hosts are the playbook's. A value it reads as a host pattern is passed as written,
  so name one host.
- **Probes** only the hosts a `-e` value names, and their jumps and nodes. Every other host stays under
  its strict `ssh_config` block and a changed key fails at its first task, not before the play.

`-e` outranks every projected variable, so a key is a lower-case name and refused when it is
Ansible's (`ansible_*`, reserved and magic names) or written by the projection on any host: exit 2.
Every value is a string under `!unsafe`, in `<run>/play.yml`, so it never renders.

## fundament controller

```
fundament controller [--site DIR] check
fundament controller [--site DIR] import-known-hosts FILE
fundament controller [--site DIR] rename-site [--from-domain OLD] [--check]
```

Code: `fundament_cli.controller`. The operator's verbs for a controller, a second one above all
([../operate/new-controller.md](../operate/new-controller.md)).

`check` is read-only: one line per prerequisite of a converge here, `ok:`, `limit:` or `finding:`
with its fix. The release against the site's pin; zensical, the `docs` extra `fundament doc --serve`
runs; `ssh`, `ssh-agent`, `ssh-add`, the rsync [fundament cp](#fundament-cp) finds (its path and
version, as information), `git` against the store's `MIN_GIT`, `git-crypt` where the store is one,
the programs the store names, and the `PATH`'s directories, each a finding where another account
than this one and root can change it, but `limit:` for what only administrator accounts can
change under `/opt/homebrew`, which does not change the exit
([../operate/new-controller.md#the-accounts-own-path](../operate/new-controller.md#the-accounts-own-path)); the [controller settings](#controller-settings),
the store refresh setting and the run's socket path lengths; the store's clone (path, remote,
upstream, behind, ahead or fresh against the remote's tip, unlocked, mode) and every other
provider's status; the automation key by `exists` only, never its value; the site checkout's
[boundary](#the-boundary) and its freshness against its upstream; the product checkout when run
from source; and per trust word the hosts whose key a converge would accept now
([Host keys](#host-keys): `ssh.trust` over the committed halves and the carried file, no probe).
The store's clone and the site checkout are two clones of two remotes, each reported from its own
configuration. A refusal that prints commands (a store, settings or a state under the bare site
name) prints them below its finding, one per line; while a run is open on that state, nothing but
the release and that finding is printed.
Each freshness is one `ls-remote`, no fetch: the line says `(ls-remote)`. Both
remotes are reached with the account's own URL rewrites and ssh command
([../secret-store/providers.md#hermetic-git](../secret-store/providers.md#hermetic-git)), and the
URL printed is the one contacted. The site's remote is read from a configuration its worktrees
share with agents, so only ssh and a local path are contacted, and a checkout configuration that
rewrites URLs or allows a protocol is not contacted at all. A site checkout without an upstream is stated, not checked. Exit 0 ready, 1
findings, 2 refused (usage, the site path, the site does not load). The site's `make init` runs
it, once `fundament` is on `PATH`.

`import-known-hosts` merges the carried file of another controller (its `<state>/known_hosts`,
copied over) into this one's, under the [run lock](#the-run-lock): only plain lines whose host
field is a model host, written as `<alias> <type> <key>`; every line carried here stays. It
prints `merged: <alias> <fingerprint>` per key and counts what it skipped: hashed lines, markers,
patterns, other names, lines without a key. A line whose key type is carried here, or earlier in
the file, for the same alias with another key refuses the whole import, naming both
fingerprints, and nothing is written. Exit 0 merged, 2 refused, 4 a run holds the lock.

`rename-site` moves, after the site's base domain changed, what goes by the old key
(`<site>.<old domain>`) to the new one: the store's settings file and checkout or keychain
service, the converge's settings, and the run state, of the site and of each part
(`fundament_cli.rename_site`, the store's part in `fundament_secrets.rename`). It finds the old
key by the root commit its settings file records, or takes `--from-domain`. It refuses where any
target exists, where the old settings record another repository or none, where a run, a session
or its agent is open on the old state (exit 4), and in an agent session. It copies into staging
directories of its own, opens the copy as the new store by the code a run uses and compares its
refs with the old store's, renames the copies into place with the store's settings file last, and
renames each old item to `<name>.moved`; nothing is deleted, the removal is printed one command per
line and `check` names each leftover until it is gone. `--check` changes nothing and prints the
plan and every refusal. Until it ran, the store is refused with exit 4 and this command printed
([../operate/change-base-domain.md](../operate/change-base-domain.md)).

## fundament ssh

```
fundament ssh [--site DIR] HOST [-t] [--at HOST=ADDRESS]... [--rekey HOST] [-- CMD...]
fundament ssh-config [--site DIR]
```

Code: `fundament_cli.ssh_session`. `fundament ssh` takes the operator to a model host by its name:
a shell, or `CMD`, as the host's login (root; a play target's own login) with the site's
automation key, the key a converge uses. No `~/.ssh/config` entry and no `known_hosts` of the
operator is read or written. One session, built only from the converge's own parts, in this order:

1. The site path and the [boundary](#the-boundary) (`checked_commit`): the site checkout on `main`,
   clean, outside every agent worktree; the product checkout too when run from source.
2. The [release pin](#the-release-pin) and the [settings](#controller-settings), then a session
   directory `<state>/ssh/s-<id>`, 0700, holding a flock for its life. Each start first
   clears every session directory whose flock is free (`ssh.clear_stale`: the agent emptied and
   stopped, the directory removed). It never lies under `<state>/run`, so a converge's sweep of
   dead runs never takes a live session, and it takes no run lock: a session writes nothing a
   converge reads, so it may run beside one.
3. The [snapshot](#the-snapshot) of the checked commit into the session directory, the model, the
   inventory.
4. The host: one the inventory lists in `unreachable` is refused naming its finding; a parked host,
   a device or an unknown name is refused.
5. The store, opened on the model just loaded (its view derives from it; the snapshot is not loaded
   a second time). No [store refresh](#the-store-refresh), whether or not the slots are present: a
   session works while the store's remote is down, and no git or keychain call but the reads
   below. The trap is a stale slot: a clone that lags a rotation serves the old value. The
   automation key's slot is pinned, so the login then fails closed; a play target's host-key slot
   that lags makes ssh refuse the host (`Host key verification failed`). `fundament controller
   check` names a clone behind; bring it to its remote's tip, or converge once.
6. The host keys (below), then the socket directory under `~/.local/state/fundament/secrets/.s/`
   as for a run ([The run directory](#the-run-directory)), the agent, [the way](#the-way-to-a-cloud-vm)
   to a host with more than one and then the session's `ssh_config`. The
   agent: `ssh.Agent` as in a run, the key read from the store into memory and piped into
   `ssh-add -t <agent_key_lifetime> -`, never on disk, then `Agent.verify` (exactly the public half).
7. ssh as a child. While it runs, INT and QUIT are its own (Ctrl-C reaches the remote side or
   stops ssh); HUP and TERM stop it. When ssh exits, or on HUP or TERM, the converge's teardown
   runs: `ssh-add -D`, the agent stopped, the session directory and its sockets removed. A parent
   killed with SIGKILL leaves the key in the agent for at most `agent_key_lifetime`; the next start
   clears it.

**The configuration** `<session>/ssh_config` comes from the run's own block writer
(`ssh.host_block`, `ssh.jump_command`; the run's file is unchanged by the split). One block per
pinned ssh host, `Host <host>.<site>` (a model name has no dot): `HostName` its address,
`HostKeyAlias` the host, `User` its login, strict on the session's files. A `fundament_jump` becomes
the runner's `ProxyCommand`, `<ssh> -F <session config> -W '[%h]:%p' <carrier>.<site>`, so the hop
takes the carrier's own block; every other block says `ProxyCommand none`. The defaults go under
`Host *.<site>`, never `Host *`: `IdentityFile public/site/automation-key.pub`, `IdentityAgent` the
session's socket, and the run's options (`IdentitiesOnly yes`, `ForwardAgent no`, `BatchMode yes`,
`PasswordAuthentication no`, `KbdInteractiveAuthentication no`), with `StrictHostKeyChecking yes`
instead of `accept-new`, and `ControlMaster no`, `ControlPath none`: no connection outlives the
agent. So there is never a password prompt, and `-t` asks ssh for a terminal for `CMD` (a shell
always has one).

**Host keys, never trusted on first use.** The keys are the converge's seed (`cli._seed`: the
committed halves from the snapshot, a play target's slot value from the store, read only for the
hosts the session connects through, the host and its jump: each read is a process of the provider) in
`<session>/known_hosts.seed`, and a copy of the carried `<state>/known_hosts`, only read: a host
with a half accepts it or the line carried for it, as in a run
([Host keys](#host-keys)); a host without a half its carried line; a play target its slot value
only. A host the converge would trust on first use (no half, nothing carried) gets no block, and a
session that needs it, itself, as a jump or as a guest's node, is refused with the fix: converge it
once, or `fundament controller import-known-hosts FILE`. A play target whose slot is empty is refused with exit 3, as in the converge. A host whose
slot key was delivered presents its half, so a slot key change needs no `ssh-keygen -R`. A
reinstalled host presents neither its half nor its carried line and ssh refuses it (`Host key
verification failed`); check its fingerprint out of band, then
`fundament converge --limit <host> --rekey <host>` installs the slot key again.

`--rekey HOST` reads a host that presents another key than the one committed for it, before
its converge installed the slot key (a rented VM born with its own key, half converged), without
a converge: the session accepts the key `HOST` presents for this session only, by the converge's
own probe (`cli.probe_host`, the same conditions and words: `HOST` is a host the session connects
through, the host itself, its node or its carrier, with a committed half). Before the command runs
stderr carries `probe: ...` with the presented fingerprint and `host key accepted for <host>: the
key it presented, for this run only (--rekey)`; the record's `rekey` field holds the same. A host
that presents its half or its carried line says so and nothing is accepted. The key is pinned in the
session's seed file only, removed with the session: nothing is carried (`<state>/known_hosts`
is unchanged), committed or stored, so the next session without the flag refuses the host again
until its converge installed the slot key. Check the fingerprint out of band first: the session
runs as root on whatever answered.

**A pct guest** (connection `community.proxmox.proxmox_pct_remote`) is reached the runner's way,
as root on its node: `ssh -t <node>.<site>` running `pct enter <vmid>`, or with `CMD`
`pct exec <vmid> -- CMD`, each word quoted for the node's shell (`pct exec` runs it without a
shell in the guest). No `ProxyCommand` into the guest's own sshd: that is a path the flows do not
admit. A guest whose run state is the operator's may be stopped; `pct` then says so. On an ssh host,
on a jump path and on a node alike, `-- CMD...` keeps every argument as given: each word is quoted
for the remote shell, so the command receives exactly the argv typed. Shell syntax (a pipe, a
redirect, a glob or a variable expanded on the host) needs `-- sh -c '...'`. A file goes to a
guest, or any host, with [fundament cp](#fundament-cp).

**The record.** One per session under `<output>/<id>/report.json`: the local user, the controller,
the host and the node or carrier it went through, the automation key's fingerprint, the commit,
start, end and exit, and `timing`: the monotonic seconds of each phase; never the command's text. The host's log cannot tell a session from a converge,
since both log in with the automation key; this record is the one place that can. Every session
ends with one stderr line naming the host, its exit and the record.

**Where the time goes.** `timing` in the record has one field per phase, in seconds: before
anything connects `boundary` (git checks of the checkout), `settings` (with the release pin),
`sweep` (stale sessions), `snapshot`, `load` (the model), `inventory`, `store_open`, `host_keys` (the
slot reads), `known_hosts` (files and `ssh_config`), `agent_start`, `key_load` (the key from the
store into the agent), `agent_verify`, and `before_connect`, their sum from the start of the
session to the record's `start`; then `ssh` (`cp`: `probe`, `transfer`, `digest`) and `teardown`.
A phase that raised is there too. Python's start and imports come before the first phase. To see
where a slow start goes: `jq .timing <output>/<id>/report.json`, the id and path on the last
stderr line.

Exit: ssh's own once it ran (255 its own failure); before that 2 refused (an agent session, usage,
the boundary, the pin, the host, a host key not pinned), 3 the automation key or a play target's
slot is missing, 4 the store is locked, denied or unreachable.

### Agents and fundament ssh

`fundament ssh` and `fundament cp` are the operator's; an agent session is refused, in this order
(a guard, not a proof, like the converge's boundary):

1. `CLAUDECODE=1` in the environment, refused first with exit 2: `refused: fundament ssh is the
   operator's: it holds the site's automation key, root on every host, and an agent session
   (CLAUDECODE=1) never runs it; fundament ssh-config shows what a session pins`. The workspace
   guard refuses a command that unsets or changes that variable.
2. The boundary: a site checkout in an agent worktree (`.claude/worktrees` or any linked worktree),
   off `main` or dirty is refused with exit 2 before the store opens.
3. In a sandboxed shell, the state: the session's lock under `<state>/ssh` lies outside the
   sandbox's write allow, so opening it fails (exit 1) before the store opens, as a converge's run
   lock does. Read from the sandbox's configuration, not tried.
4. The store: every path it trusts lies below the `secrets` segment the agent sandbox denies
   ([../secret-store/index.md#boundary-1-the-path-rule](../secret-store/index.md#boundary-1-the-path-rule)):
   `StoreDenied`, exit 4, before any key is read.
5. The sockets: they lie under the same segment, and the sandbox admits unix sockets under
   `/tmp/claude` only, so a sandboxed shell can neither make the session's socket directory nor
   start the agent there.

An agent may run `fundament ssh-config`.

### fundament ssh-config

Read-only: it prints what a session's configuration would hold for every host, from the working
tree and the carried file, never the store, and writes nothing. First the pinned keys, one comment
line per key with where it comes from (a committed half, a line carried here; a play target as
`pinned from the store at the session`); then the hosts no session of their own reaches, each with
the reason (a pct guest names its node and `pct enter <vmid>`; a host the converge would trust on
first use names the fix; a host without a connection names its finding); then the blocks with the
session's paths as placeholders (`<state>/ssh/s-<id>`). The blocks hold the model's addresses: for a
host with [more than one way](#the-way-to-a-cloud-vm) a comment line names the others, since only
a session probes. Connections through that text need
`fundament ssh`: the key is in the session's agent only while the session runs. Exit 0, or 2 when the
site path is refused or the model does not load.

Not verified: no session reached a host here. The configuration was resolved with `ssh -G` and the
agent's lifetime run against a stand-in for ssh (`tests/cli/test_ssh_session.py`).

## fundament cp

```
fundament cp [--site DIR] SRC DST [--owner USER[:GROUP]] [--mode MODE] [--delete]
             [--at HOST=ADDRESS]...
```

Code: `fundament_cli.cp`. One copy between this controller and a model host, `HOST:PATH` on one
side: a word whose part before the first `:` is a model name (`./a:b` names a local file with a
colon). It runs in a [fundament ssh](#fundament-ssh) session for the one copy: root with the
automation key in a short-lived agent, every host key pinned and none trusted on first use, the
runner's jump path, a pct guest through its node, the same refusals in an agent session. DST names
the exact target: a file is never placed into a directory of that name, and a directory's contents
land in DST. A host's path is absolute, without `..`, whitespace or shell syntax: rsync hands it to
the host's shell unquoted.

The copy first probes the target over the session, by exit code only: whether it has rsync, whether
the path is a directory. Then:

| Copy | Way |
|---|---|
| A file to a host with `--owner` or `--mode`; any file to a pct guest; a file to a host without rsync | streamed over ssh into `install -m MODE [-o USER] [-g GROUP] /dev/stdin DST`, on a guest inside `pct exec <vmid> --` on its node: owner and mode right at once, no temporary file on the node, no rsync on the target |
| A file to a host without `--owner` and `--mode`; a directory to a host; a pull from a host | rsync, its remote shell the session's `ssh -F <session config>`; after a push, owner and mode over the same session: `chown [-R] USER[:GROUP] DST`, `chmod MODE` on the file or on each file of the directory |
| A directory to a pct guest; a pull from one | rsync through the node: remote shell `ssh -F <session config> <node>.<site> pct exec <vmid> --`, host part `rsync:`, `--rsync-path=` empty, so the node runs `pct exec <vmid> -- rsync --server ...` |
| A target without rsync | a pulled file streams out with `cat`; a directory is refused: converge the host once, the base role installs rsync |

Without `--mode` a streamed file takes the source's mode less group and other write; a file pulled
by stream is 0600. rsync gives a new file the source's mode as the target's umask allows, so keep a
key file 0600 on the controller. `--delete` is for a directory and only when given; `--owner` and
`--mode` are refused on a pull. The target's directory must exist:
`fundament ssh HOST -- install -d -m 0755 <dir>`.

On a Mac controller the runs of Ansible carry `OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES`: a task that makes HTTPS calls in a forked worker (the one that asks a hosted directory) is otherwise aborted by the Objective-C runtime ("a worker was found in a dead state"). Proxy settings are left as the caller has them.

The controller's rsync is the one on `PATH`; on macOS that is openrsync (protocol 29, "rsync version
2.6.9 compatible"), and the copy uses only options it has: `-c`, `-r`, `--delete`, `-e`,
`--rsync-path`. Owner and mode are never rsync options. `fundament controller check` names the
rsync it finds, as information; without one a file streams and a directory is refused.

**The record** `<output>/<id>/report.json`, as for a session, adds the source, the destination, the
owner, the mode, the way (`rsync` or `stream`) and per file its target path, size and sha256, never
the content. rsync runs without `-v`, so no file list reaches a log.

Placing files on a container guest, a key for a service account and a certificate:

```
fundament ssh <guest> -- install -d -m 0755 /etc/<service>
fundament cp service.key <guest>:/etc/<service>/service.key --owner <account>:<account> --mode 0600
fundament cp service.pem <guest>:/etc/<service>/service.pem --mode 0644
```

Measured: the stream into `pct exec` passes stdin whole (`ssh root@<node> 'pct exec <vmid> -- sh -c
"cat > <path>"' < <file>`, three files on two container guests). Not measured: stdout through
`pct exec`, which rsync's protocol and a streamed pull from a guest need, so a directory to a guest
and every pull from a guest wait on the operator's check, run on the controller in a site checkout
on `main`:

1. `mkdir -p /tmp/fcp/d && echo one > /tmp/fcp/d/a && echo two > /tmp/fcp/d/b`
2. `fundament ssh <guest> -- cat /etc/hostname` prints the guest's name: stdout passes.
3. `fundament cp /tmp/fcp/d <guest>:/root/fcp` exits 0, and its record lists `a` and `b` with
   the sha256 that `shasum -a 256 /tmp/fcp/d/a /tmp/fcp/d/b` prints.
4. `fundament ssh <guest> -- sha256sum /root/fcp/a /root/fcp/b` prints the same sums.
5. `fundament cp <guest>:/root/fcp /tmp/fcp/back` exits 0, and `diff -r /tmp/fcp/d
   /tmp/fcp/back` prints nothing.
6. Clean up: `fundament ssh <guest> -- rm -r /root/fcp`, then `rm -r /tmp/fcp`.

A failure of rsync's protocol shows as `error: unexpected end of file` or a hang in step 3 or 5;
record the output. Exit: the failing step's code (rsync's, ssh's or the remote command's); before
any step as for `fundament ssh`.

## A pct guest

A container the rules admit no ssh to is reached through its node, as `guests.connection` says
([../model/virt.md#connection](../model/virt.md#connection)): connection
`community.proxmox.proxmox_pct_remote`. A guest with an ssh flow takes ssh; its first contact is still
`pct`, since `lxc_container` bootstraps it on its node before the first ssh
([../virt.md#lxc_container](../virt.md#lxc_container)), so the node comes first.

That plugin is paramiko's, which reads the operator's `~/.ssh`. The configuration's
`paramiko_connection` section keeps it on the run's trust: a `proxy_command` running the run's `ssh`
with its `ssh_config`, so the node's key is judged as any host's, with the session inside that hop
checking and recording no key and searching none. The agent holds the one key. A node's sshd must
admit local forwarding, which `ssh_server` does. The report names the node, not the guest. A guest
whose node has no connection is a finding with the node's reason.

Not verified: these options were read back through ansible-core's configuration; no `pct` connection
ran.

## The boundary

No agent-written code may run in the process that holds the store
([../secret-store/index.md#boundary-2-the-converge](../secret-store/index.md#boundary-2-the-converge)).
`boundary.checkout_refusal` checks the visible half of that before the store opens,
with no override. HEAD is read before and after the whole check and must be one
commit on `main` both times; that commit is what the snapshot exports.

Both checkouts are refused when:

- the path is not its real path, or has a `.claude/worktrees` segment;
- it is a worktree, a gitfile `.git`, a git dir elsewhere, or `core.worktree` moves it;
- HEAD is not `refs/heads/main`;
- an index entry carries a flag that hides an edit (assume-unchanged, skip-worktree),
  or a gitlink exists;
- `info/exclude` or `info/attributes` holds a pattern;
- any file is changed or untracked;
- a `refs/replace/` ref or `info/grafts` exists;
- any `filter.*` key is configured: a filter driver would run a program on status.

The site checkout besides, on the site directory and what it reads beside it
(`boundary.Shared`: a shared roles directory, every file of which counts as read):

- an ignored file a reader of the site reads (`loader.layout_reads`); other ignored
  files pass;
- any link: in HEAD's tree, on the way from the checkout's top to the site directory,
  or anywhere under it, ignored or not, dot directories included (a `.venv` link
  refuses the run);
- a `text`, `eol`, `crlf`, `ident`, `working-tree-encoding` or `filter` attribute on a
  site file.

The site directory may be a subdirectory of its checkout; the whole checkout is
checked. Git runs hermetically, every call under a deadline. It is a guard, not a
proof: HEAD is checked by name, so a branch named `main` without upstream passes.

Public halves the gate writes into `public/` dirty the checkout, and the next run is
refused until the operator commits them; the report lists them.

### The snapshot

`snapshot.export_site` writes the site subtree of the pinned commit into
`<run>/site/<the site's path in its checkout>` from raw blobs, read-only, each
blob's hash verified, refusing links, gitlinks and colliding paths; the roles
directory a site shares (`site.yml site_roles`,
[../model/site-roles.md#shared-between-the-sites-of-one-repository](../model/site-roles.md#shared-between-the-sites-of-one-repository))
goes beside it at its own path; a `.git` directory marks `<run>/site` as the
top, so the loader resolves `site_roles` in the snapshot as in the checkout. A part of the
site lies inside its directory ([../model/part.md](../model/part.md)) and is carried with it. An
edit, a commit or an ignored file in the worktree after the check never reaches
the run. Every reader
takes the snapshot: `load_site`, the store's view, the public halves, the inventory
source, the pre-flight, the gate, every lookup, the copy of a site role to its host.
Writes go to the real checkout: the gate's public halves.

### The product checkout

The snapshot covers the site only. From a source checkout the product loads from
that checkout during the run; it keeps the boundary check before the run and the
pre-flight's recheck from the child. An installed release has no such window.

## Controller settings

`~/.config/fundament/secrets/converge/<site>.<base domain>.toml`, optional, held to the same path
rule, owner and mode as the store's settings file, since it decides where the run's
configuration and the carried `known_hosts` live. Keys and defaults:
`settings.load_run_settings`. File and default state go by the store's key (`SiteInfo.key`, the
site's name and base domain), so two sites of one name share neither the run lock nor the carried
host keys. Where the store's settings file records another repository under that key, both are
refused before they are read
([../secret-store/index.md#whose-store-it-is](../secret-store/index.md#whose-store-it-is)). A change of
the base domain moves them to the new key with [`rename-site`](#fundament-controller).

- `state` - the run lock, the carried `known_hosts`, the run directories; default
  `~/.local/state/fundament/<site>.<base domain>`. A site that names one shares it with every
  site that names the same.
- `output` - the kept outputs of each run; default `<state>/out`.
- `agent_key_lifetime` - how long the agent holds the key: a run's bound.
- `store_refresh` - default `true`: every run brings the store's clone to its remote's tip
  before it reads the store ([The store refresh](#the-store-refresh)). `false` for a controller
  that works alone offline; every report then says the refresh was skipped.

Both directories are absolute, their own real path, under the caller's home and outside
the site and product checkouts. They hold no secret, so they lie outside the store's
`secrets` segment and every tool can read a run's log; only the sockets lie under
`~/.local/state/fundament/secrets/`.

Settings or a state under the bare site name, the place of earlier releases, are never used. They
are refused with exit 4, the old paths and the operator's `mv` commands, one per line; nothing is
moved. While a run or a session may be open there, by its lock or by its agent's socket, the
refusal says so instead and prints no command. `fundament controller check` prints the same
with the store's commands:
[../operate/repin.md#a-site-goes-by-name-and-base-domain](../operate/repin.md#a-site-goes-by-name-and-base-domain).

## The run directory

`<state>/run/<run-id>`, 0700, removed on every exit. It holds the generated
configuration, the inventory source, `run.yml` and `limit` (a play's `play.yml`), `ssh_config`, the run's
`known_hosts` files, each host's site role params (a secret's ref, never its value) and the snapshot. The agent socket
and control paths live apart under `~/.local/state/fundament/secrets/.s/`, under the
store's path rule since the agent is root on every host, short enough for `sun_path`; a home too long is refused.

Outputs go to `<output>/<run-id>/` and are kept: `ansible.log`, `play.json`,
`report.json`, `report.txt`. Nothing removes them. A [fundament ssh](#fundament-ssh) or
[fundament cp](#fundament-cp) session lives apart, in `<state>/ssh/s-<id>`, and keeps its record in
`<output>/<id>/report.json`.

### The run lock

`settings.RunLock` is a flock on `<state>/lock`: one run per site and controller, for
`converge`, `play`, `ca list` and `ca revoke` alike. Once the lock is taken the runner writes its
holder into the file, and adds the child's pid when `ansible-playbook` starts:

```
pid 4711 on ctl1, user op: converge run 20261126T143300Z-1a2b since 2026-11-26T14:33:00Z, ansible-playbook pid 4730
```

A second run on this controller is refused with exit 4 and names that line:
`<state>/lock: another run of this site holds the run lock on this controller (...); the lock
goes with the last process holding it, the runner or its ansible-playbook, so it is never
stale: wait for that run, or stop it`.

The lock's descriptor goes to `ansible-playbook` (`pass_fds`), so a runner killed alone
with SIGKILL leaves the lock with its still running child: the next run is refused before it
clears the dead run's directory and empties its agent. The runner never unlocks: the flock
belongs to the open file description, so unlocking the runner's descriptor would free it
under a living child; closing it frees the lock once the last holder is gone. With the lock
held, every other run directory is a dead runner's and is removed.

The lock does not cross controllers: two controllers never converge one site at the same
time, by the operator's rule ([../operate/new-controller.md#two-controllers-one-site](../operate/new-controller.md#two-controllers-one-site)).
`fundament controller import-known-hosts FILE` takes the same lock.

## The store refresh

Every run (`converge`, `play`, `ca list`, `ca revoke`, `--check` included, since the secret gate writes
there) brings the store's clones to their remotes' tips right after it opens the store, before
the host-key slots, the automation key and the secret gate read it (`cli.refresh_store`,
`Store.refresh`). Without it a controller that last pulled before another wrote would deploy an
old value, or mint a credential a second time. The git-crypt provider takes the store's lock,
requires a clean tree, fetches and rebases under the store's marker: the transaction's own pull
([../secret-store/providers.md#the-transaction](../secret-store/providers.md#the-transaction)),
which on a clone without commits of its own is a fast-forward. The report says what was done
(`store refresh: git-crypt: origin/main fast-forwarded from ... to ...`). A provider without a
copy of its own (the keychain) does nothing.

A clone only ahead of its remote (a write whose push failed, a minted value among them) holds
everything the remote has: the run goes on, nothing is pushed, and the report says
`store refresh: git-crypt: the clone holds <n> commit(s) its remote lacks; the next store write
pushes them`. The run's end [names them and asks](#the-end-of-run-check).

Refused with exit 4, nothing changed:

- a remote out of reach: `store refresh: the store's remote origin (<url>): git fetch failed:
  <git's error>; the run is refused before the secret gate, which would read a clone that may lag
  its remote. A controller that works alone offline sets store_refresh = false in <settings file>`;
- a clone that diverged from its remote, each holding commits the other lacks, never merged or
  reset: `store refresh: <clone>: HEAD <commit> and origin/main <commit> have diverged, ...`,
  resolved by hand in the clone (`git pull --rebase`, then `git push`);
- a ref that the clone's commit holds, or the remote's tip would bring, and that is not encrypted
  there: `store refresh: <ref> (commit <commit>): not encrypted in <commit> of <clone>, ...`
  ([../operate/failed-converge.md#a-value-that-is-not-encrypted-in-the-commit](../operate/failed-converge.md#a-value-that-is-not-encrypted-in-the-commit)).

`store_refresh = false` in the [controller settings](#controller-settings) skips the refresh;
every report then has the line `store refresh: skipped: store_refresh = false in <file>`.

## The end-of-run check

A write that stays in one controller's clone is read by no other controller. So every run that
opened the store ends by saying which commits the clone holds and its remote lacks
(`cli.run_verb`, `Store.unpushed`): `converge`, `play`, `ca list`, `ca revoke` and the plays of
`person status` and `person offboard`, each run of `part build` its own; failed runs and
`--check` too. A run refused before it opens the store has nothing to check. Nothing is
fetched: the answer is what the remote lacked at the clone's last fetch or push, so it is given
offline as well. The lines close the report:

```
store unpushed: git-crypt: the clone <dir> holds 2 commit(s) its remote origin lacks:
store unpushed: git-crypt:   <commit> secret: replace host/fw/config-snapshot
store unpushed: git-crypt:   <commit> secret: put host/hv1/zfs-key-tank
```

With a terminal (stdin and stderr both one, and no `--json`) the run then asks, after the
report:

```
git-crypt: push the 2 commit(s) now? [y/N]
```

`y` or `yes` pushes them under the checks of a store write
([../secret-store/providers.md#the-transaction](../secret-store/providers.md#the-transaction)),
rebasing as one does. The outcome is printed and joins the report:

| Case | Line |
|---|---|
| pushed | `store push: git-crypt: pushed 2 commit(s)` |
| the push failed (remote out of reach or refusing, a conflict, an unclean checkout) | `store push: git-crypt: not pushed: <why>; the commits stay in the clone` |
| any other answer, end of input, Ctrl-C | `store push: git-crypt: not pushed; the next store write pushes them` |
| no terminal, or `--json` | no question: `store push: git-crypt: not pushed (no terminal to ask); the next store write pushes them` |

The exit code is the run's own in every case, whatever the answer or the push's outcome. A clone
that cannot be read (locked, mid-rebase) says `store unpushed: cannot be checked: <why>`. A
provider without a copy of its own (the keychain) says nothing.

## Hermetic Ansible

Every setting that can load code or decide what runs is fixed in an `ansible.cfg`
the runner generates; the list with reasons is `ansible_cfg.settings`.

- **Paths.** Ansible's home and temp in the run directory; the collection path the
  release's own root (package data of the `fundament-cli` wheel, else the source
  checkout's `collections/`); role, library and plugin paths at a directory that
  never exists.
- **Inputs.** One inventory source, only `fundament.core.site` enabled, vars plugins
  off, so no `host_vars/` or `group_vars/` is read.
- **Facts.** `inject_facts_as_vars` off: a site role can replace the Python on its
  host, and an injected fact would outrank an inventory variable of its name. Product
  roles read `ansible_facts[...]`.
- **Connection.** Pipelining on (`secret_file` requires it), the ssh executable
  absolute, ssh arguments naming the run's `ssh_config`.
- **Safety.** Debug off, host key checking on, force handlers.

The child is `sys.executable -I -m ansible playbook fundament.core.converge -e
@<run>/run.yml --limit @<run>/limit`. Its environment drops `ANSIBLE_*`, `PYTHON*`,
the agent's variables, `EDITOR`, `PAGER` and a shell's startup inputs; sets
`ANSIBLE_CONFIG`, `SSH_AUTH_SOCK`, `SHELL` (POSIX `sh`, since ssh runs a
`ProxyCommand` as `$SHELL -c`); keeps `HOME` and `PATH`. Every `ssh`, `ssh-agent` and
`ssh-add` the runner starts gets the same scrubbed environment.

Ansible starts only under a UTF-8 locale. A caller's locale that is one stays; under any
other (`LC_ALL=C`) the child gets `LC_ALL` set to `C.UTF-8`, or to `en_US.UTF-8` where the
platform lacks the first.

`run.yml` is written with the `!unsafe` tag on the one `fundament_run` mapping, so it
is data and never renders. A collection declares `requires_ansible` in
`meta/runtime.yml`: without the file the mismatch setting passes silently.

### What the release carries

The `fundament-cli` wheel ships every collection under `ansible_collections/`: `fundament/*` and the
external ones `fundament.core`'s `galaxy.yml` depends on, with theirs. A controller installs the wheel and
needs nothing from Galaxy itself, which a hermetic run could not read anyway: the release's root is its
only collection path.

Beside them the wheel carries the product's hand-written docs under `fundament_cli/product/`: `doc/`
without `generated/`, and `model/README.md`, listed by the build hook `python/cli/hatch_build.py`.
`release.doc_root()` finds them, or a source checkout's `doc/`, and `fundament doc` copies them under
`product/` of every site's tree and of the `--reference-only` tree, so the handbook links the pages of the
release the site runs. Links into `doc/generated/` point at the tree's own `reference/` and at an ADR
index the tree builds from the ADRs' front matter, `model/README.md` becomes `product/site-model.md`, and
a link the tree cannot resolve keeps its text, unlinked.

- `galaxy.yml`'s `dependencies` is the one home of the ranges.
- `collections/requirements.lock.json` is what they resolved to, transitive dependencies included:
  `make collections/lock` rewrites it, with `ansible-galaxy`.
- `make collections/vendor`, which `make sync`, `make test` and `make wheels` run, installs the lock's
  versions under `collections/`, gitignored but for `fundament/`, and lists them. So a source checkout
  has one collection root too. The tarballs come from `ansible-galaxy collection download` into
  `.cache/galaxy/<lock digest>` of the main checkout (beside the git common directory), shared by
  every worktree, and install from there with `--offline`. It needs `galaxy.ansible.com` and its
  download host only when no worktree fetched this lock yet, and retries, since a proxy may cut a
  Galaxy response short. It installs into a
  staging tree under `.cache/` and swaps that in only when every collection of the lock installed:
  a failure leaves the vendored collections as they were and says so.

Before any store is opened, `release.dependency_refusals` refuses a release whose root lacks a
dependency `galaxy.yml` names, or carries one outside its range, by name and range; a missing one would
otherwise fail mid-play on a module's name. Beside it `release.kit_refusals` refuses a release without the host kit
`fundament.linux.host_kit` ships (the `fundament_host` wheel under its `files/wheels`, untracked, and
`files/envs/core`): in a source checkout `make wheels` or `make kit` (which `make sync` runs) builds it;
an installed release without it is a broken wheel. Both run for `converge` and `play`, exit 2.

### Roles from the release

`include_role` resolves an unknown name as a path, and a path would load site content
into the process that holds the store. So each row of `fundament_run.tier_roles`
carries `run`: the role itself for a product role, `fundament.linux.site_role` for a
site role, and the name of a site role never reaches `include_role`. Before any run
file is written, `release.role_refusals` checks the `run` of every role of every tier
role order: a collection role name, in a release namespace, its collection carrying
`galaxy.yml` or `MANIFEST.json`, the role directory inside the collection root. A
collection missing from the release fails per role, by name.

Then `site_role_problems` reads the snapshot's `collections/`
([../model/site-roles.md#the-tree-check](../model/site-roles.md#the-tree-check)). Any
of these stops the run with exit 2.

## Site roles

A site's own role lives under its `collections/` and runs on its host, never in the
child: [../model/site-roles.md](../model/site-roles.md) says what it may hold,
[../linux.md#site_role](../linux.md#site_role) how it runs. A host that runs one needs
`ansible-core` from its distribution. A play target's site roles run on its carrier
from [`fundament play linux.site_roles`](#fundament-play), never in a converge.

## The inventory plugin

`fundament.core.site` is the run's one inventory, a wrapper over `inventory(site)`
([../model/inventory.md#the-projection](../model/inventory.md#the-projection)). Refused
before any host is added: a relative or linked site, `host_vars/` or `group_vars/`
beside the source, a second source. A `ModelError` is a parser error listing every
problem. SSH options are the run's `ssh_config`, never inventory variables.

Where the runner chose another way than the model's to a host, the source carries `ways`, and the
plugin applies them to the projection (`inventory.rerouted`, the runner's own reading): the host's
`ansible_host`, the jump of every host behind it, a spoke's hop through its gateway.

The source also carries `as_of`, the committer time of the pinned site commit, UTC to the
second (`boundary.commit_time`); the plugin loads the site with it, and a binding reads it
as `Site.as_of`. It moves only with the commit, so a value derived from it makes no change
on its own ([../model/approvals.md#directoryjson](../model/approvals.md#directoryjson)).

`ansible-core` treats inventory values as data. Only the secret lookups the projection
recorded (the lazy become password, a product role's bound secret) render, and only where
the value equals `lookup_expression(ref)` byte for byte. A site role's secret is none of
them: it reaches the inventory as its ref under `fundament_params`, flat or login -> ref,
and is resolved on the host by `fundament.core.site_params` from the refs file the runner
writes ([Site roles](#site-roles)); the projection refuses any value that is not plain
data before the plugin sees it. Whatever resolves a ref at run time, the lookup, a
`secret_file` or `site_params` task, reads it only from the scope of the host the value
reaches, `host_slots` of the site the play variable `fundament_site_dir` names, before the
store is read ([../secret-store/ansible.md#lookup-secret](../secret-store/ansible.md#lookup-secret)),
so a site role or a binding defect cannot place another host's secret.

`site.connection_refusal` re-checks each connection variable before Ansible sees it,
since the ssh plugin puts `ansible_user` into its command line unescaped. Refused too:
a host named in `inventory.RESERVED_HOSTS`, keys starting `_`, magic names, any
`ansible_*` key the projection does not write, an `ansible_host` that is loopback,
unspecified, link-local or multicast.

### No delegation

A product role delegates only where the task cannot run on its target: to the reserved
`localhost`, or to a host a per-host input names; never to a literal inventory name.
ansible-core resolves a delegate by inventory name, so a site host named like the
controller would answer for it. A role that needs the controller's files uses
[fundament.core.controller_files](../core.md#controller_files). The role-surface check
refuses `delegate_to`, `local_action` and `delegate_facts`; each use is an exception
with its reason in `fundament_model.rolesurface`, pinned by task digest or, for the
appliance roles and the pack of a part, per role.

## SSH

### The agent

`ssh-agent -D -a <socket dir>/a`, a child of the runner. The automation key
(`site/automation-key`) is read from the store in the runner's memory and piped into
`ssh-add -t <agent_key_lifetime> -`, never written; missing is exit 3. The agent must
then hold exactly the public half `public/site/automation-key.pub`, else exit 1. The pack
of a part holds the site's key beside the part's ([fundament play](#fundament-play)).

### ssh_config

Passed with `-F`, so neither the operator's nor the system file applies. One block per
ssh host, keyed by address, `HostKeyAlias` the model name; two ssh hosts on one address
are refused. A `fundament_jump` becomes a `ProxyCommand` running the same ssh with the
same file, forwarding to `[%h]:%p`. Every site string written goes through the writer's
own check (`ssh.config_word`, `address_word`, `alias_word`): a refusal names host and
field, exit 2. `Host *`: only the automation key, batch mode, the run's known-hosts file,
no forwarding, no host key updates.

### The way to a cloud VM

A [cloud VM](../model/cloud.md#cloud-vm-placement) is projected at its tunnel address, which exists
only while its tunnel does. Where the controller sits in a pool that ends on a cloud VM, a gateway
whose responder is down takes the pool with it: the gateway is then reached on its public side,
where [its door](../network.md#the-ikev2-responder-of-a-linux-host) is open, and what lies behind it
through it. `converge`, `play`, `ssh` and `cp` choose by one rule (`converge.ways.choose`), after
the agent holds the key and before the play or the session:

| Way | To | Where it comes from |
|---|---|---|
| tunnel | the model's address, directly | `connection` |
| through the gateway | the model's address, hopping through the gateway on the gateway's own way | a cloud VM or other WireGuard peer of a gateway whose pool the controller sits in (`fundament_behind`, [../model/virt.md#connection](../model/virt.md#connection)) |
| public | the addresses the controller's resolver gives for the host's first public name | a cloud VM's `names` with `public: true` (`fundament_public`) |

- The way taken is the first that presents a key the controller knows for the host (its public half or
  a carried line), tried in the order tunnel, through the gateway, public.
- A host no key is known for yet is a first contact, and the public side is tried first: public,
  tunnel, through the gateway. The host `--rekey` names is tried the same way.
- `--at HOST=ADDRESS` states the way to a cloud VM, and nothing is probed to choose it: the provider's
  address at the first contact before the public record answers, or any later time the name does
  not. Refused for a host that is no cloud VM, or none the run connects to or may hop through.
- A run on a host behind a gateway takes `--at <gateway>=<address>` where a key of the gateway is
  known here: the first contact of the gateway is a run on the gateway itself. It is taken also
  where the host then answers at its tunnel address, so the same command holds once the VPN is up.
  Refused where `--at` states the way to every host behind it, since no hop is left.
- No way answers: the run dials the tunnel address, and the report names what was tried. A key that
  answers but is not the host's is the run's [host-key refusal](#host-keys).

A probe is a key exchange with public-key authentication off, as the host-key probe; an address
that drops it costs 10 seconds. Every connection checks the host's key under the host's name
(`HostKeyAlias`), whatever address it dials, so the public way is trusted exactly as the tunnel:
a later contact there checks the committed half or the carried line, and nothing is trusted on
first use again. A guest of the gateway and a `pct` guest of a cloud node follow their parent's way.

The report has one `way to <host>:` line per host with more than one way: the way taken and why.
A session prints it where the way is not the tunnel and keeps it in its record (`ways`). A play
also chooses the way to every host it reaches without being told its name: a cloud VM that is an
IKEv2 responder (a revocation or a leaver reaches it), the online signer, and the directory's
servers on a directory site, where a key of it is known. `--at` for one of those that has no known
key and that no `-e` value names is refused with that reason: a play makes no first contact with it.

A way holds for the whole run. A responder that starts during a run closes the door within a
minute: an open connection survives, a new one to the public address does not, and the hosts that
need one fail as unreachable. Connect to the VPN and run again.

### Host keys

The trust of every contacted host is decided before the play (`ssh.trust`), from two
files:

- **The seed file** `<run>/known_hosts.seed`: one line per key the site holds, a managed
  host's public half from the snapshot and a play target's imported slot value.
- **The carried file** `<state>/known_hosts`, never in the site or the store; a line
  counts only for its own alias. Model hosts' lines are merged back on every exit. A
  marker, pattern or host-list line is the operator's, carried untouched. A hashed line
  names no alias: while one exists, a host with nothing else reads `hashed-line-present`.
  The file is per controller; another controller's comes over with
  `fundament controller import-known-hosts FILE` ([fundament controller](#fundament-controller)).

| Host | Block | Accepted | Trust word |
|---|---|---|---|
| Play target with a slot value | strict, seed file only | its imported slot value | `slot` |
| Managed host with a public half | strict, seed then carried | its half, or the line carried for its alias | `half`, `carried-pre-delivery`, `unprobed`, `refused` |
| The host `--rekey` names, presenting neither | strict, seed then carried | the key it presented, pinned in this run's (or `fundament ssh` session's) seed | `rekey` |
| Managed host without a half, a line carried | `accept-new`, carried first | the carried line | `carried`, `unprobed`, `refused` |
| Managed host without a half, nothing carried | `accept-new`, carried first | the first key it presents | `first-use`, `hashed-line-present` |
| Play target without a slot value | scanned, refused with exit 3 | nothing | - |

A host with a half accepts the carried line because a host keeps the key it was born with
until its converge installs the slot's (`fundament.linux.ssh_host_key`); the report lists
such hosts as `host key delivery pending`. A short-lived cloud VM at Verda
(`presence: ephemeral`) is born with a key the provision made for it, whose line the provision
wrote into the run's copy of this file and this run's end merged back: its first probe reads
`carried-pre-delivery` (with a half) or `carried` (without), never a key to check out of band
and never `--rekey` ([../cloud.md](../cloud.md#a-host-born-with-a-key-of-the-controllers-own)). A container its node created after its half was
committed is born with the slot's key ([../virt.md#lxc_container](../virt.md#lxc_container)):
its first probe reads `half`. A probe that shows the half drops the host's
carried line at the merge, so the key from before delivery is never accepted again.

**The probe.** Each contacted host with a half or a carried line gets a key exchange
before the child starts, public-key authentication off. Neither half nor line matches:
`refused`, exit 3, naming the fingerprints. Without the probe an impostor fails only at
its first task, after the play started.

**After a reinstall** the host presents a new key, neither its half nor its carried line:
the probe refuses it. Check the new key out of band (the console, `ssh-keygen -lf
/etc/ssh/ssh_host_ed25519_key.pub` on the host), then converge that host once with

```
fundament converge --limit <host> --rekey <host>
```

`--rekey` names one host with a committed half. Its probe's key is pinned in this run's
seed only (trust word `rekey`, the fingerprint on the probe's report line), its carried line
is dropped, and its converge installs the slot key, so the half is true again. The next run
without the flag accepts the half only. A host without a half is trusted on first use once
`ssh-keygen -R <host> -f <state>/known_hosts` removed its line. For a play target, after
checking the scanned fingerprint:

```
fundament secret put <host-key ref> --from-file <file>
```

## converge.yml

`fundament.core.converge`, run only by the runner. Phase 0 runs on every host of the run,
without facts, `any_errors_fatal`, tagged `always`:

1. `fundament.core.preflight`, `run_once`, a thin action over
   `fundament_cli.converge.preflight.check`, the one runner module the collection imports.
   It refuses a `site_dir` that is not the runner's snapshot, loads the site and the store,
   and refuses, naming host and rule:
   - a host outside the model, or a play host that is no run target;
   - more or fewer than one site directory among the play's hosts;
   - a product checkout the boundary now refuses;
   - a tier differing from `fundament_run.tiers`;
   - a target or `hub_only` host in `unreachable_targets` or with a refused input
     ([../model/inventory.md#refused-inputs](../model/inventory.md#refused-inputs));
   - a target without `ansible_host`;
   - `fundament_run.slots` or `awaited` other than `run_slots` and `awaited_slots`
     recomputed from the model;
   - a play target whose host-key slot is in the run's slots and empty.

   A refusal or a model error sets `fundament_exit` 2, an unavailable store 4.
2. `fundament.core.secret_gate`, `run_once`, with the run's slots, its `awaited` ones and
   `public_dir` the checkout's `public/`: a limited run creates values for its own hosts
   only, and a `stop` slot of a host outside the run does not stop it
   ([../secret-store/ansible.md#secret_gate](../secret-store/ansible.md#secret_gate)).
   Under `--check` too: it creates a missing `generate` slot (the report names it on a
   `generated:` line, its public half is to commit) and stops on a missing `stop` slot.

Then one play per tier, in the model's `TIERS` order, with `hosts` from
`fundament_run.tiers`, facts gathered, `force_handlers`. The roles of a tier run wave by wave
(`fundament_run.waves`, `tasks/roles.yml`): a host that writes a slot applies its roles before
the hosts of its tier that read it
([../model/secrets.md#a-slot-a-converge-writes](../model/secrets.md#a-slot-a-converge-writes));
a run without such a pair has one wave. The include loop runs over
`fundament_run.tier_roles[<tier>]` for the roles in the host's `fundament_roles`, including
each row's `run`, tagged through `apply` with the row's tags, its phase and its role name.
Host lists come from the runner, not from groups: under `host_pattern_mismatch=error` a
group that never formed fails the run, while an empty list matches nothing.

A `hub_only` host runs phase 0 and its tier play but no role until roles carry a hub marker.

The last play fails for each on-demand guest a tier left out as `not read`
([Targets and hubs](#targets-and-hubs)). It is last because a play whose every host failed ends the run.

### The package lists

A task of every tier play, after the OS gate and before the roles, `tags: always`: the role
`fundament.linux.package_lists`. On the Debian family it runs `apt-get update --error-on=any`
where the host holds no list or its last successful refresh (apt's
`periodic/update-success-stamp`, which the module writes) is older than an hour; the same
refresh runs in a check run, since Ansible's check mode never asks the sources and an install
would resolve against empty or old lists. It is the one thing a check run does to a host
([../adr/check-run-refreshes-the-package-lists-and-nothing-else.md](../adr/check-run-refreshes-the-package-lists-and-nothing-else.md)):
the task name says it changes only the lists, a check run adds a line that it refreshed them, and
it is not counted among the changes a real run would make. A real run counts it where a list
differs. A source that cannot be reached fails the task by its name, in either mode; Proxmox's
enterprise archive alone is a warning, since `proxmox` disables it later. A `hub_only` host and a
host of another family get nothing; dnf asks its sources itself when it resolves a transaction.
The playbooks of `fundament play` that install on a host start with the same role.

What a first check run may still stop at: a host without `python3-apt` (the `apt` module
refuses check mode there rather than install it), and a role that installs from a source the run
itself adds, which a check run announces and does not write.

### The OS gate

The first task of every tier play, `tags: always`, an assert over the facts and the host's
`fundament_os`: `distribution` is in `fundament_os.distributions`, and
`distribution_version` plus a dot starts with `fundament_os.release` plus a dot. So 12 is
not 120, and a point release 12.5 passes as 12. Facts still choose `apt` or `dnf` inside a
role; the gate makes a row chosen for one OS and a branch taken for another unable to
disagree silently. It fails that host in its tier play; the others go on, the run exits 1.

Around a release upgrade the gate refuses rather than warns:

1. Have a definition for the new release
   ([../model/catalogue.md#a-sites-own-operating-systems](../model/catalogue.md#a-sites-own-operating-systems))
   and, for a managed guest, an image of it.
2. Upgrade the host.
3. Change its `os`, commit, converge. A host that takes the site's `default_os` gets an `os`
   line of its own; changing `default_os` moves every host that takes it
   ([../model/hosts.md#the-operating-system](../model/hosts.md#the-operating-system)).

## Targets and hubs

- No `--limit`: every managed host that is installed. A host with `planned: true` is not
  installed yet and is none of them
  ([../model/inventory.md#planned-hosts](../model/inventory.md#planned-hosts)), so a site that
  goes live in steps runs its installed part with the one plain command, without `--limit` and
  without `--no-hubs`.
- `--limit NAME`, repeatable: a model host or a class, never a pattern. A name that is both
  or neither, a parked or planned host and an empty class are refused.
- Every limit adds the managed hosts `hubs_of` names as `hub_only`, unless `--no-hubs`. A hub
  the product does not manage is dropped and reported. So is a managed hub no connection derives
  for, with the finding that says why: the summary names it before any play runs, never
  as an unreachable host mid-run. A hub that is planned is dropped and reported as planned. A hub-only host runs no role yet, so leaving it out loses no
  refresh. The summary's `hub <name>: <reasons> (for <targets>)` line says each added hub and why.
- A container guest of presence `on-demand` is the operator's to run. Each tier play asks
  its node first (`incus list` and `incus info`, or `pct list` and `pct status`, before facts
  are gathered): a guest that is stopped, or absent because the list does not name it, is left
  out of the run with the line `<guest>: on-demand guest of <node>, stopped; left out of this
  run. Start it with fundament play virt.guest_state ...`, instead of failing as unreachable; a
  run whose only target it is fails with that line. Where a read fails, an unreachable node
  included, the line says `not read` with the read's own error: the guest is left out, every
  tier still converges, and the run's last play fails for that guest. In a dry run of a node still
  to get Incus the line says `to be created` and no `incus` is asked. Asked in the play, not by
  the pre-flight: the node's tier in the same run may just have created and started it, and only
  the node holds the state. The node is a contacted host of the run.

The secret gate asks a run for the slots its hosts read (`secret_slots.run_slots`): each
target's and hub's own, the runner's (the automation key), and no other. A converge that
reaches every installed host asks, besides, for every site-wide slot (`site/...` but a provider
slot only controller plays read, every enabled person's, every identity account's), less those
only planned hosts read, which wait for their installation, and less every required `stop`
slot no host of the run reads: the operator is never asked for a value the run cannot use. A limited run asks
for none of them: the lookup renders a ref for a host from that host's own set, so a slot no target reads
would be no use to it. A slot a planned host's converge writes is asked of no run.

`targets.tier_roles` gives per tier one role order that every managed host's role list is a
subsequence of, computed over the whole site so a limited run has the same order; ties break
by phase, then name; contradicting orders are refused.

## The report

The callback `fundament.core.report` keeps the pre-flight's refusals and warnings, the gate's
public fields, the first `fundament_exit` and the recap per host, in `play.json`, with `reached`,
the hosts a role's task came to, `tasks`, by host the names of the tasks that changed or
failed, and `completed`, the hosts that came to the mark after their tier's roles and handlers:
every role the run had for them ran to its end
([fundament overview](../operate/site-overview.md) reads them). The runner
adds site, commit, product versions, targets, `tags` (a converge's `--tags`, else null), `mode: check (diff)` under `--check` (`mode: diff` under `--diff` alone), hubs, refusals,
per host with more than one way the one taken and why, per contacted host the key its connections accept, the probes, the hosts whose host key
delivery is pending (`carried-pre-delivery` or `rekey`, a run line, not a load finding), first contacts, scans with the import to make, the public files
to commit, the hosts trusted on first use and, last,
[the end-of-run check](#the-end-of-run-check), and writes `report.json` and `report.txt`, with the
text to stderr. `report.text` escapes control characters, so site text cannot drive the terminal
or forge a line. The store's walk warning at half the bound appears here too.

## The secret store, the operator's half

Before the first converge:

```
fundament secret init-store [--remote URL]   # once per site, on one controller
fundament secret check
fundament secret init site/automation-key
fundament secret list
```

Commit `public/` to the site. Import what already exists (`put --from-file`, `import`), since a
generated value opens nothing on an existing host; a `stop` slot must be imported or phase 0
stops the run with exit 3, naming every missing ref. After a run commit the public halves the
report names. The command: [../secret-store/cli.md](../secret-store/cli.md); settings and the
path rule: [../secret-store/index.md](../secret-store/index.md).

## What a site provides

- The site checkout as a clean clone on `main`, run from by the operator, with none of what
  [The boundary](#the-boundary) refuses; no git filter (git LFS included).
- `release` in `site.yml`, the exact release the controller installs
  ([The release pin](#the-release-pin)); `fundament check` clean before a commit.
- `site/automation-key` in the store and its public half in `public/`.
- Every play target's host key imported; every managed host's public half committed.
- An OS for every managed host, its `os` or the site's `default_os`, and an image of it for every
  managed guest.
- On the controller: `ssh`, `ssh-agent`, `ssh-add`, `git` (and `git-crypt`) on `PATH`;
  `fundament controller check` lists what is missing.
- A site checkout pulled before a run on a controller that was idle: the run converges the
  commit on `main` here, and `fundament controller check` names a `main` behind its upstream.
- No commit while a run checks; commit the gate's public halves after a run.
