# Roles, the profile table and tiers

Which roles a host runs, in which order, with which parameter values, and
in which tier it converges and reboots. Schema:
[model/README.md#catalogue](../../model/README.md#catalogue) (`roles.yml`,
`cpus.yml`, hardware rows),
[model/README.md#the-profile-table](../../model/README.md#the-profile-table).
The table is `profile_table.py`; the role catalogue `rolespecs.py`; tiers
`operations.py`.

## A parameter is declared once, at its role

A role declares its options in `meta/argument_specs.yml` (the `main` entry
point), as every Ansible role does, and in `meta/fundament.yml` which of
them a host may set on its own (`per_host`), which are URLs (`url`, with
`signed`) and which its binding alone sets (`bound`). There is no second declaration in
the model: `make catalogue/roles` translates the specs into the model's
declaration form
([catalogue.md#typed-parameters](catalogue.md#typed-parameters)) and
writes the package file `catalogue/roles.yml`:

```
make catalogue/roles
```

The file is generated and untracked, and it is for installs only:

- A package running from a source checkout (`catalogue.source_checkout()`:
  the package beside `collections/ansible_collections`) never reads the
  file. It generates the product's role catalogue in memory from
  `collections/` on every load, so an argument spec edited without
  `make catalogue/roles` is never loaded stale.
- An installed package reads only its file; without one the loader refuses,
  naming the wheel `make wheels` builds.
- `make wheels` depends on `catalogue/roles` and builds the model wheel
  into `dist/model`. The hatch build hook (`python/model/hatch_build.py`)
  refuses a wheel or sdist whose file is missing, does not parse or is not
  a mapping, and, where the repository's `collections/` is beside the
  package, one whose file differs from a regeneration from it. The
  comparison imports `fundament_model.rolespecs` from the build
  environment, so a comparing build runs without isolation, as
  `make wheels` does; an isolated build with `collections/` present is
  refused with that reason. A build from an sdist has no `collections/`
  and checks the parse only. Editable installs are exempt, so `uv sync`
  still bootstraps a fresh checkout.

The test session generates the fixture sites' `roles.yml` at start
(`tests/conftest.py`), so a bare `pytest` on a fresh checkout loads them.

Generating it
keeps `load_site(site_dir)` the one entry with one argument
([index.md#loading](index.md#loading)): the alternative, role specs passed
to the loader, would hand every caller (the store's view entry point among
them) a second path to find. Which Ansible types translate and which are
refused is the README's; a refused type stops the build, so a role whose
specs the model cannot check never reaches a site.

A site's own roles are read at load from `<site>/collections/` by
`rolespecs.read_roles`, the same form without the surface check; nothing is
generated, and a site's `catalogue/roles.yml` is refused by name
([site-roles.md#the-load](site-roles.md#the-load)). A site role named like a
product role is refused, the layer rule of
[catalogue.md#two-layers](catalogue.md#two-layers).

The resolved value of every option becomes a host variable under the
option's own name ([inventory.md#the-projection](inventory.md#the-projection)),
written after the connection and `fundament_*` variables. Two rules keep it
from overwriting anything, checked by the build and again at load for every
role, product or site:

- every option starts with `<role>_`, the role's short name (the last
  segment of its qualified name), so two roles never share an option;
- no option is an `ansible_*` or `fundament_*` name, an Ansible magic
  variable, or a name in `inventory.PROJECTED`, which would silently
  replace the connection or the product's variables.

`PROJECTED` is the one list of every variable the projection and its
plugin write, including the names outside the two prefixes (the guest id
the `pct` connection reads). It is a literal, not derived from the
projection code; a test holds every key the fixtures project, role options
aside, inside it, so a new projected variable without an entry fails.
`rolespecs.option_problem` is the one test the build program, the build
hook (which regenerates through it) and the load check share.

Classes declare no parameters: revision 3's class `params` are withdrawn. A
class gives values, in the profile table; the declaration is the role's.

### Path options

An option of Ansible type `path` is a model `path` (`rolespecs.SCALARS`,
`entities.PARAM_TYPES`), written as `{type: path}` into `roles.yml`. At
load `params.path_problem` admits only a canonical absolute path: `/`
followed by segments of letters, digits and `. _ + -`, no empty, `.` or
`..` segment, no trailing `/`. Why: a path option reaches argv and file
paths, where a word starting with `-` is an option and `..` or `//`
names another file or a second spelling of one. A role that passes a path
into argv may still assert the same on its own inputs for a direct
caller; the model does not rely on it.

### Integer options

The model admits an `int` option only as an integer, never a bool or a
string (`params._value`), so a value the runner projects is one. A
direct caller passes Ansible's own check, which takes `6_00`, a trailing
newline and non-ASCII digits as a string `| int` reads. A role that
writes an integer option into a file or a slice therefore guards it with
`(x | string) is match('^[0-9]+\Z')` (and its bound) and renders it
through `| int`, so the file gets the number the guard checked, never
the raw text. The roles that do: `fail2ban`, `auditd`, `base`
(`base_grub_timeout`), `unattended_updates` (the timeouts), `host_kit`
(`host_kit_keep_builds`).

### URL options

Ansible has no URL type, so an option that is a URL stays `type: str` in
`meta/argument_specs.yml` and is named under `url` in `meta/fundament.yml`,
beside `per_host`. The build refuses a `url` entry that is not a declared
`str` option, and a default that fails the check, and writes the option
as `{type: url}` into `roles.yml` (`entities.PARAM_TYPES`). At load
`params.url_problem` admits `""` (unset) or an https URL whose host is a
lowercase DNS name (`_check.DOTTED`), not `localhost` and not a legacy
IPv4 form (a name `inet_aton` reads although it is no dotted quad, or
whose last label is numeric or `0x`), or an IP literal that is no
loopback, unspecified, link-local, multicast or reserved address, an IPv4
address embedded in IPv6 (mapped, compatible, `64:ff9b::/96`, 6to4
`2002::/16`) judged as well, with a port in
1..65535 if any, no user info, no query, no fragment, and a path of
`/`-separated segments of unreserved characters with no `.` or `..`
segment and no trailing `/`. So a URL value carries no `%`, brace, quote
or control character, and with them no template language; a role does not
repeat the check. The value is checked as printable ASCII before
`urllib.parse.urlsplit` reads it, because `urlsplit` drops tabs and line
breaks without a word. A refusal names the reason.

`signed: [option]` in `meta/fundament.yml`, beside `url`, admits `http`
as well for that option (`ParamSpec.signed`, `url_problem(value,
signed)`); every other check stays. It is for a URL whose role verifies a
signature over what it fetches, so the transport adds nothing the
signature does not already prove: today `base_mirror_debian`, whose
sources carry `Signed-By`
([../base/base.md#mirror-and-sources](../base/base.md#mirror-and-sources)).
The build refuses a `signed` entry that `url` does not list, and the
loader a `signed` on any type but `url`. What keeps the signature check
on is the role surface's `apt-insecure` rule
([The role surface](#the-role-surface)) and the role's own guard; a URL
option without `signed` stays https only.

### Bound options

`bound: [option]` in `meta/fundament.yml` names the options the role's
profile row's binding alone sets ([Bindings](#bindings)). Each is declared
in `meta/argument_specs.yml` like any other, `required: true` or with a
default, so a direct caller still meets Ansible's check. Rules, checked by
the build and at load:

- `bound` names declared options only, and no option is both `bound` and
  `per_host`: the binding is its one writer.
- No level sets a bound option ([Parameter values](#parameter-values)): a
  value for one on a host, a hardware or CPU row or a class of either
  layer is a load problem naming the role. Without the rule a class value
  and a binding could both set it, and the winner would be an accident of
  merge order.
- The binding returns exactly the role's `bound` set, no key more or
  fewer.

`roles.yml` carries the set as `bound` per role.

## Role names

A role name is a collection role name, `<namespace>.<collection>.<role>`:
exactly three segments, each a lowercase letter followed by lowercase
letters, digits or underscores (`profile_table.ROLE`). Checked at load
for every role of every catalogue layer, every profile row's `role`,
every `after` entry, and every role directory `fundament-catalogue-roles`
reads; a name that fails is a load refusal naming it, never a silent
skip. No path, bare name, `..` or `-` passes, so nothing a row names can
reach `include_role` as a path.

A site role takes the site's own namespace
([site-roles.md#the-load](site-roles.md#the-load)). Whether a role may run is
the converge's: a product role must resolve in the release's collections, a
site role runs on its host and never loads in the child
([../converge/index.md#roles-from-the-release](../converge/index.md#roles-from-the-release)).
The model checks the shape only, since sites load for more than the
converge.

## The role surface

A role option is data, never rendered; what a role's own expressions do
with it is the role's surface. `fundament_model.rolesurface` is a lexical
check over a role's own files against the constructs through which a site
value reaches a second template language, a shell, the controller or
another host's variables. `rolespecs.collect` runs `surface_problems` over
every role and every collection playbook
(`ansible_collections/*/*/playbooks/*.yml`) of every root it builds and
writes no `roles.yml` while a problem stands, so `make catalogue/roles` and
with it `make check` fail. A site's roles pass the same check, with no
exception, in the runner and in `fundament-catalogue-roles --site`; for them it
is no boundary ([site-roles.md#the-tree-check](site-roles.md#the-tree-check)).

Lexical means: a name computed at run time and handed to a construct no
rule names is beyond it. The check refuses the constructs that take
computed names (a lookup by a computed plugin name, a called computed
subscript, the `vars` magic); it claims no full coverage. The control is
the standing review item of every role theme: no site value reaches a
second template language, a shell, a controller delegation or another
host's variables
([../decisions/2026-10-28-converge-runner-fixes-3.md#decisions](../decisions/2026-10-28-converge-runner-fixes-3.md#decisions)).

Scanned:

- every file Ansible loads under `tasks/`, `handlers/`, `defaults/`,
  `vars/` and `meta/` (`.yml`, `.yaml`, `.json`, no suffix), keys
  included, `!unsafe` values skipped;
- every file an `include_tasks` or `import_tasks` names inside the role,
  as a task file, wherever it lives (`files/`, `templates/`, `vars/`);
- every file under `templates/`, whole and recursively.

`files/` ships verbatim and is scanned for the `apt-insecure` rule only
(text files; a binary such as a wheel is skipped), since what it writes
onto a host is what apt reads. A file under `templates/` or a text file under
`files/` past `rolesurface.MAX_TEXT` gets the `size` rule and no scan, since the
scan costs memory by the token. A template is measured before it is read, so a
binary one past the ceiling gets the same rule; one below it is `lex: unreadable`.
A stated limit: the ceiling is per file, and six templates at it peak near 900 MB.
The task rules
(delegation, connection, shell, include, target) apply to every scanned
YAML file, defaults and vars included. Jinja's own lexer reads each
string, as an expression under `when`, `changed_when`, `failed_when`,
`until` and an assert's `that`, as a template elsewhere.

The rules; `rolesurface.RULES` holds each reason, and a refusal carries
it:

| Rule | Refuses |
|---|---|
| `lex` | a string Jinja cannot tokenize, an unclosed region (the lexer ends one at the end of input without an error), a `#jinja2:` header, a file that does not parse |
| `format-call` | `.format`, `.format_map`, or either as a string literal |
| `format-filter` | the `format` filter |
| `percent` | the `%` operator |
| `dunder` | a name or string literal starting `__` |
| `attr` | the `attr` filter |
| `computed-call` | a call of a subscript whose key is not one literal or `inventory_hostname` |
| `size` | a file under `templates/` or a text file under `files/` past `rolesurface.MAX_TEXT` |
| `lookup` | a `lookup` or `query` whose plugin is not a plain literal, a templated `loop_with` |
| `delegate` | `delegate_to`, `local_action`, `delegate_facts` ([No delegation](../converge/index.md#no-delegation)) |
| `connection` | the `connection` keyword, and any `ansible_*` set by a task's `vars:`, `set_fact` (both forms), or a top-level name of defaults or vars |
| `hostvars` | `hostvars` other than `hostvars[inventory_hostname]`, after a dot too, and the string literal `'hostvars'` |
| `vars` | the name `vars` (not after a dot), and a lookup or query of the `vars` plugin, `with_vars` and `loop_with: vars` too |
| `target` | a magic name (`inventory_hostname`, `hostvars`, `vars`, `groups` and the rest) assigned by `set`, `for`, `with`, `macro`, `call`, `set_fact`, a task's `vars:`, `loop_var`, `index_var`, `register`, or a top-level name of defaults or vars |
| `shell` | `shell`, `raw`, `script`, `command` without `argv`, an `action:` or `local_action:` naming one of them, the `pipe` and `lines` lookups (`with_pipe`, `with_lines` and `loop_with:` of either too), an argv that is not a literal list or whose program is templated, and an argv that runs a shell (with or without `-c`), `su`, `runuser`, `ssh`, `watch` or an interpreter on an inline program, behind any wrapper, `find -exec`, `uv run` or `uvx` ([Inline programs](#inline-programs)) |
| `include` | an include whose path is templated, holds a newline or a NUL, or leaves the role, in the forms `rolesurface.include_target` reads (its own key, `file=...`, `_raw_params=...`, `action:`); a templated, absolute or `..` `tasks_from`, `vars_from`, `defaults_from` or `handlers_from`; an `include_role` or `import_role` whose name is templated or not a literal string |
| `regex-anchor` | a `match`, `search` or `regex_search` literal ending in `$`, which admits a trailing newline |
| `apt-insecure` | an apt switch that skips the signature check or the metadata's checks ([apt-insecure](#apt-insecure)), in role YAML (`!unsafe` values included), templates and `files/` |
| `vars-file` | `include_vars` in every spelling (`action:` included), `vars_files`, `vars_from` (on `import_role`, `include_role` and a play's `roles:` entry), `vars_prompt`, and a role include whose `public` is not false, read through `args:` and `action:` too |
| `validate` | a `validate:` of a write that is not a literal string, does not start with an absolute program, or runs a shell ([Inline programs](#inline-programs)) |
| `environment` | a task's `environment:` that is not a literal mapping, a templated name, and, literal or not, a name the loader, libc, an interpreter, a library or a shell takes code, a search path, options or trust from (`rolesurface.ENV_REFUSED`, among them `LD_*`, `*_PRELOAD`, `PATH`, `PYTHON*`, `OPENSSL_*`, `GLIBC_TUNABLES`, `PERL5*`, `NODE_OPTIONS`, `GIT_*`, `LOCPATH`, the shells' and the CA bundles' names); values may be templated |
| `args` | in every task, block and play of a task list: a module's or action's arguments given as a template string, a task's `args:` or `vars:` that is not a mapping, a templated key in a module's arguments, `args:` or `vars:`; `module_defaults` anywhere, roles and collection playbooks alike; in defaults, vars and meta a templated top-level key |

An `action:` or `local_action:` is read as Ansible splits it: a string, or a
mapping's `module`, whose first word is the module and whose other words are its
arguments. So `action: {module: "shell id"}` meets the rules of `shell`, and the
same holds for `script`, `include_role`, `include_vars` and `include_tasks`, of
which `script` and `include_vars` read on the controller.

Why `vars-file`: variables from another file, a prompt or another role's
scope (a public include exports the included role's variables to the
play) outrank or join the role's own, and the names they set (`ansible_*`
among them) are seen by no `connection` or `target` rule, which read `vars/`, `defaults/` and a
task's `vars:`. A role's variables come from its `vars/` and `defaults/`
only.

Why `validate`: a write's `validate:` runs as root on the new file, split
into words, so a templated part adds words as well as values; it is an
argv in one string, and the shell rule's reading applies to its words.
Why `environment`: the mapping reaches every program the task runs, so a
computed mapping or name can set anything, and the refused names run what
their value says even when literal. A role that needs an optional value
passes it on the argv, never as a conditional name
([../host/kit.md#the-environment-routine](../host/kit.md#the-environment-routine)).

Why `args`: Ansible resolves a templated argument string or key, and a
string `args:` or `vars:`, into names and values at run time (a
`set_fact` from a file's YAML, `'ansible_' ~ 'host'`), so the
`connection`, `target` and `apt-insecure` rules would judge text that is
not what runs. `module_defaults` feeds its values into every matching
module's arguments, where no rule reads them, and a templated one sets
names from a file; no product role needs it. Which keys are a task's keywords is
`rolesurface.KEYWORDS` (ansible-core 2.21's task, block, play and
include-role attributes, with `listen` and `local_action`); every other
key of a task is its module.

Why `%` and `format`: both are template languages beside Jinja that reach
Python attributes; a `%` in literal YAML is not evaluated by Ansible, and
a consumer that would evaluate it (printf) falls under `shell`. Why
`hostvars`, `vars` and `target`: another host's variables template in
that host's context, so role code reads its own host's variables only,
and a rebound magic name would let a later expression pass the rule while
reading another host.

### apt-insecure

An http mirror is admitted only because apt verifies what it fetches
([URL options](#url-options)); the rule refuses what would remove that
reason. `rolesurface.apt_hits` is the matcher over text,
`rolesurface._apt_call` over module calls.

- **Text** (`rolesurface.APT_INSECURE`): the source options `trusted`
  (on in any spelling apt's boolean reading accepts: `yes`, `true`,
  `with`, `on`, `enable` or a non-zero number, `01` and `0x1` included),
  `allow-insecure`, `allow-weak`, `allow-downgrade-to-insecure`, one-line
  and deb822; `allow-unauthenticated`; `force-yes` in argv and `apt.conf`;
  `Dir::Etc::Trusted*`, which names the keys apt trusts;
  `APT::Key::gpgvcommand`, which names the verifier; `Check-Valid-Until`
  off, which lets a man in the middle replay old signed metadata from an
  http mirror, and `Min-ValidTime` (`valid-until-min`), which stretches
  it; `Check-Date` off, which admits metadata dated in the future (off in
  any spelling: `no`, `false`, `without`, `off`, `disable`, zero); dpkg
  force flags other than the configuration-file ones, in `apt.conf`
  (`Dpkg::Options`), an argv and a `dpkg.cfg.d` line. Case-insensitive,
  quoted or not.
- **Templated text.** A switch is not hidden by templating: the string
  literals of each Jinja expression and statement are glued in place and
  matched again, and a templated line naming a switch
  (`rolesurface.APT_SWITCH`) is refused whatever its value.
- **Apt text** may template plain values only
  (`rolesurface.apt_text_hits`). Text is apt's unless proven otherwise: a
  template is apt text unless some task writes it and every write of it,
  and every write of a computed source, has a literal absolute
  destination outside `/etc/apt` and `/etc/dpkg` (`rolesurface.APT_DIRS`)
  once normalised (a leading `//`, `./`, `..`;
  `rolesurface.apt_template`). The writers are `template`, `copy`,
  `lineinfile`, `blockinfile`, `replace` and `ini_file`
  (`rolesurface.WRITERS`), read in every spelling (free form, `action:`,
  `args:`); a writer's text arguments (`rolesurface.WRITER_TEXT`) are apt
  text under the same proof. A computed destination counts as apt's,
  since a variable, a built path or a `set_fact` can name either, and a
  role variable can be overridden by a task's `vars:` or a `set_fact`.
  Text also is apt's when it is a `.sources` or `.list` template or reads
  as apt configuration (`rolesurface.APT_TEXT`: an `apt.conf` key, a
  deb822 field, a one-line source). Every task file is scanned before any
  template, so a template is judged by where tasks write it. Refused there: a
  statement other than `for` and `if`; a templated key or one-line option
  bracket; a line whose key is an expression or a statement's output; an
  expression that computes text from a string literal (a filter, a
  method, `~`, `+`, a list literal of strings). A plain variable in a
  value position stays. A product or site role whose template goes to a
  computed path keeps that template to plain values, or writes it to a
  literal path.

  The rule judges direct writes only. Not seen: a file written elsewhere
  and placed into `/etc/apt` or `/etc/dpkg` in a second step (a link,
  `copy` with `remote_src`, `mv`, `get_url`, `unarchive`), an `#include`
  in an `apt.conf` part, `Dir::` keys redirecting apt's directories, and
  `APT_CONFIG` in a task's `environment`. For the release's content the
  control is the standing role-surface review item
  ([The role surface](#the-role-surface)). A site role can do this too: it is
  root on its host, and nothing here bounds it
  ([site-roles.md#what-a-site-role-is](site-roles.md#what-a-site-role-is)).
- **Module calls** (`rolesurface.APT_CALLS`), in every spelling:
  mapping, `args:`, task-level `args:`, `action:`. Free-form `k=v`
  arguments to `apt`, `package`, `deb822_repository`, `apt_key`,
  `apt_repository` or `dpkg_selections` are refused outright: Ansible's
  quoting and spacing rules are not the scan's. `apt` and `package`
  (`rolesurface.APT_MODULES`; `package` hands every argument to apt):
  `force` not false (it implies `allow_unauthenticated`; `force` of other
  modules stays free), `deb:` from a URL or templated, `dpkg_options`
  templated or with a force flag other than the configuration-file ones
  (`rolesurface.DPKG_CONF_FORCE`). `deb822_repository`
  (`rolesurface.DEB822`): `trusted` not false, `check_valid_until` off or
  templated, `signed_by` from a URL or templated, since a key fetched at
  run time is trusted on its transport. `apt_key`: `url` from a URL or
  templated.

A templated module value counts as a hit, not as false: it is computed,
and the rule cannot see what it computes to.

### Inline programs

`rolesurface.shell_argv` reads an argv word by word. It looks through
wrappers (`rolesurface.WRAPPERS`: `env` with its options and assignments,
`sudo`, `nice`, `timeout`, `xargs`, `chroot`, `systemd-run` and the rest)
and through the launchers of the rest of the argv (`find -exec`,
`-execdir`, `-ok`, `-okdir`, `rolesurface.FIND_EXEC`; `uv run`; `uvx`) to
the first effective word, and refuses:

- a templated first effective word: the program is named by a variable;
- a shell (`rolesurface.SHELL_BINS`, by basename) in any form, with or
  without `-c`: a stdin script, `-s`, `/dev/stdin` and a script file run
  shell code as well;
- a shell launcher (`rolesurface.SHELL_LAUNCHERS`): `su`, `runuser`,
  `ssh`, `watch`;
- an interpreter (`rolesurface.INTERPRETER`: Python, PyPy, Perl, Ruby,
  Node, PHP, Lua, Tcl) with an inline program (`-c`, `-e`, `-E`,
  `--eval`, `--exec`), and `awk` with a program.

`rolesurface.INLINE` and `LONG_INLINE` hold the inline flags and the
options that take an argument, skipped with it so they hide nothing.
These lists are the scope; a program that is none of them runs as
named, and a templated argument (not the program) passes.

### Surface exceptions

`rolesurface.EXCEPTIONS` is keyed by (owner, path in the role, rule id,
task name, task digest, form):

- the owner is the role name or the playbook path under the root;
- the task is the innermost task or play the hit sits in, by name and by
  `rolesurface.task_digest`: sha256 over the whole task as canonical
  JSON, every key, after YAML resolved its merge keys and aliases;
- the form is the hit's own text (an argv as the whole argv with
  whitespace collapsed, a YAML list as JSON; `rolesurface.form`).

Each entry lifts exactly one construct in one unchanged task. Another hit
in the file, another form in the task, and any change to the task (an
added `vars:`, `environment:` or `become_exe` included) is a hit again;
the entry that no longer matches is itself a problem, and the refusal
prints the task's new digest. So an exception is re-reviewed as the whole
task it lifts on every change to it. The reasons live in the table; a
site role gets none. It holds thirteen:

| Where | Task | Rule | Why it is safe, in short |
|---|---|---|---|
| `fundament.linux.host_kit`, `tasks/env.yml` | Sync the environment from its lock | `shell` | the `umask` wrapper: a literal script, the program and its arguments positional parameters `sh` never parses, `host_kit_uv_bin` a canonical absolute path ([Path options](#path-options)), so `exec` never reads it as an option |
| `fundament.linux.host_kit`, `tasks/env.yml` | Install the wheels without resolving | `shell` | the same wrapper |
| `fundament.linux.host_kit`, `tasks/env.yml` | Prove the build with its own binaries | `shell` | a computed argv from `main.yml`'s include vars (`host_kit_env_check`, a product list naming the self-test entry point), run from the build's own venv |
| `fundament.linux.host_kit`, `tasks/main.yml` | Prune the uv cache | `shell` | the `umask` wrapper |
| `fundament.linux.host_kit`, `tasks/main.yml` | Probe the installed uv version | `shell` | a templated program, `host_kit_uv_bin`, a canonical absolute path at load and in the role's guard |
| `fundament.linux.host_kit`, `tasks/main.yml` | Publish the build-info metric | `shell` | a templated program, the kit's own entry point under `host_kit_root`, a canonical absolute path |
| the core collection's `playbooks/converge.yml`, one per tier play (seven) | Apply the roles of the host | `include` | `include_role` of `item.run`: the runner's rows, each checked as a collection role of the release before the play ([../converge/index.md#roles-from-the-release](../converge/index.md#roles-from-the-release)) |

A stated limit: the digest covers the task itself, not what encloses it.
`vars`, `environment` or `become_exe` on a wrapping block, or include vars
on the include of an exempted file (`host_kit_uv_bin` set there, say),
still pass the check. Only product code can write them, and the standing
review item ([The role surface](#the-role-surface)) is the control.

## The profile table

`catalogue/profiles.yml` exists in both layers. The product owns the phase
vocabulary and its order and ships the `base` profile; a site adds
profiles under new names and class values for any class, never a phase or a
product profile. A class names the profiles it runs (`profiles` in
`classes.yml`, [Selection by OS family](#selection-by-os-family)); a product class names only profiles that ship rows, so a
profile no unit has built yet is not a dangling name.

A row is a role in a phase, optionally gated by a predicate (`when`),
ordered after other roles with a reason (`after` with `why`, each requiring
the other), fed by a binding function (`bind`), and optionally bound to OS
families (`os`). Every name a row uses is checked at load: the role in
`roles.yml` and its shape ([Role names](#role-names)), the phase, the
predicate, the binding, the families.

A row's `tags` are names (`_check.NAME`), never a template, and never one
of Ansible's special tags (`profile_table.ANSIBLE_TAGS`), which change what
a run selects; either is refused at load by name. The converge tags each
role with its row tags, its phase and its name, and `--tags` selects by
those ([../converge/index.md#the-command](../converge/index.md#the-command)).

### The role list

`role_list(site, host)`:

1. The host's classes, implied included, give its profiles
   (`profiles(site, host)`, in table order).
2. Their rows whose predicate holds on the host.
3. Sorted by phase, then by table position: product rows in file order,
   then the site's.
4. Each role once, at its earliest row.

No row of any layer names a role of `entities.RUNNER_ROLES`, today
`fundament.linux.site_role`: the load refuses it. That role takes a controller
path the runner writes, and a row of its own would hand it an empty source
([../converge/site_role.md#order-of-a-converge](../converge/site_role.md#order-of-a-converge)).
A class value for it without a row reaches no host.

`after` is checked table-wide, not per host: every row of the earlier role
must sort ahead of every row of the later one. A per-host check would pass a
table that one future host's combination of profiles breaks; the table-wide
rule means no host's deduplication can.

### Predicates

A predicate is a model fact, never a probe of the host: `hardware_gpu`,
`hardware_module` and `hardware_psu_sensors` read the host's hardware row,
`backups` whether it runs backup entries, `diag` whether its blocks carry
diag verbs (`diag_nouns(site, host)`), `realm_member` whether it joins the
directory ([inventory.md#realm-members](inventory.md#realm-members)), and:

- `realm_ca_consumer`: on a directory site, a host that is no realm
  member and provides a service whose type declares `realm_ca`
  ([catalogue.md#blocks-and-the-active-rule](catalogue.md#blocks-and-the-active-rule)):
  it talks TLS to the directory from outside the realm. Structural only;
  whether the CA file exists is the binding's to refuse
  ([../identity/ca_trust.md](../identity/ca_trust.md)).

- `encrypted_layout`: `install_layout(site, host)` is `encrypted`
  ([operations.md#install-layout](operations.md#install-layout)).
- `kernel_audit`: the host's kind is in `operations.INSTALLED_KINDS`, so
  it owns its kernel's audit subsystem; never a container or an
  appliance. By kind, not by class: a class flag would lie on a container
  of an audited class.
- `ssh_beyond_segment`: the host provides an ssh service
  (`query.ssh_service`) and `policy.flows_to(site, host)` holds an
  `allow` rule reaching that service's ssh port (by the service, or a
  segment or interface target whose protocol is tcp or any and whose
  ports cover it) from a source prefix inside no prefix of a segment the
  host has an attachment on, in the same family. Flows, not segment
  roles, because the flows say who reaches sshd. The controller's own
  reach flow counts as beyond, so most hosts hold it
  ([../base/fail2ban.md](../base/fail2ban.md)). The
vocabulary is `profile_table.PREDICATES`, the functions themselves; the
load check reads their names there, so a row the load admits is one
`role_list` can evaluate. A new predicate is a product change.

The hardware selection facts (`cpu`, `gpu`, `modules`, `bmc.sensors`) are
board facts on the hardware row; a CPU's values live on a `cpus.yml` row
the boards carrying that CPU share, because they follow the CPU, not the
board. A board's `memory` and `memory_reserve` are no selection fact and
no parameter level: the profile table never reads them, only the
hypervisor's memory budget does ([virt.md#queries](virt.md#queries)). Both
row kinds are site rows
([catalogue.md#hardware-profiles-are-site-rows](catalogue.md#hardware-profiles-are-site-rows)).

### Bindings

A `bind` row names `bind_<name>(site, host)` in `fundament_model.bindings`:
the values a role takes from other model entities rather than from a
level below, under the role's own option names. A binding is pure and
raises `ModelError` on a site value it cannot emit; it comes with the
role that needs it. Every row of one role names the same binding or none,
else the load refuses the table. A binding name may hold `_`.

A value is one of:

- a plain value, checked like a level's (`check_value` against the
  option's spec, so a bound `url` or `path` passes the same check as a
  site one, then `lookup_problem`);
- `Lookup(ref)`: a secret input, never a string. The ref must be in
  `host_slots(site, host)`
  ([secrets.md#the-slots-of-a-host](secrets.md#the-slots-of-a-host)),
  else the load refuses it naming host and ref;
- `Refusal(why)`: the binding will not render this input for this host.
  The site loads, the line is a finding
  ([inventory.md#refused-inputs](inventory.md#refused-inputs)), the
  projection writes no value, and the runner's pre-flight refuses the host
  as a target. Never a load problem: one host's missing fact must not
  block every other reader of the site.

`profile_table.bound_values(site, host)` runs, for every role in the
host's role list, the binding of its earliest row and returns each value
as `Param(value, "binding")`. It refuses a key set other than the role's
`bound` set, a value that fails its option, a `Lookup` outside the host's
slots, and any string at any depth, keys included, that holds a control
character: no bound value spans a line of a configuration file. A binding
never reads another bound option, only resolved level values
(`profile_table.level_values`): an order among bindings would be a second
table. `profile_table.binding_refusals(site, host)` lists the refusals as
`<role>.<option>` -> why. The load runs `bound_values` for every host, so
a malformed site value a binding reads (a window, an upstream name) is a
load problem.

The bindings, their outputs and sources: the docstrings in
`bindings.py`, and per role the pages under
[../base/index.md](../base/index.md) and
[../identity/index.md](../identity/index.md).

### Selection by OS family

A class's `profiles` is a list, for any OS, or a mapping of OS family to list.
`profiles(site, host)` takes the host's family's key, else its `like`'s
([catalogue.md#what-a-site-adds](catalogue.md#what-a-site-adds)). `managed` holds
the mapping, with a key for every product family that has a collection; a family
with neither a collection nor `like` has no key there and gets only what the
site's classes name. Refused at load: a host of any other family on a class whose
mapping lacks both keys; a mapping on a class that does not imply `managed`, which
could never apply; a managed host, not parked, that would run no role on such a
family, since a converge that does nothing reads as converged. A site does not
extend `managed`'s mapping, since it may not redefine a product class: it writes a
class of its own that implies `managed`.

A row's `os` lists the families it runs on. On any other family a row whose
predicate holds is **refused, not skipped** (`profile_table._os_problems`, in
`check_table`): a silently absent login path is the failure this exists to stop. A
row that should be skipped elsewhere belongs in another profile, which is what the
mapping is for. The family's name, its `like` or the role in its `also_runs` admits
a row. A row whose predicate does not hold needs no admission: a local site's bastion
on `rhel` loads, without the identity rows.

The family selects rows and nothing inside a role; the facts choose there
([../converge/index.md#the-os-gate](../converge/index.md#the-os-gate)).

## Parameter values

`params_for(site, host)` gives every option of every role in the host's
role list as `Param(value, level)`. A bound option has level `binding`
([Bindings](#bindings)) and nothing else sets it; every other option takes
the first level that sets it (`profile_table.LEVELS`):

1. `host`: the host's `params`, options the role declares per host only;
2. `hardware`: the host's hardware row;
3. `cpu`: that row's CPU row;
4. `site-class`: the site layer's class values;
5. `product-class`: the product layer's class values;
6. `default`: the role's.

Values are keyed `<role>.<option>` on every level. The hardware levels sit
above the classes because a board's need (a driver, a console) is a fact a
class cannot know. A host value on an option not declared per host is
refused: a host is a deviation from its classes, never a second place to
configure a role (decision 36 C4).

At load every host is resolved once. Refused: two of a host's classes
giving different values at one level with nothing above to decide, a
required option no level sets, and a lookup-shaped value
([Lookup-shaped values](#lookup-shaped-values)). That check runs where
every level passes: on each host's resolved value, the role default and
a record's filled-in field defaults included (`profile_table.resolve`);
on each level's values after their record fields are filled
(`role_values`); and on every default of an option in a site layer's
`roles.yml`, record field defaults included (`params.spec_defaults`), at
catalogue merge, since a default lands as a host variable too.

### Lookup-shaped values

`params.lookup_shaped`: a string, or a string inside a list or mapping,
keys included, that

- names the secret plugin (`params.SECRET_PLUGIN`) anywhere;
- carries Ansible's `#jinja2:` override header anywhere: it changes the
  delimiters the lexer assumes;
- holds, as Jinja's own lexer tokenizes it, a name token `lookup`,
  `query` or `q` that is not an attribute (after `.`), whatever the
  call's position or argument: the argument can be concatenated or
  filtered into the plugin's name, so no spelling check of it refuses
  it;
- or cannot be tokenized by Jinja at all (fail closed).

The lexer, not a pattern over the delimiters, decides where a template
region ends, so a `}}` inside a string literal does not end one;
`fundament-model` requires Jinja2 for it (`python/model/pyproject.toml`).
Plain text and Jinja without those names reach the role as data.
The lexer's verdict is memoized by value (`params._lexed_lookup`), since an alias
is one string and each use reaches it; the strings are values of a site's model
and hold no secret. Go-template text (alert text with `{{ $labels.x }}` or
`{{ with query "..." }}`) is refused as well, the first as
untokenizable; a role that takes such text needs its own opt-in
([../decisions/2026-10-28-converge-runner-fixes-2.md#open](../decisions/2026-10-28-converge-runner-fixes-2.md#open)).
`params.lookup_problem` is the one refusal message; person-profile
delivery parameters take the same check
([people.md#person-profiles](people.md#person-profiles)).

A secret is bound by the slot model, never by a param: a param lands as
a host variable under its option's name, and a lookup there would let
site data choose which secret a role input renders
([../converge/index.md#the-inventory-plugin](../converge/index.md#the-inventory-plugin)).

A value for a role the host does not run is
inert. `params_redundant(site)` reports values equal to the role default,
a report, not a refusal.

## Tiers

One vocabulary orders hosts for converge and, reversed, for reboots
(`entities.TIERS`). `tier_of(site, host)`:

1. `appliance` by kind;
2. `hypervisor` by a class with `guests` or guests placed on it;
3. else the earliest tier other than `client` among the services the host
   provides;
4. else `client`.

A service type carries its tier (`tier`); without it the type defaults by
what it is (the README lists the rule). The product marks a host's own
agents (ssh, the node exporter, the log source) `client` and the hubs
(metrics, logs, alerting, dashboards) `hub`. Without that marking every
managed host would land in `shared`, since every one provides the agents its
`managed` class implies; and because `client` ranks ahead of `hub` in
`TIERS`, the agents count only on a host that provides nothing else, or no
host could land in `hub`. A parked host has no tier.

Tiers replace revision 3's consumption derivation (`operations.dependents`,
deleted): the services a host provides say what it is to the others, which
the derivation could only guess from flows and mounts. How reboots use the
tiers: [operations.md#maintenance](operations.md#maintenance).

## What a site provides

- Its own profiles and class values in `catalogue/profiles.yml`. Every key and
  `after` entry naming a product role, there and on hardware, CPU and host
  `params`, by its current name: the host-side roles are `fundament.linux`'s, and
  a stale name is refused at load.
- Its CPU rows in `catalogue/cpus.yml` and role values that follow a board
  or a CPU on those rows.
- Host `params` only for options a role declares per host.
- Where it ships its own roles, the tree of
  [site-roles.md#what-a-site-provides](site-roles.md#what-a-site-provides);
  options named with the role's prefix, never like a projected variable; role
  names in the site's own namespace.
- Row tags that are names and not Ansible's special tags.
- Site roles that pass [The role surface](#the-role-surface): no
  formatting, delegation, connection keyword, shell form, computed
  lookup, `vars` or other host's `hostvars`, no assigned magic name, no
  include outside the role.
- URL values that pass [URL options](#url-options), path values that
  pass [Path options](#path-options).
- No value at any level for an option a role declares `bound`.
- Site roles free of the `apt-insecure` switches and calls, `files/`
  included, apt text that templates values only, mapping arguments to
  every module, no `module_defaults`, and no `include_vars`,
  `vars_files`, `vars_from`, `vars_prompt` or public role include. A
  template written to a computed path is apt text: plain values only, or
  a literal destination.
