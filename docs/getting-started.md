# Getting Started

> CodeAnalyzer is a native Avalonia (.NET) desktop app — there is no Docker,
> no server, no browser. This file covers the current state through
> Phase 9. It replaces an earlier version of this document written for a
> since-abandoned Docker/FastAPI/Neo4j/Qdrant platform; ignore any other
> instructions you may have seen referencing `docker compose`, `make up`,
> or a `codeanalyzer` CLI — none of that applies to this app.

## Prerequisites

- **.NET 10 SDK** (`dotnet --version` should print `10.x`)
- **Graphify**, installed as a `uv` tool (see below) — required
- **Ollama**, installed and running locally — optional; only needed for the
  local (non-hosted) LLM provider. OpenRouter/xAI work without it.

CodeAnalyzer never installs or bundles Graphify or Ollama itself — the
in-app setup wizard checks for both on first launch and tells you what's
missing, but you install them yourself, same as any other CLI tool.

### Install Graphify

```bash
# Requires uv (https://docs.astral.sh/uv/) — pipx or pip work too, uv is fastest
uv tool install graphifyy

# Optional, only if you plan to attach a live PostgreSQL database as extra
# context alongside a repository:
uv tool install graphifyy[postgres,sql]

graphify --version
```

If `graphify` isn't resolvable on PATH after install (uv installs shims
under `~/.local/bin`, which needs to be on PATH itself), CodeAnalyzer's
Settings window lets you point at the executable directly instead of
relying on PATH.

### Install Ollama (optional, local models only)

Install from https://ollama.com, then pull a model:

```bash
ollama pull llama3.1:8b
ollama serve   # usually starts automatically as a background service
```

CodeAnalyzer talks to Ollama's local HTTP API directly
(`http://localhost:11434` by default, configurable in Settings) — it does
not run Ollama in Docker or proxy it through anything.

---

## 1. Clone and build

```bash
git clone <repo-url> DatabaseAnalyzer
cd DatabaseAnalyzer/desktop
dotnet build CodeAnalyzer.Desktop/CodeAnalyzer.Desktop.csproj
```

## 2. Run it

```bash
dotnet run --project CodeAnalyzer.Desktop
```

Or run the already-built executable directly (faster on repeat runs, since
`dotnet run` re-checks the build first):

```bash
# Windows
./CodeAnalyzer.Desktop/bin/Debug/net10.0/CodeAnalyzer.Desktop.exe

# macOS / Linux
./CodeAnalyzer.Desktop/bin/Debug/net10.0/CodeAnalyzer.Desktop
```

On first launch, a setup wizard checks for Graphify and Ollama and guides
you through anything missing before the main window opens.

## 3. Use it

1. **Select Folder…** — pick a local repository to analyze.
2. Optionally check **Include database source** to attach a `.sql` schema
   file or a live PostgreSQL connection string alongside the code.
3. **Build Graph** — runs Graphify's extraction + clustering; the resulting
   graph opens in the middle pane once it finishes.
4. **Settings** (top-right of the chat pane) — choose Ollama / OpenRouter /
   xAI, enter a model name, and Test Connection. API keys are stored in
   your OS credential store (Windows Credential Manager / macOS Keychain /
   Linux Secret Service), never in the app's SQLite database.
5. **Chat** — ask questions about the indexed repository. Answers are
   grounded in context retrieved from the Graphify graph plus a lexical
   (SQLite FTS5) search over the repository's source files; chat history
   persists across restarts.
6. **Update Index** re-runs Graphify incrementally after code changes;
   **Rebuild Index** (same button as Build Graph, relabeled once a
   repository has been indexed) forces a full rebuild.

Application data (SQLite database, cached graphs, logs) lives under:

- Windows: `%LOCALAPPDATA%\CodeAnalyzer`
- macOS: `~/Library/Application Support/CodeAnalyzer`
- Linux: `$XDG_DATA_HOME/CodeAnalyzer` (falls back to `~/.local/share/CodeAnalyzer`)

---

## Publishing a self-contained build

```bash
cd desktop
dotnet publish CodeAnalyzer.Desktop -c Release -r win-x64   --self-contained -p:PublishSingleFile=true
dotnet publish CodeAnalyzer.Desktop -c Release -r osx-x64    --self-contained -p:PublishSingleFile=true
dotnet publish CodeAnalyzer.Desktop -c Release -r osx-arm64  --self-contained -p:PublishSingleFile=true
dotnet publish CodeAnalyzer.Desktop -c Release -r linux-x64  --self-contained -p:PublishSingleFile=true
```

Output lands under `CodeAnalyzer.Desktop/bin/Release/net10.0/<rid>/publish/`.
The published build embeds the .NET runtime and every NuGet dependency
(Avalonia, SQLite, etc.) — it does **not** embed Graphify or Ollama; those
stay external, exactly as in a dev build. See phases.md's Phase 10 for
packaging/installer status.

---

## Running the desktop app's own tests

There is no separate test project yet (Phase 10 tracks adding proper
automated tests); verification so far has been real integration checks run
against the built assembly during development — see phases.md for what's
been verified per phase.
