# CodeAnalyzer Desktop Architecture

Current implementation on `research_v3`, reviewed 5 December 2026.
Research tool: [research-architecture.md](research-architecture.md).

## Scope and Components

The product is a local desktop application in `desktop/CodeAnalyzer.Desktop`.
It targets .NET 10 and uses Avalonia, CommunityToolkit.Mvvm, an embedded WebView,
and Microsoft.Data.Sqlite. It runs Graphify as an external process and calls local
or hosted language-model providers over HTTP. No CodeAnalyzer application server,
container stack, or vector database is required for the product workflow.

| Component | Responsibility |
|---|---|
| `App.axaml.cs` | Database migration, archived-chat cleanup, startup diagnostics, window selection |
| `Views/MainWindow*` | Source controls, embedded graph, chat, application wiring |
| `ViewModels/MainWindowViewModel.cs` | Repository selection, cached snapshots, build/update actions |
| `ViewModels/ChatViewModel.cs` | Sessions, retrieval, streaming answer generation, message persistence |
| `Services/Graphify/GraphifyService.cs` | Graphify discovery, extraction, schema merge, clustering, update, query |
| `Services/Repositories/` | SQLite-backed repositories for application state and source-text search |
| `Services/Providers/` | Ollama, Gemini, OpenRouter, and xAI implementations |
| `Services/Credentials/` | Platform credential storage |
| `DependencyService`, setup wizard, settings | Dependency diagnostics and provider configuration |

The isolated research application is a separate executable and has no
`ProjectReference` to the product. Its five retrieval strategies are not part of
the normal product chat pipeline.

The research application's redesigned workbench, comparison views and verification
status are documented in [research-architecture.md](research-architecture.md).
The research UI redesign does not change this product application's views.

## Startup and Dependency Setup

1. Open the local database, apply migrations, and purge expired archived chats.
2. Load the configured Graphify executable path and run dependency diagnostics.
3. If diagnostics are unhealthy, show the setup wizard before the main window.
4. Open the main window after the wizard closes. Diagnostic failures fall back
   to the main window's error handling rather than preventing startup.

The wizard displays Graphify, Ollama, and model status, supports rechecks and
installation/configuration actions, and can display cached dependency status.
Graphify gates its Continue action; missing Ollama/models do not prevent graph
analysis. Settings manage provider/model configuration and connection checks.

Graphify and Ollama are external installations, not bundled components. Local
inference needs an installed, running Ollama instance and a suitable model.
Hosted answer providers require network access and credentials. Graph analysis
and local inference can run without hosted APIs once dependencies are available.

## Repository and Graph Lifecycle

A repository has a stable database identity. Builds and updates create separate
snapshot records, retaining artifact locations and associated index metadata.

```text
Selected repository + optional database input
    -> Graphify extraction
    -> optional external SQL schema extraction and graph merge
    -> clustering and visualization
    -> copy artifacts to application snapshot cache
    -> snapshot record and snapshot-scoped source-text index
    -> embedded graph and repository chat
```

Repository selection is required. Database input is optional:
a PostgreSQL DSN can be attached to extraction; an external SQL schema file is
extracted in a staging directory and merged with the repository graph.
Graphify's database support requires its corresponding installation extras.

`GraphifyService` passes arguments through `ProcessStartInfo.ArgumentList`,
captures output and exit status, and masks PostgreSQL credentials in progress
and error text. The raw DSN is not snapshot metadata; a non-secret database
descriptor is stored instead.

Graphify produces `graphify-out/graph.json`, `graph.html`, and
`GRAPH_REPORT.md` under the source. JSON and HTML are required by the cache-copy
path. Snapshot copies live under the application's own data directory.

Opening an existing repository loads its latest cached snapshot without
re-extracting. Rebuild performs a full extraction. Update invokes
`graphify update`, restoring the source graph JSON from cache if necessary,
then records a new snapshot and refreshes the source-text index.

### Staleness Detection

The current UI marks an index modified when Git HEAD differs from the recorded
commit or the working tree is dirty. Missing cached HTML marks it unavailable.
A valid existing snapshot for a non-Git folder is trusted.

