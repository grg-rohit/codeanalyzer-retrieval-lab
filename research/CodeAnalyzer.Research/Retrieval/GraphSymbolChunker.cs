using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.RegularExpressions;
using CodeAnalyzer.Research.Embeddings;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>
/// Produces <see cref="CodeChunk"/>s anchored at real symbol boundaries
/// instead of arbitrary line windows, by reading a real, already-built
/// graph.json (Graphify's own AST-derived node-link export — same file
/// <see cref="GraphRetrievalStrategy"/> reads for its own stats) rather
/// than running a second parser. Each graph node already has a starting
/// line (<c>source_location</c>, e.g. "L401") but not an end line —
/// Graphify records where a symbol starts, not where it stops — so the end
/// is estimated as the next symbol's start line in the same file, capped
/// to <see cref="MaxSymbolChunkLines"/>; the last symbol in a file (no
/// "next") falls back to a fixed <see cref="FallbackChunkLines"/> window,
/// same width <see cref="CodeChunker"/>'s own line-based chunker already
/// uses. Deliberately v1-scoped: no generated summaries, no parent-child
/// expansion — just real boundaries plus the graph's own call/import edges
/// as metadata.
/// </summary>
public static partial class GraphSymbolChunker
{
    private const int MaxSymbolChunkLines = 120;
    private const int FallbackChunkLines = 40;

    public static IEnumerable<CodeChunk> ChunkFromGraph(string repositoryPath, string graphJsonPath)
    {
        using var document = JsonDocument.Parse(File.ReadAllText(graphJsonPath));
        var root = document.RootElement;

        if (!root.TryGetProperty("nodes", out var nodesElement) || nodesElement.ValueKind != JsonValueKind.Array)
            yield break;

        var labelById = new Dictionary<string, string>(StringComparer.Ordinal);
        var symbols = new List<(string Id, string SourceFile, int Line, string? Label, string? Community)>();

        // Every real source file the graph mentions at all, callable or
        // not — used below to catch a file that has genuinely zero
        // callable symbols (e.g. seed.py: pure top-level script code, no
        // `def`/`class` anywhere) so it doesn't silently vanish from this
        // chunker entirely.
        var allSourceFiles = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        foreach (var node in nodesElement.EnumerateArray())
        {
            var id = GetString(node, "id");
            if (id is null)
                continue;

            var label = GetString(node, "label");
            labelById[id] = label ?? id;

            // Real bug found via live testing: at least one non-callable
            // node (a root/repository-level entry, not a real symbol) has a
            // blank source_file — Path.Combine(repositoryPath, "") resolves
            // to the repository directory itself, and File.ReadAllLines on
            // a directory throws UnauthorizedAccessException, not
            // IOException, crashing the fallback loop below. Only track
            // genuinely non-blank paths as real source files.
            var nodeSourceFile = GetString(node, "source_file");
            if (!string.IsNullOrWhiteSpace(nodeSourceFile))
                allSourceFiles.Add(nodeSourceFile);

            // Real bug found via live testing: graph.json has file-level
            // nodes (file_type "code", but the whole-file entry, not a
            // symbol) and docstring/comment nodes (file_type "rationale"/
            // "document", label = the docstring's own text) mixed in with
            // real functions — chunking those produced junk 1-line chunks
            // and symbol labels that were actually docstring prose.
            // "_callable": true reliably identifies real function/class
            // symbols (verified against this repo's own graph.json: 68
            // callable nodes with clean labels like "slugify()" vs. 92
            // non-callable file/docstring/document nodes) — only those
            // become chunks. Every node (callable or not) still goes into
            // labelById above, since a "calls" edge could in principle
            // target any node id and still deserves a readable label.
            if (!node.TryGetProperty("_callable", out var callableProp) || callableProp.ValueKind != JsonValueKind.True)
                continue;

            var location = GetString(node, "source_location");
            var line = ParseLine(location);
            if (nodeSourceFile is null || line is null)
                continue;

            var community = GetString(node, "community_name");
            symbols.Add((id, nodeSourceFile, line.Value, label, community));
        }

        var relatedSymbolsById = BuildRelatedSymbols(root, labelById);
        var filesWithSymbolChunks = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        foreach (var fileGroup in symbols.GroupBy(s => s.SourceFile, StringComparer.OrdinalIgnoreCase))
        {
            var ordered = fileGroup.OrderBy(s => s.Line).ToList();

            string[] lines;
            try
            {
                lines = File.ReadAllLines(Path.Combine(repositoryPath, fileGroup.Key));
            }
            catch (IOException)
            {
                continue;
            }

            for (var i = 0; i < ordered.Count; i++)
            {
                var (id, sourceFile, start, label, community) = ordered[i];

                var end = i + 1 < ordered.Count
                    ? Math.Min(ordered[i + 1].Line - 1, start + MaxSymbolChunkLines - 1)
                    : Math.Min(lines.Length, start + FallbackChunkLines - 1);
                end = Math.Max(start, end);

                if (start > lines.Length)
                    continue;

                var clampedEnd = Math.Min(end, lines.Length);
                var text = string.Join('\n', lines[(start - 1)..clampedEnd]);
                if (string.IsNullOrWhiteSpace(text))
                    continue;

                filesWithSymbolChunks.Add(fileGroup.Key);
                var relatedSymbols = relatedSymbolsById.GetValueOrDefault(id);
                yield return new CodeChunk(sourceFile, start, clampedEnd, text, label, community, relatedSymbols);
            }
        }

        // Real bug found via live testing (fastapi_signin, seed-script
        // question, three separate runs — all identically "the context
        // does not contain any information about a seed script"): a direct
        // check of the real chunk list confirmed seed.py produces ZERO
        // chunks above, because it genuinely has zero callable symbols (no
        // function/class definitions at all — just top-level imports and
        // statements). That's not a ranking or embedding problem, it's a
        // structural blind spot in "only chunk real symbols" — any
        // script-only file becomes permanently invisible to Vector
        // (graph-symbol) and to Hybrid's Tier 1 seed-scoring, no matter how
        // relevant its content is. Give any file that ended up with zero
        // symbol chunks one whole-file fallback chunk instead — capped the
        // same width as a trailing symbol's own tail chunk, so a large
        // script-only file doesn't blow out the embedding batch. Files that
        // already got at least one real symbol chunk are untouched by this;
        // it only fires for the genuinely-empty case.
        foreach (var sourceFile in allSourceFiles)
        {
            if (filesWithSymbolChunks.Contains(sourceFile))
                continue;

            string[] lines;
            try
            {
                lines = File.ReadAllLines(Path.Combine(repositoryPath, sourceFile));
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                // Defends against any other degenerate source_file value
                // that resolves to something File.ReadAllLines can't open
                // as a real file (a directory, a denied path, etc.) — not
                // just the specific blank-source_file case already filtered
                // out above.
                continue;
            }

            if (lines.Length == 0)
                continue;

            var end = Math.Min(lines.Length, FallbackChunkLines);
            var text = string.Join('\n', lines[..end]);
            if (string.IsNullOrWhiteSpace(text))
                continue;

            yield return new CodeChunk(sourceFile, 1, end, text, SymbolLabel: null, Community: null, RelatedSymbols: null);
        }
    }

