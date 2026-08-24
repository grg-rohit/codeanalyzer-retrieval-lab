using System;
using System.Collections.Generic;
using System.Linq;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Embeddings;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>
/// Method B from the research spec — a vector-RAG baseline: chunk the
/// repository, embed each chunk through Ollama, then hand the vectors to a
/// pluggable <see cref="IVectorIndex"/> for storage/search (either
/// brute-force in-memory or a real sqlite-vec ANN index — see that
/// interface for why both exist).
/// </summary>
public sealed class VectorRetrievalStrategy(string embeddingModel, HttpClient httpClient, IVectorIndex vectorIndex) : IRetrievalStrategy, IDisposable
{
    private const int TopK = 5;

    private readonly OllamaEmbeddingClient _embeddingClient = new(httpClient, embeddingModel);
    private IReadOnlyList<string> _lastSources = [];

    /// <summary>Always "Vector", regardless of backend — the backend choice is recorded separately (see ExperimentResult.VectorBackend), not treated as a different retrieval method.</summary>
    public string Name => "Vector";

    /// <summary>"in-memory" or "sqlite-vec" — read by ExperimentRunner to tag results with which backend produced them.</summary>
    public string VectorBackendName => vectorIndex.BackendName;

    /// <summary>Total chunks indexed — real data for the Stats panel, not a placeholder.</summary>
    public int ChunkCount => vectorIndex.Count;

    public async Task IndexRepositoryAsync(string repositoryPath, CancellationToken cancellationToken = default)
    {
        // vectorIndex.Count > 0 before any AddAsync call on this instance
        // only happens when it was constructed against an existing cache
        // file that already had rows (see SqliteVecIndex/LangChainVectorIndex's
        // own reload-on-construction logic) — re-chunking and re-embedding
        // the whole repository again would be redundant and slow.
        if (vectorIndex.Count > 0)
            return;

        var chunks = CodeChunker.ChunkRepository(repositoryPath).ToList();

        const int batchSize = 16;
        for (var i = 0; i < chunks.Count; i += batchSize)
        {
            var batch = chunks.Skip(i).Take(batchSize).ToList();
            var vectors = await _embeddingClient.EmbedAsync(batch.Select(c => c.Text).ToList(), cancellationToken);

            var items = batch.Zip(vectors, (chunk, vector) => (Chunk: chunk, Vector: vector)).ToList();
            await vectorIndex.AddAsync(items, cancellationToken);
        }
    }

    public async Task<string> RetrieveContextAsync(string question, CancellationToken cancellationToken = default)
    {
        var queryVector = await _embeddingClient.EmbedOneAsync(question, cancellationToken);
        var ranked = await vectorIndex.SearchAsync(queryVector, TopK, cancellationToken);

        _lastSources = ranked.Select(r => r.Chunk.FilePath).Distinct(StringComparer.OrdinalIgnoreCase).ToList();

        return string.Join("\n\n", ranked.Select(r =>
            $"{r.Chunk.FilePath} (lines {r.Chunk.StartLine}-{r.Chunk.EndLine}, distance {r.Distance:F3}):\n{r.Chunk.Text}"));
    }

    public IReadOnlyList<string> GetRetrievedSources() => _lastSources;

    public void Dispose() => vectorIndex.Dispose();
}
