---
id: a-landing-runs-a-set-under-ninety-seconds-and-the-full-check-runs-nightly
title: A landing runs a set held to 90 seconds, the slow groups join by the changed area, the full check runs nightly and at a candidate
date: 2026-12-15
status: proposed
---

# A landing runs a set held to 90 seconds, the slow groups join by the changed area, the full check runs nightly and at a candidate

## Context

Every landing ran `make check`: 4958 cases (2264 test functions in 252 files), 4936 passed and
22 skipped in 401 s of pytest wall time under a guest load of 15 to 23, one run at one commit.
The review of the tests found the cost in three groups, not in the count: 3498 cases (71%) take
under 0.05 s and together 37 s of summed time, while 631 cases (12.7%) are 65.5% of the summed
time:

- the 30 or so files that run a real ansible-playbook: about 498 cases, 727 s summed;
- `tests/secret_store/test_secret_hold.py`: 34 cases, 237 s summed (real processes and signals);
- `tests/test_hand_scripts.py`: 99 cases, 67 s summed (the operator's Mac scripts against a
  stand-in Mac).

Everything else is 4327 cases and 542 s summed; the wall time of that remainder is an estimate of
about 140 s at the load of that run, and has not been measured.

The operator decided on 2026-12-15 (answer 1a) and added: "but try to keep the tests here under
90 seconds; perhaps take corner cases out as well." Corrected the same day: do not measure for
the budget, observe it; when a landing run breaks it, step in at the next run.

## Decision

- A landing runs the landing set: lint, the wheels and every test outside the three slow groups,
  plus each slow group whose area the change touches. `make check/landing` runs it against
  `BASE` (default `origin/agent/main`), prints which groups it ran and which it left to the full
  check, the count of skipped cases with the reason, the slowest cases and, as its last line,
  its wall time against the budget and the load at its start.
- The areas are those of the group. The ansible-playbook files join where a collection or the
  runner changed; the hold test where the secret store changed; the hand-script test where the
  scripts under `tools/probe` changed. A changed test file of a group joins its group.
- A change to the selection itself, to a helper every test shares (`tests/conftest.py` and the
  helpers beside it), to `pyproject.toml`, `uv.lock` or the `Makefile` runs the full check.
  A change git cannot read runs it too.
- The selection is `tools/landing.toml`: one file, read by `tools/landing.py`. Nothing is marked
  in the test files.
- The full check is `make check`, unchanged. It runs once a night on `agent/main` and at a
  candidate. The city sets both up.
- The budget is observed, not measured for. Where a landing run takes longer than 90 seconds,
  the cut is made at that point by this rule: a slow case may move to the full check; a corner
  case that covers only an unusual branch of a contract already tested in its common case may be
  deleted, as long as it is no trap (a defect that happened or an easy mistake, named so) and no
  security property. Traps and security properties stay.

## Consequences

- A landing that touches no slow area does not run 65.5% of the summed test time. What a change
  to the model, the host library or the doc generators breaks in a live play shows at the next
  full check, not at the landing; the model and the host library are not areas of the live group
  because the model is imported by 133 of the 252 files and would join the group at nearly every
  landing.
- A skipped case is a hole nobody sees; the landing prints its count and reason. The guest has no
  `age`, so 17 hold cases skip there whatever the selection says.
- A new test file that runs a real ansible-playbook joins the landing set until it is added to
  the group in `tools/landing.toml`.
- A builder runs `make check/landing` before hand-over; `make check` stays the gate of a
  candidate.

## First cut

The first observed landing run took 154 s (4390 passed, load 17.5, 24 cpus, 4 workers). By the rule
above, twelve slow files moved from the landing set to groups of their own in `tools/landing.toml`,
each with the part of the product it needs as its area: the IKEv2 first start and the gateway
ways, the inventory plugin and the projection of the model, the wheels and the release, the
person commands and the handbook pages, the booking share export, the backup program, the
prometheus backup jobs and the host network files. A change outside the area of a moved file shows
what it breaks there at the next full check. No case was deleted.

## Second cut

Two landings that touched a collection ran 294 s and 295 s: the area `collections/*` pulled every
file that runs a real ansible-playbook (25 files, about 300 s summed) into the landing of any
change under the collections, a README included. The group is now one per thing that is run, and
a group joins where the roles, playbooks or plugins its files read changed (found by running each
file and listing the sources it opened), so a change to one role runs the files that run that
role:

- The files that copy a role into a scratch tree and run it have that role (and the plugins they
  load) as their area.
- The files that go through the runner share `python/cli/*`, the plugins and playbooks of
  `fundament.core` and every collection's plugins; each adds the playbooks and roles it drives.
- A role's `meta/` (argument spec, `fundament.yml`) feeds the catalogue the runner and the site
  model read, so it joins `live_runner` and `live_site_model`, whatever role it is.
- `inert` lists what no test reads: the README of a collection and of a role. A change to only
  those joins no group.
- `test_roles.py` (every role) and four short files that depend on most of the collections stay
  in the landing set.