    /// <summary>Every outgoing edge from a symbol, whatever the relation type ("calls", or anything else Graphify records) — resolved to the target's real label, not its raw id.</summary>
    private static Dictionary<string, IReadOnlyList<string>> BuildRelatedSymbols(JsonElement root, Dictionary<string, string> labelById)
    {
        var result = new Dictionary<string, List<string>>(StringComparer.Ordinal);

        if (root.TryGetProperty("links", out var linksElement) && linksElement.ValueKind == JsonValueKind.Array)
        {
            foreach (var link in linksElement.EnumerateArray())
            {
                var source = GetString(link, "source");
                var target = GetString(link, "target");
                if (source is null || target is null || !labelById.TryGetValue(target, out var targetLabel))
                    continue;

                if (!result.TryGetValue(source, out var list))
                    result[source] = list = [];
                list.Add(targetLabel);
            }
        }

        return result.ToDictionary(kv => kv.Key, kv => (IReadOnlyList<string>)kv.Value, StringComparer.Ordinal);
    }

    private static string? GetString(JsonElement element, string propertyName) =>
        element.TryGetProperty(propertyName, out var value) && value.ValueKind == JsonValueKind.String
            ? value.GetString()
            : null;

    private static int? ParseLine(string? sourceLocation)
    {
        if (sourceLocation is null)
            return null;

        var match = LinePattern().Match(sourceLocation);
        return match.Success && int.TryParse(match.Groups[1].Value, out var line) ? line : null;
    }

    [GeneratedRegex(@"L(\d+)")]
    private static partial Regex LinePattern();
}
