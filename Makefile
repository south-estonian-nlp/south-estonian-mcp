# Common tasks for the Võro MCP server. Run `make help` for the list.
.DEFAULT_GOAL := help
SHELL := /bin/bash

DATA_ASSET := vro-data.tar.xz
GIELLA_ASSET := giella-share.tar.xz

.PHONY: help install data giella giella-build setup test local-url \
        package-data package-giella deploy \
        deploy-new-secret deploy-local-secret deploy-release deploy-release-force \
        deploy-local deploy-local-force deploy-none undeploy

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) \
	  | awk -F':.*## ' '{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install: ## Create .venv and install the package
	python3 -m venv .venv
	.venv/bin/pip install -U pip
	.venv/bin/pip install -e .
	# Vabamorf for convert_estonian_forms; --no-deps skips estnltk's heavy extras.
	.venv/bin/pip install --no-deps estnltk==1.7.5

data: ## Download the SQLite datasets into data/
	mkdir -p data && .venv/bin/south-estonian-mcp setup --data --force

giella: ## Download the prebuilt GiellaLT artifacts into data/giella-share/
	mkdir -p data && .venv/bin/south-estonian-mcp setup --giella --force

giella-build: ## Build the GiellaLT artifacts from source (heavy toolchain)
	scripts/install_giella_artifacts.sh

setup: ## One-command local setup (Debian/Ubuntu)
	scripts/run_local_ubuntu.sh

test: ## Run the smoke tests
	PYTHONPATH=src python -m unittest discover -s tests

local-url: ## Print local MCP path plus Claude, Codex, and JSON client config
	@bin="$(CURDIR)/.venv/bin/south-estonian-mcp"; \
	 [[ -x "$$bin" ]] || echo "(not built yet, run 'make install' first)"; \
	 echo "Local MCP server binary:"; \
	 echo "  $$bin"; \
	 echo; \
	 echo "Claude Code:"; \
	 echo "  claude mcp add vro -- $$bin"; \
	 echo; \
	 echo "Codex CLI:"; \
	 echo "  codex mcp add vro -- $$bin"; \
	 echo; \
	 echo "Generic JSON MCP client config:"; \
	 printf '%s\n' \
	   "  {" \
	   "    \"mcpServers\": {" \
	   "      \"vro\": {" \
	   "        \"command\": \"$$bin\"," \
	   "        \"cwd\": \"$(CURDIR)\"" \
	   "      }" \
	   "    }" \
	   "  }"

package-data: ## Build the reviewed public dataset release archive
	@set -eu; stage=$$(mktemp -d); trap 'rm -rf "$$stage"' EXIT; \
	  python3 src/vro_mcp/public_data.py data/south_estonian_public.db "$$stage/NOTICE"; \
	  cp data/LICENSE "$$stage/LICENSE"; \
	  files=(LICENSE NOTICE); \
	  if grep -Fq 'LICENSE-NC-SA' "$$stage/NOTICE"; then \
	    cp data/LICENSE-NC-SA "$$stage/LICENSE-NC-SA"; files+=(LICENSE-NC-SA); \
	  fi; \
	  data_files=(south_estonian_public.db); \
	  if [ -f data/lewn-public.xml ]; then \
	    data_files+=(lewn-public.xml); \
	  fi; \
	  COPYFILE_DISABLE=1 tar cJf $(DATA_ASSET) --uid 0 --gid 0 --uname root --gname root -C data "$${data_files[@]}" -C "$$stage" "$${files[@]}"

package-giella: ## Build the giella-share release archive from data/giella-share/
	test -f data/giella-share/LICENSE || { echo "data/giella-share/LICENSE missing; build with 'make giella-build' first"; exit 1; }
	tar cJf $(GIELLA_ASSET) -C data/giella-share .

deploy: ## Deploy to Modal using the secret + settings from .env
	./scripts/deploy_modal.sh

deploy-new-secret: ## Generate a fresh secret URL, save it to .env, then deploy
	NEW_SECRET=1 ./scripts/deploy_modal.sh

deploy-local-secret: ## Push the MCP_PATH secret defined in .env to Modal, then deploy
	LOCAL_SECRET=1 ./scripts/deploy_modal.sh

deploy-release: ## Deploy using the Hugging Face release, skipping existing files
	DATA_SOURCE=release ./scripts/deploy_modal.sh

deploy-release-force: ## Deploy and overwrite Modal data from the Hugging Face releases
	DATA_SOURCE=release FORCE_DATA=1 ./scripts/deploy_modal.sh

deploy-local: ## Deploy and upload data from DATA_DIR, defaulting to ./data
	DATA_SOURCE=local DATA_DIR="$(DATA_DIR)" ./scripts/deploy_modal.sh

deploy-local-force: ## Deploy and overwrite Modal data from DATA_DIR
	DATA_SOURCE=local FORCE_DATA=1 DATA_DIR="$(DATA_DIR)" ./scripts/deploy_modal.sh

deploy-none: ## Deploy code only; never inspect or change Modal data
	DATA_SOURCE=none ./scripts/deploy_modal.sh

undeploy: ## Remove Modal app, volume, and secret
	./scripts/remove_modal.sh
