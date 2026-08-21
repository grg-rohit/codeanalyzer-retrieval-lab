using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services;

/// <summary>
/// Detects whether CodeAnalyzer's external dependencies (Graphify, Ollama)
/// are actually available, surfaced through the Phase 6 first-run setup
/// wizard rather than failing opaquely the first time a build or chat is
/// attempted. Never installs anything itself — detect, guide, re-verify.
/// </summary>
public interface IDependencyService
{
    Task<DependencyStatus> CheckGraphifyAsync(CancellationToken cancellationToken = default);

    Task<DependencyStatus> CheckOllamaAsync(CancellationToken cancellationToken = default);

    Task<DependencyStatus> CheckModelsAsync(CancellationToken cancellationToken = default);

    Task<SetupDiagnostics> RunSetupDiagnosticsAsync(CancellationToken cancellationToken = default);
}
