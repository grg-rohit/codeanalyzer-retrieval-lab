namespace CodeAnalyzer.Desktop.Models;

/// <summary>Result of running all dependency checks together at startup.</summary>
public sealed class SetupDiagnostics
{
    public required DependencyStatus Graphify { get; init; }

    public required DependencyStatus Ollama { get; init; }

    public required DependencyStatus Models { get; init; }

    /// <summary>
    /// Gates the wizard's Continue button. Ollama/models are soft-required
    /// — missing them blocks chat (Phase 8) later, not repository
    /// analysis, so only Graphify gates this.
    /// </summary>
    public bool CanProceed => Graphify.Installed;

    /// <summary>
    /// True only when nothing needs the user's attention — the wizard is
    /// skipped entirely and startup goes straight to the main window.
    /// </summary>
    public bool AllHealthy => Graphify.Installed && Ollama.Installed && Models.Installed;
}
