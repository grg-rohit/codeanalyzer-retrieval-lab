namespace CodeAnalyzer.Desktop.Models;

/// <summary>Result of checking one external dependency (Graphify, Ollama, or an Ollama model).</summary>
public sealed class DependencyStatus
{
    public required string Name { get; init; }

    public required bool Installed { get; init; }

    public string? Version { get; init; }

    public string? Location { get; init; }

    public string? ErrorMessage { get; init; }
}
