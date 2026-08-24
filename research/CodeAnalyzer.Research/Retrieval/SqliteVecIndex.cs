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
/// near-identical vector, ~1.0 for an orthogonal one).
///
/// dataSource defaults to ":memory:" (session-only, as originally built);
/// passing a real file path (see VectorIndexCache) makes this reusable
/// across app restarts. vec0's own virtual table only stores the
/// embedding, never the chunk's file/lines/text, so a companion
/// chunk_metadata table carries that — without it, reopening an existing
/// file would find real vectors but have nothing to map a search hit back
/// to a CodeChunk. On construction, if that companion table already has
/// rows, they're loaded immediately so Count and search results are
/// correct before any AddAsync call — VectorRetrievalStrategy uses
/// Count > 0 at the very start of indexing to skip re-embedding entirely
/// when a cached index is reused this way.
/// </summary>
public sealed class SqliteVecIndex : IVectorIndex
{
    private readonly SqliteConnection _connection;
    private readonly Dictionary<long, CodeChunk> _chunksByRowId = [];
    private long _nextRowId = 1;
    private bool _tableCreated;

    public SqliteVecIndex(string? dataSource = null)
    {
        _connection = new SqliteConnection($"Data Source={dataSource ?? ":memory:"}");
        _connection.Open();
        _connection.EnableExtensions(true);
        _connection.LoadExtension("vec0");

        LoadExistingDataIfPresent();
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

            using (var command = _connection.CreateCommand())
            {
                command.Transaction = transaction;
                command.CommandText = "INSERT INTO vec_chunks(rowid, embedding) VALUES ($rowid, $embedding);";
                command.Parameters.AddWithValue("$rowid", rowId);
                command.Parameters.AddWithValue("$embedding", ToVectorLiteral(vector));
                command.ExecuteNonQuery();
            }

            using (var command = _connection.CreateCommand())
            {
                command.Transaction = transaction;
                command.CommandText = """
                    INSERT INTO chunk_metadata(rowid, file_path, start_line, end_line, text)
                    VALUES ($rowid, $filePath, $startLine, $endLine, $text);
                    """;
                command.Parameters.AddWithValue("$rowid", rowId);
                command.Parameters.AddWithValue("$filePath", chunk.FilePath);
                command.Parameters.AddWithValue("$startLine", chunk.StartLine);
                command.Parameters.AddWithValue("$endLine", chunk.EndLine);
                command.Parameters.AddWithValue("$text", chunk.Text);
                command.ExecuteNonQuery();
            }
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

        using (var command = _connection.CreateCommand())
        {
            command.CommandText = $"CREATE VIRTUAL TABLE vec_chunks USING vec0(embedding float[{dimensions}] distance_metric=cosine);";
            command.ExecuteNonQuery();
        }

        using (var command = _connection.CreateCommand())
        {
            command.CommandText = """
                CREATE TABLE chunk_metadata (
                    rowid INTEGER PRIMARY KEY,
                    file_path TEXT NOT NULL,
                    start_line INTEGER NOT NULL,
                    end_line INTEGER NOT NULL,
                    text TEXT NOT NULL
                );
                """;
            command.ExecuteNonQuery();
        }

        _tableCreated = true;
    }

    private void LoadExistingDataIfPresent()
    {
        using var checkCommand = _connection.CreateCommand();
        checkCommand.CommandText = "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'chunk_metadata';";
        if (checkCommand.ExecuteScalar() is not string)
            return; // fresh file (or :memory:) — nothing to reload.

        using var readCommand = _connection.CreateCommand();
        readCommand.CommandText = "SELECT rowid, file_path, start_line, end_line, text FROM chunk_metadata;";
        using var reader = readCommand.ExecuteReader();
        while (reader.Read())
        {
            var rowId = reader.GetInt64(0);
            _chunksByRowId[rowId] = new CodeChunk(reader.GetString(1), reader.GetInt32(2), reader.GetInt32(3), reader.GetString(4));
            if (rowId >= _nextRowId)
                _nextRowId = rowId + 1;
        }

        _tableCreated = true;
        Count = _chunksByRowId.Count;
    }

    private static string ToVectorLiteral(float[] vector) =>
        "[" + string.Join(",", vector.Select(v => v.ToString("R", CultureInfo.InvariantCulture))) + "]";
}
