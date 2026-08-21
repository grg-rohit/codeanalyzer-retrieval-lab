using System.Collections.Generic;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services.Repositories;

public interface IChatMessageRepository
{
    Task<ChatMessageRecord> AddAsync(
        string sessionId, string role, string content, string? snapshotId = null, string? retrievedContextJson = null);

    /// <summary>Oldest first — the natural reading order for a chat transcript.</summary>
    Task<IReadOnlyList<ChatMessageRecord>> GetForSessionAsync(string sessionId);
}
