# Converge runner fixes 2

Branch `agent/converge-runner-fixes-2`. Layout and format:
`../conventions/index.md`. Revises
[2026-10-28-converge-runner-fixes.md](2026-10-28-converge-runner-fixes.md)
and [2026-10-28-converge-runner.md](2026-10-28-converge-runner.md).

## Change

Decisions 46 and 47 on the converge runner's trust surface: logins are
names, the runner checks every site word it writes into `ssh_config` or
an argv, only the projection's recorded lookups are trusted and a lookup
reads only its host's slots, and the run reads a hash-verified snapshot of
the commit the check pinned. `fundament-model` 0.5.3, `fundament-secrets`
0.3.3, `fundament-cli` 0.2.2 (on those two), `fundament.core` 0.5.2.
Mechanism: [../converge/index.md](../converge/index.md).

## Decisions

1. **Logins are names** (decision 46, ruling 1). Every model field that
   names a remote account (a play target's `login.user`, a grant's
   `runas`, a share's `owner` and `group`, an offsite provider's
   `admin_login` and `account`, an edge `web-hosting` provider's
   `account`, the product's system accounts) is a `_check.LOGIN` at load,
   checked through `Check.login`, a refusal naming the field. An entity
   login (person, identity account, command account, diag identity) is
   `NAME` and `LOGIN` both, so it carries no `_`: it is a ref segment.
   Revises `2026-10-27-model-revision-3-fixes.md#1`: `MAX_LOGIN` and the
   all-digits rule go, and a login with a leading digit no longer loads.
   Reason: a free-text `login.user` reached the jump's `ProxyCommand` and
   ran a command on the controller with the run's agent socket. Home:
   [../model/people.md#logins](../model/people.md#logins).
2. **The writer checks every site word** (ruling 2). `ssh.config_word` is
   the one path for a site string into `ssh_config`, the scan's argv and
   the seed file: a positive charset (`ssh.WORD`), not a denylist;
   `address_word` adds an IP address (`Host`, the jump, the scan target),
   `alias_word` a model host name (`HostKeyAlias`, the seed's host
   field). Inside the `ProxyCommand` every word is shell-quoted, the
   `-W` target single-quoted, a line break refused. The limit file takes
   model host names only, a seed line with an odd key type is dropped,
   and `settings.path_refusal` also refuses `$` and `;`. The inventory
   plugin writes the connection variables and re-checks each before
   Ansible sees it (`site.connection_refusal`); an `ansible_*` variable
   the projection does not write fails the parse. Reason: the load check
   alone left the writer trusting whatever reached it; ssh expands
   `${ENV}` in path options, `ansible.cfg` reads `;` as a comment, and
   Ansible's ssh plugin writes `ansible_user` into its command line
   unescaped. Home:
   [../converge/index.md#ssh_config](../converge/index.md#ssh_config),
   [../converge/index.md#the-inventory-plugin](../converge/index.md#the-inventory-plugin).
3. **Trust by recorded lookup** (ruling 3). The projection records in
   `Inventory.lookups` every variable it writes as a secret lookup, and
   the inventory plugin trusts a value as a template only where that
   record names host and key and the value is `lookup_expression(ref)`
   byte for byte; a recorded lookup with another value fails the parse. A
   lookup-shaped value (`params.lookup_shaped`) is a load refusal on
   each host's resolved value (every level, the role default and filled
   record field defaults included), on every default of a site
   `roles.yml` option, and on a person-profile delivery parameter.
   Lookup-shaped means the secret plugin's name or Ansible's `#jinja2:`
   header anywhere, a name token `lookup`, `query` or `q` (not an
   attribute) as Jinja's own lexer tokenizes the value, or a value the
   lexer cannot tokenize. Revises `2026-10-28-converge-runner.md#12`.
   Reason: trust by shape let a site param choose which secret a role
   input renders; a concatenated or filtered argument defeats any check
   of its spelling, a pattern over the delimiters misreads a `}}` inside
   a string literal, and a value the lexer cannot read is refused rather
   than guessed. `fundament-model` requires Jinja2 for the lexer.
   Home:
   [../converge/index.md#the-inventory-plugin](../converge/index.md#the-inventory-plugin),
   [../model/roles.md#lookup-shaped-values](../model/roles.md#lookup-shaped-values).
4. **A lookup reads only its host's slots** (ruling 3, decision 47 B).
   The lookup `fundament.core.secret`, `exists=true` included, refuses a
   ref outside `host_slots(site, inventory_hostname)` before the store is
   opened; no host, or one outside the model, is a refusal too. Site-wide
   slots are not lookup-able. Conditions of decision 47 B: a future
   consumer relation widens `host_slots` by refs or a ref prefix of one
   entity kind, never a site-wide wildcard; a refused lookup fails the
   task naming host and ref before the store is read; the gate's set and
   the pre-flight's recomputation both build `run_slots` on `host_slots`;
   a param on one host naming another host's slot is refused. Reason: the
   check in the lookup covers the projection's lookups and every lookup
   a role writes, in one place. Home:
   [../model/secrets.md#the-slots-of-a-host](../model/secrets.md#the-slots-of-a-host),
   [../secret-store/ansible.md#lookup-secret](../secret-store/ansible.md#lookup-secret).
5. **The run reads a snapshot of the checked commit** (ruling 4).
   `boundary.checked_commit` reads HEAD before and after the whole check,
   one commit on `main` both times, else a refusal; `snapshot.export`
   writes that commit's site subtree from raw blobs, each hash verified,
   read-only into the run directory, and every reader of the run (model,
   store view, seed, agent, inventory, pre-flight, gate, lookups,
   merge-back) reads it. The gate writes public halves into the checkout
   through its `public_dir` option; the merge-back compares with the
   snapshot's half or the gate's reported public key. The pre-flight's
   site recheck and HEAD comparison go; it checks that the site is the
   run's read-only snapshot instead. Reason: objects are immutable by id,
   so the window between check and read closes for the site, and ignored
   files and attributes play no part in the bytes. `git archive` is not
   used: it converts and substitutes. Home:
   [../converge/index.md#the-snapshot](../converge/index.md#the-snapshot).
6. **The site boundary refuses what makes git show other bytes** (ruling
   4, extends `2026-10-28-converge-runner-fixes.md#7`): a replace ref or
   a graft (both checkouts; `core.useReplaceRefs=false` pinned,
   `GIT_NO_REPLACE_OBJECTS` in the store's git environment), and for the
   site checkout an ignored file a reader reads (`loader.layout_reads`),
   any link in the committed site tree, and a `text`, `eol`, `crlf`,
   `ident`, `working-tree-encoding` or `filter` attribute on a site file.
   All links, not only those leaving the checkout: a site holds YAML and
   public halves. The ignored and attribute checks stay although the
   snapshot makes them inert, so the worktree the operator sees is what
   converges. Ignored files are listed with `--ignored=traditional`: the
   `matching` mode names an ignored directory, not the files inside it.
   Home:
   [../converge/index.md#the-second-boundary](../converge/index.md#the-second-boundary).
7. **Every site reader refuses links.** `load_site` and `load_site_info`
   refuse a link among the layout's directories and their entries before
   reading anything. Reason: readers outside the converge (the secret
   CLI, queries) read the worktree. Home:
   [../model/index.md#loading](../model/index.md#loading).
8. **The product checkout keeps its checks; its open window is a stated
   limit of decision 40** (decision 47 A). The snapshot covers the site
   only. The product checkout keeps the boundary check, the pre-flight
   recheck and the rules on `.claude/worktrees` and the real path; its
   collection and packages load from it during the run, open after the
   recheck. Reason: closing it means exporting the release collection
   into the run directory, a theme of its own. Home:
   [../converge/index.md#the-product-checkout](../converge/index.md#the-product-checkout).
9. **Git filters stay refused, Git LFS included; decision 45 stands**
   (rulings 5 and 6). Reason: site data is YAML and public halves.
   `2026-10-28-converge-runner-fixes.md#2` is unchanged.

## Consequences

- A login, `runas`, share owner or group, offsite or web-hosting account
  that is not a login name (uppercase, a leading digit, a space) no
  longer loads; an entity login carries no `_`.
- A param, a role default or a delivery parameter that calls `lookup`,
  `query` or `q`, names the secret plugin, carries `#jinja2:` or that
  Jinja cannot tokenize (Go-template text included) no longer loads.
- A site with a link, a replace ref or graft, an ignored file a reader
  reads, or one of the converting attributes on a site file is refused
  by the converge; a commit made during the check refuses the run.
- A role cannot look up a site-wide slot or another host's slot.
- The run's snapshot lives under the run directory and goes with it.

## Open

- Not verified: a live play (`ansible-playbook` binds a port the sandbox
  refuses), the lookup and the gate inside a real play, a delegated
  become lookup (refused by the host scope by design), `ansible-lint`.
- Go-template text (Prometheus or Grafana alert text) no longer loads as
  a param: `{{ $labels.x }}` is untokenizable, `{{ with query "..." }}`
  names `query`. A role input that takes such text needs its own opt-in
  escape on the option's spec, built by the observability theme with
  the first such role.
- `converge-runner-backlog`: export the release collection into the run
  directory and point the collection path at it, to close the product
  checkout's window (entry 8).
- A role that needs another entity's slot widens `host_slots` by that
  relation, under decision 47 B's first condition, with the first such
  role; revises `2026-10-28-converge-runner-fixes.md#open`, which put the
  widening on `run_slots`.
- `2026-10-28-converge-runner.md#open`, ignored files the run loads:
  closed for the site (entry 6); the product checkout's ignored files
  (the built role catalogue, the host kit wheels, `__pycache__`) are
  still not checked, part of entry 8's window. Still open besides:
  `PATH` under obligation 2, output retention, the hub marker,
  `tier_roles` as a model query.
