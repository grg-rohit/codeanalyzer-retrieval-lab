using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using CodeAnalyzer.Research.Evaluation;
using Microsoft.Data.Sqlite;

namespace CodeAnalyzer.Research.Persistence;

public sealed record ChatSessionSummary(string Id, string Name, DateTimeOffset CreatedAt);

public sealed record SavedAnswer(
    string Method, IReadOnlyList<string> Sources, int ContextTokens, long LatencyMs, string Answer,
    double FilePrecision, double FileRecall, double SymbolRecall, string? VectorBackend, int? Score);

public sealed record SavedTurn(string QuestionId, string Question, SavedAnswer Graph, SavedAnswer Vector);

/// <summary>Real, computed-from-research.db comparison numbers for one method ("Graph" or "Vector") — powers the Stats panel, never hardcoded/placeholder text.</summary>
public sealed record AggregateMethodStats(
    string Method, int TurnCount, double AvgLatencyMs, double AvgContextTokens,
    double AvgFilePrecision, double AvgFileRecall, double AvgSymbolRecall, double? AvgScore);

/// <summary>
/// Chat-session persistence for the research tool, built on the same
/// research_experiments/research_questions/retrieval_results/llm_answers
/// tables the original design's batch "experiment" concept used — here, a
/// chat session IS a research_experiments row, and every question in it
/// (whether typed by hand or auto-sent from a loaded benchmark file) is one
/// research_questions row with two retrieval_results/llm_answers rows
/// (Graph, Vector) attached. Every turn is persisted immediately when its
/// answers finish, matching the product app's own "each message saves as
/// it happens" behavior — scores can be attached afterward via UpdateScore.
/// </summary>
public sealed class ResearchChatRepository
{
    public string CreateSession(string repositoryPath, string name)
    {
        using var connection = ResearchDatabase.Open();
        using var command = connection.CreateCommand();
        var id = Guid.NewGuid().ToString("n");
        command.CommandText = "INSERT INTO research_experiments (id, name, repository) VALUES ($id, $name, $repository);";
        command.Parameters.AddWithValue("$id", id);
        command.Parameters.AddWithValue("$name", name);
        command.Parameters.AddWithValue("$repository", repositoryPath);
        command.ExecuteNonQuery();
        return id;
    }

    public List<ChatSessionSummary> GetSessionsForRepository(string repositoryPath)
    {
        using var connection = ResearchDatabase.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            SELECT id, name, created_at FROM research_experiments
            WHERE repository = $repository
            ORDER BY created_at DESC;
            """;
        command.Parameters.AddWithValue("$repository", repositoryPath);

        var results = new List<ChatSessionSummary>();
        using var reader = command.ExecuteReader();
        while (reader.Read())
            results.Add(new ChatSessionSummary(reader.GetString(0), reader.GetString(1), DateTimeOffset.Parse(reader.GetString(2))));
        return results;
    }

    public void RenameSession(string sessionId, string name)
    {
        using var connection = ResearchDatabase.Open();
        using var command = connection.CreateCommand();
        command.CommandText = "UPDATE research_experiments SET name = $name WHERE id = $id;";
        command.Parameters.AddWithValue("$name", name);
        command.Parameters.AddWithValue("$id", sessionId);
        command.ExecuteNonQuery();
    }

    public void DeleteSession(string sessionId)
    {
        using var connection = ResearchDatabase.Open();
        using var command = connection.CreateCommand();
        command.CommandText = "DELETE FROM research_experiments WHERE id = $id;";
        command.Parameters.AddWithValue("$id", sessionId);
        command.ExecuteNonQuery();
    }

    /// <summary>Persists one chat turn (a question plus its Graph and Vector answers) immediately. Returns the new question's id, used later for UpdateScore.</summary>
    public string AddTurn(string sessionId, string question, string? expectedContextJson, ExperimentResult graph, ExperimentResult vector)
    {
        using var connection = ResearchDatabase.Open();
        using var transaction = connection.BeginTransaction();

        var questionId = Guid.NewGuid().ToString("n");
        using (var command = connection.CreateCommand())
        {
            command.Transaction = transaction;
            command.CommandText = """
                INSERT INTO research_questions (id, experiment_id, question, expected_context)
                VALUES ($id, $experimentId, $question, $expectedContext);
                """;
            command.Parameters.AddWithValue("$id", questionId);
            command.Parameters.AddWithValue("$experimentId", sessionId);
            command.Parameters.AddWithValue("$question", question);
            command.Parameters.AddWithValue("$expectedContext", (object?)expectedContextJson ?? DBNull.Value);
            command.ExecuteNonQuery();
        }

        InsertAnswer(connection, transaction, questionId, graph);
        InsertAnswer(connection, transaction, questionId, vector);

        transaction.Commit();
        return questionId;
    }

    /// <summary>Loads a session's full turn history, oldest first — used when switching sessions, same as reopening a chat in the product app.</summary>
    public List<SavedTurn> GetTurnsForSession(string sessionId)
    {
        using var connection = ResearchDatabase.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            SELECT q.id, q.question, r.method, r.retrieved_items_json, r.context_tokens, r.latency_ms, a.answer_text, a.score
            FROM research_questions q
            JOIN retrieval_results r ON r.question_id = q.id
            JOIN llm_answers a ON a.question_id = q.id AND a.method = r.method
            WHERE q.experiment_id = $sessionId
            ORDER BY q.created_at ASC, q.id ASC;
            """;
        command.Parameters.AddWithValue("$sessionId", sessionId);

        var byQuestion = new Dictionary<string, (string Question, SavedAnswer? Graph, SavedAnswer? Vector)>();
        var order = new List<string>();

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            var questionId = reader.GetString(0);
            var question = reader.GetString(1);
            var method = reader.GetString(2);
            var answer = ParseAnswer(method, reader.GetString(3), reader.GetInt32(4), reader.GetInt64(5),
                reader.GetString(6), reader.IsDBNull(7) ? null : reader.GetInt32(7));

            if (!byQuestion.TryGetValue(questionId, out var entry))
            {
                entry = (question, null, null);
                order.Add(questionId);
            }

            byQuestion[questionId] = method == "Graph" ? (entry.Question, answer, entry.Vector) : (entry.Question, entry.Graph, answer);
        }

