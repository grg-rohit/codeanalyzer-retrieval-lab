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
    private const int MinTopK = 5;
    private const int MaxTopK = 40;
    private const double TopKFraction = 0.01;

    private readonly GraphRetrievalStrategy _graphStrategy = new();
    private readonly OllamaEmbeddingClient _embeddingClient = new(httpClient, embeddingModel);
    private readonly InMemoryVectorIndex _vectorIndex = new();

    private string? _repositoryPath;
    private IReadOnlyList<string> _lastSources = [];
    private IReadOnlyList<string> _lastLog = [];

    public string Name => "Vector (graph-symbol)";

    /// <summary>Real chunk count — powers the Stats panel, same role as VectorRetrievalStrategy.ChunkCount.</summary>
    public int ChunkCount => _vectorIndex.Count;

    public async Task IndexRepositoryAsync(string repositoryPath, CancellationToken cancellationToken = default)
    {
        _repositoryPath = repositoryPath;
        await _graphStrategy.IndexRepositoryAsync(repositoryPath, cancellationToken);

        var graphJsonPath = Path.Combine(repositoryPath, "graphify-out", "graph.json");
        // ManifestChunker adds a small, fixed set of infrastructure/manifest
        // files (docker-compose.yml, Dockerfile, package.json, ...) that
        // Graphify's Python-only graph never sees — see that class's doc
        // comment for the real REOS failure this closes.
        var chunks = GraphSymbolChunker.ChunkFromGraph(repositoryPath, graphJsonPath)
            .Concat(ManifestChunker.ChunkManifestFiles(repositoryPath))
            .ToList();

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
        _lastSources = [];
        _lastLog = [];
        var queryVector = await _embeddingClient.EmbedOneAsync(question, cancellationToken);
        var topK = ComputeTopK(_vectorIndex.Count);
        var ranked = await _vectorIndex.SearchAsync(queryVector, topK, cancellationToken);

        _lastSources = ranked.Select(r => r.Chunk.FilePath).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        _lastLog = new[] {
            $"[SYMBOL VECTOR] Embedded question; backend={_vectorIndex.BackendName}; indexed chunks={_vectorIndex.Count}; requested top K={topK}; returned={ranked.Count}.",
            "[SYMBOL VECTOR] Ranked symbol/manifest chunks below supplied content to synthesis. Distances are not confidence scores."
        }.Concat(ObservationLog.Ranked(ranked)).ToList();

        return string.Join("\n\n", ranked.Select(r => r.Chunk.SymbolLabel is { } label
            ? $"{r.Chunk.FilePath} ({label}, lines {r.Chunk.StartLine}-{r.Chunk.EndLine}, distance {r.Distance:F3}):\n{r.Chunk.Text}"
            : $"{r.Chunk.FilePath} (lines {r.Chunk.StartLine}-{r.Chunk.EndLine}, distance {r.Distance:F3}):\n{r.Chunk.Text}"));
    }

    public IReadOnlyList<string> GetRetrievedSources() => _lastSources;
    public IReadOnlyList<string> GetExecutionLog() => _lastLog;

    /// <summary>
    /// Real bug found via live testing against a large real repository
    /// (REOS: 2,379 symbol chunks, vs. this session's small test repo's 18):
    /// a fixed top-5 retrieval breadth that works fine when 5 chunks cover a
    /// quarter of the whole codebase covers roughly 0.2% of a codebase two
    /// orders of magnitude bigger — nowhere near enough for a broad
    /// "architecture overview" question, confirmed by real REOS runs
    /// retrieving 3-4 files touching a tiny, arbitrary slice (billing/audit
    /// log/error tracking) while never mentioning the actual application
    /// core. Scales retrieval breadth with the indexed chunk count instead
    /// of a constant: unaffected on a small repo (18 chunks → clamps to the
    /// original 5, no regression on the small-repo results already
    /// verified), meaningfully broader on a large one (2,379 chunks → 24).
    /// The 1% fraction and the 5/40 bounds are a reasoned starting point,
    /// not a proven-optimal constant — re-verify against a real large-repo
    /// benchmark before trusting the resulting numbers, same as every other
    /// fix this session.
    /// </summary>
    private static int ComputeTopK(int totalChunks) =>
        Math.Clamp((int)Math.Ceiling(totalChunks * TopKFraction), MinTopK, MaxTopK);
}
