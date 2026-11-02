# The host kit

The role `fundament.linux.host_kit` gives every host that runs a product
program one Python environment the product pins: an exact interpreter
patch, the host core library ([index.md](index.md)) and the host
programs, built from a lock under a local prefix, never the distribution's
interpreter or packages. A distribution upgrade cannot change what a
program imports; two hosts converged a month apart run the same bytes; an
upgrade is built beside the live environment, proved on the host and only
then switched to; every host publishes which build it runs.

Inputs and their defaults: `meta/argument_specs.yml` of the role (values
in `defaults/main.yml`, held equal by a test); the inputs that are URLs:
`meta/fundament.yml` (`url`). `host_kit_prefix`, `host_kit_uv_bin` and
`host_kit_textfile_dir` are `path` options, checked at load as canonical
absolute paths
([../model/roles.md#path-options](../model/roles.md#path-options)). Product constants that are not inputs:
`vars/main.yml`, tested against `fundament_host.names`. The release pins
are among them (`host_kit_uv_version`, `host_kit_uv_sha256`,
`host_kit_python_version`, `host_kit_uv_upstream`): they build paths, the
download URL and the build id, so a site value there would be a path or a
second template. They are not in `roles.yml`, so the model refuses them as
params ([../model/roles.md#parameter-values](../model/roles.md#parameter-values)),
and role vars outrank host vars besides.

## What a site provides

Nothing is required. The role runs on every host through the product's
`base` profile. Optional, as class values in the site's
`catalogue/profiles.yml` or on hardware and CPU rows
([../model/roles.md#parameter-values](../model/roles.md#parameter-values)):
the install prefix (`host_kit_prefix`, on local disk), the uv binary path
(`host_kit_uv_bin`), mirrors for the two downloads (`host_kit_uv_mirror`,
`host_kit_python_mirror`), index arguments for service environments
(`host_kit_uv_extra_args`, an argv, never a shell) and the number of builds
kept (`host_kit_keep_builds`). The two mirrors are `url` options, checked
at load as https URLs
([../model/roles.md#url-options](../model/roles.md#url-options)); an empty
value means upstream. A uv mirror is a base that reproduces upstream's
layout `<base>/<version>/uv-<triple>.tar.gz`; the site names the base,
never a pattern. The role declares no
per-host option, so a host cannot set them on its own. The textfile
directory and the TLS flag are not site values: a binding function derives
them from the observability role and from the programs a host carries
([../model/roles.md#bindings](../model/roles.md#bindings); none binds
`host_kit` yet, so the role defaults apply). The consumers bind the kit's
resolved prefix and textfile directory from it, never a second default
([../base/index.md#the-kit-and-its-consumers](../base/index.md#the-kit-and-its-consumers)). `fundament converge` hands the resolved
values to the role as host variables through the inventory projection
([../converge/index.md#the-inventory-plugin](../converge/index.md#the-inventory-plugin)).

Before a converge the controller runs `make wheels` (or `make check`):

```
make wheels
```

The wheel is untracked; without it the role fails on the controller,
before it touches a host. The same target builds the model wheel, role
catalogue included
([../model/roles.md#a-parameter-is-declared-once-at-its-role](../model/roles.md#a-parameter-is-declared-once-at-its-role)),
and last the `fundament-cli` wheel into `dist/cli`, which carries both
collections, this host wheel inside `fundament.linux`
([../converge/index.md#hermetic-ansible](../converge/index.md#hermetic-ansible)).

A host needs egress to the uv release host and the managed-interpreter
host, unless the two mirror inputs name reachable copies. It must be Linux
on glibc and one of the architectures in `host_kit_architectures`
(`vars/main.yml`); anything else is refused by an assert at role start.

## Order of a converge

1. **Run once.** The role ends at once when `host_kit_converged` is set on
   the host: a dependency gated differently by two consumers is two role
   instances in one play, and without the guard the kit syncs once per
   instance. Needs ansible-core 2.18 (`meta: end_role`). The fact is set
   last, so a run that failed on the way never marks the host done.
2. **Normalise the prefix** into the fact `host_kit_root`: trailing slashes
   are stripped, and what remains must be a canonical absolute path (no
   empty, `.` or `..` component, not `/`), else the role fails with the
   input in the message. The same guard holds `host_kit_uv_bin` and
   `host_kit_textfile_dir` to the same canonical pattern
   (`host_kit_canonical_path`) and each element of
   `host_kit_uv_extra_args` to a single printable word, for a caller that
   does not go through the model: `host_kit_uv_bin` follows `exec` in the
   `umask` wrapper, where a word starting with `-` is an option of `exec`.
   Every later path derives from `host_kit_root`; no later task reads
   `host_kit_prefix`. Two spellings of one directory
   (`/opt/fundament/`, `/opt//fundament`) would make the prune miss the
   live build by string and delete it; a relative path would depend on the
   connection's working directory. `host_kit_keep_builds` below 1 is
   refused too.
3. **Refuse what cannot be built**: not Linux, an architecture without a
   pinned uv, musl (`ldd --version`). The uv target triple is derived from
   `ansible_architecture`.
4. **Install uv.** A read-only probe of `host_kit_uv_bin --version`; when it
   does not show `host_kit_uv_version`, one block downloads the tarball
   from `(host_kit_uv_mirror or host_kit_uv_upstream) ~ '/' ~ version ~
   '/uv-' ~ triple ~ '.tar.gz'`, a Jinja concatenation with no substitution
   on a site value (`str.format` on a site param read controller memory),
   checked against `host_kit_uv_sha256` for the triple, unpacks it into
   `<root>/uv-<version>` with root ownership whatever the archive says, and
   copies only `uv` to `host_kit_uv_bin`. One condition for the whole
   chain: a host with the pinned uv but a lost prefix must not unpack a
   tarball nobody fetched. Superseded uv trees and tarballs are removed by
   comparing against the two exact live names, never by a pattern.
5. **Build the core environment** through the environment routine
   ([below](#the-environment-routine)), proved by
   `fundament-host-selftest --check` (plus `--require-tls-trust` when
   `host_kit_require_tls_trust` is set).
6. **Publish the build-info metric** through `current`, so it names the
   live build ([Self-test](#self-test)).
7. **Prune the uv cache.**
8. **Set** `host_kit_build` (the live build id) and `host_kit_converged`.

Idempotency: unchanged inputs name the existing complete build; nothing is
synced, the switch and the metric are unchanged, nothing restarts.

## The environment routine

`tasks/env.yml` builds one environment; the role runs it for the core
environment and a consumer includes it for a named service environment.
Steps, in order:

1. On the controller, list the manifest (`*.toml`, `uv.lock`) and the
   wheels with their sha256 through `fundament.core.controller_files`
   ([below](#controller-files)); assert manifest, lock and at least one wheel
   exist (an empty find would hash to the same name on every host).
2. **Build id**: sha1 over the sorted entries `<name>:<sha256>` (a wheel as
   `wheels/<name>`), joined with `|`, followed by the interpreter pin and
   the uv pin. Names and not only contents, because `copy` never removes a
   file: a renamed input with unchanged bytes must not reuse a directory.
   The pins are part of the id, so a new interpreter patch is a new build.
3. A build directory without its `done` marker is a build that failed
   halfway: it is removed and rebuilt from scratch.
4. Ship manifest, lock and wheels into `builds/<id>/`.
5. `uv sync --locked --no-dev` with the managed interpreter of
   `host_kit_python_version` only (no distribution interpreter, no system
   site-packages), under a `umask 022` wrapper that keeps argv intact (a
   077 become shell would make the environment unreadable to non-root
   units). `--locked` refuses a lock that no longer describes its manifest.
   The manifest is `package = false`; then the wheels are installed with
   `uv pip install --no-deps --no-index`: nothing is resolved for them.
   Both tasks give uv a literal `UV_*` mapping (environment path, cache,
   interpreter directory, managed-only preference, downloads, no
   progress), as the role surface requires
   ([../model/roles.md#the-role-surface](../model/roles.md#the-role-surface),
   rule `environment`); `host_kit_python_mirror`, when set, reaches the
   sync as `--python-install-mirror` on the argv, so no name of the
   mapping is conditional.
6. Run the check argv with the new build's own binaries. A failure fails
   the converge with the old environment still live.
7. Touch `done`. The change signal of a build is whether `done` existed
   before, never uv's output: a wording change in uv would otherwise make
   every converge look unchanged and never restart a consumer.
8. Switch `current` to the build (a symlink).
9. Prune: every other build without `done`, and of the complete
   predecessors ordered by mtime (names are hashes) all but the newest
   `host_kit_keep_builds - 1`. The live build is excluded by name. Managed
   interpreters under `<root>/python` are never pruned: predecessor
   environments link into them and are the rollback.

Check mode runs the probes and the controller-side listing; it builds,
switches and removes nothing.

### Controller files

`fundament.core.controller_files(paths, patterns)` is an action plugin of
the core collection (`plugins/action/controller_files.py`; documentation
stub under `plugins/modules/`). It runs in the controller process: no
inventory host, no transport, so no site host can answer for the
controller ([../converge/index.md#no-delegation](../converge/index.md#no-delegation)).
It returns `files: [{path, checksum}]`, sha256, sorted by path; a missing
directory lists nothing. Only regular files directly in a path count.
The path check is lexical; the reads then go by descriptor: each directory
is opened from `/` one component at a time without following a link
(`fundament_secrets.open_dir`
([../secret-store/index.md#public-halves](../secret-store/index.md#public-halves))),
each entry is opened `O_NOFOLLOW` relative to it and hashed through that
descriptor, so the object checked is the object read, and lexically below
a root is really below it. Refused, failing the task:

- a path that is relative, holds a `..` component, or lies outside both
  roots: the calling role's `files/` directory and the release root
  (`release_root()`, the collections path the action ships in);
- a link at any component of a path;
- a pattern that is a path (holds `/`, or is `.` or `..`): a pattern is a
  file-name glob;
- a matching entry that is a link.

A caller passes the role's own include vars (`{{ role_path }}/files/...`),
never a host or site variable; a variable may only select among
product-defined names. The roots are taken by real path.

### Layout on a host

```
<uv_bin>
<root>/uv-<version>/  uv-<version>.tar.gz
<root>/python/        managed interpreters, shared, never pruned
<root>/cache/         uv cache
<root>/builds/<id>/{venv,wheels,pyproject.toml,uv.lock,done}
<root>/current ->     builds/<id>
<root>/envs/<name>/{builds/<id>/...,current}    a service environment
<textfile_dir>/fundament_host_kit.prom
```

`<root>` is `host_kit_root`. Each build's entry-point scripts name their
own build's interpreter, so a path through `current` runs one build
consistently; an environment is not relocatable and is built at its final
path.

### Service environments

A service whose program needs PyPI dependencies gets its own environment
under `<root>/envs/<name>`, with the same uv, the same interpreter pin and
the same build-beside, prove, switch and prune. The core environment has no
runtime dependencies. A consumer role includes the routine after the kit
has run on the host:

| Variable | Meaning |
|---|---|
| `host_kit_env_name` | the environment's name |
| `host_kit_env_manifest` | controller directory with `pyproject.toml` and `uv.lock` |
| `host_kit_env_wheels` | controller directory with the wheels |
| `host_kit_env_check` | argv proving the build; its first element an entry point of the environment |

The two directories lie below the consumer's own `files/` or the release
root ([Controller files](#controller-files)). It sets
`host_kit_env_build_id` and `host_kit_env_root`. No service environment
exists yet.

## Self-test

`fundament-host-selftest` runs with the environment's own interpreter and
proves the environment, not the code: it imports every module and
resolves every export first (lazy loading would otherwise hide a module
that cannot be imported), then exercises the traps the library closes,
one case each (`fundament_host.selftest.CASES`). Nothing binds a port or
dials out.

- **Trust anchors.** It counts the CA certificates the default TLS context
  loaded plus the hashed entries of the CA directory (OpenSSL reads a
  hashed directory lazily, so the loaded count is 0 on layouts whose HTTPS
  works). Zero is a warning, fatal with `--require-tls-trust`. Evidence
  that anchors exist, not a handshake.
- **Output**, last line:
  `checked|wrote|unchanged python=<version> core=<version> build=<id> tls_ca=<n>`.
  The build id is read from the interpreter's real `sys.prefix`.
- **Metric.** `--metric PATH` writes the family
  `fundament_host_kit_build_info{python,core,build} 1` only when the text
  differs, so the file's mtime dates the last environment change, not the
  last converge. `--check` writes nothing.

A host left behind shows as a minority `python` or `build` label across
hosts; no alert reads it yet.

## Holding a daemon to the live build

`tasks/restart_stale.yml`, included by a consumer right after the task that
starts a long-running unit, with `host_kit_unit`, under the same `when:`
and tags. It needs `host_kit_build`, so the kit must have run on the host
in the same play. It reads the unit's main pid and
`/proc/<pid>/environ`, and restarts the unit when `FUNDAMENT_HOST_KIT_BUILD`
(`fundament_host.names.BUILD_ENV`) does not equal the live build id; a
process without the variable counts as stale, a process that went away
between the reads is not a failure.

Why the process and not the unit file: a handler's restart is lost for good
when a play aborts after the template wrote the new id, and the next run
finds the file current. Why host state and not a run fact: a play that ran
the kit without the daemon's role would use the fact up. `systemctl show
-p Environment` shows the unit file, not the process; read
`/proc/<pid>/environ` when checking by hand.

## For a consumer role

The consumers so far are `unattended_updates` and `disk_encryption`
([../base/index.md#the-kit-and-its-consumers](../base/index.md#the-kit-and-its-consumers)).

- Order the role after the kit in the profile table, with
  `after: [fundament.linux.host_kit]` and its `why` on the row
  ([../model/roles.md#the-profile-table](../model/roles.md#the-profile-table)),
  never with a meta dependency: ordering is declared once, and the
  converge's `include_role` runs a role's meta dependencies again on every
  include.
- Take the kit's prefix and textfile directory as bound inputs, from the
  host's resolved `host_kit_prefix` and `host_kit_textfile_dir`, never as
  a default of your own.
- `host_kit_require_tls_trust` is a host-level value, never a dependency
  parameter (argument spec).
- Declare the role's own options in its `meta/argument_specs.yml`, every
  option with a default or `required: true`, and the options a host may set
  in `meta/fundament.yml` (`per_host`). A checkout loads the specs
  directly; the installed catalogue file is rebuilt with the wheel, and a
  wheel whose file differs from the specs is refused:

  ```
  make wheels
  ```

  Every option starts with the role's short name and `_`, and none is an
  `ansible_*`, `fundament_*` or magic variable name or a projected
  variable (`inventory.PROJECTED`): the value becomes a
  host variable under that name
  ([../model/roles.md#a-parameter-is-declared-once-at-its-role](../model/roles.md#a-parameter-is-declared-once-at-its-role)).
  The role joins a host through a profile-table row
  ([../model/roles.md#the-profile-table](../model/roles.md#the-profile-table)).
- A unit runs `ExecStart=<prefix>/current/venv/bin/<entry>` with
  `SyslogIdentifier=<entry>`, the settings file path in `Environment=`,
  `FUNDAMENT_UNIT=%n` where the program takes a lock or names its unit,
  and, when long-running, `FUNDAMENT_HOST_KIT_BUILD=<host_kit_build>`
  followed by `restart_stale` in the role. A oneshot, timer job or hook
  starts from `current` each time and needs neither.
- An entered program follows [index.md#how-a-program-uses-the-library](index.md#how-a-program-uses-the-library).
- Nothing resolves at run time: no `uv run`, `pip` or fetch in a unit.

## Rolling back by hand

Pointing `current` at a predecessor build, restarting the units that carry
the build line and republishing the metric buys time only: the next
converge switches back to the build its inputs name. A lasting rollback is
a change of the inputs (the wheel or a pin).

## Not verified

What has not run on a Linux host: the decision record of this unit,
[../decisions/2026-10-26-host-core.md#open](../decisions/2026-10-26-host-core.md#open).
