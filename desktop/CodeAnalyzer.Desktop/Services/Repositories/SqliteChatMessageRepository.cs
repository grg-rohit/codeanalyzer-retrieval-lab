using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;
using CodeAnalyzer.Desktop.Services.Persistence;

namespace CodeAnalyzer.Desktop.Services.Repositories;

public sealed class SqliteChatMessageRepository : IChatMessageRepository
{
    public Task<ChatMessageRecord> AddAsync(
        string sessionId, string role, string content, string? snapshotId = null, string? retrievedContextJson = null)
    {
        var now = DateTimeOffset.UtcNow;

        using var connection = SqliteConnectionFactory.Open();
        using var transaction = connection.BeginTransaction();

        long messageId;
        using (var command = connection.CreateCommand())
        {
            command.Transaction = transaction;
            command.CommandText = """
                INSERT INTO chat_messages (session_id, snapshot_id, role, content, retrieved_context_json, created_at)
                VALUES ($sessionId, $snapshotId, $role, $content, $retrievedContextJson, $now);
                """;
            command.Parameters.AddWithValue("$sessionId", sessionId);
            command.Parameters.AddWithValue("$snapshotId", (object?)snapshotId ?? DBNull.Value);
            command.Parameters.AddWithValue("$role", role);
            command.Parameters.AddWithValue("$content", content);
            command.Parameters.AddWithValue("$retrievedContextJson", (object?)retrievedContextJson ?? DBNull.Value);
            command.Parameters.AddWithValue("$now", now.ToString("O"));
            command.ExecuteNonQuery();
        }

        using (var idCommand = connection.CreateCommand())
        {
            idCommand.Transaction = transaction;
            idCommand.CommandText = "SELECT last_insert_rowid();";
            messageId = (long)idCommand.ExecuteScalar()!;
        }

        // Keep the session's updated_at current so "most recently active"
        // ordering (GetActiveForRepositoryAsync) reflects real usage.
        using (var touch = connection.CreateCommand())
        {
            touch.Transaction = transaction;
            touch.CommandText = "UPDATE chat_sessions SET updated_at = $now WHERE id = $sessionId;";
            touch.Parameters.AddWithValue("$now", now.ToString("O"));
            touch.Parameters.AddWithValue("$sessionId", sessionId);
            touch.ExecuteNonQuery();
        }

        transaction.Commit();

        return Task.FromResult(new ChatMessageRecord
        {
            Id = messageId,
            SessionId = sessionId,
            SnapshotId = snapshotId,
            Role = role,
            Content = content,
            RetrievedContextJson = retrievedContextJson,
            CreatedAt = now,
        });
    }

    public Task<IReadOnlyList<ChatMessageRecord>> GetForSessionAsync(string sessionId)
    {
        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            SELECT id, session_id, snapshot_id, role, content, retrieved_context_json, created_at
            FROM chat_messages
            WHERE session_id = $sessionId
            ORDER BY created_at ASC, id ASC;
            """;
        command.Parameters.AddWithValue("$sessionId", sessionId);

        var results = new List<ChatMessageRecord>();
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            results.Add(new ChatMessageRecord
            {
                Id = reader.GetInt64(0),
                SessionId = reader.GetString(1),
                SnapshotId = reader.IsDBNull(2) ? null : reader.GetString(2),
                Role = reader.GetString(3),
                Content = reader.GetString(4),
                RetrievedContextJson = reader.IsDBNull(5) ? null : reader.GetString(5),
                CreatedAt = DateTimeOffset.Parse(reader.GetString(6)),
            });
        }

        return Task.FromResult<IReadOnlyList<ChatMessageRecord>>(results);
    }
}
