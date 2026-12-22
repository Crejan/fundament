# Read a finding

*Explanation.*

Three outcomes of reading a site, each with its own reach. A line names its file, entity, role or
host; this page says what it stops and where to look.

| Outcome | What it stops | Where it is listed | Exit |
|---|---|---|---|
| Model problem | every reader: check, doc, flows, slots, converge, play. The site does not load | `fundament check`: one `model:` line each on stderr, all at once; every other command fails the same way | `check` 2, `flows` and the intake commands 2, `converge` 1 |
| Finding | the site loads; the converge's pre-flight refuses the host a finding names, or nothing refuses (an advisory) | `fundament check` stdout `finding:` lines; `fundament doc` `findings.md` | `check` 1 |
| Run refusal | one run, before the play or in phase 0 | stderr of `converge` or `play`, `report.txt` and `report.json` | 2, 3 or 4 ([failed-converge.md](failed-converge.md)) |

`fundament check` prints four kinds of lines on stdout, then `check <site>: ok`, `N finding(s)`
(`N new, M acknowledged` where the site acknowledges lines, [below](#acknowledge-a-finding)) or
`refused (N problem(s))` on stderr:

- `finding:` the load's findings: a host no connection derives for
  ([../model/inventory.md#unreachable-hosts](../model/inventory.md#unreachable-hosts)), an input a
  host gets no value for: a binding refuses it, a required option no level sets, a `role_only`
  param left out ([../model/inventory.md#refused-inputs](../model/inventory.md#refused-inputs)),
  and the advisories no converge refuses: a forward no flow admits, a tunnel source NAT
  ([../model/loading.md#the-stages](../model/loading.md#the-stages), step 8), a policy kind in `check` or
  `manual` mode with relations no row holds, an `implicit_off` name no flow carries
  ([../model/policy.md#policy-modes](../model/policy.md#policy-modes)), and an artifact a converge
  fetches with no checksum to hold it against: an image row without `sha256`, a version or URL of
  the site's own without its digest. The converge warns and goes on; state the digest where the line
  says ([../model/findings.md#finding-unchecked-fetch](../model/findings.md#finding-unchecked-fetch)).
  Also from `check` itself:
  `policy.lock` differing or missing, `policy.proposed.yml` out of date
  ([../model/policy.md#policylock](../model/policy.md#policylock)).
- `role:` a site role fails the tree check or the declaration and surface check
  ([../model/site-roles.md#check-before-merging](../model/site-roles.md#check-before-merging)).
  The converge refuses the run on it.
- `release:` the pin differs from the installed release ([repin.md](repin.md)).
- `layout:` the site's `Makefile` or its fixed pages differ from the release's layout
  ([site-pages.md](site-pages.md)).

A finding names its own repair where one exists; the automation key's, for example, names the
`fundament secret` commands. An agent fixes what is in the site files and hands the rest to the
operator as commands.

## Acknowledge a finding

A line the site accepts goes into `acknowledged.yml` with the reason, so the next check shows
what is news. It still counts: `check` exits 1 and the pre-flight refuses what it refuses. The
format and the rules: [../model/findings.md#acknowledged-findings](../model/findings.md#acknowledged-findings).

1. `fundament check --acknowledge-template` prints the new lines as entries with an empty
   reason and today's date; it writes no file.
2. Copy the entries you accept into `SITE/acknowledged.yml` and write each `reason`; a reason may
   link the site's own hand step, `[restart by hand](doc/by-hand.md#restart-by-hand)`.
3. `fundament check`: the accepted lines print as `acknowledged: ... (reason: ...)` above
   the new ones, the summary reads `check <site>: N new, M acknowledged`; an entry without a reason
   is exit 2.
4. Commit `acknowledged.yml` with the change it belongs to. A line
   `acknowledged.yml: no such finding any more: ...` means the finding is fixed or reworded:
   remove the entry, or re-read the new wording and update it.

## Who does what

- **Agent:** `fundament check` after every edit; a model problem is fixed before anything
  else; a finding is fixed or reported to the operator with the line, the host and the repair.
- **Operator:** the store's part of a finding (an import), and the decision on an advisory.

## Concept page

[../model/loading.md#the-stages](../model/loading.md#the-stages), step 8; the refusals of a run:
[../converge/index.md#exit-codes](../converge/index.md#exit-codes).
