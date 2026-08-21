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

        // v2 (Phase 4) — record what database input (if any) contributed to
        // a snapshot, human-readably, rather than leaving it opaque inside
        // content_fingerprint's hash. Never a credential: see
        // ContentFingerprint's databaseDescriptor doc comment — this is the
        // same non-secret "postgres:host/db" / "sqlfile:name.sql" / "none"
        // string, never the DSN itself.
        """
        ALTER TABLE repository_snapshots ADD COLUMN database_descriptor TEXT NOT NULL DEFAULT 'none';
        """,

        // v3 (Phase 7) — persistent chat. Sessions belong to the stable
        // repository, not one snapshot; individual messages may record
        // which snapshot supplied their context (nullable — Phase 8 wires
        // that up, not this one).
        """
        CREATE TABLE chat_sessions (
            id TEXT PRIMARY KEY,
            repository_id TEXT NOT NULL,
            title TEXT NOT NULL,

            archived_at TEXT,

            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY(repository_id)
                REFERENCES repositories(id)
                ON DELETE CASCADE
        );

        CREATE INDEX idx_chat_sessions_repository_id ON chat_sessions(repository_id);

        CREATE TABLE chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            session_id TEXT NOT NULL,
            snapshot_id TEXT,

            role TEXT NOT NULL
                CHECK(role IN ('user', 'assistant', 'system')),

            content TEXT NOT NULL,
            retrieved_context_json TEXT,

            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY(session_id)
                REFERENCES chat_sessions(id)
                ON DELETE CASCADE,

            FOREIGN KEY(snapshot_id)
                REFERENCES repository_snapshots(id)
        );

        CREATE INDEX idx_chat_messages_session_id ON chat_messages(session_id);
        """,

        // v4 (Phase 9) — lexical retrieval over raw source file content.
        // Verified necessary: `graphify query` only ever returns Graphify's
        // own extracted nodes (types/methods/imports) — it has no node at
        // all for a string literal or error-message text, so a question
        // phrased around behavior described only in a comment or a literal
        // ("stop a bad API key from being accepted") can have zero matching
        // start nodes even though the exact answer sits in one line of one
        // file. FTS5's own BM25 ranking (ORDER BY rank) needs no separate
        // rank column. One row per source file (not per line) — SQLite FTS5
        // is virtual-table-only, so no FOREIGN KEY here; rows are deleted
        // and re-inserted per snapshot_id in SqliteSourceTextIndexRepository
        // instead.
        """
        CREATE VIRTUAL TABLE source_text_index USING fts5(
            content,
            file_path UNINDEXED,
            snapshot_id UNINDEXED
        );
        """,

        // v5 — version-resilient LLM/dependency layer. Each hosted or local
        // provider remembers its own model/endpoint choice independently
        // (switching providers in Settings no longer forgets the others');
        // dependency check results are cached so the setup wizard can show
        // last-known status instantly instead of blank while a live
        // re-check runs.
        """
        CREATE TABLE llm_configuration (
            provider TEXT PRIMARY KEY,
            model_name TEXT,
            endpoint TEXT,
            last_verified_at TEXT
        );

        CREATE TABLE app_dependencies (
            dependency_name TEXT PRIMARY KEY,
            version TEXT,
            path TEXT,
            status TEXT NOT NULL,
            last_checked_at TEXT NOT NULL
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
