.DEFAULT_GOAL := help
PYTHON ?= python3

# The uv, Python-download and Ansible caches land in .cache/ of the checkout, not
# in $TMPDIR, which sessions share.
export UV_CACHE_DIR ?= $(CURDIR)/.cache/uv
export UV_TOOL_DIR ?= $(CURDIR)/.cache/uv-tools
export UV_PYTHON_INSTALL_DIR ?= $(CURDIR)/.cache/uv-python
export ANSIBLE_LOCAL_TEMP ?= $(CURDIR)/.cache/ansible-tmp
export PYTHONDONTWRITEBYTECODE ?= 1

# Every target that needs the environment syncs through this, so the workspace's own members
# are installed at the tree's version even where the environment was synced before a release
# raised it (tools/sync_env.py).
SYNC := $(PYTHON) tools/sync_env.py

.PHONY: help
help: ## List every target with its description
	@grep -hE '^[a-zA-Z0-9_/.-]+:.*## ' $(MAKEFILE_LIST) \
	  | sort \
	  | awk -F ':.*## ' '{ printf "  %-26s %s\n", $$1, $$2 }'

.PHONY: sync
sync: ## Create or update the dev environment (.venv) from pyproject.toml, the vendored collections and the host kit's wheel
	$(SYNC)
	uv run --locked python tools/vendor_collections.py install
	$(MAKE) kit

# The booking host's environment is the tested one: its lock starts as the workspace's, so
# `uv lock` keeps those versions and drops what the service does not need. After every
# change of uv.lock that a check names.
BOOKING_ENV := collections/ansible_collections/fundament/cloud/roles/booking/files/env

.PHONY: booking/lock
booking/lock: ## Derive the booking host's lock (fundament.cloud's booking role) from uv.lock
	cp uv.lock $(BOOKING_ENV)/uv.lock
	uv lock --project $(BOOKING_ENV)

# The external collections the release carries, gitignored under collections/; the runner's
# only collection path is the release's root. First run per checkout: galaxy.ansible.com and
# its download host. Staged under .cache/ and swapped in only when the whole lock installed, so a
# failed download leaves the old tree.
.PHONY: collections/vendor
collections/vendor: ## Install the lock's external collections under collections/ (no network when they are there)
	$(SYNC) --locked
	uv run --locked python tools/vendor_collections.py install

.PHONY: collections/lock
collections/lock: ## Resolve fundament.core's galaxy.yml ranges into collections/requirements.lock.json
	$(SYNC) --locked
	uv run --locked python tools/vendor_collections.py lock

# The session limit patch scripts nvidia_desktop ships, pinned in its files/nvidia-patch.lock.json;
# a test holds the scripts to the pin. Network: api.github.com, raw.githubusercontent.com.
.PHONY: vendor/nvidia-patch
vendor/nvidia-patch: ## Without COMMIT report the newest upstream nvidia-patch commit; with COMMIT=<sha> fetch both scripts there, show the diff, write them and the pin
	$(PYTHON) tools/vendor_nvidia_patch.py $(if $(COMMIT),--commit $(COMMIT))

# The role parameter catalogue the model package ships; untracked, built from argument specs
# before any reader.
ROLES := python/model/src/fundament_model/catalogue/roles.yml

.PHONY: catalogue/roles
catalogue/roles: ## Build catalogue roles.yml from every role's meta/argument_specs.yml
	$(SYNC) --locked
	uv run --locked fundament-catalogue-roles --out $(ROLES) collections

.PHONY: test
test: catalogue/roles collections/vendor kit ## Run the unit tests
	uv run --locked pytest

.PHONY: lint
lint: ## Lint the Python sources
	uv run --locked ruff check tools tests python collections docslint_fundament.py

# The scan of invariants/every_fetched_artifact_is_pinned_by_digest.md: one line per fetch no
# sha256 pins and a count. Reported only, the exit code is 0: it holds no check and no landing.
.PHONY: pins
pins: ## Report every fetch of an artifact that no sha256 pins (reported only, never red)
	uv run --locked python tools/pin_scan.py

# The wheel the host_kit role ships; untracked, built by every consumer first.
WHEELS := collections/ansible_collections/fundament/linux/roles/host_kit/files/wheels
# The booking service's wheel, which fundament.cloud's booking role installs the same way.
BOOKING_WHEELS := collections/ansible_collections/fundament/cloud/roles/booking/files/wheels
# The host wheel again, for the environment fundament.workstation's place role builds around
# the binding it fetches.
PLACE_WHEELS := collections/ansible_collections/fundament/workstation/roles/place/files/wheels

