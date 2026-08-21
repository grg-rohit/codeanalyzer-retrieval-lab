namespace CodeAnalyzer.Desktop.Models;

/// <summary>
/// Outcome of a Graphify build — a result type rather than exceptions for
/// the expected failure modes (not installed, extraction failed, artifacts
/// missing), per architecture.md's "Error model": failures should surface
/// as application-level errors, not raw process exceptions.
/// </summary>
public sealed class GraphBuildResult
{
    public required bool Success { get; init; }

    public string? ErrorCode { get; init; }

    public string? ErrorMessage { get; init; }

    /// <summary>Paths inside the CodeAnalyzer-managed cache, not the original graphify-out/.</summary>
    public string? GraphJsonPath { get; init; }

    public string? GraphHtmlPath { get; init; }

    public string? GraphReportPath { get; init; }

    public static GraphBuildResult Failure(string errorCode, string message) => new()
    {
        Success = false,
        ErrorCode = errorCode,
        ErrorMessage = message,
    };

    public static GraphBuildResult Ok(string graphJsonPath, string graphHtmlPath, string graphReportPath) => new()
    {
        Success = true,
        GraphJsonPath = graphJsonPath,
        GraphHtmlPath = graphHtmlPath,
        GraphReportPath = graphReportPath,
    };
}
