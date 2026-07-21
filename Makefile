.PHONY: install test demo web mcp mcp-http forge gauge cast signoz-up signoz-down stack-up stack-down sample clean

install:            ## install deps into a local uv venv (py3.12)
	uv sync --extra dev

test:               ## run the test suite
	uv run pytest -q

demo:               ## run the end-to-end two-agent demo (fixture backend)
	TRACEDELTA_DB=tracedelta.db uv run python scripts/demo.py

web:                ## serve the web workspace at http://127.0.0.1:8700
	TRACEDELTA_DB=tracedelta.db uv run tracedelta-web

mcp:                ## run TraceDelta MCP over stdio (for Claude Code stdio config)
	TRANSPORT_MODE=stdio uv run tracedelta-mcp

mcp-http:           ## run TraceDelta MCP over HTTP at http://127.0.0.1:9000/mcp
	TRANSPORT_MODE=http uv run tracedelta-mcp

sample:             ## regenerate docs/sample_capsule.json
	TRACEDELTA_DB=$$(mktemp -u).db uv run python scripts/gen_sample.py

# ---- Foundry: forge the SigNoz deployment from casting.yaml --------------
gauge:              ## validate required tools for the deployment
	foundryctl --format text gauge

forge:              ## generate casting.yaml.lock + pours/ from casting.yaml
	foundryctl --format text forge

cast:               ## forge + deploy SigNoz via Foundry (full pipeline)
	foundryctl --format text cast

signoz-up: forge    ## bring up the Foundry-forged SigNoz stack
	docker compose -f pours/deployment/compose.yaml up -d

signoz-down:
	docker compose -f pours/deployment/compose.yaml down

# ---- TraceDelta overlay (demo app + MCP + web) --------------------------
stack-up:           ## build + start demo app, SigNoz MCP, TraceDelta MCP + web
	docker compose -f deploy/tracedelta.compose.yaml up -d --build

stack-down:
	docker compose -f deploy/tracedelta.compose.yaml down

clean:
	rm -f *.db *.db-wal *.db-shm
