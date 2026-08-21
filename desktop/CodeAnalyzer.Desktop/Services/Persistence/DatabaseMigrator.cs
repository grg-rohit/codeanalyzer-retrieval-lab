using System.Collections.Generic;
using Microsoft.Data.Sqlite;

namespace CodeAnalyzer.Desktop.Services.Persistence;

/// <summary>
/// Lightweight versioned migrations using SQLite's built-in
/// <c>PRAGMA user_version</c> counter — no external migration framework
/// needed for a single-file embedded database. Each entry runs exactly
/// once, in order; add new entries for future phases rather than editing
/// old ones.
/// </summary>
public static class DatabaseMigrator
{
    private static readonly IReadOnlyList<string> Migrations =
    [
        // v1 (Phase 2) — repository identity, index/snapshot history, settings.
        """
        CREATE TABLE repositories (
            id TEXT PRIMARY KEY,
            repo_path TEXT NOT NULL UNIQUE,
            name TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_opened_at TEXT
        );

        CREATE TABLE repository_snapshots (
            id TEXT PRIMARY KEY,
            repository_id TEXT NOT NULL,

            git_commit TEXT,
            content_fingerprint TEXT NOT NULL,

            graph_json_path TEXT,
            graph_html_path TEXT,
            graph_report_path TEXT,

            indexed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY(repository_id)
                REFERENCES repositories(id)
                ON DELETE CASCADE
        );

        CREATE INDEX idx_repository_snapshots_repository_id
            ON repository_snapshots(repository_id);

        CREATE TABLE app_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        """,
    ];

    public static void Migrate(SqliteConnection connection)
    {
        var currentVersion = GetUserVersion(connection);

        for (var i = currentVersion; i < Migrations.Count; i++)
        {
            using var transaction = connection.BeginTransaction();

            using (var command = connection.CreateCommand())
            {
                command.Transaction = transaction;
                command.CommandText = Migrations[i];
                command.ExecuteNonQuery();
            }

            SetUserVersion(connection, transaction, i + 1);
            transaction.Commit();
        }
    }

    private static int GetUserVersion(SqliteConnection connection)
    {
        using var command = connection.CreateCommand();
        command.CommandText = "PRAGMA user_version;";
        return (int)(long)command.ExecuteScalar()!;
    }

    private static void SetUserVersion(SqliteConnection connection, SqliteTransaction transaction, int version)
    {
        using var command = connection.CreateCommand();
        command.Transaction = transaction;
        // PRAGMA doesn't support parameter binding; the value is our own
        // int loop counter, never user input, so direct interpolation is safe.
        command.CommandText = $"PRAGMA user_version = {version};";
        command.ExecuteNonQuery();
    }
}
