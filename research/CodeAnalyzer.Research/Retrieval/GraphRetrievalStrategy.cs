using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>Method A from the research spec — the existing product retrieval path (Graphify extraction + query), reused for comparison.</summary>
public sealed partial class GraphRetrievalStrategy : IRetrievalStrategy
{
    private readonly GraphifyRunner _graphify = new();
    private string? _graphJsonPath;
    private IReadOnlyList<string> _lastSources = [];
    private IReadOnlyList<string> _lastLog = [];

    public string Name => "Graph";

    /// <summary>Node/edge/community counts read from the just-built graph.json — real data for the Stats panel, not a placeholder. Null until indexed (or if the file couldn't be parsed).</summary>
    public (int Nodes, int Edges, int Communities)? GraphStats { get; private set; }

    public async Task IndexRepositoryAsync(string repositoryPath, CancellationToken cancellationToken = default)
    {
        var graphJsonPath = Path.Combine(repositoryPath, "graphify-out", "graph.json");

        // Reuse an existing graph.json across app restarts instead of
        // unconditionally re-running extract+cluster-only every time —
        // "Rebuild Index" (MainWindowViewModel) deletes graphify-out/
        // first when a genuinely fresh extraction is wanted.
        if (!File.Exists(graphJsonPath))
            await _graphify.BuildGraphAsync(repositoryPath, cancellationToken);

        _graphJsonPath = graphJsonPath;
        GraphStats = TryReadGraphStats(_graphJsonPath);
    }

    /// <summary>
    /// graph.json is Graphify's own networkx node-link export — verified
    /// directly against a real `graphify extract` + `cluster-only` run:
    /// top-level "nodes" and "links" arrays give node/edge counts, and each
    /// node's "community" integer field gives the community count via
    /// distinct values (there's no separate top-level community-count field).
    /// </summary>
    private static (int Nodes, int Edges, int Communities)? TryReadGraphStats(string graphJsonPath)
    {
        try
        {
            using var document = JsonDocument.Parse(File.ReadAllText(graphJsonPath));
            var root = document.RootElement;

            var nodes = root.TryGetProperty("nodes", out var nodesElement) ? nodesElement : default;
            var links = root.TryGetProperty("links", out var linksElement) ? linksElement : default;
            if (nodes.ValueKind != JsonValueKind.Array || links.ValueKind != JsonValueKind.Array)
                return null;

            var communities = new HashSet<int>();
            foreach (var node in nodes.EnumerateArray())
            {
                if (node.TryGetProperty("community", out var community) && community.ValueKind == JsonValueKind.Number)
                    communities.Add(community.GetInt32());
            }

            return (nodes.GetArrayLength(), links.GetArrayLength(), communities.Count);
        }
        catch (Exception ex) when (ex is IOException or JsonException)
        {
            return null;
        }
    }

    public async Task<string> RetrieveContextAsync(string question, CancellationToken cancellationToken = default)
    {
        if (_graphJsonPath is null)
            throw new InvalidOperationException("IndexRepositoryAsync must run before RetrieveContextAsync.");

        _lastSources = [];
        _lastLog = [];
        var context = await _graphify.QueryAsync(_graphJsonPath, question, cancellationToken);
        _lastSources = ExtractSourceFiles(context);
        _lastLog = [
            "[GRAPH] Queried existing graph with the original question; no query rewriting.",
            $"[GRAPH] Extracted {_lastSources.Count} distinct source paths from src= markers. These are graph references, not verified file reads.",
            $"[GRAPH OUTPUT]\n{ObservationLog.Preview(context)}"
        ];
        return context;
    }

    public IReadOnlyList<string> GetRetrievedSources() => _lastSources;
    public IReadOnlyList<string> GetExecutionLog() => _lastLog;

    /// <summary>graphify query's text output embeds each node's file as `[src=path ...]` — pull the distinct file paths out of that.</summary>
    private static IReadOnlyList<string> ExtractSourceFiles(string context)
    {
        var files = new SortedSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (Match match in SourcePattern().Matches(context))
        {
            var path = match.Groups[1].Value;
            if (!string.IsNullOrWhiteSpace(path))
                files.Add(path);
        }
        return files.ToList();
    }

    [GeneratedRegex(@"src=([^\s\]]+)")]
    private static partial Regex SourcePattern();
}
