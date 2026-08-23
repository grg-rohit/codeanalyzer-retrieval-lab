namespace CodeAnalyzer.Research.ViewModels;

/// <summary>One chat turn — a question plus its Graph and Vector answers, shown side by side.</summary>
public sealed class TurnViewModel
{
    public required string Question { get; init; }

    public required AnswerViewModel Graph { get; init; }

    public required AnswerViewModel Vector { get; init; }
}
