using System;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;
using CodeAnalyzer.Desktop.Services.Persistence;
using Microsoft.Data.Sqlite;

namespace CodeAnalyzer.Desktop.Services.Repositories;

public sealed class SqliteRepositoryRepository : IRepositoryRepository
{
    public Task<RepositoryRecord> FindOrCreateAsync(string repoPath)
    {
        using var connection = SqliteConnectionFactory.Open();
        using var transaction = connection.BeginTransaction();

        var existing = TryGetByPath(connection, transaction, repoPath);
        var now = DateTimeOffset.UtcNow;

        RepositoryRecord result;
        if (existing is not null)
        {
            UpdateLastOpenedAt(connection, transaction, existing.Id, now);
            result = new RepositoryRecord
            {
                Id = existing.Id,
                RepoPath = existing.RepoPath,
                Name = existing.Name,
                CreatedAt = existing.CreatedAt,
                LastOpenedAt = now,
            };
        }
        else
        {
            var id = Guid.NewGuid().ToString("n");
            var name = System.IO.Path.GetFileName(repoPath.TrimEnd(
                System.IO.Path.DirectorySeparatorChar, System.IO.Path.AltDirectorySeparatorChar));

            Insert(connection, transaction, id, repoPath, name, now);

            result = new RepositoryRecord
            {
                Id = id,
                RepoPath = repoPath,
                Name = name,
                CreatedAt = now,
                LastOpenedAt = now,
            };
        }

        transaction.Commit();
        return Task.FromResult(result);
    }

    private static RepositoryRecord? TryGetByPath(SqliteConnection connection, SqliteTransaction transaction, string repoPath)
    {
        using var command = connection.CreateCommand();
        command.Transaction = transaction;
        command.CommandText = """
            SELECT id, repo_path, name, created_at, last_opened_at
            FROM repositories
            WHERE repo_path = $repoPath;
            """;
        command.Parameters.AddWithValue("$repoPath", repoPath);

        using var reader = command.ExecuteReader();
        if (!reader.Read())
            return null;

        return new RepositoryRecord
        {
            Id = reader.GetString(0),
            RepoPath = reader.GetString(1),
            Name = reader.IsDBNull(2) ? null : reader.GetString(2),
            CreatedAt = DateTimeOffset.Parse(reader.GetString(3)),
            LastOpenedAt = reader.IsDBNull(4) ? null : DateTimeOffset.Parse(reader.GetString(4)),
        };
    }

    private static void Insert(
        SqliteConnection connection, SqliteTransaction transaction,
        string id, string repoPath, string? name, DateTimeOffset now)
    {
        using var command = connection.CreateCommand();
        command.Transaction = transaction;
        command.CommandText = """
            INSERT INTO repositories (id, repo_path, name, created_at, last_opened_at)
            VALUES ($id, $repoPath, $name, $createdAt, $lastOpenedAt);
            """;
        command.Parameters.AddWithValue("$id", id);
        command.Parameters.AddWithValue("$repoPath", repoPath);
        command.Parameters.AddWithValue("$name", (object?)name ?? DBNull.Value);
        command.Parameters.AddWithValue("$createdAt", now.ToString("O"));
        command.Parameters.AddWithValue("$lastOpenedAt", now.ToString("O"));
        command.ExecuteNonQuery();
    }

    private static void UpdateLastOpenedAt(
        SqliteConnection connection, SqliteTransaction transaction, string id, DateTimeOffset now)
    {
        using var command = connection.CreateCommand();
        command.Transaction = transaction;
        command.CommandText = "UPDATE repositories SET last_opened_at = $lastOpenedAt WHERE id = $id;";
        command.Parameters.AddWithValue("$lastOpenedAt", now.ToString("O"));
        command.Parameters.AddWithValue("$id", id);
        command.ExecuteNonQuery();
    }
}
