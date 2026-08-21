using System;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;
using CodeAnalyzer.Desktop.Services.Persistence;

namespace CodeAnalyzer.Desktop.Services.Repositories;

public sealed class SqliteSnapshotRepository : ISnapshotRepository
{
    public Task<RepositorySnapshot> CreateAsync(
        string repositoryId,
        string? gitCommit,
        string contentFingerprint,
        string databaseDescriptor,
        string graphJsonPath,
        string graphHtmlPath,
        string? graphReportPath)
    {
        var id = Guid.NewGuid().ToString("n");
        var now = DateTimeOffset.UtcNow;

        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            INSERT INTO repository_snapshots
                (id, repository_id, git_commit, content_fingerprint, database_descriptor,
                 graph_json_path, graph_html_path, graph_report_path, indexed_at)
            VALUES
                ($id, $repositoryId, $gitCommit, $contentFingerprint, $databaseDescriptor,
                 $graphJsonPath, $graphHtmlPath, $graphReportPath, $indexedAt);
            """;
        command.Parameters.AddWithValue("$id", id);
        command.Parameters.AddWithValue("$repositoryId", repositoryId);
        command.Parameters.AddWithValue("$gitCommit", (object?)gitCommit ?? DBNull.Value);
        command.Parameters.AddWithValue("$contentFingerprint", contentFingerprint);
        command.Parameters.AddWithValue("$databaseDescriptor", databaseDescriptor);
        command.Parameters.AddWithValue("$graphJsonPath", graphJsonPath);
        command.Parameters.AddWithValue("$graphHtmlPath", graphHtmlPath);
        command.Parameters.AddWithValue("$graphReportPath", (object?)graphReportPath ?? DBNull.Value);
        command.Parameters.AddWithValue("$indexedAt", now.ToString("O"));
        command.ExecuteNonQuery();

        return Task.FromResult(new RepositorySnapshot
        {
            Id = id,
            RepositoryId = repositoryId,
            GitCommit = gitCommit,
            ContentFingerprint = contentFingerprint,
            DatabaseDescriptor = databaseDescriptor,
            GraphJsonPath = graphJsonPath,
            GraphHtmlPath = graphHtmlPath,
            GraphReportPath = graphReportPath,
            IndexedAt = now,
        });
    }

    public Task<RepositorySnapshot?> GetLatestAsync(string repositoryId)
    {
        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            SELECT id, repository_id, git_commit, content_fingerprint, database_descriptor,
                   graph_json_path, graph_html_path, graph_report_path, indexed_at
            FROM repository_snapshots
            WHERE repository_id = $repositoryId
            ORDER BY indexed_at DESC
            LIMIT 1;
            """;
        command.Parameters.AddWithValue("$repositoryId", repositoryId);

        using var reader = command.ExecuteReader();
        if (!reader.Read())
            return Task.FromResult<RepositorySnapshot?>(null);

        return Task.FromResult<RepositorySnapshot?>(new RepositorySnapshot
        {
            Id = reader.GetString(0),
            RepositoryId = reader.GetString(1),
            GitCommit = reader.IsDBNull(2) ? null : reader.GetString(2),
            ContentFingerprint = reader.GetString(3),
            DatabaseDescriptor = reader.GetString(4),
            GraphJsonPath = reader.IsDBNull(5) ? null : reader.GetString(5),
            GraphHtmlPath = reader.IsDBNull(6) ? null : reader.GetString(6),
            GraphReportPath = reader.IsDBNull(7) ? null : reader.GetString(7),
            IndexedAt = DateTimeOffset.Parse(reader.GetString(8)),
        });
    }
}
