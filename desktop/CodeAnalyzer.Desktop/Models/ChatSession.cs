using System;

namespace CodeAnalyzer.Desktop.Models;

/// <summary>
/// Belongs to a stable repository, not one particular index snapshot — a
/// chat stays meaningful across re-indexing. See architecture.md's
/// "Persistent chat model".
/// </summary>
public sealed class ChatSession
{
    public required string Id { get; init; }

    public required string RepositoryId { get; init; }

    public required string Title { get; init; }

    /// <summary>Null = active. Non-null = archived, hidden from the normal list, auto-purged after 30 days.</summary>
    public DateTimeOffset? ArchivedAt { get; init; }

    public required DateTimeOffset CreatedAt { get; init; }

    public required DateTimeOffset UpdatedAt { get; init; }
}
