# Make a release

*Task.*

What a release of the product is, who does what, the one command the operator runs on the Mac,
what it shows, and how a site takes the release. The decision:
[../adr/one-version-for-the-product-moved-by-a-release.md](../adr/one-version-for-the-product-moved-by-a-release.md).

## What a release is

- The product has one version, the `version` of the root `pyproject.toml`; every package and
  every collection carries it. The tree carries the number of the release it is a candidate for;
  a commit of its own raises it, landed like any change.
- The middle number rises with a release that asks something of a site (model, findings, lock, a
  hand step), the last with one that asks nothing. A change that asks something of a site writes
  its note under the number the tree carries, in [repin.md](repin.md#what-a-repin-brings).
- A release is the tag `v<version>` on `main`, on the commit the operator built and saw. A
  controller builds from the tag as before (`make install`,
  [install-release.md](install-release.md#build-and-install)); no built wheel is kept and no
  run on a hosting service is needed. `fundament --version` says whether a build is the release:
  `fundament 0.7.0 (release v0.7.0, built from <commit>)`, or `(not a release: <why>; built from
  <commit>)`.

## Who does what

- **Mayor:** names the number and the candidate: the version commit is on `agent/main`, and the
  repin notes of that number are written.
- **The guest:** the full check (`make check`) runs on that commit; the release is made from a
  candidate that passed it.
- **Operator:** runs the script below on the Mac. Agents never tag, never move `main`, and the
  script refuses an agent session.

## The command

In the operator's own account on the Mac, in the root of the product's checkout, after
`gastown/sync --apply` brought `agent/main` there:

```
git switch --detach agent/main && make release
```

It takes no value. It needs `git`, `make` and `uv` on the `PATH`, the Python that
`.python-version` names ([install-release.md](install-release.md#build-and-install)) and the
network for the build; the build takes minutes. The first half of the command makes the script
the candidate's own; the script stops where the checkout is not at `agent/main`.

What a run prints, one heading per step, `as expected: ...` per check, the last line the log's
path:

| Step | What it does |
|---|---|
| `checkout` | `git`, `make` and `uv` are found; the checkout is the product's; no tracked file is changed and none is untracked |
| `candidate` | `agent/main` is the commit checked out; the version is read from the tree; `v<version>` is on no other commit here or at `origin`; `main` here and at `origin` can move forward to the candidate |
| `build` | `make wheels` builds the candidate into a directory of the run; the built tool, run from there without installing it, prints `fundament <version> (not a release: no tag v<version>; built from <commit>)` with that commit: not a release, for the one right reason |
| `main` | `main` moves to the candidate by fast-forward, here and at `origin` |
| `tag` | it says that a pushed tag is not taken back and asks once: type the tag's name (`v<version>`). Then the annotated tag is made on the commit the build showed and pushed. Where the checkout, `agent/main` or `main` moved since the build, or a file changed, it stops and tags nothing |
| `release build` | the build once more; the built tool now prints `fundament <version> (release v<version>, built from <commit>)` |
| `report` | the three lines for the mayor: `version`, `tag`, `commit` |

Anything that differs is `STOPPED at "<step>": <reason>` as the log's last line, with `left:` above
it saying what was done (nothing pushed; `main` pushed; the tag pushed). A second run goes on where
the first stopped and says `already: ...` for every step that is done. A tag is not made again for
a version that is tagged: raise the version in a commit of its own, land it, sync, run again.

The log is one file, `~/Library/Logs/fundament/release-<time>-<pid>.log`; it holds no secret. Send
the mayor the three lines of the `report` step; the log only where a step stopped. The checkout
stays at the release's commit, detached.

## What stays unverified on macOS

The script's flow (its refusals, its order, the tag only on the commit that was shown) is tested
in the guest against a bare repository as `origin`, with a stand-in for the build. On the Mac
the run shows only what only the Mac shows: that the candidate builds there and that the built
tool starts and says what it is. Nothing else runs there: the product's tests ran in the guest,
on Linux, and the Mac-only parts (the controller account, the Secure Enclave, Touch ID) are the
hand scripts' and the hand check's ([new-controller.md](new-controller.md)). What the first run on
a Mac is first to show: `uv tool run` on the macOS interpreter, the wheels' build there, and
what `origin` accepts of the push of `main` and of the tag (a protected branch or a key that asks
for a touch).

## How a site takes the release

1. Install the release on the controller: `make install` in the checkout at the tag
   ([install-release.md](install-release.md)); `fundament --version` says `release v<version>`.
2. Move the pin by [repin.md](repin.md): read the notes of every release after the site's pin up
   to the new one, then edit `release` in `site.yml`.

A site runs on the release it pins. Another fundament state runs only when asked for, with
`fundament --other-release`, and warns ([repin.md](repin.md)).

## Concept page

[../converge/index.md#the-release-pin](../converge/index.md#the-release-pin).
