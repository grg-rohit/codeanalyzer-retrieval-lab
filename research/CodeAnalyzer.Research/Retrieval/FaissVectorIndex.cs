using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Embeddings;
using FaissNet;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>
/// Real ANN-capable vector search via Meta's FAISS, through the FaissNet
/// binding. Verified directly against a live index before writing this
/// class: Index.CreateDefault + AddWithIds + Search with real vectors
/// (near-zero distance for a near-identical vector, correct squared-L2 for
/// an orthogonal one). FaissNet reports squared L2, not cosine — vectors
/// are L2-normalized before indexing/querying so squared-L2/2 equals
/// cosine distance for unit vectors, matching every other IVectorIndex's
/// convention (0 = identical, ~1 = orthogonal).
/// </summary>
public sealed class FaissVectorIndex : IVectorIndex
{
    private FaissNet.Index? _index;
    private readonly Dictionary<long, CodeChunk> _chunksById = [];
    private long _nextId = 1;

    public string BackendName => "faiss";

    public int Count => _chunksById.Count;

    public Task AddAsync(IReadOnlyList<(CodeChunk Chunk, float[] Vector)> items, CancellationToken cancellationToken = default)
    {
        if (items.Count == 0)
            return Task.CompletedTask;

        _index ??= FaissNet.Index.CreateDefault(items[0].Vector.Length, MetricType.METRIC_L2);

        var vectors = new float[items.Count][];
        var ids = new long[items.Count];
        for (var i = 0; i < items.Count; i++)
        {
            var id = _nextId++;
            _chunksById[id] = items[i].Chunk;
            vectors[i] = Normalize(items[i].Vector);
            ids[i] = id;
        }

        _index.AddWithIds(vectors, ids);
        return Task.CompletedTask;
    }

    public Task<IReadOnlyList<(CodeChunk Chunk, double Distance)>> SearchAsync(
        float[] queryVector, int topK, CancellationToken cancellationToken = default)
    {
        if (_index is null)
            return Task.FromResult<IReadOnlyList<(CodeChunk, double)>>([]);

        var result = _index.Search([Normalize(queryVector)], topK);
        var distances = result.Item1[0];
        var ids = result.Item2[0];

        var ranked = new List<(CodeChunk, double)>();
        for (var i = 0; i < ids.Length; i++)
        {
            if (ids[i] < 0 || !_chunksById.TryGetValue(ids[i], out var chunk))
                continue; // FaissNet pads short result sets with id -1
            ranked.Add((chunk, distances[i] / 2.0));
        }

        return Task.FromResult<IReadOnlyList<(CodeChunk, double)>>(ranked);
    }

    public void Dispose() => _index?.Dispose();

    private static float[] Normalize(float[] vector)
    {
        var magnitude = MathF.Sqrt(vector.Sum(v => v * v));
        if (magnitude < 1e-8f)
            return vector;

        var normalized = new float[vector.Length];
        for (var i = 0; i < vector.Length; i++)
            normalized[i] = vector[i] / magnitude;
        return normalized;
    }
}
