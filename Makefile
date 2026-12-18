# One command per stage. `make eval` from a clean clone downloads the reports, rebuilds the index
# and runs configurations A, B and C on the current test documents. New runs are added to
# data/results.duckdb next to the published ones; expect close, not identical, numbers.
PY = uv run python -m

.PHONY: setup corpus index eval test models monitor mcp

models:            ## download the local models (needs Ollama running)
	ollama pull nomic-embed-text
	ollama pull qwen3.5:9b
	ollama pull gemma4:12b

setup:
	uv sync

data/reports.csv:
	$(PY) ask_the_auditor.corpus discover

corpus: data/reports.csv
	$(PY) ask_the_auditor.corpus download

data/pages.jsonl: corpus
	$(PY) ask_the_auditor.pages

index: data/pages.jsonl
	$(PY) ask_the_auditor.index page window

eval: setup index   ## about 2 hours on an M2 Pro laptop
	$(PY) eval.retrieval_eval
	$(PY) eval.run_eval --version v1 --notes "config A"
	$(PY) eval.run_eval --version v2 --notes "config B"
	$(PY) eval.run_eval --version v2 --model gemma4:12b --notes "config C"
	$(PY) eval.write_results

monitor:           ## rerun the accepted configuration and flag any drop (the roll-back trigger)
	$(PY) eval.monitor --rerun

mcp:               ## start the MCP server on stdio
	$(PY) ask_the_auditor.mcp_server

test:
	uv run pytest -q
