# A converge failed

*Runbook.*

`fundament converge` and `fundament play` stop at the first refusing step and exit with a code
that says which kind of thing is wrong. Steps, refusals and codes are the converge guide's
([../converge/index.md#the-command](../converge/index.md#the-command),
[../converge/index.md#exit-codes](../converge/index.md#exit-codes)); this page maps them to what
to do.

## Where to read

- stderr of the run, the same text as `report.txt`.
- `<output>/<run-id>/`: `report.txt`, `report.json`, `play.json`, `ansible.log`; `<output>`
  defaults to `~/.local/state/fundament/<site>.<base domain>/out` and is never cleaned
  ([../converge/index.md#the-run-directory](../converge/index.md#the-run-directory)).
- `report.json` holds per host the recap, the key its connection accepted, first contacts,
  public files to commit, `generated:` slots and the pre-flight's refusals
  ([../converge/index.md#the-report](../converge/index.md#the-report)).

## By exit code

| Exit | Meaning | What to do |
|---|---|---|
| 1 | a host failed or was unreachable, the play failed, the model does not load, the agent holds another key, a signal, the merge-back failed | read the failed host's task in `ansible.log`. The model: `fundament check SITE`. An OS gate failure: the host's `os` differs from its facts ([../converge/index.md#the-os-gate](../converge/index.md#the-os-gate)). An on-demand guest stopped: the run names `fundament play SITE virt.guest_state ...` |
| 2 | usage or refused before the play: the site path, the boundary, the snapshot, the settings, the release pin, a role outside the release, a tag, a site word ssh cannot carry, an unreadable public half, the pre-flight | the line names the rule. Boundary: the site checkout must be on `main`, clean, with nothing untracked; commit the public halves the last run wrote ([../converge/index.md#the-boundary](../converge/index.md#the-boundary)). Pin: [repin.md](repin.md). Pre-flight: a target with a finding ([read-findings.md](read-findings.md)) |
| 3 | missing: the automation key, a `stop` slot, a play target's host key; or a probe refused a host key | a missing slot: the line names every ref; `fundament secret SITE put <ref> --from-file <file>`. A refused host key: the report names both fingerprints; check the host out of band ([replace-host.md](replace-host.md)) |
| 4 | the store is locked, denied or unreachable, its refresh was refused, another run holds the site's run lock, or the run state or its settings lie under the bare site name or are another repository's | [Exit 4](#exit-4) |

## Exit 4

`fundament secret SITE status` names the store provider's state.

- **`locked`:** the git-crypt clone lacks its key. In the clone, with the exported key file:
  ```
  git-crypt unlock <exported key file>
  ```
- **`denied`:** the path rule, the clone's mode or state
  ([../secret-store/providers.md#the-checkout](../secret-store/providers.md#the-checkout)); the line
  names the repair, for the mode `chmod 700 <clone>`.
- **`store <site>.<base domain>: ...`:** the store belongs to another repository, records none, or
  lies under the bare site name; the line prints the commands or the next step
  ([../secret-store/index.md#whose-store-it-is](../secret-store/index.md#whose-store-it-is), at a
  repin [repin.md](repin.md#a-site-goes-by-name-and-base-domain)).
- **`run state <site>.<base domain>: ...`:** the run state or the converge's settings of a release
  before lie under the bare site name; the lines below it are the operator's commands. `a run or a
  session is open`, `an agent answers` or `cannot be told` instead: no command until it is gone
  ([repin.md](repin.md#a-run-that-is-open)). Moving them is not optional: they hold the host keys
  this controller trusts.
- **`store refresh: the store's remote ... git fetch failed`:** the run brings the store's clone to
  its remote's tip before the secret gate and could not reach the remote. Restore the network or the
  remote. A controller that works alone and offline sets `store_refresh = false` in
  `~/.config/fundament/secrets/converge/<site>.<base domain>.toml`; every report then says the
  refresh was skipped
  ([../converge/index.md#the-store-refresh](../converge/index.md#the-store-refresh)).
- **`store refresh: ... have diverged`:** the clone and its remote each hold commits the other
  lacks, and the refresh fast-forwards only. In the clone: `git pull --rebase`, then `git push`;
  nothing was changed. A clone only ahead of its remote (a write whose push failed) is no
  refusal: the run goes on, and the next store write pushes those commits.
- **`another run of this site holds the run lock on this controller (pid ... on ..., user ...:
  converge run ... since ...)`:** the line names the holder, and the `ansible-playbook` pid once the
  play runs. The lock is never stale: it goes with the last process holding it, the runner or, when
  the runner was killed alone, its `ansible-playbook`. Wait for that run, or stop it (`kill <pid>`
  of the runner, else of the `ansible-playbook`). The next run then clears the dead run's directory.

## By stage

```mermaid
flowchart LR
  A[path, ansible-core] --> B[boundary] --> C[settings, lock] --> D[snapshot] --> E[load, pin, tiers]
  E --> F[roles, tags, slots] --> G[store refresh, host keys, probe] --> H[phase 0: pre-flight, secret gate] --> I[tier plays]
```

- Up to the probe: nothing has reached a host. Fix and run again.
- Phase 0 runs on the controller before any host changes: the pre-flight refuses a target with
  exit 2, the secret gate stops on missing `stop` slots with exit 3 and creates the missing
  `generate` slots, in `--check` too ([../converge/index.md#convergeyml](../converge/index.md#convergeyml)).
- The tier plays: one host's failure fails that host; the others go on; exit 1. After the fix, run
  again, with `--limit` on the failed hosts where only they failed.

## Who does what

- **Operator:** runs, reads the report, fixes the store and the checkout's state.
- **Agent,** given the report: fixes what is in the site files, runs `fundament check` and
  `fundament flows`, and hands back the commands to run again.

## Concept page

[../converge/index.md](../converge/index.md).
