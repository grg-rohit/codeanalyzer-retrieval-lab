using System;

namespace CodeAnalyzer.Desktop.Models;

/// <summary>
/// A repository's stable identity — separate from any particular index of
/// it. See architecture.md's "Repository identity and snapshots".
/// </summary>
public sealed class RepositoryRecord
{
    public required string Id { get; init; }

    public required string RepoPath { get; init; }

    public string? Name { get; init; }

    public required DateTimeOffset CreatedAt { get; init; }

    public DateTimeOffset? LastOpenedAt { get; init; }
}
