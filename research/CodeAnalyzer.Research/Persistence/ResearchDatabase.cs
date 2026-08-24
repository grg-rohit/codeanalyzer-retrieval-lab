using System;
using System.IO;
using Microsoft.Data.Sqlite;

namespace CodeAnalyzer.Research.Persistence;

/// <summary>
/// A completely separate SQLite file from the product app's
/// codeanalyzer.db — full isolation, per the spec's "keep product and
/// research separate." This also matters in practice: research is
/// developed on its own git branch, switched to and from the product
/// branch repeatedly; a shared, version-tracked schema would risk
/// migration-number conflicts across branches the moment they diverge.
/// A separate file sidesteps that entirely — app-data lives outside git,
/// so it's unaffected by which branch is checked out, and research's
/// tables can never appear in (or conflict with) the product's own
/// migration history.
///
/// Uses simple `CREATE TABLE IF NOT EXISTS` rather than the product's
/// versioned PRAGMA user_version migration list — this schema only ever
/// needs one shape for a research tool with this scope. The one exception
/// is <see cref="RelaxMethodCheckConstraintIfNeeded"/>: adding the
/// "Direct" retrieval method required loosening `retrieval_results`/
/// `llm_answers`'s original `CHECK(method IN ('Graph', 'Vector'))` on an
/// already-shipped schema, so a real one-time migration was unavoidable —
/// `CREATE TABLE IF NOT EXISTS` alone would leave an existing database's
/// old constraint in place and reject every "Direct" row at insert time.
/// </summary>
public static class ResearchDatabase
{
    public static string DatabasePath { get; } = ResolvePath();

    public static SqliteConnection Open()
    {
        Directory.CreateDirectory(Path.GetDirectoryName(DatabasePath)!);

        var connection = new SqliteConnection($"Data Source={DatabasePath}");
        connection.Open();

        using (var pragma = connection.CreateCommand())
        {
            pragma.CommandText = "PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON;";
            pragma.ExecuteNonQuery();
        }

        Migrate(connection);
        return connection;
    }

    private static void Migrate(SqliteConnection connection)
    {
        using (var command = connection.CreateCommand())
        {
            command.CommandText = """
                CREATE TABLE IF NOT EXISTS research_experiments (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    repository TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS research_questions (
                    id TEXT PRIMARY KEY,
                    experiment_id TEXT NOT NULL,
                    question TEXT NOT NULL,
                    expected_context TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                    FOREIGN KEY(experiment_id)
                        REFERENCES research_experiments(id)
                        ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS retrieval_results (
                    id TEXT PRIMARY KEY,
                    question_id TEXT NOT NULL,
                    method TEXT NOT NULL,

                    retrieved_items_json TEXT NOT NULL,
                    context_tokens INTEGER NOT NULL,
                    latency_ms INTEGER NOT NULL,

                    FOREIGN KEY(question_id)
                        REFERENCES research_questions(id)
                        ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS llm_answers (
                    id TEXT PRIMARY KEY,
                    question_id TEXT NOT NULL,
                    method TEXT NOT NULL,

                    answer_text TEXT NOT NULL,
                    score INTEGER
                        CHECK(score IS NULL OR score BETWEEN 0 AND 3),

                    FOREIGN KEY(question_id)
                        REFERENCES research_questions(id)
                        ON DELETE CASCADE
                );
                """;
            command.ExecuteNonQuery();
        }

        RelaxMethodCheckConstraintIfNeeded(connection, "retrieval_results");
        RelaxMethodCheckConstraintIfNeeded(connection, "llm_answers");

        using (var indexes = connection.CreateCommand())
        {
            // Run last, unconditionally — covers both a fresh database and
            // one that just went through the rebuild below (rebuilding a
            // table drops any index that belonged to it).
            indexes.CommandText = """
                CREATE INDEX IF NOT EXISTS idx_research_questions_experiment_id ON research_questions(experiment_id);
                CREATE INDEX IF NOT EXISTS idx_retrieval_results_question_id ON retrieval_results(question_id);
                CREATE INDEX IF NOT EXISTS idx_llm_answers_question_id ON llm_answers(question_id);
                """;
            indexes.ExecuteNonQuery();
        }
    }

