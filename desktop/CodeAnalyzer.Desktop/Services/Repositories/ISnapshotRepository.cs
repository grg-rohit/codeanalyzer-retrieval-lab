using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services.Repositories;

/// <summary>Data access for the <c>repository_snapshots</c> table.</summary>
public interface ISnapshotRepository
{
    Task<RepositorySnapshot> CreateAsync(
        string repositoryId,
        string? gitCommit,
        string contentFingerprint,
        string databaseDescriptor,
        string graphJsonPath,
        string graphHtmlPath,
        string? graphReportPath);

    /// <summary>Most recently indexed snapshot for a repository, or null if never built.</summary>
    Task<RepositorySnapshot?> GetLatestAsync(string repositoryId);
}
