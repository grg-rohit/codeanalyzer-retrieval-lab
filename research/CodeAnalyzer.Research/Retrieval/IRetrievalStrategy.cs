using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>
/// Common shape for every retrieval method under comparison — the
/// experiment runner drives every implementation identically, so the only
/// thing that differs between a "Graph RAG" run, a "Vector RAG" run, and a
/// "Direct" (no index) run is which strategy is plugged in.
/// </summary>
public interface IRetrievalStrategy
{
    /// <summary>"Graph" | "Vector" | "Direct" — used as the `method` column in retrieval_results/llm_answers.</summary>
    string Name { get; }

    Task IndexRepositoryAsync(string repositoryPath, CancellationToken cancellationToken = default);

    /// <summary>Retrieves and returns context text for one question. Updates what GetRetrievedSources() reports.</summary>
    Task<string> RetrieveContextAsync(string question, CancellationToken cancellationToken = default);

    /// <summary>Source file paths behind the most recent RetrieveContextAsync call.</summary>
    IReadOnlyList<string> GetRetrievedSources();

    /// <summary>Human-readable log lines describing how the most recent RetrieveContextAsync call worked internally — empty for strategies with nothing agentic to show (everything except Hybrid).</summary>
    IReadOnlyList<string> GetExecutionLog() => [];
}
