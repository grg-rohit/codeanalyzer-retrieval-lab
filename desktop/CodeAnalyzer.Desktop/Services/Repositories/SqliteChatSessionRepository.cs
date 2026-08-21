using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;
using CodeAnalyzer.Desktop.Services.Persistence;

namespace CodeAnalyzer.Desktop.Services.Repositories;

public sealed class SqliteChatSessionRepository : IChatSessionRepository
{
    public Task<ChatSession> CreateAsync(string repositoryId, string title)
    {
        var id = Guid.NewGuid().ToString("n");
        var now = DateTimeOffset.UtcNow;

        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            INSERT INTO chat_sessions (id, repository_id, title, created_at, updated_at)
            VALUES ($id, $repositoryId, $title, $now, $now);
            """;
        command.Parameters.AddWithValue("$id", id);
        command.Parameters.AddWithValue("$repositoryId", repositoryId);
        command.Parameters.AddWithValue("$title", title);
        command.Parameters.AddWithValue("$now", now.ToString("O"));
        command.ExecuteNonQuery();

        return Task.FromResult(new ChatSession
        {
            Id = id,
            RepositoryId = repositoryId,
            Title = title,
            ArchivedAt = null,
            CreatedAt = now,
            UpdatedAt = now,
        });
    }

    public Task<IReadOnlyList<ChatSession>> GetActiveForRepositoryAsync(string repositoryId)
    {
        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            SELECT id, repository_id, title, archived_at, created_at, updated_at
            FROM chat_sessions
            WHERE repository_id = $repositoryId AND archived_at IS NULL
            ORDER BY updated_at DESC;
            """;
        command.Parameters.AddWithValue("$repositoryId", repositoryId);

        var results = new List<ChatSession>();
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            results.Add(new ChatSession
            {
                Id = reader.GetString(0),
                RepositoryId = reader.GetString(1),
                Title = reader.GetString(2),
                ArchivedAt = reader.IsDBNull(3) ? null : DateTimeOffset.Parse(reader.GetString(3)),
                CreatedAt = DateTimeOffset.Parse(reader.GetString(4)),
                UpdatedAt = DateTimeOffset.Parse(reader.GetString(5)),
            });
        }

        return Task.FromResult<IReadOnlyList<ChatSession>>(results);
    }

    public Task RenameAsync(string sessionId, string newTitle)
    {
        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = "UPDATE chat_sessions SET title = $title, updated_at = $now WHERE id = $id;";
        command.Parameters.AddWithValue("$title", newTitle);
        command.Parameters.AddWithValue("$now", DateTimeOffset.UtcNow.ToString("O"));
        command.Parameters.AddWithValue("$id", sessionId);
        command.ExecuteNonQuery();
        return Task.CompletedTask;
    }

    public Task ArchiveAsync(string sessionId)
    {
        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = "UPDATE chat_sessions SET archived_at = $now WHERE id = $id;";
        command.Parameters.AddWithValue("$now", DateTimeOffset.UtcNow.ToString("O"));
        command.Parameters.AddWithValue("$id", sessionId);
        command.ExecuteNonQuery();
        return Task.CompletedTask;
    }

    public Task DeleteImmediatelyAsync(string sessionId)
    {
        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = "DELETE FROM chat_sessions WHERE id = $id;";
        command.Parameters.AddWithValue("$id", sessionId);
        command.ExecuteNonQuery();
        return Task.CompletedTask;
    }

    public Task<int> PurgeExpiredArchivedAsync()
    {
        var cutoff = DateTimeOffset.UtcNow.AddDays(-30);

        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            DELETE FROM chat_sessions
            WHERE archived_at IS NOT NULL AND archived_at < $cutoff;
            """;
        command.Parameters.AddWithValue("$cutoff", cutoff.ToString("O"));
        var purged = command.ExecuteNonQuery();
        return Task.FromResult(purged);
    }
}
