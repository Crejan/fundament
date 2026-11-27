# The site's Makefile: the same text in every site, as the installed fundament release ships it
# (`fundament check --makefile-template` prints it; `fundament check` names a copy that
# differs). Run make in the site directory. Agents run help, check, doc and slots; init is the
# operator's: it opens the secret store.
SITE ?= $(CURDIR)

.DEFAULT_GOAL := help
.PHONY: help init check doc slots

help: ## List the targets
	@awk -F ':.*## ' '/^[a-z]+:.*## / { printf "  %-6s %s\n", $$1, $$2 }' $(firstword $(MAKEFILE_LIST))
	@echo "Agents run only help, check, doc and slots; init is the operator's."

init: ## The operator's: whether this controller is ready for the site, each missing step with its command; writes nothing
	@command -v fundament >/dev/null || { echo "init: fundament is not on PATH. In the product checkout, at the release site.yml pins: make install (doc/operate/install-release.md)" >&2; exit 2; }
	fundament controller "$(SITE)" check

check: ## After every edit: fundament check, then fundament flows; the exit is flows' when it fails, else check's
	fundament check "$(SITE)"; status=$$?; fundament flows --site "$(SITE)" || exit; exit $$status

doc: ## The site's docs, built and served on localhost until Ctrl-C
	fundament doc "$(SITE)" --serve

slots: ## The secret slots the model derives; reads no store
	fundament secret "$(SITE)" slots
