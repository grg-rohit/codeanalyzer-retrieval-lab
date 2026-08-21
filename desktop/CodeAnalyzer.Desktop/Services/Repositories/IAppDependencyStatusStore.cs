using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services.Repositories;

/// <summary>
/// Data access for the <c>app_dependencies</c> table — caches the last
/// live dependency-check result so the setup wizard's "Check Again" can
/// paint instantly with last-known state before the fresh check completes,
/// instead of going blank.
/// </summary>
public interface IAppDependencyStatusStore
{
    Task<CachedDependencyStatus?> GetAsync(string dependencyName);

    Task SaveAsync(string dependencyName, string? version, string? path, string status);
}
