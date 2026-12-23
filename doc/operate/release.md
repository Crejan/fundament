# Make a release

*Task.*

What a release of the product is, who does what, the one command the operator runs on the Mac,
what it shows, and how a site takes the release. The decision (proposed):
[../adr/one-version-for-the-product-moved-by-a-release.md](../adr/one-version-for-the-product-moved-by-a-release.md).

## What a release is

- The product has one version, the `version` of the root `pyproject.toml`; every package and
  every collection carries it. The tree carries the number of the release it is a candidate for;
  a commit of its own raises it, landed like any change.
- The middle number rises with a release that asks something of a site (model, findings, lock, a
  hand step), the last with one that asks nothing. A change that asks something of a site writes
  its note under the number the tree carries, in [repin.md](repin.md#what-a-repin-brings).
- A release is the tag `v<version>` on `main`, on the commit the operator built and saw, and a
  GitHub release of that tag with the wheels the operator built, `constraints.txt`,
  `python-version` and a `SHA256SUMS` over them. The tag's message carries the sha256 of that
  SHA256SUMS (`published wheels sha256:<64 digits>`): it is the anchor a site pins, and it comes
  from the operator's own build, never from a download. A controller installs the published
  wheels against it ([install-release.md](install-release.md#install-the-published-release)); a
  build from a checkout (`make install`) is for a trial and for the guest. The decision:
  [../adr/a-release-carries-its-wheels-on-github-and-a-site-pins-their-checksum.md](../adr/a-release-carries-its-wheels-on-github-and-a-site-pins-their-checksum.md).
  A release is built once and promoted: the files the operator is shown are built once, with the
  tag made locally, and the tag publishes exactly those files; no build follows and none is
  discarded. The decision:
  [../adr/a-release-is-built-once-and-the-tag-publishes-those-files.md](../adr/a-release-is-built-once-and-the-tag-publishes-those-files.md).
  `fundament --version` says what a tool is: `fundament 0.8.0 (release v0.8.0, published wheels
  sha256:<64 digits>, built from <commit>)` for the installed published release, `(release v0.8.0,
  built from <commit>)` for a build at the tag, or `(not a release: <why>; built from <commit>)`.

## Who does what

- **Mayor:** names the number and the candidate: the version commit is on `agent/main`, and the
  repin notes of that number are written.
- **The guest:** the full check (`make check`) runs on that commit; the release is made from a
  candidate that passed it. The list of the invariants whose check is a run on a trial machine
  (not part of `make check`, about 35 minutes of machine time each) runs in the guest too, by a builder, on that
  commit; each run's record line goes into the release gate's close note and into the invariant's
  file. The list: `a_fresh_service_makes_no_state_of_its_own_before_its_newest_dump_is_loaded`,
  `python3 tools/trial-host/restore_run.py` with the variables of its page
  ([the run](../../tools/trial-host/README.md#the-restore-run)). It needs a trial state that holds
  the snapshots that page names and that no builder uses at that time.
- **Operator:** runs the script below on the Mac. Agents never tag, never move `main`, and the
  script refuses an agent session.

## The command

In the operator's own account on the Mac, in the root of the product's checkout, after
`gastown/sync --apply` brought `agent/main` there:

```
git switch --detach agent/main && make release
```

It takes no value. It needs `git`, `make`, `uv` and `gh` (the GitHub CLI, logged in as the
operator: `brew install gh`, `gh auth login`) on the `PATH`, the Python that `.python-version`
names ([install-release.md](install-release.md#build-and-install)) and the network for the build;
the build takes minutes. The repository on GitHub is the one the checkout's remote `origin` names
(`--repo OWNER/NAME` for another). The first half of the command makes the script
the candidate's own; the script stops where the checkout is not at `agent/main`.

What a run prints, one heading per step, `as expected: ...` per check, the last line the log's
path:

| Step | What it does |
|---|---|
| `checkout` | `git`, `make` and `uv` are found; the checkout is the product's; no tracked file is changed and none is untracked |
| `candidate` | `agent/main` is the commit checked out; the version is read from the tree; `v<version>` is on no other commit here or at `origin`; `main` here and at `origin` can move forward to the candidate |
| `build` | the annotated tag is made here on the candidate, so the build records it, then `make wheels` builds the candidate once, into `~/Library/Caches/fundament/release-v<version>`; the built tool, run from there without installing it, prints `fundament <version> (release v<version>, built from <commit>)`; the directory holds exactly the release's files, and the script writes the `SHA256SUMS` over them and prints its sha256. A tag that was already made here before the run stays as it is |
| `main` | `main` moves to the candidate by fast-forward, here and at `origin` |
| `tag` | it says that a pushed tag is not taken back and asks once: type the tag's name (`v<version>`). Where the checkout, `agent/main` or `main` moved since the build, or a file changed, it stops and tags nothing. Then the tag is made again with `published wheels sha256:<that sha256>` in its message, on the same commit, and pushed |
| `upload` | with `gh`: a draft release of the tag with the files, fetched back and checked against the tag's checksum and the digests of SHA256SUMS, then published |
| `report` | the three lines for the mayor (`version`, `tag`, `commit`) and the two lines a site pins, `release_sha256` and `release_source` |

Anything that differs is `STOPPED at "<step>": <reason>` as the log's last line, with `left:` above
it saying what was done (nothing pushed; `main` pushed; the tag pushed). A second run goes on where
the first stopped and says `already: ...` for every step that is done. A tag is not made again for
a version that is tagged: raise the version in a commit of its own, land it, sync, run again.

Where a run ends before the tag is pushed (any answer but the tag's name, a stop, Ctrl-C), it
removes the local tag it made and says so; the build stays in the kept directory and a run again
builds anew. A tag that was there before the run, or one that is pushed, is never removed. A run
that is killed (not stopped) cannot do it and leaves the tag: `git tag -d v<version>`, because a
build with that tag here calls itself a release.

A failed upload leaves the tag pushed, as it is, and keeps the built files, because a build is not
assumed to make the same bytes again and the tag's checksum is of these. `left:` then names the
command that repeats it, which is the command above: the run finds the tag, checks the kept files
against it and goes on at `upload`. A release whose upload did not happen is told apart by that
step: `already: ... is published on GitHub with the built files` where it did, a draft or nothing
where it did not. A run that finds the tag pushed, the kept files gone and the release not on
GitHub stops: the checksum names bytes that no longer exist, and the version is raised.

The log is one file, `~/Library/Logs/fundament/release-<time>-<pid>.log`; it holds no secret. Send
the mayor the lines of the `report` step; the log only where a step stopped. The checkout
stays at the release's commit, detached.

## What stays unverified on macOS

The script's flow (its refusals, its order, the tag only on the commit that was built, the
checksum in the tag, the one build whose files are the uploaded ones) is tested in the guest against a bare repository as `origin`, with stand-ins
for the build and for `gh`. On the Mac the run shows only what only the Mac shows: that the
candidate builds there, that the built tool starts and says what it is, and what GitHub accepts
of the upload (a login, the size of the files, the draft and its publication). Nothing else runs
there: the product's tests ran in the guest,
on Linux, on the tree, not on the published wheels (of those the release runs `fundament
--version` before the tag is pushed, and nothing else), and the Mac-only parts (the controller account, the Secure Enclave, Touch ID) are the
hand scripts' and the hand check's ([new-controller.md](new-controller.md)). What the first run on
a Mac is first to show: `uv tool run` on the macOS interpreter, the wheels' build there, and
what `origin` accepts of the push of `main` and of the tag (a protected branch or a key that asks
for a touch).

## How a site takes the release

1. Move the pin by [repin.md](repin.md): read the notes of every release after the site's pin up
   to the new one, then edit `release`, `release_sha256` and `release_source` in `site.yml` (the
   last two are the report's lines).
2. Install the release on the controller from its published wheels
   ([install-release.md](install-release.md#install-the-published-release)); `fundament
   --version` says `release v<version>, published wheels sha256:<release_sha256>`.

A site runs on the release it pins. Another fundament state runs only when asked for, with
`fundament --other-release`, and warns ([repin.md](repin.md)).

## Concept page

[../converge/index.md#the-release-pin](../converge/index.md#the-release-pin).
