namespace CodeAnalyzer.Desktop.Models;

public sealed class ProviderConnectionResult
{
    public required bool Success { get; init; }

    /// <summary>One of ProviderErrorCodes when Success is false.</summary>
    public string? ErrorCode { get; init; }

    public string? ErrorMessage { get; init; }

    public static ProviderConnectionResult Ok() => new() { Success = true };

    public static ProviderConnectionResult Failure(string errorCode, string message) => new()
    {
        Success = false,
        ErrorCode = errorCode,
        ErrorMessage = message,
    };
}

/// <summary>Matches phases.md Phase 6's "distinguish: bad key, unreachable endpoint, provider error, unsupported model".</summary>
public static class ProviderErrorCodes
{
    public const string BadKey = "BadKey";
    public const string Unreachable = "Unreachable";
    public const string ProviderError = "ProviderError";
    public const string UnsupportedModel = "UnsupportedModel";
}
