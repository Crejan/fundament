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
sync: ## Create or update the dev environment (.venv) from pyproject.toml
	uv sync

.PHONY: test
test: ## Run the unit tests
	uv run --locked pytest

.PHONY: lint
lint: ## Lint the Python sources
	uv run --locked ruff check tools tests python

.PHONY: check
check: lint test ## Everything a branch must pass before review

.PHONY: worktree/%/add
worktree/%/add: ## Create .claude/worktrees/<slug> on branch agent/<slug> (from develop; BASE=<branch> to stack)
	$(PYTHON) tools/worktree.py add $* $(if $(BASE),--base $(BASE))

.PHONY: worktree/%/rm
worktree/%/rm: ## Remove the worktree and delete its branch once on develop (FORCE=1 unmerged, DISCARD=1 dirty)
	$(PYTHON) tools/worktree.py rm $* $(if $(FORCE),--force) $(if $(DISCARD),--discard)

.PHONY: integrate/%
integrate/%: ## Rebase agent/<slug> onto develop and fast-forward develop (clean tree, make check green)
	$(PYTHON) tools/worktree.py integrate $*
