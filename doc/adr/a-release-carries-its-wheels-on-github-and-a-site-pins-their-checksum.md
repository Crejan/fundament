---
id: a-release-carries-its-wheels-on-github-and-a-site-pins-their-checksum
title: A release carries its wheels on GitHub, a controller installs them from there, and the site pins their checksum
date: 2026-12-17
status: accepted
---

# A release carries its wheels on GitHub, a controller installs them from there, and the site pins their checksum

Accepted by the mayor on 2026-12-17; the decision is the operator's of that day, quoted below,
and the mayor accepts the builder's choices named in it (the annotated tag's message carries the
checksum, the site states `release_sha256` and `release_source`, the release also publishes
`python-version`, no comparison at a converge).

## Context

A release is the tag `v<version>` on `main`
([one-version-for-the-product-moved-by-a-release](one-version-for-the-product-moved-by-a-release.md)),
and a site pins the exact release
([a-site-pins-the-exact-release-another-fundament-state-runs-only-when-asked-for-and-warns](a-site-pins-the-exact-release-another-fundament-state-runs-only-when-asked-for-and-warns.md)).
What a controller ran of it was whatever `make install` built from the tag: the product's own
code came from a build on that machine, and nothing tied the bytes of that build to the ones the
operator had seen. The installed tool's public packages are fixed to the commit's `uv.lock`
([tool-environment-is-fixed-by-the-commit](tool-environment-is-fixed-by-the-commit.md)), their
files taken at the index's word.

## Decision

The operator's decision of 2026-12-17, reported through the operator's session and confirmed by
the operator on that summary, verbatim but for the repository's owner and name, which the product
names nowhere (the customer-token check refuses them in every file and commit message of the
product):

