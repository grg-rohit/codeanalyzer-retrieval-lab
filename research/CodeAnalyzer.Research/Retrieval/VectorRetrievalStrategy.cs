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
    private IReadOnlyList<string> _lastLog = [];

    /// <summary>Always "Vector", regardless of backend — the backend choice is recorded separately (see ExperimentResult.VectorBackend), not treated as a different retrieval method.</summary>
    public string Name => "Vector";

    /// <summary>"in-memory" or "sqlite-vec" — read by ExperimentRunner to tag results with which backend produced them.</summary>
    public string VectorBackendName => vectorIndex.BackendName;

    /// <summary>Total chunks indexed — real data for the Stats panel, not a placeholder.</summary>
    public int ChunkCount => vectorIndex.Count;

    public async Task IndexRepositoryAsync(string repositoryPath, CancellationToken cancellationToken = default)
    {
        // Resume rather than restart. vectorIndex.Count > 0 at entry means
        // either a real prior full index (this call then adds nothing more,
        // since every chunk is already present) or a PARTIAL one left behind
        // by a retry after a mid-run failure — MainWindowViewModel keeps the
        // same vectorIndex instance alive across a same-session retry
        // instead of discarding it, specifically so this can resume.
        // CodeChunker.ChunkRepository is a deterministic, ordered walk (no
        // randomness, same repo content -> same order), so skipping the
        // first `alreadyIndexed` chunks correctly continues where a failed
        // attempt left off. The previous behavior (`if (Count > 0) return;`)
        // treated ANY existing progress as "fully done," silently leaving a
        // partially-indexed repository stuck incomplete on every retry — a
        // real bug found via a live embedding failure partway through a
        // large repository.
        var alreadyIndexed = vectorIndex.Count;
        var chunks = CodeChunker.ChunkRepository(repositoryPath).Skip(alreadyIndexed).ToList();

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
        _lastSources = [];
        _lastLog = [];
        var queryVector = await _embeddingClient.EmbedOneAsync(question, cancellationToken);
        var ranked = await vectorIndex.SearchAsync(queryVector, TopK, cancellationToken);

        _lastSources = ranked.Select(r => r.Chunk.FilePath).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        _lastLog = new[] {
            $"[VECTOR] Embedded question using {embeddingModel}; backend={vectorIndex.BackendName}; indexed chunks={vectorIndex.Count}; requested top K={TopK}; returned={ranked.Count}.",
            "[VECTOR] Hits below supplied chunk content to synthesis. Lower cosine distance ranks earlier; it is not a confidence score."
        }.Concat(ObservationLog.Ranked(ranked)).ToList();

        return string.Join("\n\n", ranked.Select(r =>
            $"{r.Chunk.FilePath} (lines {r.Chunk.StartLine}-{r.Chunk.EndLine}, distance {r.Distance:F3}):\n{r.Chunk.Text}"));
    }

    public IReadOnlyList<string> GetRetrievedSources() => _lastSources;
    public IReadOnlyList<string> GetExecutionLog() => _lastLog;

    public void Dispose() => vectorIndex.Dispose();
}