    /// <summary>
    /// A database created before "Direct" existed still has the original
    /// `CHECK(method IN ('Graph', 'Vector'))` baked into its stored table
    /// definition — `CREATE TABLE IF NOT EXISTS` is a no-op against an
    /// already-existing table, so the new schema text above never reaches
    /// it on its own. Detects the old constraint via `sqlite_master` and,
    /// only if found, performs SQLite's standard rebuild-and-copy
    /// migration (there is no `ALTER TABLE ... DROP CONSTRAINT`). Every
    /// existing row — including real user data, not just this branch's own
    /// test rows — is preserved by the copy.
    /// </summary>
    private static void RelaxMethodCheckConstraintIfNeeded(SqliteConnection connection, string tableName)
    {
        string? existingSql;
        using (var check = connection.CreateCommand())
        {
            check.CommandText = "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = $name;";
            check.Parameters.AddWithValue("$name", tableName);
            existingSql = check.ExecuteScalar() as string;
        }

        if (existingSql is null || !existingSql.Contains("CHECK(method IN ('Graph', 'Vector'))", StringComparison.Ordinal))
            return;

        using var transaction = connection.BeginTransaction();

        using (var rename = connection.CreateCommand())
        {
            rename.Transaction = transaction;
            rename.CommandText = $"ALTER TABLE {tableName} RENAME TO {tableName}_pre_direct;";
            rename.ExecuteNonQuery();
        }

        using (var create = connection.CreateCommand())
        {
            create.Transaction = transaction;
            create.CommandText = tableName == "retrieval_results" ? RetrievalResultsTableSql : LlmAnswersTableSql;
            create.ExecuteNonQuery();
        }

        using (var copy = connection.CreateCommand())
        {
            copy.Transaction = transaction;
            copy.CommandText = $"INSERT INTO {tableName} SELECT * FROM {tableName}_pre_direct;";
            copy.ExecuteNonQuery();
        }

        using (var drop = connection.CreateCommand())
        {
            drop.Transaction = transaction;
            drop.CommandText = $"DROP TABLE {tableName}_pre_direct;";
            drop.ExecuteNonQuery();
        }

        transaction.Commit();
    }

    private const string RetrievalResultsTableSql = """
        CREATE TABLE retrieval_results (
            id TEXT PRIMARY KEY,
            question_id TEXT NOT NULL,
            method TEXT NOT NULL,
            retrieved_items_json TEXT NOT NULL,
            context_tokens INTEGER NOT NULL,
            latency_ms INTEGER NOT NULL,
            FOREIGN KEY(question_id) REFERENCES research_questions(id) ON DELETE CASCADE
        );
        """;

    private const string LlmAnswersTableSql = """
        CREATE TABLE llm_answers (
            id TEXT PRIMARY KEY,
            question_id TEXT NOT NULL,
            method TEXT NOT NULL,
            answer_text TEXT NOT NULL,
            score INTEGER CHECK(score IS NULL OR score BETWEEN 0 AND 3),
            FOREIGN KEY(question_id) REFERENCES research_questions(id) ON DELETE CASCADE
        );
        """;

    private static string ResolvePath()
    {
        // Mirrors the product's AppDataPaths per-OS logic, but its own
        // filename — sibling to, never inside, codeanalyzer.db.
        if (OperatingSystem.IsWindows())
        {
            var localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            return Path.Combine(localAppData, "CodeAnalyzer", "research.db");
        }

        if (OperatingSystem.IsMacOS())
        {
            var home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            return Path.Combine(home, "Library", "Application Support", "CodeAnalyzer", "research.db");
        }

        var xdgDataHome = Environment.GetEnvironmentVariable("XDG_DATA_HOME");
        if (!string.IsNullOrEmpty(xdgDataHome))
            return Path.Combine(xdgDataHome, "CodeAnalyzer", "research.db");

        var homeDir = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        return Path.Combine(homeDir, ".local", "share", "CodeAnalyzer", "research.db");
    }
}
