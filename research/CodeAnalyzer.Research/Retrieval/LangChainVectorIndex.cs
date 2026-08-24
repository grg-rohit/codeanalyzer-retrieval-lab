using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Embeddings;
using LangChain.Databases;
using LangChain.Databases.Sqlite;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>
/// The real LangChain.NET vector store (LangChain.Databases.Sqlite's
/// SqLiteVectorDatabase, in-memory via ":memory:"), not a hand-rolled
/// substitute — verified directly before writing this class:
/// GetOrCreateCollectionAsync + AddAsync/SearchAsync round-trips real
/// vectors, text, and metadata correctly. LangChain's own EDistanceMetrics
/// only offers Euclidean/Manhattan (no Cosine) at the database level, and
/// reports non-squared L2, not squared — vectors are L2-normalized before
/// indexing/querying so (distance^2)/2 equals cosine distance for unit
/// vectors, matching every other IVectorIndex's convention (0 = identical,
/// ~1 = orthogonal). See CodeAnalyzer.Research.csproj's own comment for
/// why this package is used despite two transitive CVEs neither reachable
/// through this usage.
///
/// dataSource defaults to ":memory:" (session-only, as originally built);
/// passing a real file path (see VectorIndexCache) makes this reusable
/// across app restarts — verified directly before wiring this in: a
/// second SqLiteVectorDatabase instance pointed at the same file finds the
/// first instance's rows immediately (IsEmptyAsync false, search returns
/// the persisted vector with its real text/metadata) — no companion table
/// needed here, unlike SqliteVecIndex, since SearchAsync already
/// reconstructs each CodeChunk from the response's own Text/Metadata. The
/// one thing LangChain's collection interface doesn't expose is a row
/// count, so knownChunkCount (from the cache manifest) seeds Count
/// directly when reopening an existing file.
/// </summary>
public sealed class LangChainVectorIndex(string? dataSource = null, int? knownChunkCount = null) : IVectorIndex
{
    private const string CollectionName = "chunks";
    private const string FilePathKey = "filePath";
    private const string StartLineKey = "startLine";
    private const string EndLineKey = "endLine";

    private readonly SqLiteVectorDatabase _database = new(dataSource ?? ":memory:", EDistanceMetrics.Euclidean);
    private IVectorCollection? _collection;
    private int _count = knownChunkCount ?? 0;

    public string BackendName => "langchain";

    public int Count => _count;

    public async Task AddAsync(IReadOnlyList<(CodeChunk Chunk, float[] Vector)> items, CancellationToken cancellationToken = default)
    {
        if (items.Count == 0)
            return;

        _collection ??= await _database.GetOrCreateCollectionAsync(CollectionName, items[0].Vector.Length, cancellationToken);

        var vectors = items.Select(item => new Vector
        {
            Text = item.Chunk.Text,
            Embedding = Normalize(item.Vector),
            Metadata = new Dictionary<string, object>
            {
                [FilePathKey] = item.Chunk.FilePath,
                [StartLineKey] = item.Chunk.StartLine,
                [EndLineKey] = item.Chunk.EndLine,
            },
        }).ToList();

        await _collection.AddAsync(vectors, cancellationToken);
        _count += items.Count;
    }

    public async Task<IReadOnlyList<(CodeChunk Chunk, double Distance)>> SearchAsync(
        float[] queryVector, int topK, CancellationToken cancellationToken = default)
    {
        if (_collection is null && _count == 0)
            return []; // never indexed at all — nothing to search, and no dimension to create a collection with.

        // _collection can still be null here when reopening an existing
        // file whose rows came from a previous session (knownChunkCount >
        // 0, AddAsync never called on THIS instance) — GetOrCreateCollectionAsync
        // finds the existing on-disk collection by name regardless of which
        // call site creates the handle first.
        _collection ??= await _database.GetOrCreateCollectionAsync(CollectionName, queryVector.Length, cancellationToken);

        var request = new VectorSearchRequest { Embeddings = [Normalize(queryVector)] };
        var settings = new VectorSearchSettings { NumberOfResults = topK };
        var response = await _collection.SearchAsync(request, settings, cancellationToken);

        return response.Items.Select(item =>
        {
            var metadata = item.Metadata;
            var filePath = metadata is not null && metadata.TryGetValue(FilePathKey, out var fp) ? fp?.ToString() ?? string.Empty : string.Empty;
            var startLine = metadata is not null && metadata.TryGetValue(StartLineKey, out var sl) ? Convert.ToInt32(sl) : 0;
            var endLine = metadata is not null && metadata.TryGetValue(EndLineKey, out var el) ? Convert.ToInt32(el) : 0;
            var chunk = new CodeChunk(filePath, startLine, endLine, item.Text ?? string.Empty);
            var cosineDistance = (double)item.Distance * item.Distance / 2.0;
            return (chunk, cosineDistance);
        }).ToList();
    }

    public void Dispose() => _database.Dispose();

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
