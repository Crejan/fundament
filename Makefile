.DEFAULT_GOAL := help
PYTHON ?= python3

# A sandboxed shell may write only inside the checkout and $TMPDIR, and
# $TMPDIR is shared between sessions; every cache lands in .cache/ here.
export UV_CACHE_DIR ?= $(CURDIR)/.cache/uv
export UV_TOOL_DIR ?= $(CURDIR)/.cache/uv-tools
export UV_PYTHON_INSTALL_DIR ?= $(CURDIR)/.cache/uv-python
export ANSIBLE_LOCAL_TEMP ?= $(CURDIR)/.cache/ansible-tmp
export PYTHONDONTWRITEBYTECODE ?= 1

.PHONY: help
help: ## List every target with its description
	@grep -hE '^[a-zA-Z0-9_/%.-]+:.*## ' $(MAKEFILE_LIST) \
	  | sort \
	  | awk -F ':.*## ' '{ printf "  %-26s %s\n", $$1, $$2 }'

.PHONY: sync
sync: ## Create or update the dev environment (.venv) from pyproject.toml, and the vendored collections
	uv sync
	uv run --locked python tools/vendor_collections.py install

# The external collections the release carries, gitignored under collections/; the runner's
# only collection path is the release's root. First run per checkout: galaxy.ansible.com and
# its download host.
.PHONY: collections/vendor
collections/vendor: ## Install the lock's external collections under collections/ (no network when they are there)
	uv sync --locked
	uv run --locked python tools/vendor_collections.py install

.PHONY: collections/lock
collections/lock: ## Resolve fundament.core's galaxy.yml ranges into collections/requirements.lock.json
	uv sync --locked
	uv run --locked python tools/vendor_collections.py lock

# The role parameter catalogue the model package ships; untracked, built from argument specs
# before any reader.
ROLES := python/model/src/fundament_model/catalogue/roles.yml

.PHONY: catalogue/roles
catalogue/roles: ## Build catalogue roles.yml from every role's meta/argument_specs.yml
	uv sync --locked
	uv run --locked fundament-catalogue-roles --out $(ROLES) collections

.PHONY: test
test: catalogue/roles collections/vendor ## Run the unit tests
	uv run --locked pytest

.PHONY: lint
lint: ## Lint the Python sources
	uv run --locked ruff check tools tests python collections

# The wheel the host_kit role ships; untracked, built by every consumer first.
WHEELS := collections/ansible_collections/fundament/linux/roles/host_kit/files/wheels

# Without build isolation the backend comes from .venv, which a fresh checkout
# (every new develop worktree) does not have yet; the locked sync is a no-op otherwise.
# The model wheel, built after its role catalogue: the build hook refuses it otherwise.
MODEL_WHEEL := dist/model
# The runner's wheel carries every collection, the host wheel inside fundament.linux and the
# vendored ones included: built last.
CLI_WHEEL := dist/cli

.PHONY: wheels
wheels: catalogue/roles collections/vendor ## Build the host wheel into the host_kit role, the model wheel into dist/model, the CLI wheel (with every collection) into dist/cli (no build isolation: the lock pins the backend)
	rm -rf $(WHEELS) && uv build --wheel --no-build-isolation --out-dir $(WHEELS) python/host
	rm -rf $(MODEL_WHEEL) && uv build --wheel --no-build-isolation --out-dir $(MODEL_WHEEL) python/model
	rm -rf $(CLI_WHEEL) && uv build --wheel --no-build-isolation --out-dir $(CLI_WHEEL) python/cli
	rm -rf dist/iso && uv build --wheel --no-build-isolation --out-dir dist/iso python/iso

.PHONY: check
check: wheels lint test ## Everything a branch must pass before it integrates

.PHONY: worktree/%/add
worktree/%/add: ## Create .claude/worktrees/<slug> on branch agent/<slug> (from develop; BASE=<branch> to stack)
	$(PYTHON) tools/worktree.py add $* $(if $(BASE),--base $(BASE))

.PHONY: worktree/%/rm
worktree/%/rm: ## Remove the worktree and delete its branch once on develop (FORCE=1 unmerged, DISCARD=1 dirty)
	$(PYTHON) tools/worktree.py rm $* $(if $(FORCE),--force) $(if $(DISCARD),--discard)

.PHONY: integrate/%
integrate/%: ## Rebase agent/<slug> onto develop and fast-forward develop (clean tree, make check green)
	$(PYTHON) tools/worktree.py integrate $*
