using System;

namespace CodeAnalyzer.Desktop.Models;

/// <summary>
/// One Graphify indexing run of a repository. A repository can have many
/// snapshots over time; chat messages may reference the specific snapshot
/// that answered them. See architecture.md's "Snapshot invalidation".
/// </summary>
public sealed class RepositorySnapshot
{
    public required string Id { get; init; }

    public required string RepositoryId { get; init; }

    public string? GitCommit { get; init; }

    public required string ContentFingerprint { get; init; }

    /// <summary>
    /// Non-secret description of the database input, if any — e.g. "none",
    /// "sqlfile:schema.sql", or "postgres:host/dbname". Never a credential.
    /// </summary>
    public required string DatabaseDescriptor { get; init; }

    public string? GraphJsonPath { get; init; }

    public string? GraphHtmlPath { get; init; }

    public string? GraphReportPath { get; init; }

    public required DateTimeOffset IndexedAt { get; init; }
}