> fundament releases are published on GitHub (the product's public repository) with the built
> wheels and a SHA256SUMS; a controller installs the release from there instead of building from
> the tag; the site pins the checksum beside the version, and the install refuses anything that
> does not match.

Worked out by the mayor from the session's four points, which the operator can object to:

1. The release script uploads exactly the wheels its build step showed, plus `constraints.txt` and
   a SHA256SUMS, to the GitHub release of the tag. It runs on the Mac with the operator's GitHub
   access; agents publish nothing (the script refuses an agent session as before).
2. The anchor is the site's pin: a controller trusts nothing it downloads without it. The pinned
   value is one sha256, that of the release's SHA256SUMS file, and it reaches the site's pin from
   the operator's own build output, never from a download.
3. A trial run (a commit that is no release) keeps building from the checkout, and so does the
   guest, which never fetches from GitHub.
4. The controller account's set-up installs the pinned release from GitHub; `uv` and the
   interpreter of `.python-version` stay preconditions; the public dependencies come from PyPI at
   the versions of the release's `constraints.txt`.

What the builder chose to work these out (named in the bead's notes, where the operator can
object), and how:

- **What a release publishes.** The files `make wheels` leaves in `dist/` and nothing else: the
  wheels of `fundament-model`, `fundament-secrets`, `fundament-cli`, `fundament-iso` and
  `fundament-intake` at the version, `constraints.txt`, and `python-version` (the interpreter the
  wheels were built on, so a controller without a checkout knows what to install on), plus a
  `SHA256SUMS` (`<sha256>  <name>` per line) over those files. The wheels are the ones of the
  build that says `release v<version>`, made after the tag. The build is not assumed to be
  reproducible: the checksum is of what the operator built.
- **Where the checksum is carried: the annotated tag's message.** The release script makes the
  tag, builds the release's files, then makes the tag again with a line
  `published wheels sha256:<64 digits>` in its message and only then pushes it. A checkout that
  has the tag has the checksum, and `gastown/sync` carries tags into the guest. Rejected: a file
  per release committed on `main` after the tag, which would leave `main` ahead of `agent/main`
  and stop the next candidate's fast-forward until an inbox merge; and GitHub's release page,
  which is a download. A second `make release` of the same version makes no tag (a tagged version
  is not made again); it finds the tag pushed, takes its checksum, and goes on at the upload with
  the files the first run kept (`~/Library/Caches/fundament/release-v<version>`), which it first
  checks against the tag; where the release is already on GitHub it fetches the files back and
  checks them against the tag's checksum, and says `already`.
- **What the site states.** Two lines of `site.yml`, beside `release`: `release_sha256` (the
  checksum above, 64 lower-case digits) and `release_source` (the address under which a release
  tag holds its files: `<source>/v<version>/<file>`, `https`). The load refuses a value of
  another shape. It does not refuse a release without them: a site's pin precedes the release's
  publication by design (the repin lands before the operator's release), so the load cannot tell a
  published release from one still to be made; the install, which needs both, is where their
  absence stops. A site pinned to a state that is no release states neither: its controller
  installs by the trial path. The address is the site's and not the product's because the
  product names no account (see above); the release script finds the repository from its own
  remote and prints both lines for the operator to copy.
- **The install.** `tools/probe/install_release.py --release <version> --checksum <sha256>
  --source <address>`, stdlib only on the Mac's own `python3`. It fetches SHA256SUMS and refuses
  unless its sha256 is the pinned one; refuses unless SHA256SUMS names exactly the release's own
  files, each once (a file outside them, or one missing, is refused); fetches each named file
  into a directory of its own and refuses unless each has its digest; finds the interpreter of
  `python-version` (nothing is downloaded for it); and only then runs `uv tool install --reinstall`
  from those local files, the product's own distributions by path and the public packages at the
  versions of `constraints.txt`. A partial download, a changed file or an unnamed one leaves the
  earlier tool as it was. The controller account's set-up and the city's repin script call it.
- **The version line.** An install of the published wheels leaves a record in the tool's
  environment, and `fundament --version` then says
  `fundament <version> (release v<version>, published wheels sha256:<64 digits>, built from <commit>)`;
  a build says `fundament <version> (release v<version>, built from <commit>)` or why it is no
  release, as before. The record names the wheel it installed and holds only while the installed
  package's own origin (PEP 610) is that wheel, so a later `make install` ends it without
  touching it. A script that compares the line with the
  pin sees which of the two it has and, for the first, the checksum it was installed from.

### Statements this changes

- [../operate/release.md](../operate/release.md): "a controller builds from the tag as before ...
  no built wheel is kept" no longer holds; a release has its wheels on GitHub and a checksum in
  its tag.
- [../operate/install-release.md](../operate/install-release.md): the install of a release is the
  published wheels; "build and install" is the trial path and the guest's.
- [tool-environment-is-fixed-by-the-commit](tool-environment-is-fixed-by-the-commit.md): "no hash
  check" and "an installer of our own is not taken" hold for the public packages; the product's
  own distributions of a release are now verified by an installer of our own (stdlib, one file).
  Its home text gets an entry under its `## Corrections` when this record is accepted.
- [a-site-pins-the-exact-release-another-fundament-state-runs-only-when-asked-for-and-warns](a-site-pins-the-exact-release-another-fundament-state-runs-only-when-asked-for-and-warns.md):
  the pin gains two lines beside `release`; what a run refuses is unchanged.

## Consequences

- A controller runs the bytes the operator built and checked, or the install stops: the
  checksum is the operator's, carried by the tag and the site's commit, and a download that
  differs in any file is refused. The public packages are still the index's word at the locked
  versions; only the product's own distributions are verified here.
- The first of the two builds a release script makes (before the tag, `not a release`) is shown
  and discarded; the files that are published are those of the second.
- The build path stays for trial runs and for the guest (`make install`, `make wheels`).
- `fundament` does not yet compare the site's `release_sha256` with the installed tool's record
  at a run; the install is where it holds, and the version line carries the value for a script to
  compare.
- Nothing was fetched from GitHub or published in the guest. The upload and the first download
  are the operator's release run on the Mac ([../operate/release.md](../operate/release.md)).