# Without build isolation the backend comes from .venv, which a fresh checkout
# (every new worktree) does not have yet; the locked sync is a no-op otherwise.
# The controller wheels, one flat directory `uv tool install --find-links` reads: the model
# (built after its role catalogue: the build hook refuses it otherwise), the store, the
# runner (every collection, the host wheel inside fundament.linux and the vendored ones
# included: built last) and the image builder. Beside them uv.lock as constraints:
# `uv tool install` reads no lock, and would take the newest of the index, which no test ran;
# and python-version, the interpreter the wheels were built on, so a controller without the
# checkout knows what to install on. What lies in dist/ is what a release publishes, with a
# SHA256SUMS over it (tools/probe/release.py).
DIST := dist
CONSTRAINTS = $(DIST)/constraints.txt

# A converge from a source checkout ships it to every host: the pre-flight refuses a release
# without it (`release.kit_refusals`).
.PHONY: kit
kit: ## Build the host wheel into the host_kit and place roles and the booking wheel into the booking role
	$(SYNC) --locked
	rm -rf $(WHEELS) && uv build --wheel --no-build-isolation --out-dir $(WHEELS) python/host
	rm -rf $(BOOKING_WHEELS) && uv build --wheel --no-build-isolation --out-dir $(BOOKING_WHEELS) python/booking
	rm -rf $(PLACE_WHEELS) && mkdir -p $(PLACE_WHEELS) && cp $(WHEELS)/fundament_host-*.whl $(PLACE_WHEELS)/

.PHONY: wheels
wheels: catalogue/roles collections/vendor kit ## Build the host wheel into the host_kit role, then the model, store, CLI (with every collection), iso and intake wheels into dist/ with uv.lock's versions as constraints.txt (DIST=<dir> for another; no build isolation: the lock pins the backend)
	rm -rf $(DIST)
	uv build --wheel --no-build-isolation --out-dir $(DIST) python/model
	uv build --wheel --no-build-isolation --out-dir $(DIST) python/secret_store
	uv build --wheel --no-build-isolation --out-dir $(DIST) python/cli
	uv build --wheel --no-build-isolation --out-dir $(DIST) python/iso
	uv build --wheel --no-build-isolation --out-dir $(DIST) python/intake
	uv export --quiet --frozen --all-packages --all-extras --no-dev --no-emit-workspace \
		--output-file $(CONSTRAINTS)
	cp .python-version $(DIST)/python-version

# The operator's controller: the CLI wheel as a uv tool, with its docs extra (zensical, for
# `fundament doc --serve`), the intake and iso wheels (their commands) and the model and store
# wheels from the same dist/, so `fundament` is on PATH outside any checkout and the release
# root is the wheel's own package data. uv's own tool and Python directories, not the .cache/
# redirects above: a tool under the checkout would go with the worktree, and so would the
# interpreter it runs on. The one make target a site needs. The wheel's name is expanded when
# the recipe runs, after `wheels` built it: a shell glob cannot carry the `[docs]` suffix.
# The interpreter is the one .python-version names, never the first python3 on PATH (on a Mac
# that is Apple's 3.9). uv takes it from PATH or its own Python directory and downloads none
# here: the build above did not need one either, and a controller account may have no route
# for it. `make install/interpreter` runs first so a missing one stops before the build.
PYTHON_VERSION := $(shell cat .python-version)
UV_OWN := env -u UV_TOOL_DIR -u UV_PYTHON_INSTALL_DIR

# The tool is the account's, and the account is the operator's: an agent session that ran this
# replaced the guest's installed fundament, which every site's landing runs. CLAUDECODE is the
# test the hand scripts keep (tools/probe/handlib.py refuse_agent).
.PHONY: install/operator
install/operator:
	@[ -z "$$CLAUDECODE" ] || { \
	  echo "install: refused: an agent session (CLAUDECODE is set) does not install the product into the account, it would replace the tool every site's landing runs. The guest's tool is built by gastown/city/tool-at-pin; a trial run installs with uv tool install into a tool and a bin directory of its own (UV_TOOL_DIR, UV_TOOL_BIN_DIR)" >&2; \
	  exit 2; }

.PHONY: install/interpreter
install/interpreter:
	@$(UV_OWN) uv python find --system $(PYTHON_VERSION) >/dev/null 2>&1 || { \
	  echo "install: no Python $(PYTHON_VERSION) (the interpreter .python-version names) on PATH or in uv's own Python directory; nothing is downloaded for it. Install it, then run make install again: brew install python@$(PYTHON_VERSION) (a Mac), or uv python install $(PYTHON_VERSION)" >&2; \
	  exit 2; }

.PHONY: install
install: install/operator install/interpreter wheels ## Install the CLI with its docs extra and the intake and iso commands from the built wheels as a uv tool, at uv.lock's versions, on the interpreter .python-version names: `fundament` on PATH, outside any checkout (DIST=<dir> as for wheels)
	$(UV_OWN) uv tool install --reinstall --python $(PYTHON_VERSION) --no-python-downloads \
		--find-links $(DIST) --constraints $(CONSTRAINTS) \
		--with $(DIST)/fundament_intake-*.whl --with $(DIST)/fundament_iso-*.whl \
		"$(wildcard $(DIST)/fundament_cli-*.whl)[docs]"

