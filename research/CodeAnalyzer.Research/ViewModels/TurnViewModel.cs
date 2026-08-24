using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;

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
    public required string Question { get; init; }

    public ObservableCollection<AnswerViewModel> Answers { get; } = [];

    [ObservableProperty]
    private bool _isLoading = true;
}
