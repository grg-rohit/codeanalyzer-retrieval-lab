using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Embeddings;
using Microsoft.Data.Sqlite;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>
/// Real ANN-capable vector search via the sqlite-vec SQLite extension.
/// Verified directly against a live loaded extension on this machine
/// before writing this class: LoadExtension("vec0"), CREATE VIRTUAL TABLE
/// ... USING vec0(... distance_metric=cosine), and a MATCH-based KNN query
/// all confirmed working with real vectors (cosine distance ~0 for a
/// near-identical vector, ~1.0 for an orthogonal one). A fresh in-memory
/// SQLite database per experiment run — this index only needs to live for
/// one run, same as InMemoryVectorIndex.
/// </summary>
public sealed class SqliteVecIndex : IVectorIndex
{
    private readonly SqliteConnection _connection;
    private readonly Dictionary<long, CodeChunk> _chunksByRowId = [];
    private long _nextRowId = 1;
    private bool _tableCreated;

    public SqliteVecIndex()
    {
        _connection = new SqliteConnection("Data Source=:memory:");
        _connection.Open();
        _connection.EnableExtensions(true);
        _connection.LoadExtension("vec0");
    }

    public string BackendName => "sqlite-vec";

    public int Count { get; private set; }

    public Task AddAsync(IReadOnlyList<(CodeChunk Chunk, float[] Vector)> items, CancellationToken cancellationToken = default)
    {
        if (items.Count == 0)
            return Task.CompletedTask;

        EnsureTable(items[0].Vector.Length);
        Count += items.Count;

        using var transaction = _connection.BeginTransaction();
        foreach (var (chunk, vector) in items)
        {
            var rowId = _nextRowId++;
            _chunksByRowId[rowId] = chunk;

            using var command = _connection.CreateCommand();
            command.Transaction = transaction;
            command.CommandText = "INSERT INTO vec_chunks(rowid, embedding) VALUES ($rowid, $embedding);";
            command.Parameters.AddWithValue("$rowid", rowId);
            command.Parameters.AddWithValue("$embedding", ToVectorLiteral(vector));
            command.ExecuteNonQuery();
        }
        transaction.Commit();

        return Task.CompletedTask;
    }

    public Task<IReadOnlyList<(CodeChunk Chunk, double Distance)>> SearchAsync(
        float[] queryVector, int topK, CancellationToken cancellationToken = default)
    {
        using var command = _connection.CreateCommand();
        command.CommandText = """
            SELECT rowid, distance FROM vec_chunks
            WHERE embedding MATCH $query
            ORDER BY distance LIMIT $topK;
            """;
        command.Parameters.AddWithValue("$query", ToVectorLiteral(queryVector));
        command.Parameters.AddWithValue("$topK", topK);

        var results = new List<(CodeChunk, double)>();
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            var rowId = reader.GetInt64(0);
            var distance = reader.GetDouble(1);
            if (_chunksByRowId.TryGetValue(rowId, out var chunk))
                results.Add((chunk, distance));
        }

        return Task.FromResult<IReadOnlyList<(CodeChunk, double)>>(results);
    }

    public void Dispose() => _connection.Dispose();

    private void EnsureTable(int dimensions)
    {
        if (_tableCreated)
            return;

        using var command = _connection.CreateCommand();
        command.CommandText = $"CREATE VIRTUAL TABLE vec_chunks USING vec0(embedding float[{dimensions}] distance_metric=cosine);";
        command.ExecuteNonQuery();
        _tableCreated = true;
    }

    private static string ToVectorLiteral(float[] vector) =>
        "[" + string.Join(",", vector.Select(v => v.ToString("R", CultureInfo.InvariantCulture))) + "]";
}
