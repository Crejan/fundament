# Read a finding

*Explanation.*

Three outcomes of reading a site, each with its own reach. A line names its file, entity, role or
host; this page says what it stops and where to look.

| Outcome | What it stops | Where it is listed | Exit |
|---|---|---|---|
| Model problem | every reader: check, doc, flows, slots, converge, play. The site does not load | `fundament check`: one `model:` line each on stderr, all at once; every other command fails the same way | `check` 2, `flows` and the intake commands 2, `converge` 1 |
| Finding | the site loads; the converge's pre-flight refuses the host a finding names, or nothing refuses (an advisory) | `fundament check` stdout `finding:` lines; `fundament doc` `findings.md` | `check` 1 |
| Run refusal | one run, before the play or in phase 0 | stderr of `converge` or `play`, `report.txt` and `report.json` | 2, 3 or 4 ([failed-converge.md](failed-converge.md)) |

`fundament check` prints three kinds of lines on stdout, then `check <site>: ok`, `N finding(s)`
or `refused (N problem(s))` on stderr:

- `finding:` the load's findings: a host no connection derives for
  ([../model/inventory.md#unreachable-hosts](../model/inventory.md#unreachable-hosts)), an input a
  host gets no value for: a binding refuses it, a required option no level sets, a `role_only`
  param left out ([../model/inventory.md#refused-inputs](../model/inventory.md#refused-inputs)),
  and the advisories no converge refuses: a forward no flow admits, a tunnel source NAT
  ([../model/index.md#loading](../model/index.md#loading), step 8), a policy kind in `check` or
  `manual` mode with relations no row holds, an `implicit_off` name no flow carries
  ([../model/policy.md#policy-modes](../model/policy.md#policy-modes)). Also from `check` itself:
  `policy.lock` differing or missing, `policy.proposed.yml` out of date
  ([../model/policy.md#policylock](../model/policy.md#policylock)).
- `role:` a site role fails the tree check or the declaration and surface check
  ([../model/site-roles.md#check-before-merging](../model/site-roles.md#check-before-merging)).
  The converge refuses the run on it.
- `release:` the pin differs from the installed release ([repin.md](repin.md)).

A finding names its own repair where one exists; the automation key's, for example, names the
`fundament secret` commands. An agent fixes what is in the site files and hands the rest to the
operator as commands.

## Who does what

- **Agent:** `fundament check SITE` after every edit; a model problem is fixed before anything
  else; a finding is fixed or reported to the operator with the line, the host and the repair.
- **Operator:** the store's part of a finding (an import), and the decision on an advisory.

## Concept page

[../model/index.md#loading](../model/index.md#loading), step 8; the refusals of a run:
[../converge/index.md#exit-codes](../converge/index.md#exit-codes).
