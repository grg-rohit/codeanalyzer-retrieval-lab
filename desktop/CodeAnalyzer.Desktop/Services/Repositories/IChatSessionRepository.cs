using System.Collections.Generic;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services.Repositories;

public interface IChatSessionRepository
{
    Task<ChatSession> CreateAsync(string repositoryId, string title);

    /// <summary>Excludes archived sessions, most recently updated first.</summary>
    Task<IReadOnlyList<ChatSession>> GetActiveForRepositoryAsync(string repositoryId);

    Task RenameAsync(string sessionId, string newTitle);

    /// <summary>Hides the session without deleting it — recoverable for 30 days (auto-purged after).</summary>
    Task ArchiveAsync(string sessionId);

    /// <summary>Hard-deletes immediately, cascading to its messages. No recovery.</summary>
    Task DeleteImmediatelyAsync(string sessionId);

    /// <summary>Hard-deletes sessions archived more than 30 days ago. Returns how many were purged.</summary>
    Task<int> PurgeExpiredArchivedAsync();
}
