using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Embeddings;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>
/// Brute-force, exact cosine-similarity search held entirely in memory for
/// one experiment run. No approximation error, no extra dependency — at
/// the repository scale this tool targets (hundreds to low thousands of
/// chunks), a linear scan is fast and, being exact, arguably more rigorous
/// for a methodology comparison than an ANN index would be.
/// </summary>
public sealed class InMemoryVectorIndex : IVectorIndex
{
    private readonly List<(CodeChunk Chunk, float[] Vector)> _items = [];

    public string BackendName => "in-memory";

    public int Count => _items.Count;

    public Task AddAsync(IReadOnlyList<(CodeChunk Chunk, float[] Vector)> items, CancellationToken cancellationToken = default)
    {
        _items.AddRange(items);
        return Task.CompletedTask;
    }

    public Task<IReadOnlyList<(CodeChunk Chunk, double Distance)>> SearchAsync(
        float[] queryVector, int topK, CancellationToken cancellationToken = default)
    {
        // Reported as a cosine *distance* (1 - similarity), so results are
        // directly comparable to SqliteVecIndex's distance_metric=cosine output.
        IReadOnlyList<(CodeChunk Chunk, double Distance)> ranked = _items
            .Select(item => (item.Chunk, Distance: 1.0 - CosineSimilarity(queryVector, item.Vector)))
            .OrderBy(x => x.Distance)
            .Take(topK)
            .ToList();

        return Task.FromResult(ranked);
    }

    public void Dispose()
    {
    }

    private static float CosineSimilarity(float[] a, float[] b)
    {
        float dot = 0, magnitudeA = 0, magnitudeB = 0;
        for (var i = 0; i < a.Length; i++)
        {
            dot += a[i] * b[i];
            magnitudeA += a[i] * a[i];
            magnitudeB += b[i] * b[i];
        }
        return dot / (System.MathF.Sqrt(magnitudeA) * System.MathF.Sqrt(magnitudeB) + 1e-8f);
    }
}
