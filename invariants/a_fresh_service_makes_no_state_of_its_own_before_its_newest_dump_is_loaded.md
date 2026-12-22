# A fresh service makes no state of its own before its newest dump is loaded

A service whose repository holds snapshots of its entry is installed, then loaded from the
newest one, before it makes an organisation, an account, a bot, a realm or a backup of its own.

## Decided

By the operator, on 2026-12-22, with
[the ADR of the restore point](../doc/adr/a-fresh-service-is-restored-at-its-roles-restore-point-after-its-software-is-installed.md):
accept the ADR, and make this an invariant of fundament, its check the restore run on the trial
machine in the guest, due when the order in the zulip or backup role changes and before each
release; the identity provider follows with its own run when a trial machine with an identity
provider exists.

## Check

One run: `python3 tools/trial-host/restore_run.py`, with `TRIAL_HOST_HOME` and
`TRIAL_HOST_SSH_PORT` of a trial state that holds the snapshots its page names
([tools/trial-host/README.md](../tools/trial-host/README.md#the-restore-run)). It prints PASS and
one record line, or the first deviation and exit status 1. It is no part of `make check` or of
`make check/landing`: it takes about 35 minutes of machine time (a run is three boots and one converge). It is a program, no steps by hand.

What it shows, on the trial machine's Ubuntu 26.04 image: on an installed machine a marker (a
channel with a name made for the run) that only the dump brings back, the backup unit, the
repository carried to the stand-in of a machine that is installed and has no state of the
service. Before the restore the backup unit of that machine fails and names the guard file. After
ONE converge (failed 0) the marker is there, the organisation and the bots are the dump's (the
organisation's id and creation time are those of the installed machine), the converge's output
holds no `fundament: made`, the guard file exists, the repository holds no seed (the snapshots
it held when carried in). The first backup after it is one new snapshot, and that snapshot
holds the marker.

It is due:

- when the order of tasks in the `zulip` role changes: the restore point's place relative to the
  installer, the data volume, the uploads bind and every task that makes state of the service's
  own (the settings lines, the identity provider block, the organisation and the bots), or when
  the `backup` role's `reprovision` or `restore_point` entry changes;
- before each release: the release's candidate commit, run in the guest by a builder
  ([doc/operate/release.md](../doc/operate/release.md#who-does-what)).

A record is `property | date | product commit | environment | result`, added below by whoever
ran it. It stands for the property until the order it shows changes.

## A hit

A deviation stops the run at its first step and is a defect of the change that moved the order,
not of the run: the order is repaired, or the invariant is questioned with the operator. The
machine is stopped and the state's snapshots are as they were on every way out.

## What it covers

- The chat server (the service type with the catalogue word `restore_point`).
- Per run: the order of the restore point against the installer, the settings, the identity
  provider block, the organisation and the bots; the guard file as the gate of the backup unit;
  that no seed is made over a restored repository; that the first backup after the restore holds
  the dump's content.

## What it does not cover

- The identity provider (keycloak): its type has no `restore_point` word yet. It follows with
  its own run when a trial machine with an identity provider exists.
- A real provider (latency, locks, host key), a real dump's size and the room and time it needs
  on the root filesystem, a real public name and certificate after the restore, persons signing
  in to the restored organisation, the vendor's push service (closed on every trial state: the
  run refuses a state whose proxy lets it through, and never registers a machine there).
- A dump of another Zulip, Postgres or base OS release: `fundament-zulip-load` refuses it, read
  from the program and not shown by this run.
- A load killed half-way and a converge killed between the load and the accounts: the ADR's
  evidence shows them once; the run does not repeat them.

## Records

- a_fresh_service_makes_no_state_of_its_own_before_its_newest_dump_is_loaded | 2026-12-22 | product
  commit d9a046f3816a0e4c3d50725ffffbdeece91b3326 | the trial machine (QEMU, Ubuntu 26.04 cloud
  image, snapshots `zulip-installed` and `installed-bare` of its state) | PASS, 32 minutes
