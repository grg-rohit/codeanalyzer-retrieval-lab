using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using CodeAnalyzer.Research.Embeddings;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>
/// Real gap found via live testing against REOS: a "what does
/// docker-compose.yml contribute to this repo" question failed on 4 of 5
/// methods — not because retrieval ranked the file low, but because the
/// file was never a retrieval candidate at all. Graphify's graph only
/// parses Python (so infrastructure/manifest files are never graph nodes),
/// and <see cref="CodeChunker"/>'s repo-wide walk only indexes
/// <c>IndexableExtensions</c> (source code, not YAML/JSON/Dockerfiles), so
/// these files are structurally absent from both the graph and the vector
/// indexes, not just poorly retrieved.
///
/// Deliberately NOT a search-time fallback (e.g. "grep the whole repo if
/// the normal approach comes up empty") — that would import Direct's
/// undirected, LLM-driven trial-and-error search into two methods whose
/// entire comparative value in this study is being a *different*,
/// index-based strategy (see docs/research-architecture.md, "Why compare
/// these five methods"). Giving every method an escape hatch to Direct's
/// behavior on a miss would make the five methods converge toward the same
/// worst case instead of measuring five distinct techniques.
///
/// Instead this is a small, fixed, closed set of well-known
/// architecturally-significant filename patterns (compose files,
/// Dockerfiles, package manifests, CI workflow files), chunked once at
/// index time exactly like any other file. Each method's own existing
/// retrieval mechanism — embedding similarity for Vector (graph-symbol),
/// Tier 1 seed ranking for Hybrid — then decides for itself, using the
/// same ranking logic it already uses for code, whether a given question
/// actually needs one of these chunks. No new branching logic, no
/// nondeterminism, no escalation trigger: this only changes what's *in*
/// the index, not how either method searches it.
/// </summary>
public static class ManifestChunker
{
    private const int ChunkLines = 200;
    private const int OverlapLines = 20;

    private static readonly HashSet<string> ExcludedDirectoryNames = new(StringComparer.OrdinalIgnoreCase)
    {
        "bin", "obj", "node_modules", ".git", "dist", "build", "venv", ".venv", "__pycache__", "graphify-out",
    };

    public static IEnumerable<CodeChunk> ChunkManifestFiles(string repositoryPath)
    {
        foreach (var file in EnumerateManifestFiles(repositoryPath))
        {
            var relativePath = Path.GetRelativePath(repositoryPath, file).Replace('\\', '/');

            string[] lines;
            try
            {
                lines = File.ReadAllLines(file);
            }
            catch (IOException)
            {
                continue;
            }

            if (lines.Length == 0)
                continue;

            for (var start = 0; start < lines.Length; start += ChunkLines - OverlapLines)
            {
                var end = Math.Min(start + ChunkLines, lines.Length);
                var text = string.Join('\n', lines[start..end]);
                if (!string.IsNullOrWhiteSpace(text))
                    yield return new CodeChunk(relativePath, start + 1, end, text, SymbolLabel: "manifest");

                if (end == lines.Length)
                    break;
            }
        }
    }

    private static IEnumerable<string> EnumerateManifestFiles(string root)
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
                if (IsManifestFile(Path.GetFileName(file), file))
                    yield return file;
            }
        }
    }

    /// <summary>
    /// A deliberately small, closed set — the exact opposite of Direct's
    /// open-ended search. Covers the file types that actually caused the
    /// real REOS failure (compose/Dockerfile) plus the other conventional
    /// "where does the system's shape live" manifests, without trying to be
    /// exhaustive.
    /// </summary>
    private static bool IsManifestFile(string fileName, string fullPath)
    {
        if (fileName.Equals("package.json", StringComparison.OrdinalIgnoreCase)
            || fileName.Equals("requirements.txt", StringComparison.OrdinalIgnoreCase)
            || fileName.Equals("pyproject.toml", StringComparison.OrdinalIgnoreCase)
            || fileName.Equals(".env.example", StringComparison.OrdinalIgnoreCase)
            || fileName.Equals("Makefile", StringComparison.OrdinalIgnoreCase))
            return true;

        if (fileName.StartsWith("docker-compose", StringComparison.OrdinalIgnoreCase)
            && (fileName.EndsWith(".yml", StringComparison.OrdinalIgnoreCase) || fileName.EndsWith(".yaml", StringComparison.OrdinalIgnoreCase)))
            return true;

        if (fileName.Equals("Dockerfile", StringComparison.OrdinalIgnoreCase)
            || fileName.StartsWith("Dockerfile.", StringComparison.OrdinalIgnoreCase))
            return true;

        var normalizedPath = fullPath.Replace('\\', '/');
        if (normalizedPath.Contains("/.github/workflows/", StringComparison.OrdinalIgnoreCase)
            && (fileName.EndsWith(".yml", StringComparison.OrdinalIgnoreCase) || fileName.EndsWith(".yaml", StringComparison.OrdinalIgnoreCase)))
            return true;

        return false;
    }
}
