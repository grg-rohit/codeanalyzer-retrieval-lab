namespace CodeAnalyzer.Research.Models;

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

public static class ProviderErrorCodes
{
    public const string BadKey = "BadKey";
    public const string Unreachable = "Unreachable";
    public const string ProviderError = "ProviderError";
    public const string UnsupportedModel = "UnsupportedModel";
}
