using System.Collections.Generic;

namespace CodeAnalyzer.Research.Evaluation;

public sealed class ExperimentResult
{
    public required string Method { get; init; } // "Graph" | "Vector"

    public required string Question { get; init; }

    public required IReadOnlyList<string> RetrievedSources { get; init; }

    public required int ContextTokens { get; init; }

    public required long LatencyMs { get; init; }

    public required string Answer { get; init; }

    /// <summary>"in-memory" | "sqlite-vec" for Vector results; null for Graph (no vector backend involved).</summary>
    public string? VectorBackend { get; init; }

    /// <summary>NaN when the question has no expected_files to compare against.</summary>
    public double FilePrecision { get; init; }

    public double FileRecall { get; init; }

    /// <summary>NaN when the question has no expected_symbols.</summary>
    public double SymbolRecall { get; init; }

    /// <summary>0-3 human score, null until scored — see phases.md's "Human evaluation".</summary>
    public int? Score { get; set; }

    /// <summary>Tool-execution log for agentic strategies (Hybrid) — empty for everything else.</summary>
    public IReadOnlyList<string> ExecutionLog { get; init; } = [];
}
