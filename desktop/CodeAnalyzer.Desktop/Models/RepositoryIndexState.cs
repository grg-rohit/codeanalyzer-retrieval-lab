namespace CodeAnalyzer.Desktop.Models;

/// <summary>
/// The current state of a repository's index, per phases.md Phase 5's
/// "Change detection". Drives which actions (Open Graph / Update Index /
/// Rebuild Index / Build Graph) are shown.
/// </summary>
public enum RepositoryIndexState
{
    /// <summary>No snapshot has ever been built for this repository.</summary>
    NotIndexed,

    /// <summary>A build or update is currently running.</summary>
    Indexing,

    /// <summary>A snapshot exists, its cached artifacts are present, and source hasn't changed since.</summary>
    Indexed,

    /// <summary>A snapshot exists, but git HEAD changed or the working tree is dirty since it was built.</summary>
    ModifiedSinceIndex,

    /// <summary>A snapshot is recorded in SQLite, but its cached graph.html is missing/corrupt on disk.</summary>
    IndexUnavailable,

    /// <summary>The most recent build/update attempt failed.</summary>
    IndexFailed,
}
