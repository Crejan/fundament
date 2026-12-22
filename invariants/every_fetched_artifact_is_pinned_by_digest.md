# Every fetched artifact is pinned by a digest

Every key, archive and program a converge fetches is checked against a sha256 that the product
pins or the site states, before it is written or run. Where a site or an image row may leave the
sha256 out and does, the fetch loads and warns, and `fundament check` lists a finding; a sha256 the
file does not match always stops.

## Decided

By the operator, on 2026-12-22, in their words: "wenn keine sha hinterlegt ist nur warnen". It
is an invariant, its check is a static scan, and a hit is reported only.

## Check

The scan `tools/pin_scan.py` (`make pins`), and its test
`tests/test_pin_scan.py::test_every_fetched_artifact_is_pinned_by_digest_scan_names_each_that_is_not_and_exits_zero`.

The scan runs in `make check` and in every `make check/landing`, after the lint and before the
tests. It reads the roles and playbooks of the collections, their programs under `files/` and
`plugins/`, and the product's own Python (`python/`, `tools/`). The landing's output shows its
count in the line `pins: <n> fetch(es) no sha256 pins, reported only: nothing is held`.

## A hit

It is reported, one line per hit: `pins: <file>:<line>: <what is fetched>: <why it counts>`,
then the count. The exit code is 0 whatever the scan finds, and so it is where a file cannot be
read (`pins: not scanned: <file>: <reason>`). A hit holds no landing and no release. This is the
operator's decision, not a gap. A hit is repaired as ordinary work: the product pins the digest,
or the role takes the digest from the site, or the fetch warns where the site leaves it out.

## What it covers

- `get_url` without a checksum, with a checksum left out where the site states no digest
  (`omit`), or whose checksum comes from a role variable that is empty by default with nothing in
  the role that stops on it; the last two are no hit where the task file warns (a `debug` task whose
  text says `unchecked`).
- `uri` that writes the response to a file, `unarchive` of a URL, `apt`, `package` or `pip` of a
  URL: none of them takes a checksum.
- `uri` that fetches text a task then writes (an apt key) where no assert of the file compares
  its sha256, or one that applies only where a digest is stated.
- A command that runs `curl` or `wget`, clones with `git clone` by a name, or pipes into a shell.
- `git` by anything but a 40 digit commit id: a tag is no digest.
- In Python: `urlopen` or `open_url` in a function that writes what it read to a file,
  `urlretrieve`, and `curl`, `wget` or `git clone` called as a program, in a function that
  compares no sha256 or sha512, or only `if sha256 and ...` and does not warn (a string of the
  function says `unchecked`).

## What it does not cover

- What a pinned vendor installer fetches by itself: the chat server's installer after its
  tarball is pinned, a toolchain installer after the installer is pinned (the toolchain it then
  fetches).
- Packages from an apt repository once the repository's key is pinned: apt checks them against
  the signed index. Likewise a container template fetched by the platform's own tool, which
  checks its signed index.
- Data read from a site's own devices and services (a status query, a certificate revocation
  list, a vendor API): data, not an artifact a converge writes or runs. The scan reads a
  `urlopen` that only reads as such.
- First use of trust where a vendor publishes no digest. The roles' comments name them: the
  network image of a trial host is checked against a signed checksum file instead of a digest the
  product pins; a bundle whose vendor publishes no sha256 is pinned by the site after it looked at
  the file (the remote desktop bundle of a site's own URL).
- A checksum whose value is wrong: the scan reads that a digest is demanded, not that it matches
  the artifact. The run stops on it, and a missing one is the finding `unchecked_fetches` lists
  ([findings](../doc/model/findings.md#finding-unchecked-fetch)).
- A fetch the scan cannot read: a module of another collection, a command assembled from a
  variable, a fetch in a file type it does not parse.

## Open

Nothing. The operator decided on 2026-12-22 that a missing checksum loads and warns everywhere and
is a finding of `fundament check`, and that a wrong one always stops
([the record](../doc/adr/a-missing-checksum-warns-and-is-a-finding-a-wrong-one-stops.md)).
