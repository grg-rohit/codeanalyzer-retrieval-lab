using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Embeddings;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>
/// v1 of the "does chunking at real symbol boundaries beat arbitrary line
/// windows" experiment — same embed-then-brute-force-search shape as
/// <see cref="VectorRetrievalStrategy"/>, but chunks come from
/// <see cref="GraphSymbolChunker"/> (real Graphify symbol boundaries)
/// instead of <see cref="CodeChunker"/>'s line windows. Deliberately no
/// backend choice and no on-disk persistence — a real repo's symbol count
/// is far smaller than its line-chunk count (160 vs 10,261 on this
/// session's own test repository), so re-embedding fresh on every index is
/// cheap enough that the extra complexity isn't worth it for this
/// comparison.
/// </summary>
public sealed class GraphSymbolVectorRetrievalStrategy(string embeddingModel, HttpClient httpClient) : IRetrievalStrategy
{
    private const int TopK = 5;

    private readonly GraphRetrievalStrategy _graphStrategy = new();
    private readonly OllamaEmbeddingClient _embeddingClient = new(httpClient, embeddingModel);
    private readonly InMemoryVectorIndex _vectorIndex = new();

    private string? _repositoryPath;
    private IReadOnlyList<string> _lastSources = [];

    public string Name => "Vector (graph-symbol)";

    /// <summary>Real chunk count — powers the Stats panel, same role as VectorRetrievalStrategy.ChunkCount.</summary>
    public int ChunkCount => _vectorIndex.Count;

    public async Task IndexRepositoryAsync(string repositoryPath, CancellationToken cancellationToken = default)
    {
        _repositoryPath = repositoryPath;
        await _graphStrategy.IndexRepositoryAsync(repositoryPath, cancellationToken);

        var graphJsonPath = Path.Combine(repositoryPath, "graphify-out", "graph.json");
        var chunks = GraphSymbolChunker.ChunkFromGraph(repositoryPath, graphJsonPath).ToList();

        const int batchSize = 16;
        for (var i = 0; i < chunks.Count; i += batchSize)
        {
            var batch = chunks.Skip(i).Take(batchSize).ToList();
            var vectors = await _embeddingClient.EmbedAsync(batch.Select(c => c.Text).ToList(), cancellationToken);

            var items = batch.Zip(vectors, (chunk, vector) => (Chunk: chunk, Vector: vector)).ToList();
            await _vectorIndex.AddAsync(items, cancellationToken);
        }
    }

    public async Task<string> RetrieveContextAsync(string question, CancellationToken cancellationToken = default)
    {
        var queryVector = await _embeddingClient.EmbedOneAsync(question, cancellationToken);
        var ranked = await _vectorIndex.SearchAsync(queryVector, TopK, cancellationToken);

        _lastSources = ranked.Select(r => r.Chunk.FilePath).Distinct(StringComparer.OrdinalIgnoreCase).ToList();

        return string.Join("\n\n", ranked.Select(r => r.Chunk.SymbolLabel is { } label
            ? $"{r.Chunk.FilePath} ({label}, lines {r.Chunk.StartLine}-{r.Chunk.EndLine}, distance {r.Distance:F3}):\n{r.Chunk.Text}"
            : $"{r.Chunk.FilePath} (lines {r.Chunk.StartLine}-{r.Chunk.EndLine}, distance {r.Distance:F3}):\n{r.Chunk.Text}"));
    }

    public IReadOnlyList<string> GetRetrievedSources() => _lastSources;
}