        var turns = new List<SavedTurn>();
        foreach (var questionId in order)
        {
            var (question, graph, vector) = byQuestion[questionId];
            if (graph is not null && vector is not null)
                turns.Add(new SavedTurn(questionId, question, graph, vector));
        }
        return turns;
    }

    private static SavedAnswer ParseAnswer(
        string method, string retrievedItemsJson, int contextTokens, long latencyMs, string answerText, int? score)
    {
        using var document = JsonDocument.Parse(retrievedItemsJson);
        var root = document.RootElement;

        var sources = root.TryGetProperty("sources", out var sourcesProp)
            ? sourcesProp.EnumerateArray().Select(e => e.GetString() ?? string.Empty).ToList()
            : new List<string>();

        var vectorBackend = root.TryGetProperty("vectorBackend", out var backendProp) && backendProp.ValueKind == JsonValueKind.String
            ? backendProp.GetString()
            : null;

        double ReadDouble(string name) =>
            root.TryGetProperty(name, out var prop) && prop.ValueKind == JsonValueKind.Number ? prop.GetDouble() : double.NaN;

        return new SavedAnswer(
            method, sources, contextTokens, latencyMs, answerText,
            ReadDouble("filePrecision"), ReadDouble("fileRecall"), ReadDouble("symbolRecall"), vectorBackend, score);
    }

    /// <summary>Averages latency/tokens/precision/recall/score per method across every turn in one session.</summary>
    public List<AggregateMethodStats> GetAggregateStatsForSession(string sessionId) =>
        ComputeAggregateStats("WHERE q.experiment_id = $scope", sessionId);

    /// <summary>Same as <see cref="GetAggregateStatsForSession"/> but across every session ever run against this repository.</summary>
    public List<AggregateMethodStats> GetAggregateStatsForRepository(string repositoryPath) =>
        ComputeAggregateStats(
            "JOIN research_experiments e ON e.id = q.experiment_id WHERE e.repository = $scope", repositoryPath);

    private static List<AggregateMethodStats> ComputeAggregateStats(string whereClause, string scopeParameter)
    {
        using var connection = ResearchDatabase.Open();
        using var command = connection.CreateCommand();
        command.CommandText = $"""
            SELECT r.method, r.retrieved_items_json, r.context_tokens, r.latency_ms, a.score
            FROM retrieval_results r
            JOIN research_questions q ON q.id = r.question_id
            JOIN llm_answers a ON a.question_id = r.question_id AND a.method = r.method
            {whereClause};
            """;
        command.Parameters.AddWithValue("$scope", scopeParameter);

        // Aggregated in C#, not SQL AVG()/json_extract() — precision/recall
        // live inside retrieved_items_json (possibly JSON null for "no
        // expected files"), and this reuses the exact same parsing ParseAnswer
        // already does rather than depending on the SQLite build's JSON1
        // support for an equivalent, harder-to-verify SQL-side computation.
        var byMethod = new Dictionary<string, List<(int Tokens, long LatencyMs, double Precision, double Recall, double SymbolRecall, int? Score)>>();

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            var method = reader.GetString(0);
            using var document = JsonDocument.Parse(reader.GetString(1));
            var root = document.RootElement;

            double ReadDouble(string name) =>
                root.TryGetProperty(name, out var prop) && prop.ValueKind == JsonValueKind.Number ? prop.GetDouble() : double.NaN;

            var entry = (
                Tokens: reader.GetInt32(2),
                LatencyMs: reader.GetInt64(3),
                Precision: ReadDouble("filePrecision"),
                Recall: ReadDouble("fileRecall"),
                SymbolRecall: ReadDouble("symbolRecall"),
                Score: reader.IsDBNull(4) ? (int?)null : reader.GetInt32(4));

            if (!byMethod.TryGetValue(method, out var list))
                byMethod[method] = list = [];
            list.Add(entry);
        }

        var results = new List<AggregateMethodStats>();
        foreach (var (method, entries) in byMethod)
        {
            static double AverageIgnoringNaN(IEnumerable<double> values)
            {
                var finite = values.Where(v => !double.IsNaN(v)).ToList();
                return finite.Count == 0 ? double.NaN : finite.Average();
            }

            var scores = entries.Where(e => e.Score.HasValue).Select(e => (double)e.Score!.Value).ToList();

            results.Add(new AggregateMethodStats(
                Method: method,
                TurnCount: entries.Count,
                AvgLatencyMs: entries.Average(e => e.LatencyMs),
                AvgContextTokens: entries.Average(e => e.Tokens),
                AvgFilePrecision: AverageIgnoringNaN(entries.Select(e => e.Precision)),
                AvgFileRecall: AverageIgnoringNaN(entries.Select(e => e.Recall)),
                AvgSymbolRecall: AverageIgnoringNaN(entries.Select(e => e.SymbolRecall)),
                AvgScore: scores.Count == 0 ? null : scores.Average()));
        }
        return results;
    }

    public void UpdateScore(string questionId, string method, int score)
    {
        using var connection = ResearchDatabase.Open();
        using var command = connection.CreateCommand();
        command.CommandText = "UPDATE llm_answers SET score = $score WHERE question_id = $questionId AND method = $method;";
        command.Parameters.AddWithValue("$score", score);
        command.Parameters.AddWithValue("$questionId", questionId);
        command.Parameters.AddWithValue("$method", method);
        command.ExecuteNonQuery();
    }

    private static void InsertAnswer(SqliteConnection connection, SqliteTransaction transaction, string questionId, ExperimentResult result)
    {
        using (var command = connection.CreateCommand())
        {
            command.Transaction = transaction;
            command.CommandText = """
                INSERT INTO retrieval_results (id, question_id, method, retrieved_items_json, context_tokens, latency_ms)
                VALUES ($id, $questionId, $method, $retrievedItemsJson, $contextTokens, $latencyMs);
                """;
            command.Parameters.AddWithValue("$id", Guid.NewGuid().ToString("n"));
            command.Parameters.AddWithValue("$questionId", questionId);
            command.Parameters.AddWithValue("$method", result.Method);
            command.Parameters.AddWithValue("$retrievedItemsJson", JsonSerializer.Serialize(new
            {
                sources = result.RetrievedSources,
                vectorBackend = result.VectorBackend,
                filePrecision = double.IsNaN(result.FilePrecision) ? (double?)null : result.FilePrecision,
                fileRecall = double.IsNaN(result.FileRecall) ? (double?)null : result.FileRecall,
                symbolRecall = double.IsNaN(result.SymbolRecall) ? (double?)null : result.SymbolRecall,
            }));
            command.Parameters.AddWithValue("$contextTokens", result.ContextTokens);
            command.Parameters.AddWithValue("$latencyMs", result.LatencyMs);
            command.ExecuteNonQuery();
        }

        using (var command = connection.CreateCommand())
        {
            command.Transaction = transaction;
            command.CommandText = """
                INSERT INTO llm_answers (id, question_id, method, answer_text, score)
                VALUES ($id, $questionId, $method, $answerText, $score);
                """;
            command.Parameters.AddWithValue("$id", Guid.NewGuid().ToString("n"));
            command.Parameters.AddWithValue("$questionId", questionId);
            command.Parameters.AddWithValue("$method", result.Method);
            command.Parameters.AddWithValue("$answerText", result.Answer);
            command.Parameters.AddWithValue("$score", (object?)result.Score ?? DBNull.Value);
            command.ExecuteNonQuery();
        }
    }
}
