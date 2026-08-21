using System.Collections.Generic;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services.Repositories;

/// <summary>
/// Lexical (SQLite FTS5) retrieval over a snapshot's raw source file
/// content — see phases.md's Phase 9 "Verified" note for why this exists
/// alongside `graphify query`: Graphify's graph has no node for a string
/// literal or comment, so a question phrased around behavior described
/// only in text (not a symbol name) can otherwise return nothing.
/// </summary>
public interface ISourceTextIndexRepository
{
    /// <summary>
    /// (Re)indexes every eligible source file under <paramref name="sourcePath"/>
    /// for <paramref name="snapshotId"/> — deletes any rows from a previous
    /// index of this snapshot first, so this is safe to call again after
    /// Update Index / Rebuild Index.
    /// </summary>
    Task ReplaceForSnapshotAsync(string snapshotId, string sourcePath);

    Task<IReadOnlyList<SourceTextHit>> SearchAsync(string snapshotId, string question, int limit = 5);
}
