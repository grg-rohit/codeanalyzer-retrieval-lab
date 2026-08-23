using System;
using System.Collections.Generic;
using System.Linq;

namespace CodeAnalyzer.Research.Evaluation;

/// <summary>
/// Deliberately simple set-overlap metrics — exact (case-insensitive) file
/// path matching for precision/recall against expected_files, and
/// substring containment for expected_symbols (a symbol like "AuthService"
/// is considered matched if any retrieved file path contains it, e.g.
/// "Services/AuthService.cs"). Not semantic, not fuzzy — this is a research
/// baseline metric, not a claim of ground truth; see
/// docs/research-methodology.md's "Limitations".
/// </summary>
public static class RetrievalMetrics
{
    /// <summary>NaN when there's nothing to compare against — don't fabricate a score for a question with no expected files.</summary>
    public static (double Precision, double Recall) ComputeByFiles(
        IReadOnlyList<string> retrievedFiles, IReadOnlyList<string> expectedFiles)
    {
        if (expectedFiles.Count == 0)
            return (double.NaN, double.NaN);

        var retrievedSet = new HashSet<string>(retrievedFiles, StringComparer.OrdinalIgnoreCase);
        var expectedSet = new HashSet<string>(expectedFiles, StringComparer.OrdinalIgnoreCase);
        var matched = retrievedSet.Count(r => expectedSet.Any(e => r.Contains(e, StringComparison.OrdinalIgnoreCase)));

        var precision = retrievedSet.Count == 0 ? 0 : (double)matched / retrievedSet.Count;
        var recall = (double)matched / expectedSet.Count;
        return (precision, recall);
    }

    /// <summary>Recall only — "was each expected symbol name found in some retrieved file's path" doesn't have a meaningful precision counterpart.</summary>
    public static double ComputeSymbolRecall(IReadOnlyList<string> retrievedFiles, IReadOnlyList<string> expectedSymbols)
    {
        if (expectedSymbols.Count == 0)
            return double.NaN;

        var matched = expectedSymbols.Count(symbol =>
            retrievedFiles.Any(file => file.Contains(symbol, StringComparison.OrdinalIgnoreCase)));
        return (double)matched / expectedSymbols.Count;
    }
}
