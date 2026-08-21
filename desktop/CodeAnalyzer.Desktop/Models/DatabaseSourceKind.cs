namespace CodeAnalyzer.Desktop.Models;

/// <summary>
/// The optional database input attached to a repository build. Database
/// support is an additional graph input, not a separate analysis mode —
/// Graphify's `extract` always operates on a repository folder; a database
/// (schema file or live connection) is something extra layered onto that,
/// never a replacement for it.
/// </summary>
public enum DatabaseSourceKind
{
    None,
    SqlSchemaFile,
    PostgresConnection,
}
