using System;

namespace CodeAnalyzer.Desktop.Models;

/// <summary>One provider's remembered model/endpoint choice — see llm_configuration.</summary>
public sealed class LlmConfiguration
{
    public required string Provider { get; init; }

    public string? ModelName { get; init; }

    /// <summary>Ollama's base URL; null for hosted providers (fixed URLs).</summary>
    public string? Endpoint { get; init; }

    public DateTimeOffset? LastVerifiedAt { get; init; }
}
