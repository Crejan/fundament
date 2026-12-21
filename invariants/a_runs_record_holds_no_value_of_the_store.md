# A run's record holds no value of the store

Nothing under the run's output directory contains a value the run read from the store.

## Decided

By the operator, on 2026-12-21: this is an invariant, the scan is its check, and a hit is
reported only.

## Check

The runner's own scan, `python/cli/src/fundament_cli/converge/record_check.py`, and its test
`tests/cli/test_record_check.py::test_record_holds_no_store_value_and_a_hit_is_named_by_ref_file_and_line`.

The scan runs at the end of every run that has an output directory and opened the store
(`cli.run_verb`): `converge`, `play`, and the verbs that run a play (`ca`, `person`). Every
`Store.get` of the run, in the runner and in Ansible's workers, appends its ref to a file of the
run; the scan looks in the output directory for the value of each ref. The test runs in `make
check` and in every `make check/landing`. The scan's own wording and the test's name state the
property in other words (the report line `record: <n> ref(s) the run read looked for in its
record, none found`, the test name above); they stay as they are.

## A hit

It is reported by ref, file and line, never by value: `record: <ref> is in <file> line <n>`.
The files of the run's output directory become mode 0600 (the directory 0700). The exit code of
the run does not change. This is the operator's decision, not a gap. A scan that cannot run, or
cannot read a ref, says so in the report (`record: not checked: <ref>: <reason>`) and does not
fail the run either.

## What it covers

- Every ref read through `Store.get` in a process of the run, in every file under the run's
  output directory (`ansible.log`, `play.json`, `report.json`, `report.txt`, anything else
  there; symlinks are not followed).
- Per ref: the whole value from 8 characters and its base64, each line of the value from 16
  characters, and for a record (a JSON object) each string field of it, by the same lengths.
- The report and its JSON are written before the scan, so the scan reads them too.

## What it does not cover

- A secret a host makes for itself, or a value derived from a stored one: neither is a store
  read, so neither is looked for.
- A value read without `Store.get`: a read straight from a provider is not logged, so its ref
  is never searched. The scan's own read of each value is such a read, by design.
- A pack's second load: a ref read through another load's store (a pack run alone reads that
  load's automation key) is logged by name, but the scan looks the value up in the run's own
  store, not in that load's view, so it is either not checked or checked against another value.
- A value re-encoded, or too short: only the whole value, its base64 and its lines are looked
  for. Hex, URL-encoding, a line-wrapped or JSON-escaped form are not. A whole value under 8
  characters, a line or a record field under 16, a non-string field and a nested field of a
  record are not looked for. A certificate, its frame lines and a record's ISO dates are left
  out on purpose: they are public.
- Output outside the run's output directory: the terminal, the controller's journal, the run
  directory under the state directory (removed at the end of the run), a file a play writes
  elsewhere, and everything on a host.
- Record files written after the scan: the report is written again with the scan's result, and
  again for each answer to the unpushed-commits question; those writes are not searched and a
  file created after a hit is not made private.
