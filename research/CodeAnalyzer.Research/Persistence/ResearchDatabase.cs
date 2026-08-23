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
/// needs one shape for a research tool with this scope.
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
        using var command = connection.CreateCommand();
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

            CREATE INDEX IF NOT EXISTS idx_research_questions_experiment_id
                ON research_questions(experiment_id);

            CREATE TABLE IF NOT EXISTS retrieval_results (
                id TEXT PRIMARY KEY,
                question_id TEXT NOT NULL,
                method TEXT NOT NULL
                    CHECK(method IN ('Graph', 'Vector')),

                retrieved_items_json TEXT NOT NULL,
                context_tokens INTEGER NOT NULL,
                latency_ms INTEGER NOT NULL,

                FOREIGN KEY(question_id)
                    REFERENCES research_questions(id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_retrieval_results_question_id
                ON retrieval_results(question_id);

            CREATE TABLE IF NOT EXISTS llm_answers (
                id TEXT PRIMARY KEY,
                question_id TEXT NOT NULL,
                method TEXT NOT NULL
                    CHECK(method IN ('Graph', 'Vector')),

                answer_text TEXT NOT NULL,
                score INTEGER
                    CHECK(score IS NULL OR score BETWEEN 0 AND 3),

                FOREIGN KEY(question_id)
                    REFERENCES research_questions(id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_llm_answers_question_id
                ON llm_answers(question_id);
            """;
        command.ExecuteNonQuery();
    }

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
