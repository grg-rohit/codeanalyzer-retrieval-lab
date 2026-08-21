namespace CodeAnalyzer.Desktop.Services.Graphify;

/// <summary>
/// Matches the subset of architecture.md's "Error model" that applies to
/// the Graphify integration layer.
/// </summary>
public static class GraphifyErrorCodes
{
    public const string GraphifyNotInstalled = "GraphifyNotInstalled";
    public const string RepositoryUnavailable = "RepositoryUnavailable";
    public const string GraphBuildFailed = "GraphBuildFailed";
    public const string GraphArtifactMissing = "GraphArtifactMissing";
    public const string GraphQueryFailed = "GraphQueryFailed";
}
