using System;

namespace CodeAnalyzer.Desktop.Models;

/// <summary>Last known dependency-check result, persisted so the setup wizard can show it instantly.</summary>
public sealed class CachedDependencyStatus
{
    public required string DependencyName { get; init; }

    public string? Version { get; init; }

    public string? Path { get; init; }

    public required string Status { get; init; } // "OK" | "Missing" | "Unreachable"

    public required DateTimeOffset LastCheckedAt { get; init; }
}
