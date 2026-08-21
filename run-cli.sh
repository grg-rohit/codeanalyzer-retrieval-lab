#!/usr/bin/env bash
# Native CodeAnalyzer CLI wrapper (bash/Git Bash version of run-cli.ps1).
#
# The CLI runs natively (not in Docker) so it can scan any local path
# directly - no bind mounts, no path translation. It still talks to the
# same Qdrant/Neo4j services the Docker stack runs, just via their
# host-published ports (127.0.0.1:...) instead of the Docker-internal
# service names (qdrant, neo4j) baked into .env's defaults.
#
# Usage examples (run from anywhere):
#   ./run-cli.sh scan "/c/path/to/repo"
#   ./run-cli.sh graph build "/c/path/to/repo"
#   ./run-cli.sh parse "/c/path/to/repo"
#   ./run-cli.sh embed "/c/path/to/repo"      # needs the [embeddings] extra installed
#   ./run-cli.sh chat --repo <repository_id>
#
# NOTE: commands that render a Rich progress spinner (scan/parse/graph
# build/embed) need a real terminal. Running this from a non-interactive
# pipe (no TTY) can make the spinner hang - run it from an actual
# terminal window, not through a captured/piped subprocess.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# cd to repo root so pydantic-settings finds .env there and picks up
# SECRET_KEY / API keys automatically; only the container-only hostnames
# below are overridden for this process.
cd "$REPO_ROOT"

export QDRANT_HOST=localhost
export NEO4J_URI="bolt://localhost:7687"
export OLLAMA_BASE_URL="http://localhost:11434"
export SQLITE_PATH="$REPO_ROOT/.cli-data/codeanalyzer.db"

mkdir -p "$REPO_ROOT/.cli-data"

exec "$REPO_ROOT/.venv-cli/Scripts/codeanalyzer.exe" "$@"
