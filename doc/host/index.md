# Host runtime and the host core library

How a product program runs on a managed host, and the library every such
program shares. The rule this implements is `.claude/rules/host-runtime.md`;
this page is the mechanism. The environment the library is installed into
is the host kit: [kit.md](kit.md).

## What the library is

`python/host` is the distribution `fundament-host`, import name
`fundament_host`: mechanism without domain, standard library only. No
runtime dependency means no upgrade or CVE obligation on the hosts that
carry it and no compiler or distribution package there. The API, with the
reason for each helper, lives in the module docstrings; the package
docstring holds the export table.

- **Primitives**: `process` (start a child with a deadline), `query` (ask a
  command a question), `settings`, `log`, `syslogger`, `files`, `locks`,
  `metrics`, `http`, `server`.
- **Domain namespaces**: `x509`, `zfs`, `restic`, `backup`, `updates`,
  `disks`, `identity`, exported whole (`fundament_host.x509.certificate`, never a bare
  `certificate`). `updates` and `disks` carry the base roles' programs,
  `identity` the identity client's ([programs.md](programs.md)). No
  primitive imports a domain module; a test walks the imports.
- **Self-test**: `selftest`, the entry point `fundament-host-selftest`
  the kit runs to prove an environment ([kit.md#self-test](kit.md#self-test)).

Names resolve lazily: importing the package loads no submodule, asking for
`run` loads `process` only. A login hook asks for `run`, `load_settings`
and `syslog_journal`; it must neither load TLS and `http.server` nor fail
because an unrelated module cannot be imported. The cost: `import
fundament_host` proves nothing, which is why the self-test imports every
module first.

A helper enters the library when a second caller exists or when it
codifies a trap that already cost something; the trap is one of its tests.

## Product names

Fixed by the product, the same on every site, so alert rules and unit
templates are one contract. Home: `fundament_host.names`; the kit role's
`vars/main.yml` and every template are tested against it.

| Constant | Value | Read by |
|---|---|---|
| `UNIT_ENV` | `FUNDAMENT_UNIT` | `locks`: a unit sets it to `%n` so a lock holder names its unit |
| `BUILD_ENV` | `FUNDAMENT_HOST_KIT_BUILD` | [kit.md#holding-a-daemon-to-the-live-build](kit.md#holding-a-daemon-to-the-live-build) |
| `TEMP_PREFIX` | `.fundament-` | `files.atomic_write`; the textfile collector's sweeper removes leftovers by it |
| `METRIC_PREFIX` | `fundament_` | every metric family the product publishes |
| `SYSTEM_PATH` | the fixed system search path | `process.which`: bare command names never resolve over the process `PATH` |

A site has no name prefix: where one site must be told from another
(export namespace, federation labels) `site.name` is the discriminator
([model/README.md#siteyml](../../model/README.md#siteyml)). The one
site-chosen path is the kit's install prefix, a role input.

## Conventions the library fixes

One convention per mechanism, so a caller trained on one helper cannot
misread another.

- **Deadlines are required.** `run(timeout=)`, `tool(timeout=)` and
  `lock(wait_sec=)` have no default; a non-finite or non-positive deadline
  is refused. A child without a deadline hangs a timer job or the halt
  path.
- **A child that does not die is abandoned, not waited for.** At the
  deadline `run` kills the child's process group and reaps it for
  `process.REAP_GRACE_SEC`; a child still alive (uninterruptible sleep on a
  hung network mount) is left with its pipes closed for the service
  manager to collect with the unit's cgroup, and `Result.abandoned` says
  so. `Result.timed_out` and `Result.started`, never the exit number, tell
  a timeout, an exec the OS refused and a non-zero exit apart.
- **Silence is not absence.** `query`'s `default=` covers an answered
  failure only (non-zero exit, wrong shape); a timeout or a child that
  never started always raises `CommandFailed`. A taken default is logged.
- **Two configuration channels and no third.** `settings.env` for what a
  unit passes in `Environment=`; `settings.load_settings(path, schema)` for
  the one settings file of a program. The schema lives with the program
  and is the contract with the role that renders the file (rendered as
  JSON of a validated dict). A schema default must match its own type and
  must be harmless: a missing file switches the dangerous thing off, never
  on; anything else is a required key. Every failure is one line naming the
  key, raised together as `SettingsError`. A program a caller enters takes
  no configuration from the environment, which is partly the caller's.
- **Durations are seconds** and say so in the name (`..._TIMEOUT_SEC`).
- **Logging by how the program is started.** A unit's program uses
  `log.journal` (a priority marker per line, so a traceback files at its
  priority); a program a caller enters (PAM, forced command), whose stderr
  is not the journal, uses `syslogger.syslog_journal`; a program only a
  play starts logs plain stderr. The journal tag is the unit's
  `SyslogIdentifier=`.
- **Files are replaced atomically with an explicit mode.** `atomic_write`
  writes a temp file named with `TEMP_PREFIX` beside the target and
  renames it; the parent directory is the deployer's. No directory fsync:
  no caller persists a decision to disk yet; the first that does reopens
  the question.
- **Metrics are textfiles.** `metrics` renders family-grouped exposition
  text and reads it back strictly: a bad line fails the whole file, so a
  half-read file never reads as "no data". `value=None` declares a family
  without a sample, so an alert sees an absent series instead of a
  sentinel. Metric names and help texts belong to each program; the
  format is the library's.
- **A lock is had or refused.** `lock` names its holder in the lock file;
  an uncaught `LockBusy` ends the program non-zero and a program exits
  `locks.EXIT_BUSY`. There is no way to spell "skip".
- **HTTP returns every outcome.** `http_request` has a whole-exchange
  deadline, follows no redirect unless asked, takes no proxy from the
  environment, speaks http and https only, and never sends credentials
  (`Authorization`, `Cookie`) across a redirect that leaves the origin.
  `server` has a whole-connection deadline, a connection cap and a body
  cap; a chunked request body is answered 411.
- **X.509 is read, not validated.** `x509` is a strict DER reader so no
  host carries a second OpenSSL and no check parses `openssl x509 -text`.
  It decides no trust. `Name.rfc4514()` spells a name as the
  `cryptography` package does, so a label rendered by either is the same.
- **Secrets stay off argv.** The library passes a secret only as a file
  path or as `input=` to a child.

### The backup ledger

`backup.ledger` keeps a freshness series per (source, target) pair across
runs, because a series that disappears cannot age into an alert. A pair
leaves the ledger only through `retain(target, sources)` called with a
listing that answered, for that one target, or through
`drop_targets(declared)` when its target is no longer declared; a failed
listing never deletes a series. The metric families are the constants of
`fundament_host.backup`. The run's own verdict is not the ledger's.

## How a program uses the library

- **Unit programs** are console-script entry points of a package installed
  into the kit. A unit runs `<prefix>/current/venv/bin/<entry>`; no file
  carries an interpreter path.
- **Entered programs** (a PAM hook, a forced command, a hook another
  program calls) are started as
  `<prefix>/current/venv/bin/python -I -m <module>`; the module carries a
  `__main__` guard. Isolation must happen before the first import: a
  scrub inside an entry function runs after a caller's `PYTHONPATH` has
  already been read, and an entry-point script's interpreter line carries
  no flag of the product's choosing. A test runs the self-test this way
  against a planted module.
- **Programs off the kit** are a written exception class: standard library
  only, isolated mode, a test per program that proves it does not import
  the kit. They are for a program whose silent absence would be unsafe
  when the kit is missing. None exists yet.

## Building and versioning

`make wheels` builds the wheel into the kit role (`make check` runs it
first). The build uses the backend from the workspace lock without build
isolation, so the wheel depends on the lock and not on a resolution at
build time, and it needs no network. The wheel is reproducible (a test
builds it twice and compares), which the kit's build id relies on. The
version is read through `importlib.metadata`; `requires-python` is the
workspace floor and the kit pins one exact patch above it.

The dev environment's interpreter is pinned by `.python-version`;
`make sync` provides it.

## Not in the library yet

A log-injection filter (control characters spelled out before a record
leaves) enters when a second caller needs it.
