---
paths:
  - "python/host/**"
  - "python/agents/**"
  - "python/diag/**"
  - "collections/**/roles/*/files/**"
  - "collections/**/roles/*/templates/*.service*"
  - "collections/**/roles/*/templates/*.timer*"
---

# The host runtime contract

A program that runs on a managed host runs on an interpreter and a
dependency set this product pins, never on the distribution's. A distro
upgrade must not change what a program imports.

- **One host kit.** A role builds one environment per host under a local
  prefix from a locked `pyproject`, with a pinned interpreter and a
  pinned, checksummed installer. The prefix is a role input, never a
  literal in a program: programs are installed as entry points of the
  kit, so no file carries an interpreter path.
- **Install-time, never run-time.** The environment is materialised when
  the role converges. A unit's `ExecStart` names the materialised binary.
  A resolver in a unit (`uv run`, `pip`, a network fetch at start) is a
  defect: it wants a home, a cache and the network a timer may fire
  before.
- **Build beside, switch, never sync over.** An upgrade builds a new
  environment, proves it with a self-test, then switches a symlink. A
  running service is never synced in place.
- **Local disk only.** Environments live under the prefix on local
  storage, never on a network mount.
- **Fail-open where the host must stay usable.** A PAM hook or a login
  path that depends on the kit stays fail-open when the kit is missing;
  the halt path and the watchdogs run from the kit like everything else
  and are covered by the self-test.
- **Observable.** Every host exports its interpreter and core-library
  version as a metric, so a host left behind is visible before it matters.
- **The core library** holds mechanism without domain: run a child with a
  timeout, load settings, log to the journal, write a metric file
  atomically with the right mode, take a lock, HTTP client and server,
  x509 parsing. Domain modules (zfs, restic, backup) sit on top of the
  primitives and no primitive imports one. A helper enters the library
  when a second caller exists or when it codifies a trap that already
  cost something; the trap is one of its tests.
- **One settings contract per program.** A program reads one settings
  file whose schema lives with the program; the role renders it from the
  role's inputs. The schema is the contract between role and program and
  is tested.