# Both checks run in a temporary directory of their own and are red where the run leaves anything
# in it (leaves_nothing_in_the_temporary_directory; tools/leaves_nothing.py). The wrapper keeps the
# last line of the run last: the landing's wall time line. Before the first test they print the
# size of .cache/ and the free space and stop under the floor; after the run, red or not, they
# drop what it cached of the product's own wheels (tools/cache_budget.py).
.PHONY: check
check: ## Build the wheels, lint and test everything: the full check, nightly on agent/main and at a candidate (with the token check)
	$(PYTHON) tools/cache_budget.py start
	$(PYTHON) tools/leaves_nothing.py $(MAKE) --no-print-directory check/run; status=$$?; \
	  $(PYTHON) tools/cache_budget.py end; exit $$status

.PHONY: check/run
check/run: wheels lint pins test

# The landing set: lint, the wheels and every test but the slow groups whose area the change
# did not touch (tools/landing.toml). It prints which groups it ran and left, the skipped cases
# and why, the slowest cases and its wall time against the budget. BASE is what the change is
# checked against.
BASE ?= origin/agent/main

# The operator's, on the Mac (the script refuses an agent session): `git switch --detach agent/main
# && make release` in the checkout after gastown/sync --apply. Python 3.9 is enough, so `python3`
# of the command line tools runs it before anything is installed.
.PHONY: release
release: ## The operator's release, on the Mac, in a checkout at agent/main: tag v<version> here, build once and show it, push main, ask once, push the tag and upload those files (doc/operate/release.md)
	$(PYTHON) tools/probe/release.py

.PHONY: check/landing
check/landing: ## Build the wheels, lint and run the landing set for the change against BASE (default origin/agent/main): the check at a landing and before hand-over
	$(PYTHON) tools/cache_budget.py start
	$(PYTHON) tools/leaves_nothing.py $(MAKE) --no-print-directory check/landing/run; status=$$?; \
	  $(PYTHON) tools/cache_budget.py end; exit $$status

.PHONY: cache/clean
cache/clean: ## Free the checkout's .cache/: the product's wheels uv unpacked, what uv no longer reaches, the docs build trees (the registry's downloads stay)
	$(PYTHON) tools/cache_budget.py clean

.PHONY: check/landing/run
check/landing/run: wheels lint pins
	uv run --locked python tools/landing.py --base $(BASE)

# The docratchet plugin's linter against docslint.toml. The plugin is a checkout of the
# workspace, not a dependency: the default finds it beside the beads database BEADS_DIR names;
# DOCRATCHET=<plugin checkout> overrides. docslint runs in the project environment: its
# extension (docslint_fundament.py) renders through fundament_cli. The generated home
# doc/generated is untracked and rebuilt whole; the warn report goes to .cache/
# (docslint.toml). Not part of `check` while the warn backlog is red.
DOCRATCHET ?= $(if $(BEADS_DIR),$(abspath $(BEADS_DIR)/..)/plugins/docratchet)
DOCS_PYTHON ?= uv run --locked python
DOCSLINT = PYTHONPATH="$(DOCRATCHET)$(if $(PYTHONPATH),:$(PYTHONPATH))" $(DOCS_PYTHON) -m docslint

.PHONY: docs/plugin
docs/plugin:
	@test -f "$(DOCRATCHET)/docslint/__main__.py" || { \
	  echo "docs: no docratchet plugin at '$(DOCRATCHET)'; set DOCRATCHET=<plugin checkout> or BEADS_DIR" >&2; \
	  exit 2; }

.PHONY: docs
docs: docs/plugin ## Build doc/generated (untracked): the role reference and the indexes (DOCRATCHET=<plugin checkout>)
	rm -rf doc/generated
	$(DOCSLINT) generate --root . --config docslint.toml

.PHONY: docs/check
docs/check: docs docs/build ## Build doc/generated and the zensical trees, then lint the docs with the docratchet plugin's docslint
	$(DOCSLINT) check --root . --config docslint.toml

# What a reader gets: the product reference alone, a fixture site's handbook, which carries
# the product's docs too, and its user guide, each built by zensical in strict mode
# (tools/docs_build.py).
DOCS_BUILD := .cache/docs-build

.PHONY: docs/build
docs/build: ## Build the reference tree, a fixture site's tree and its user guide with zensical; fail on a warning or an element Markdown never writes
	$(SYNC) --locked
	rm -rf $(DOCS_BUILD)
	uv run --locked fundament doc --reference-only --out $(DOCS_BUILD)/reference
	uv run --locked fundament doc --site tests/model/fixtures/sites/example --out $(DOCS_BUILD)/example
	uv run --locked fundament doc --site tests/model/fixtures/sites/example --audience users \
		--out $(DOCS_BUILD)/example-users
	uv run --locked python tools/docs_build.py $(DOCS_BUILD)/reference $(DOCS_BUILD)/example \
		$(DOCS_BUILD)/example-users
