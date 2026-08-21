using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services.Repositories;

/// <summary>
/// Data access for the <c>repositories</c> table — a repository's stable
/// identity, independent of any particular Graphify index of it.
/// </summary>
public interface IRepositoryRepository
{
    /// <summary>
    /// Finds the existing record for <paramref name="repoPath"/>, or
    /// creates one. Always updates <c>last_opened_at</c>.
    /// </summary>
    Task<RepositoryRecord> FindOrCreateAsync(string repoPath);
}