The stored fingerprint hashes source path, non-secret database descriptor,
Git commit, and Graphify version. It does not hash source contents or dirty-file
contents. Automatic detection of arbitrary non-Git edits is not implemented.

## Graph Display and Chat Retrieval

The WebView displays cached `graph.html`. Graph visibility and pane sizing are
controlled by the desktop window; visualization is separate from answer retrieval.

For each chat question, `ChatViewModel` obtains structural context through
`graphify query` and lexical context through the snapshot's FTS5 source index.
It combines available results with the conversation history and repository
identity in the provider prompt. Retrieval failure can fall back to remaining
context; it is not equivalent to proof that no relevant source exists.

FTS5 stores source text per file and snapshot:
- A supported extension allowlist and excluded-directory list bound the walk.
- Files are limited to 512 KiB, with at most 5,000 indexed files.
- Query text is converted into up to 12 distinct literal terms after stop-word
  filtering, joined with OR.
- Search returns up to five ranked snippets by default.

This is lexical source retrieval, not embedding search. The product does not
use the research vector backends.

Provider output streams to the chat view. Persisted messages can record snapshot
identity and retrieved-context metadata, so history remains readable after a new
index is built. Chat sessions support creation, rename, archive, and permanent
deletion; archived sessions older than 30 days are purged on startup.

## LLM Provider Abstraction

`ILLMProvider` separates model discovery, connectivity, and chat streaming from
the UI. Implementations cover Ollama, Gemini, OpenRouter, and xAI; the latter
OpenAI-compatible services share a base implementation. Provider-specific model
and endpoint choices are persisted independently.

API keys use OS credential stores: Windows Credential Manager, macOS Keychain,
or Linux secret-service tooling. The platform tools must be available.
Non-secret configuration belongs in SQLite. Local and hosted provider paths
remain separate from Graphify subprocess orchestration.

## Persistence and Local Files

The product uses `codeanalyzer.db`, with versioned transactional migrations
tracked by `PRAGMA user_version`.

| Store | Contents |
|---|---|
| `repositories` | Stable source identity and last-opened metadata |
| `repository_snapshots` | Commit, fingerprint, database descriptor, artifact paths, index date |
| `chat_sessions`, `chat_messages` | Conversations, archive state, optional retrieval/snapshot provenance |
| `app_settings` | Non-secret settings such as configured tool path |
| `source_text_index` | Snapshot-scoped FTS5 source content |
| `llm_configuration` | Provider-specific model/endpoint and verification state |
| `app_dependencies` | Last-known dependency version/path/status |

The application-data root is:
- Windows: `%LOCALAPPDATA%/CodeAnalyzer`
- macOS: `~/Library/Application Support/CodeAnalyzer`
- Linux: `$XDG_DATA_HOME/CodeAnalyzer`, otherwise `~/.local/share/CodeAnalyzer`

```text
CodeAnalyzer/
  codeanalyzer.db
  repos/<repository-id>/<snapshot-id>/
    graph.json
    graph.html
    GRAPH_REPORT.md
  logs/
```

SQLite stores metadata and source-text search, while Graphify artifacts remain
files. Research uses a separate database and index cache under the same root;
see the companion architecture.

## Run and Build

From the repository root:

```powershell
dotnet build desktop/CodeAnalyzer.Desktop/CodeAnalyzer.Desktop.csproj
dotnet run --project desktop/CodeAnalyzer.Desktop
```

The product has platform-specific credential adapters and application-data
paths. That is not a claim that all operating systems have been release-tested.
The current GitHub Actions workflow builds the research Windows application,
not this product executable.

## Implementation Limits

- No automatic source-content invalidation for non-Git folders.
- FTS indexing has explicit file-size/count and extension limits.
- Graph query coverage and syntax depend on the external Graphify version.
- Cached artifacts and database metadata must both remain available for reopening.
- Successful retrieval does not guarantee faithful answer synthesis.
- Local provider availability and hosted-provider credentials are runtime concerns.
