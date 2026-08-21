using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;
using CodeAnalyzer.Desktop.Services.Persistence;

namespace CodeAnalyzer.Desktop.Services.Repositories;

public sealed partial class SqliteSourceTextIndexRepository : ISourceTextIndexRepository
{
    private static readonly HashSet<string> IndexableExtensions = new(StringComparer.OrdinalIgnoreCase)
    {
        ".cs", ".xaml", ".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".kt", ".go", ".rs",
        ".cpp", ".c", ".h", ".hpp", ".rb", ".php", ".sql",
        ".md", ".txt", ".yaml", ".yml", ".json",
    };

    private static readonly HashSet<string> ExcludedDirectoryNames = new(StringComparer.OrdinalIgnoreCase)
    {
        "bin", "obj", "node_modules", ".git", "dist", "build", "venv", ".venv",
        "__pycache__", "target", "vendor", "graphify-out", ".idea", ".vs",
    };

    // Deliberately simple caps for a first pass — a repository is a user's
    // own codebase, not unbounded; revisit if a real repo ever hits them.
    private const long MaxFileSizeBytes = 512 * 1024;
    private const int MaxFilesIndexed = 5000;

    private static readonly HashSet<string> StopWords = new(StringComparer.OrdinalIgnoreCase)
    {
        "the", "a", "an", "is", "are", "do", "does", "did", "where", "what", "which", "who",
        "how", "why", "and", "or", "for", "from", "that", "this", "code", "app", "application",
        "before", "them", "being", "with", "into", "when", "there", "here", "not",
    };

    public Task ReplaceForSnapshotAsync(string snapshotId, string sourcePath)
    {
        using var connection = SqliteConnectionFactory.Open();
        using var transaction = connection.BeginTransaction();

        using (var delete = connection.CreateCommand())
        {
            delete.Transaction = transaction;
            delete.CommandText = "DELETE FROM source_text_index WHERE snapshot_id = $snapshotId;";
            delete.Parameters.AddWithValue("$snapshotId", snapshotId);
            delete.ExecuteNonQuery();
        }

        var indexed = 0;
        foreach (var file in EnumerateIndexableFiles(sourcePath))
        {
            if (indexed >= MaxFilesIndexed)
                break;

            string content;
            try
            {
                content = File.ReadAllText(file);
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                continue; // locked/unreadable — skip rather than fail the whole index
            }

            if (string.IsNullOrWhiteSpace(content))
                continue;

            using var insert = connection.CreateCommand();
            insert.Transaction = transaction;
            insert.CommandText = """
                INSERT INTO source_text_index (content, file_path, snapshot_id)
                VALUES ($content, $filePath, $snapshotId);
                """;
            insert.Parameters.AddWithValue("$content", content);
            insert.Parameters.AddWithValue("$filePath", Path.GetRelativePath(sourcePath, file));
            insert.Parameters.AddWithValue("$snapshotId", snapshotId);
            insert.ExecuteNonQuery();

            indexed++;
        }

        transaction.Commit();
        return Task.CompletedTask;
    }

    public Task<IReadOnlyList<SourceTextHit>> SearchAsync(string snapshotId, string question, int limit = 5)
    {
        var matchQuery = BuildMatchQuery(question);
        if (matchQuery is null)
            return Task.FromResult<IReadOnlyList<SourceTextHit>>([]);

        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            SELECT file_path, snippet(source_text_index, 0, '[', ']', '...', 12)
            FROM source_text_index
            WHERE snapshot_id = $snapshotId AND source_text_index MATCH $query
            ORDER BY rank
            LIMIT $limit;
            """;
        command.Parameters.AddWithValue("$snapshotId", snapshotId);
        command.Parameters.AddWithValue("$query", matchQuery);
        command.Parameters.AddWithValue("$limit", limit);

        var results = new List<SourceTextHit>();
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            results.Add(new SourceTextHit
            {
                FilePath = reader.GetString(0),
                Snippet = reader.GetString(1),
            });
        }

        return Task.FromResult<IReadOnlyList<SourceTextHit>>(results);
    }

    /// <summary>
    /// A raw chat question can't be passed straight into FTS5 MATCH syntax —
    /// quotes, colons, hyphens, and words like "NOT"/"AND" are all query
    /// operators there. Pulls out plain word tokens and OR-joins them, each
    /// quoted as a literal phrase so a token that collides with an FTS5
    /// keyword is still treated as text, not an operator.
    /// </summary>
    private static string? BuildMatchQuery(string question)
    {
        var terms = WordPattern().Matches(question)
            .Select(m => m.Value)
            .Where(w => w.Length > 2 && !StopWords.Contains(w))
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .Take(12)
            .ToList();

        return terms.Count == 0 ? null : string.Join(" OR ", terms.Select(t => $"\"{t}\""));
    }

    [GeneratedRegex("[A-Za-z0-9]+")]
    private static partial Regex WordPattern();

    private static IEnumerable<string> EnumerateIndexableFiles(string sourcePath)
    {
        var stack = new Stack<string>();
        stack.Push(sourcePath);

        while (stack.Count > 0)
        {
            var dir = stack.Pop();
            IEnumerable<string> subDirectories;
            IEnumerable<string> files;
            try
            {
                subDirectories = Directory.EnumerateDirectories(dir).ToList();
                files = Directory.EnumerateFiles(dir).ToList();
            }
            catch (Exception ex) when (ex is UnauthorizedAccessException or IOException)
            {
                continue;
            }

            foreach (var subDirectory in subDirectories)
            {
                if (!ExcludedDirectoryNames.Contains(Path.GetFileName(subDirectory)))
                    stack.Push(subDirectory);
            }

            foreach (var file in files)
            {
                if (!IndexableExtensions.Contains(Path.GetExtension(file)))
                    continue;

                long length;
                try
                {
                    length = new FileInfo(file).Length;
                }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
                {
                    continue;
                }

                if (length > 0 && length <= MaxFileSizeBytes)
                    yield return file;
            }
        }
    }
}
