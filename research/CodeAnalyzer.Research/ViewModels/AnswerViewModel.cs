using System.Collections.Generic;
using CodeAnalyzer.Research.Persistence;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace CodeAnalyzer.Research.ViewModels;

/// <summary>One method's (Graph or Vector) result for one chat turn — displayed as one card next to its counterpart.</summary>
public sealed partial class AnswerViewModel(ResearchChatRepository repository, string questionId, string method) : ObservableObject
{
    public required string MethodLabel { get; init; } // "Graph" or "Vector (in-memory)" / "Vector (sqlite-vec)"

    public required IReadOnlyList<string> RetrievedSources { get; init; }

    public required int ContextTokens { get; init; }

    public required long LatencyMs { get; init; }

    public required string Answer { get; init; }

    public double FilePrecision { get; init; }

    public double FileRecall { get; init; }

    public double SymbolRecall { get; init; }

    public required IReadOnlyList<string> ExecutionLog { get; init; }

    public bool HasExecutionLog => ExecutionLog.Count > 0;

    [ObservableProperty]
    private int? _score;

    /// <summary>Persists as soon as it's set — the turn itself already saved when the answer arrived, so a score is an update, not part of the original insert.</summary>
    partial void OnScoreChanged(int? value)
    {
        if (value is int score)
            repository.UpdateScore(questionId, method, score);
    }

    [RelayCommand]
    private void SetScore(string value) => Score = int.Parse(value);

    public string SourcesDisplay => RetrievedSources.Count == 0 ? "(none)" : string.Join(", ", RetrievedSources);

    public string MetricsDisplay
    {
        get
        {
            var parts = new List<string> { $"{ContextTokens} tokens", $"{LatencyMs}ms" };
            if (!double.IsNaN(FilePrecision))
                parts.Add($"precision {FilePrecision:F2}");
            if (!double.IsNaN(FileRecall))
                parts.Add($"recall {FileRecall:F2}");
            if (!double.IsNaN(SymbolRecall))
                parts.Add($"symbol recall {SymbolRecall:F2}");
            return string.Join("  ·  ", parts);
        }
    }
}
