namespace CodeAnalyzer.Desktop.Models;

/// <summary>One SQLite FTS5 match from <see cref="Services.Repositories.ISourceTextIndexRepository"/>.</summary>
public sealed class SourceTextHit
{
    public required string FilePath { get; init; }

    /// <summary>Context around the match, with the matched term(s) wrapped in [brackets] — see FTS5's snippet().</summary>
    public required string Snippet { get; init; }
}
