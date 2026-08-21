namespace CodeAnalyzer.Desktop.Models;

/// <summary>
/// Outcome of `graphify query` — a result type rather than exceptions,
/// matching <see cref="GraphBuildResult"/>'s pattern. A failed or empty
/// query must never block sending a chat message; the caller falls back to
/// answering without repository context.
/// </summary>
public sealed class GraphQueryResult
{
    public required bool Success { get; init; }

    public string? ErrorCode { get; init; }

    public string? ErrorMessage { get; init; }

    /// <summary>The raw NODE/EDGE text `graphify query` printed — passed straight into the LLM prompt as-is.</summary>
    public string? ContextText { get; init; }

    public static GraphQueryResult Failure(string errorCode, string message) => new()
    {
        Success = false,
        ErrorCode = errorCode,
        ErrorMessage = message,
    };

    public static GraphQueryResult Ok(string contextText) => new()
    {
        Success = true,
        ContextText = contextText,
    };
}
