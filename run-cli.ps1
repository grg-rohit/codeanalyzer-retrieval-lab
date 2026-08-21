# Native CodeAnalyzer CLI wrapper.
#
# The CLI runs natively on Windows (not in Docker) so it can scan any local
# path directly - no bind mounts, no path translation. It still talks to the
# same Qdrant/Neo4j services the Docker stack runs, just via their
# host-published ports (127.0.0.1:...) instead of the Docker-internal
# service names (qdrant, neo4j) baked into .env's defaults.
#
# Usage examples (run from anywhere):
#   .\run-cli.ps1 scan "C:\path\to\repo"
#   .\run-cli.ps1 graph build "C:\path\to\repo"
#   .\run-cli.ps1 parse "C:\path\to\repo"
#   .\run-cli.ps1 embed "C:\path\to\repo"      # needs the [embeddings] extra installed
#   .\run-cli.ps1 chat --repo <repository_id>

$RepoRoot = $PSScriptRoot

# cwd = repo root so pydantic-settings finds .env there and picks up
# SECRET_KEY / API keys automatically; only the container-only hostnames
# below are overridden for this process.
Push-Location $RepoRoot
try {
    $env:QDRANT_HOST = "localhost"
    $env:NEO4J_URI = "bolt://localhost:7687"
    $env:OLLAMA_BASE_URL = "http://localhost:11434"
    $env:SQLITE_PATH = "$RepoRoot\.cli-data\codeanalyzer.db"

    New-Item -ItemType Directory -Force -Path "$RepoRoot\.cli-data" | Out-Null

    & "$RepoRoot\.venv-cli\Scripts\codeanalyzer.exe" @args
}
finally {
    Pop-Location
}
