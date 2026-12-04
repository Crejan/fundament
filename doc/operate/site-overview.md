# See which hosts are in sync

*Task.*

`fundament overview` writes one static HTML page of where a site stands on this controller, read
only: its hosts with classes and services, which of them are in sync by the converge reports kept
here, what `fundament check` lists, and its persons and groups. The page carries no script, loads
nothing and holds no secret value; it names persons, so it is the administrators' page. It is a
first, small view: what the model alone says in full is `fundament doc`'s.

## Files

None: no site file changes.

## Commands

On the controller whose converges the page is to report, in the site directory or with its path:

| Command | Expect |
|---|---|
| `fundament overview --site DIR` | stderr: how many converge reports were read from where, then `overview <site>: <path>`; the page is `.cache/overview.html` of the working directory. Exit 0; 2 where the site does not load |
| `fundament overview --site DIR --out FILE` | the same page at `FILE` |
| `fundament overview --site DIR --runs REPORTS` | the reports under `REPORTS/<run-id>/report.json` in place of the controller's own: copies from another controller, or none |

Open the file in a browser. It is of the moment it was written: run the command again after a
check or a run.

The reports are read from the output directory of the controller's
[converge settings](../converge/index.md#controller-settings), by default
`~/.local/state/fundament/<site>.<base domain>/out`. Where the settings cannot be read (an agent
sandbox may deny them) or the directory is absent, the page says so and every host is
`never checked`.

## What a state means

The state comes from the newest `fundament converge --check` that had the host among its targets
(a hub a `--limit` added is not one). A check is only as good as what check mode sees: a task
that skips in it, and anything changed on the host since, do not show.

| State | The last check |
|---|---|
| `in sync` | changed nothing, ran a role on the host, was not narrowed by `--tags`, ran all of the host's roles to the end, as its report says per host, ended with exit 0 or 1 (another host's failure or absence does not take the state from this one), was of exactly the commit the page shows, and no run followed it |
| `unchanged at another commit` | as `in sync`, but of another commit, or the page's model is no commit: a checkout with uncommitted changes, or no checkout |
| `differs` | would change tasks on the host; their names are listed |
| `check failed` | failed tasks on the host; their names are listed |
| `unreachable` | did not reach the host |
| `not known` | says nothing either way, and the page says why: a run followed it; it stopped in the pre-flight or the secret gate; it ended without a result for the host; its report does not say that all of the host's roles ran to the end (a task ended the host's play, or the report is of a release that does not record it); it ended with an exit other than 0 and 1; no role came to the host; `--tags` narrowed it; its report is of a release that records neither |
| `never checked` | there is none |

A host no converge reaches (a device, a play target, a parked host) has no state. The last run
without `--check` is shown beside the last check, with its commit and age.

## Who does what

- **Operator:** the converges and checks whose reports the page reads; who gets the page.
- **Agent:** may write the page; it opens no secret store and contacts no host.

## Concept page

[../converge/index.md#the-report](../converge/index.md#the-report); the findings:
[read-findings.md](read-findings.md).

## Not needed

The secret store, ssh, a web server.
