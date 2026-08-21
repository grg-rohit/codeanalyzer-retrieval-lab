using System;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services.Graphify;

/// <summary>
/// Owns all Graphify CLI interaction — command construction, executable
/// discovery, subprocess lifecycle, output streaming, and artifact
/// copying — so Views/ViewModels never call Process.Start directly.
/// See architecture.md's "Graphify integration layer".
/// </summary>
public interface IGraphifyService
{
    Task<bool> CheckInstallationAsync(CancellationToken cancellationToken = default);

    Task<string?> GetVersionAsync(CancellationToken cancellationToken = default);

    /// <summary>
    /// Runs `graphify extract --code-only` then `graphify cluster-only`
    /// against <paramref name="sourcePath"/>, then copies the resulting
    /// graph.json/graph.html/GRAPH_REPORT.md into
    /// <paramref name="destinationDirectory"/> (the caller-computed
    /// per-snapshot cache directory). Streams subprocess stdout/stderr
    /// lines to <paramref name="progress"/> as they arrive.
    ///
    /// Database inputs are optional additions to the same repository
    /// build, not a separate mode: <paramref name="postgresDsn"/> is
    /// passed straight through as `--postgres` on the same extract call;
    /// <paramref name="sqlSchemaFilePath"/> (for a schema file outside
    /// <paramref name="sourcePath"/>) is extracted separately and merged
    /// in via `graphify merge-graphs`. Never log or persist
    /// <paramref name="postgresDsn"/> anywhere — it carries credentials.
    /// </summary>
    Task<GraphBuildResult> BuildGraphAsync(
        string sourcePath,
        string destinationDirectory,
        IProgress<string> progress,
        string? postgresDsn = null,
        string? sqlSchemaFilePath = null,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Incremental re-extraction via `graphify update` (code changes only —
    /// it doesn't refresh a live database source; use BuildGraphAsync for
    /// that). Never assumes `sourcePath`'s own graphify-out/ survived: if
    /// missing, it's reconstructed from <paramref name="cachedGraphJsonPath"/>
    /// first, verified to make `update` work the same either way.
    /// </summary>
    Task<GraphBuildResult> UpdateGraphAsync(
        string sourcePath,
        string cachedGraphJsonPath,
        string destinationDirectory,
        IProgress<string> progress,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Runs `graphify query "&lt;question&gt;" --graph &lt;graphJsonPath&gt;` against an
    /// already-cached graph — no extraction or clustering, and no
    /// dependency on <c>sourcePath</c> still existing on disk. This is
    /// Phase 8's retrieval step: verified (see phases.md) to return a
    /// tightly-scoped BFS/community-aware slice of the graph as
    /// ready-to-use NODE/EDGE text, cheaper and more targeted than reading
    /// and traversing graph.json directly.
    /// </summary>
    Task<GraphQueryResult> QueryAsync(
        string graphJsonPath,
        string question,
        int? budget = null,
        CancellationToken cancellationToken = default);
}
