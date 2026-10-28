# Converge runner fixes

Branch `agent/converge-runner-fixes`. Layout and format:
`../conventions/index.md`. Revises
[2026-10-28-converge-runner.md](2026-10-28-converge-runner.md).

## Change

The converge runner's review fixes: run variables untrusted, roles only
from the release, host keys pinned by the site's public halves with a
pre-play probe, the gate on the run's slots, a closed clean-tree check,
and the smaller fixes to signals, the child's shell, the parser, `--tags`
and the run's paths. `fundament-model` 0.5.2, `fundament-cli` 0.2.1
(on `fundament-model` 0.5.2, PyYAML declared), `fundament.core` 0.5.1.
Mechanism: [../converge/index.md](../converge/index.md).

## Decisions

1. **The site directory may be a subdirectory of its checkout; the whole
   checkout is checked** (the second boundary's C1 decision, as the code
   does it). Reason: a site repository may hold more than the site
   directory, and a check on the directory alone would let an edit beside
   it pass. Home:
   [../converge/index.md#the-second-boundary](../converge/index.md#the-second-boundary).
2. **Decision 45: a managed host with a public half is strict; trust on
   first use only where neither a half nor a carried line exists.**
   Revises `2026-10-28-converge-runner.md#8` ("managed hosts are trusted
   on first use until host-key delivery ships"): managed hosts are strict
   where the site holds a public half, accepting the half or the line the
   controller carried for that alias only; first use only where neither
   exists, reported per host. Reason: under first use an impostor got the
   whole play and the mismatch was reported afterwards; the half alone
   would block every adopted host, which keeps its own key until
   delivery. Conditions:
   - (a) the seed file is built before the gate mints, so an adopted
     host's first run is first use and its second has the half plus the
     carried line; the carried line lives under the runner's state
     directory only, never in the site or the store, and a line carried
     for one host is accepted for that host only;
   - (b) the report names per contacted host (the run's hosts and the
     jumps they hop through, transitively) the accepted key (public half,
     carried line, first use) and lists first-use hosts last; a host with
     a half or a carried line whose presented key matches neither is
     refused before the play, exit 3, naming the host, the fingerprint it
     presented and the half's and carried line's fingerprints it failed,
     through a pre-play probe (key exchange only, public-key
     authentication off, the scan file never trusted and deleted);
   - (c) the role-name shape is strict at load (three segments, each a
     lowercase letter then lowercase letters, digits or underscores); a
     `roles.yml` key or profile role that fails it is a load refusal
     naming it;
   - (d) the release namespace and resolution check runs before any run
     file and before the agent, exit 2 naming the role;
   - (e) the template-trust test and the role-shape test stand alone: no
     fake child, nothing they test is patched.

   Home: [../converge/index.md#host-keys](../converge/index.md#host-keys),
   [../model/roles.md#role-names](../model/roles.md#role-names).
3. **Run variables are untrusted.** `run.yml` is one `fundament_run`
   mapping under `!unsafe`, written by a YAML dumper, still passed as
   `-e @run.yml`; the inventory plugin sets the site path as plain data.
   Reason: `ansible-core` loads an `@file` trusted as a template, and a
   site row's tag ran a lookup in the process holding the store and the
   agent; play `hosts:` cannot read inventory variables, so the file
   stays. Home:
   [../converge/index.md#run-variables-are-data](../converge/index.md#run-variables-are-data).
4. **Roles run only from the release.** The model checks the role-name
   shape at load and refuses a site role in a product namespace; the
   runner checks every tier role's namespace, its own collection (a
   `galaxy.yml` or `MANIFEST.json`) and its resolution against the
   release's collection root before the child starts. Reason: a path as a
   role name loaded site Ansible content; the namespace check sits in the
   runner because sites load for more than the converge. With entry 3 this
   closes `2026-10-28-converge-runner.md#2` (C2): no site Ansible content
   reaches the child, by data or by role. Home:
   [../converge/index.md#roles-from-the-release](../converge/index.md#roles-from-the-release),
   [../model/roles.md#role-names](../model/roles.md#role-names).
5. **Row tags are names and never Ansible's special tags; `--tags` takes
   phases, row tags and role names only.** `apply` tags each role with all
   three. Extends `2026-10-28-converge-runner.md#17`. Reason: `always` and
   `never` change what a selection means, and a role name selected nothing
   before. Home:
   [../converge/index.md#the-command](../converge/index.md#the-command),
   [../model/roles.md#the-profile-table](../model/roles.md#the-profile-table).
6. **The gate takes the run's slots.** `run_slots` in the model gives the
   run's host, service and command-account slots plus the site-wide ones;
   the runner passes them, the pre-flight recomputes and refuses a
   difference; the gate's absent `slots` is every slot, a list exactly
   that list. Reason: a limited run dirtied the site for hosts outside the
   limit, and a missing `stop` slot elsewhere failed it. Home:
   [../model/secrets.md#the-slots-of-a-run](../model/secrets.md#the-slots-of-a-run),
   [../secret-store/ansible.md#secret_gate](../secret-store/ansible.md#secret_gate).
7. **The clean-tree check refuses what hides an edit**: any index tag but
   `H`, a gitlink, an `info/exclude` or `info/attributes` pattern, a
   `.git` that is not a real directory, a toplevel that does not hold the
   path; every git call of the check pins on the command line the
   settings a local config could use to hide an edit or a file
   (`boundary.CHECK_CONFIG`), and status lists every untracked file and
   submodule. Settings that change only how names compare stay the
   checkout's: forcing them reports phantom files on a case-insensitive
   filesystem. A `filter.*` key from any scope or include is refused
   before status, naming its origin: git has no switch that turns filter
   drivers off, and a driver ran a checkout program and accepted an
   edited file. Every git call of the check has a deadline
   (`boundary.GIT_TIMEOUT_SEC`, plus `boundary.GIT_GRACE_SEC` for its
   output to close) and is refused within it, whatever it left behind,
   since a `process` driver hung the check.
   The HEAD-to-branch comparison is gone; a branch named `main` without
   upstream still passes. The pre-flight re-runs the check on both
   checkouts. Reason: each evasion passed a modified checkout, and the
   comparison could not fail. Home:
   [../converge/index.md#the-second-boundary](../converge/index.md#the-second-boundary).
8. **Every program the run starts gets one scrubbed environment**
   (`ansible_cfg.tool_env`): the shell is `/bin/sh` and a shell's startup
   inputs are dropped, for the Ansible child and for every `ssh`,
   `ssh-agent` and `ssh-add` the runner runs itself. Reason: ssh runs a
   `ProxyCommand` through `$SHELL` with the run's agent socket in reach,
   and the operator's startup files ran there; the runner's own scans and
   probes take the same hop. Home:
   [../converge/index.md#hermetic-ansible](../converge/index.md#hermetic-ansible).
9. **SIGQUIT is shielded like the other stop signals, and the default
   agent key lifetime is two hours** (`settings.AGENT_KEY_LIFETIME`).
   Extends `2026-10-28-converge-runner.md#18`. Reason: Ctrl-\\ left the
   agent holding the key; the lifetime is a run's bound, not a working
   day. Home:
   [../converge/index.md#the-command](../converge/index.md#the-command),
   [../converge/index.md#controller-settings](../converge/index.md#controller-settings).
10. **The parser cannot exit without a report.** `-h`/`--help` only as the
    first argument; every parser exit is a refusal, exit 2. First contacts
    merge back on every exit path, and a failed merge-back is a report
    line saying the evidence is lost that turns an otherwise ok run into
    exit 1, never replacing another error's code; the state, output, run
    and socket paths must be their real paths before and after `mkdir`.
    Reason: a
    path to exit 0 without a report, dropped first-contact evidence, and
    a link carrying a `mkdir` into a checkout. Home:
    [../converge/index.md#the-command](../converge/index.md#the-command),
    [../converge/index.md#controller-settings](../converge/index.md#controller-settings).

## Consequences

- A site role names the site's own namespace and converges only once it
  ships in a collection of the release; a profile row tag is a name and
  never a special tag.
- `--tags` takes phases, row tags and role names only.
- A checkout with assume-unchanged or skip-worktree entries, a submodule,
  an `info/exclude` or `info/attributes` pattern or a gitfile `.git` is
  refused, whatever its local git config says. A site checkout with a
  git filter, git LFS included, is refused by the converge.
- A committed public half pins its host. A host with a half that presents
  neither it nor its carried line stops the run before any task, exit 3;
  the message names the key it presented and the keys it was checked
  against; a host with only a carried line is probed too. A jump the run
  hops through is reported and probed even outside the limit. After a
  reinstall, check the new key out of band, remove the carried line and
  commit the new public half. Edit the carried file only with
  `ssh-keygen -R`: ssh honours a hand-added pattern, host list or
  `@cert-authority` line in it for any alias.
- A failed known-hosts merge-back fails an otherwise ok run (exit 1).
  The report's last line lists the hosts trusted on first use.
- A limited run gates and writes public halves for its own hosts only.
- The settings paths must be real paths (no link); the default key
  lifetime is two hours.

## Open

- Not verified: the live play (`ansible-playbook` binds a port the
  sandbox refuses), the live probe against an impostor, the stale-agent
  test (no `ps` or `/proc` in the sandbox; it skips), the agent socket
  tests outside the sandbox's temporary directory.
- Host-key delivery retires the carried line for hosts with a half.
- A role that reads another entity's slot widens `run_slots` by that
  relation when the first such role exists.
- Still open from `2026-10-28-converge-runner.md#open`: ignored files the
  run loads, `PATH` under obligation 2, output retention, the hub marker,
  `tier_roles` as a model query.
