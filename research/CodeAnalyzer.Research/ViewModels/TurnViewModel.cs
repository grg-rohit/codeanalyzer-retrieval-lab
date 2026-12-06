using System.Collections.ObjectModel;
using System.Collections.Generic;
using System.Linq;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace CodeAnalyzer.Research.ViewModels;

/// <summary>
/// One chat turn — a question plus one answer per retrieval method that
/// ran (Graph, Vector, Direct, ...), shown side by side. Added to the
/// transcript the moment a question is sent, with IsLoading true and
/// Answers empty, so the question appears immediately (matching a normal
/// chat UI) rather than only once every method finishes; Answers fills in
/// and IsLoading flips false once the full multi-method round trip
/// completes.
/// </summary>
public sealed partial class TurnViewModel : ObservableObject
{
    public TurnViewModel()
    {
        Answers.CollectionChanged += (_, _) =>
        {
            PrimaryAnswer ??= Answers.FirstOrDefault();
            SecondaryAnswer ??= Answers.FirstOrDefault(a => a != PrimaryAnswer);
            RefreshComparison();
        };
    }
    public required string Question { get; init; }

    public ObservableCollection<AnswerViewModel> Answers { get; } = [];

    [ObservableProperty]
    private bool _isLoading = true;
    [ObservableProperty] private string _executionStatus = "Running methods sequentially…";

    [ObservableProperty] private AnswerViewModel? _primaryAnswer;
    [ObservableProperty] private AnswerViewModel? _secondaryAnswer;
    [ObservableProperty] private string _comparisonMode = "Compare";
    [ObservableProperty] private bool _compactAnswers;
    private bool _swapping;
    partial void OnPrimaryAnswerChanged(AnswerViewModel? oldValue, AnswerViewModel? newValue)
    {
        if (!_swapping && newValue == SecondaryAnswer && newValue is not null)
        { _swapping = true; SecondaryAnswer = oldValue; _swapping = false; }
        RefreshComparison();
    }
    partial void OnSecondaryAnswerChanged(AnswerViewModel? oldValue, AnswerViewModel? newValue)
    {
        if (!_swapping && newValue == PrimaryAnswer && newValue is not null)
        { _swapping = true; PrimaryAnswer = oldValue; _swapping = false; }
        RefreshComparison();
    }
    partial void OnComparisonModeChanged(string value) => RefreshComparison();
    partial void OnCompactAnswersChanged(bool value) => OnPropertyChanged(nameof(AnswerColumns));
    public bool IsAllResults => ComparisonMode == "All";
    public bool IsReading => !IsAllResults;
    public bool IsComparing => ComparisonMode == "Compare";
    public int AnswerColumns => ComparisonMode == "Compare" && SecondaryAnswer is not null && !CompactAnswers ? 2 : 1;
    public IEnumerable<AnswerViewModel> VisibleAnswers
    {
        get
        {
            if (PrimaryAnswer is not null) yield return PrimaryAnswer;
            if (ComparisonMode == "Compare" && SecondaryAnswer is not null && SecondaryAnswer != PrimaryAnswer) yield return SecondaryAnswer;
        }
    }
    [RelayCommand] private void SelectMethod(AnswerViewModel answer)
    {
        PrimaryAnswer = answer;
        if (IsAllResults) ComparisonMode = "Single";
    }
    [RelayCommand] private void SetMode(string mode) => ComparisonMode = mode;
    private void RefreshComparison()
    {
        foreach (var answer in Answers)
            answer.SelectionRole = IsAllResults ? "Available" : answer == PrimaryAnswer ? "Primary" : IsComparing && answer == SecondaryAnswer ? "Comparison" : "Available";
        OnPropertyChanged(nameof(IsAllResults)); OnPropertyChanged(nameof(IsReading));
        OnPropertyChanged(nameof(IsComparing));
        OnPropertyChanged(nameof(AnswerColumns)); OnPropertyChanged(nameof(VisibleAnswers));
    }
}
