using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Embeddings;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>
/// Pluggable vector-storage/search backend for <see cref="VectorRetrievalStrategy"/>
/// — lets the same chunking/embedding pipeline be evaluated against
/// different similarity-search implementations without touching retrieval
/// logic. Two implementations: <see cref="InMemoryVectorIndex"/> (brute-force,
/// exact, zero extra dependencies) and <see cref="SqliteVecIndex"/> (a real
/// ANN-capable vector index via the sqlite-vec SQLite extension).
/// </summary>
public interface IVectorIndex : IDisposable
{
    /// <summary>Short label recorded alongside experiment results — "in-memory" or "sqlite-vec".</summary>
    string BackendName { get; }

    /// <summary>Total chunks indexed so far — powers the real indexing-stats display, not a placeholder.</summary>
    int Count { get; }

    Task AddAsync(IReadOnlyList<(CodeChunk Chunk, float[] Vector)> items, CancellationToken cancellationToken = default);

    /// <summary>Nearest neighbors first — Distance is a cosine distance (0 = identical, ~1 = orthogonal) for both implementations, so results are comparable across backends.</summary>
    Task<IReadOnlyList<(CodeChunk Chunk, double Distance)>> SearchAsync(
        float[] queryVector, int topK, CancellationToken cancellationToken = default);
}
