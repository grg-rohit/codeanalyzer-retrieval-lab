using System;
using System.Collections.Generic;
using CodeAnalyzer.Research.Persistence;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace CodeAnalyzer.Research.ViewModels;

/// <summary>One method's (Graph or Vector) result for one chat turn — displayed as one card next to its counterpart.</summary>
public sealed partial class AnswerViewModel(ResearchChatRepository repository, string questionId, string method, int? initialScore = null) : ObservableObject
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
    private int? _score = initialScore;
    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(SetScoreCommand))]
    private bool _isPersisted = !string.IsNullOrEmpty(questionId);

    public void AttachToSavedQuestion(string savedQuestionId)
    {
        questionId = savedQuestionId;
        IsPersisted = true;
    }

    /// <summary>Persists as soon as it's set — the turn itself already saved when the answer arrived, so a score is an update, not part of the original insert.</summary>
    partial void OnScoreChanged(int? value)
    {
        if (IsPersisted && value is int score)
            repository.UpdateScore(questionId, method, score);
        OnPropertyChanged(nameof(ScoreLabel));
        OnPropertyChanged(nameof(IsScoreZero)); OnPropertyChanged(nameof(IsScoreOne));
        OnPropertyChanged(nameof(IsScoreTwo)); OnPropertyChanged(nameof(IsScoreThree));
        ScoreChanged?.Invoke(this, EventArgs.Empty);
    }

    public event EventHandler? ScoreChanged;
    [ObservableProperty] private string _selectionRole = "Available";
    public string ScoreLabel => Score is int score ? $"Score {score}" : "Unscored";
    public bool IsScoreZero => Score == 0;
    public bool IsScoreOne => Score == 1;
    public bool IsScoreTwo => Score == 2;
    public bool IsScoreThree => Score == 3;
    public int SourceCount => RetrievedSources.Count;
    public string RetrievalDisplay => $"{LatencyMs / 1000.0:F2} s";
    public string ContextDisplay => $"{ContextTokens:N0} words";
    public string MethodKey => method;
    public string Letter => method switch { "Graph" => "A", "Vector" => "B", "Direct" => "C", "Vector+Graph (Agentic)" => "D", _ => "E" };
    public string MethodColor => method switch { "Graph" => "#A78BFA", "Vector" => "#60A5FA", "Direct" => "#E9A45B", "Vector+Graph (Agentic)" => "#36B98B", _ => "#50B9CC" };
    public string PrecisionDisplay => double.IsNaN(FilePrecision) ? "N/A" : FilePrecision.ToString("F2");
    public string RecallDisplay => double.IsNaN(FileRecall) ? "N/A" : FileRecall.ToString("F2");
    public string SymbolDisplay => double.IsNaN(SymbolRecall) ? "N/A" : SymbolRecall.ToString("F2");

    [RelayCommand(CanExecute = nameof(IsPersisted))]
    private void SetScore(string value) => Score = int.Parse(value);

    public string SourcesDisplay => RetrievedSources.Count == 0 ? "(none)" : string.Join(Environment.NewLine, RetrievedSources);

    public string MetricsDisplay
    {
        get
        {
            var parts = new List<string> { $"{ContextTokens} words", $"Retrieval {LatencyMs}ms" };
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
