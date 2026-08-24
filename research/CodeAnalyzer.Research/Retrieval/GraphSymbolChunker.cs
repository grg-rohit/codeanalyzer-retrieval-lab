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

        foreach (var node in nodesElement.EnumerateArray())
        {
            var id = GetString(node, "id");
            if (id is null)
                continue;

            var label = GetString(node, "label");
            labelById[id] = label ?? id;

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

            var sourceFile = GetString(node, "source_file");
            var location = GetString(node, "source_location");
            var line = ParseLine(location);
            if (sourceFile is null || line is null)
                continue;

            var community = GetString(node, "community_name");
            symbols.Add((id, sourceFile, line.Value, label, community));
        }

        var relatedSymbolsById = BuildRelatedSymbols(root, labelById);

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

                var relatedSymbols = relatedSymbolsById.GetValueOrDefault(id);
                yield return new CodeChunk(sourceFile, start, clampedEnd, text, label, community, relatedSymbols);
            }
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
