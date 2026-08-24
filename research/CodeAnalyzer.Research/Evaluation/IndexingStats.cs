namespace CodeAnalyzer.Research.Evaluation;

/// <summary>
/// Real numbers captured once per "Index Repository" click — powers the
/// Stats panel's indexing section. Graph fields are null if graph.json
/// couldn't be read (see GraphRetrievalStrategy.TryReadGraphStats).
/// </summary>
public sealed record IndexingStats(
    int? GraphNodes,
    int? GraphEdges,
    int? GraphCommunities,
    long GraphIndexingMs,
    int VectorChunks,
    string VectorBackend,
    long VectorIndexingMs,
    long HybridIndexingMs,
    int GraphSymbolChunks,
    long GraphSymbolIndexingMs);
