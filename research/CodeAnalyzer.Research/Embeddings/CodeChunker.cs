using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace CodeAnalyzer.Research.Embeddings;

/// <summary>
/// SymbolLabel/Community/RelatedSymbols are populated only by
/// <see cref="Retrieval.GraphSymbolChunker"/> (graph-derived symbol chunks)
/// — always null for the line-based chunks this file produces.
/// </summary>
public sealed record CodeChunk(
    string FilePath, int StartLine, int EndLine, string Text,
    string? SymbolLabel = null, string? Community = null, IReadOnlyList<string>? RelatedSymbols = null);

/// <summary>
/// Deliberately simple, line-based chunking with a small overlap — no AST
/// awareness, no token-aware splitting. The spec's own instruction for the
/// vector baseline is "do not over-engineer"; this is the minimal chunker
/// needed to produce something embeddable, not a production strategy.
/// </summary>
public static class CodeChunker
{
    private const int ChunkLines = 40;
    private const int OverlapLines = 5;

    private static readonly HashSet<string> IndexableExtensions = new(StringComparer.OrdinalIgnoreCase)
    {
        ".cs", ".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".go", ".rs", ".cpp", ".c", ".h", ".rb", ".php",
    };

    private static readonly HashSet<string> ExcludedDirectoryNames = new(StringComparer.OrdinalIgnoreCase)
    {
        "bin", "obj", "node_modules", ".git", "dist", "build", "venv", ".venv", "__pycache__", "graphify-out",
    };

    public static IEnumerable<CodeChunk> ChunkRepository(string repositoryPath) =>
        ChunkFiles(repositoryPath, EnumerateFiles(repositoryPath).Select(f => Path.GetRelativePath(repositoryPath, f)));

    /// <summary>
    /// Chunks a specific, already-known-relevant set of files (e.g. a
    /// graph-pruned candidate set) instead of walking the whole repository.
    /// Deliberately does NOT apply <see cref="IndexableExtensions"/> —
    /// unlike <see cref="ChunkRepository"/>'s full-tree walk, these paths
    /// were already selected by something else (Graphify) as relevant, so
    /// re-filtering by extension here would only drop legitimately relevant
    /// non-code files (docs, config) that caller already vouched for.
    /// </summary>
    public static IEnumerable<CodeChunk> ChunkFiles(string repositoryPath, IEnumerable<string> relativeFilePaths)
    {
        foreach (var relativePath in relativeFilePaths)
        {
            string[] lines;
            try
            {
                lines = File.ReadAllLines(Path.Combine(repositoryPath, relativePath));
            }
            catch (IOException)
            {
                continue;
            }

            for (var start = 0; start < lines.Length; start += ChunkLines - OverlapLines)
            {
                var end = Math.Min(start + ChunkLines, lines.Length);
                var text = string.Join('\n', lines[start..end]);
                if (!string.IsNullOrWhiteSpace(text))
                    yield return new CodeChunk(relativePath, start + 1, end, text);

                if (end == lines.Length)
                    break;
            }
        }
    }

    private static IEnumerable<string> EnumerateFiles(string root)
    {
        var stack = new Stack<string>();
        stack.Push(root);

        while (stack.Count > 0)
        {
            var dir = stack.Pop();
            IEnumerable<string> subDirectories;
            IEnumerable<string> files;
            try
            {
                subDirectories = Directory.EnumerateDirectories(dir);
                files = Directory.EnumerateFiles(dir);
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
                if (IndexableExtensions.Contains(Path.GetExtension(file)))
                    yield return file;
            }
        }
    }
}
