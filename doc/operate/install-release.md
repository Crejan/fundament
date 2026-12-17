# Install the pinned release on a controller

*Task.*

How a controller gets `fundament` at the release a site pins, with the collections, the catalogue
and the product's docs, and what a session working in a site repository checks before it starts.
A release is installed from the wheels the operator published for it, checked against the
checksum the site pins; a build from a checkout is for a trial and for the guest. The decision:
[../adr/a-release-carries-its-wheels-on-github-and-a-site-pins-their-checksum.md](../adr/a-release-carries-its-wheels-on-github-and-a-site-pins-their-checksum.md).

## What the installed tool carries

The `fundament-cli` wheel carries every collection under `ansible_collections/` (the product's and
the external ones `fundament.core` depends on), the host kit's wheel inside
`fundament.linux.host_kit`, and the product's hand-written docs (`doc/` and `model/README.md`)
([../converge/index.md#what-the-release-carries](../converge/index.md#what-the-release-carries)).
After the install no product checkout is needed: `fundament doc --reference-only --out <dir>`
writes the release's reference (roles, playbooks, the catalogue) under `<dir>/docs/reference/` and
its docs under `<dir>/docs/product/`, this page among them.

## Install the published release

A release has its files on GitHub under its tag: the wheels of the model, store, CLI, iso and
intake packages at the version, `constraints.txt` (the versions `uv.lock` names), `python-version`
(the interpreter the wheels were built on) and a `SHA256SUMS` over them. The site pins what makes
them trustworthy, in `site.yml` beside `release`: `release_sha256`, the sha256 of that SHA256SUMS,
which the operator's release run printed and took from the operator's own build, and
`release_source`, the `https` address (no credentials in it) under which a release tag holds its files
([../converge/index.md#the-release-pin](../converge/index.md#the-release-pin)).

Preconditions: `uv` and the Python of `python-version` on the controller account's own `PATH`
([new-controller.md](new-controller.md#the-accounts-own-path)), and the `python3` of the command
line tools to run the script. Nothing is built, and no checkout or `git` is needed. From any
checkout of the product at the release (the controller account's set-up does this step itself):

```
python3 tools/probe/install_release.py --release <release> --checksum <release_sha256> \
    --source <release_source>
```

It stops at the first difference, and nothing is installed before every file has passed:

1. SHA256SUMS is fetched from `<source>/v<release>/` and its sha256 is the pinned one;
2. it names exactly the release's own files, each once: the five wheels of that version,
   `constraints.txt` and `python-version`; one more, one fewer or a malformed line is refused;
3. each file is fetched into a directory of the run and has the digest SHA256SUMS names;
4. the interpreter of `python-version` is on the machine (nothing is downloaded for it);
5. `uv tool install --reinstall` from those local files: the product's own packages by path, the
   public ones from the index at the versions of `constraints.txt`
   ([../adr/tool-environment-is-fixed-by-the-commit.md](../adr/tool-environment-is-fixed-by-the-commit.md));
6. a record in the tool's environment says which published release it was installed from.

A partial download, a changed file or a file the SHA256SUMS does not name leaves the tool that was
installed as it was. The log is `~/Library/Logs/fundament/install-release-<time>-<pid>.log`; its
last line is `RESULT: PASS` or `RESULT: STOPPED at "<step>": <reason>`. The tool then says
`fundament <release> (release v<release>, published wheels sha256:<release_sha256>, built from
<commit>)`: a script compares that line with the pin. What is not checked: the public packages'
bytes (the index's word, at the locked versions); the interpreter's patch release and `uv` itself.

An agent session refuses the script, as it refuses `make install`: the tool is the account's.

## Build and install

The path of a trial run (a commit that is no release) and of the guest. Preconditions, all found on the controller account's own `PATH`
([new-controller.md](new-controller.md#the-accounts-own-path)): `git`, `make`, `uv` (on a Mac
Homebrew's, `brew install uv`: the installer script of uv's authors puts it under `~/.local/bin` of
the account that ran it, which the controller account does not read) and the Python that the
product's `.python-version` names (on a Mac `brew install python@3.14` for 3.14; the system's
`python3` is Apple's 3.9 and plays no part). `make install` stops before it builds anything where
that Python is on neither `PATH` nor uv's own Python directory, and names the install command; it
downloads none.

The operator's step, in the product checkout at the commit the site is to run:

```
make install
```

`make install` replaces the tool of the account that runs it, so it refuses in an agent session
(`CLAUDECODE` set) and names what an agent uses instead.

On a Mac with a controller account the set-up script does this step in that account
([new-controller.md](new-controller.md#the-controller-account)); the rest of this section is what
it runs.

`make install` runs `make wheels` (the catalogue's `roles.yml`, the vendored collections, the host
kit's wheel, then the model, store, CLI, iso and intake wheels into `dist/`; the CLI wheel
records the checkout's commit, and whether its tree held uncommitted changes, in
`fundament_cli/build-info.json`; beside the wheels `constraints.txt`, the versions `uv.lock` names),
then

```
env -u UV_TOOL_DIR -u UV_PYTHON_INSTALL_DIR uv tool install --reinstall \
    --python <the version of .python-version> --no-python-downloads \
    --find-links dist --constraints dist/constraints.txt \
    --with dist/fundament_intake-*.whl --with dist/fundament_iso-*.whl \
    "dist/fundament_cli-<version>-py3-none-any.whl[docs]"
```

into uv's own tool directory (the Makefile points `UV_TOOL_DIR` and `UV_PYTHON_INSTALL_DIR` into
the checkout's `.cache/`, and `env -u` drops both), on the interpreter `--python` names: without it
uv takes the first `python3` on `PATH`, which on a Mac is Apple's 3.9 and cannot install the
package. `--no-python-downloads` keeps uv from fetching an interpreter the controller account
may have no route for; where none is found, uv's own refusal names the version, and `make install`
checks first and says how to install it. So `fundament` is on `PATH` outside any checkout, with the
intake commands, `fundament iso` and the `docs` extra, zensical, which `fundament doc --serve` and
`--build` run ([../converge/index.md#installing-the-cli](../converge/index.md#installing-the-cli)).
`--reinstall` moves an installed tool to a rebuilt wheel of the same version, and an install of a
build leaves the record of an earlier install of published wheels out of force (it names the
wheel it installed, which the tool no longer comes from), so the version line says what the tool
is. The `[docs]` suffix
takes the wheel's file name, not a glob; the Makefile expands it after the build.

The public Python packages of the tool are taken at the versions of `constraints.txt`, so the
installed tool runs what the tests of its commit ran
([../adr/tool-environment-is-fixed-by-the-commit.md](../adr/tool-environment-is-fixed-by-the-commit.md)):
`uv tool install` reads no lock, and without the file takes the newest the index has. A newer
version a controller holds goes back to the locked one at the install. uv checks no hash of the
file here: the packages' bytes are taken at the index's word. The interpreter's patch release and
`uv` itself are the machine's own.

- The build writes into the product checkout: `dist/`, `.venv`, the caches under `.cache/`, the
  vendored collections under `collections/`, the host wheel under the `host_kit` role and the
  booking wheel under the `booking` role, all untracked. A session working in a site repository
  does not run it.
- `make wheels DIST=<dir>` puts the wheels into another directory; the rest of the build still
  writes into the checkout. The product has no form that builds without writing into it.
- On a controller without the checkout: copy `dist/` over, `constraints.txt` with it, and run the
  same `uv tool install` there (without `env -u ...` where nothing set them, and with `--python`
  naming the version the release was built on: `fundament-cli`'s `requires-python` is `>=3.12`);
  `uv` takes the public dependencies from its index at the file's versions, zensical among them.
  After that, nothing of the docs needs the network.
- An install without the `docs` extra (one made before it was part of `make install`) lacks
  zensical: `fundament doc --serve` and `--build` say so and exit 2, and
  `fundament controller check` names it.

## Before a site session works

| Check | Expect |
|---|---|
| `fundament --version` | `fundament <version> (release v<version>, published wheels sha256:<release_sha256>, built from <commit>)` for the published release installed as above, `fundament <version> (release v<version>, built from <commit>)` for a build at the tag; its version is the pin, the commit the product's the build was made at ([site-pages.md#the-product-commit](site-pages.md#the-product-commit)). A build that is no release says so instead: `(not a release: <why>; built from <commit>)`, with the why `no tag v<version>`, `tag v<version> is on another commit` or `changed files` |
| `release` in `site.yml` | the same version, quoted, three numbers ([../converge/index.md#the-release-pin](../converge/index.md#the-release-pin)) |
| `fundament check` | no `release:` line; one names the pin, the installed version and commit and why they differ, and `converge` and `play` refuse the site with exit 2 until the pin and the install agree, unless the run asks for another fundament state with `fundament --other-release` |
| `fundament doc --reference-only --out <dir>` | the reference and `<dir>/docs/product/operate/index.md` |
| `fundament doc --serve` | `doc: serving <dir> at http://localhost:<port>/`; the handbook there until Ctrl-C (an operator's terminal: an agent sandbox may deny the user's cache and a local port) |

A different release is the operator's to install, or the pin's to move ([repin.md](repin.md)). How a
release is made: [release.md](release.md).

The operator's readiness check for one site is `make init` in its directory: it stops with the
install above while `fundament` is not on `PATH`, else runs `fundament controller check`,
one line per step of this page and [new-controller.md](new-controller.md), each missing one with
its exact command; it writes nothing
([site-pages.md#the-site-makefile](site-pages.md#the-site-makefile)).

## From a source checkout instead

Run from a checkout's environment (`.venv/bin/fundament`), the release is the checkout:

- the collections are its `collections/`, which `make sync` vendors and kits; without the host kit
  every converge and play is refused (`release.kit_refusals`, exit 2);
- the docs are its `doc/`;
- `converge` and `play` hold the product checkout to the boundary too: a git checkout on `main`,
  clean, outside `.claude/worktrees`
  ([../converge/index.md#the-product-checkout](../converge/index.md#the-product-checkout));
- the version is the checkout's, whatever commit it is at; `fundament --version` says
  `(not a release: a source tree, no build commit)`.

A tree that is no git checkout (an export) was not tried; the boundary's rules require one.

## Who does what

- **Operator:** the install, on each controller (the build only for a trial).
- **Agent:** the checks above; a missing or different release is a line to the operator, never an
  install or a build.

## Concept page

[../converge/index.md#installing-the-cli](../converge/index.md#installing-the-cli).
