using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Linq;
using System.Net.Http;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Evaluation;
using CodeAnalyzer.Research.Persistence;
using CodeAnalyzer.Research.Retrieval;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace CodeAnalyzer.Research.ViewModels;

/// <summary>
/// Chat-session management plus the dual-retrieval RAG pipeline itself —
/// mirrors the product app's own ChatViewModel closely (same session-list/
/// message-flow shape), except every "message" runs both Graph and Vector
/// retrieval and shows both answers side by side instead of one.
/// </summary>
public partial class ResearchChatViewModel : ObservableObject
{
    private readonly ResearchChatRepository _repository = new();

    private string? _repositoryPath;
    private ExperimentRunner? _runner;

    public ObservableCollection<ChatSessionSummary> Sessions { get; } = [];

    public ObservableCollection<TurnViewModel> Turns { get; } = [];

    // HasSelectedSession/CanSend both read SelectedSession/IsIndexed/IsSending
    // /NewMessageText — every one needs NotifyCanExecuteChangedFor here, or
    // the buttons get cached disabled at construction and never re-enable.
    // (Real bug, found the hard way in the product app's own ChatViewModel
    // earlier this session — not repeating it here.)
    [ObservableProperty]
    private ChatSessionSummary? _selectedSession;

    partial void OnSelectedSessionChanged(ChatSessionSummary? value)
    {
        RenameText = value?.Name ?? string.Empty;
        _ = LoadTurnsAsync();
        RenameCommand.NotifyCanExecuteChanged();
        DeleteCommand.NotifyCanExecuteChanged();
    }

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(SendCommand))]
    private string _newMessageText = string.Empty;

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(SendCommand))]
    private bool _isSending;

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(SendCommand))]
    private bool _isIndexed;

    [ObservableProperty]
    private string _renameText = string.Empty;

    [ObservableProperty]
    private string _statusText = string.Empty;

    // --- Stats panel: replaces the old fake dashboard. Real numbers only —
    // indexing stats come from ExperimentRunner.IndexAsync, comparison
    // stats are computed from research.db rows via ResearchChatRepository. ---

    [ObservableProperty]
    private bool _isStatsVisible;

    partial void OnIsStatsVisibleChanged(bool value)
    {
        if (value)
            RefreshAggregateStats();
    }

    [ObservableProperty]
    private IndexingStats? _indexingStats;

    public ObservableCollection<AggregateMethodStats> AggregateStats { get; } = [];

    private void RefreshAggregateStats()
    {
        AggregateStats.Clear();
        if (SelectedSession is null)
            return;

        foreach (var stats in _repository.GetAggregateStatsForSession(SelectedSession.Id))
            AggregateStats.Add(stats);
    }

    public void LoadForRepository(string repositoryPath)
    {
        _repositoryPath = repositoryPath;
        _runner = null;
        IsIndexed = false;
        IndexingStats = null;
        IsStatsVisible = false;
        Sessions.Clear();
        Turns.Clear();
        AggregateStats.Clear();

        foreach (var session in _repository.GetSessionsForRepository(repositoryPath))
            Sessions.Add(session);

        SelectedSession = Sessions.FirstOrDefault();
    }

    /// <summary>Called once, right after MainWindowViewModel finishes indexing both strategies — every chat turn afterward reuses this same runner without re-indexing.</summary>
    public void SetActiveRunner(ExperimentRunner runner)
    {
        _runner = runner;
        IsIndexed = true;
    }

    /// <summary>Real node/edge/chunk counts from the indexing run that just finished — see IndexingStats.</summary>
    public void SetIndexingStats(IndexingStats stats) => IndexingStats = stats;

    private async Task LoadTurnsAsync()
    {
        Turns.Clear();
        if (SelectedSession is null)
            return;

        foreach (var saved in _repository.GetTurnsForSession(SelectedSession.Id))
        {
            Turns.Add(new TurnViewModel
            {
                Question = saved.Question,
                Graph = ToAnswerViewModel(saved.QuestionId, saved.Graph),
                Vector = ToAnswerViewModel(saved.QuestionId, saved.Vector),
            });
        }

        if (IsStatsVisible)
            RefreshAggregateStats();
    }

    [RelayCommand]
    private void NewChat()
    {
        if (_repositoryPath is null)
            return;

        var name = $"Chat {DateTime.Now:g}";
        var id = _repository.CreateSession(_repositoryPath, name);
        Sessions.Insert(0, new ChatSessionSummary(id, name, DateTimeOffset.Now));
        SelectedSession = Sessions[0];
    }

    private bool HasSelectedSession() => SelectedSession is not null;

    [RelayCommand(CanExecute = nameof(HasSelectedSession))]
    private void Rename()
    {
        if (SelectedSession is null || string.IsNullOrWhiteSpace(RenameText))
            return;

        var name = RenameText.Trim();
        _repository.RenameSession(SelectedSession.Id, name);

        var index = Sessions.IndexOf(SelectedSession);
        if (index >= 0)
        {
            var renamed = SelectedSession with { Name = name };
            Sessions[index] = renamed;
            SelectedSession = renamed;
        }
    }

    [RelayCommand(CanExecute = nameof(HasSelectedSession))]
    private void Delete()
    {
        if (SelectedSession is null)
            return;

        var deleted = SelectedSession;
        _repository.DeleteSession(deleted.Id);
        Sessions.Remove(deleted);
        Turns.Clear();
        SelectedSession = Sessions.FirstOrDefault();
    }

    private bool CanSend() => IsIndexed && !IsSending && !string.IsNullOrWhiteSpace(NewMessageText);

    [RelayCommand(CanExecute = nameof(CanSend))]
    private async Task SendAsync()
    {
        if (string.IsNullOrWhiteSpace(NewMessageText) || _runner is null)
            return;

        if (SelectedSession is null)
            NewChat(); // auto-start a session, matching the product app's own "no separate New Chat click required" behavior

        if (SelectedSession is null)
            return;

        var question = NewMessageText.Trim();
        NewMessageText = string.Empty;

        await RunTurnAsync(new BenchmarkQuestion { Repository = _repositoryPath ?? string.Empty, Question = question });
    }

    /// <summary>Runs one question through both strategies and persists the turn — used by SendAsync (typed questions) and by "Load Benchmark" (auto-sent questions with ground truth).</summary>
    public async Task RunTurnAsync(BenchmarkQuestion question)
    {
        if (_runner is null || SelectedSession is null)
            return;

        IsSending = true;
        try
        {
            var results = await _runner.RunQuestionAsync(question);
            var graphResult = results.FirstOrDefault(r => r.Method == "Graph");
            var vectorResult = results.FirstOrDefault(r => r.Method == "Vector");
            if (graphResult is null || vectorResult is null)
                return;

            var expectedContextJson = question.ExpectedFiles.Count > 0 || question.ExpectedSymbols.Count > 0
                ? System.Text.Json.JsonSerializer.Serialize(new { question.ExpectedFiles, question.ExpectedSymbols, question.Difficulty })
                : null;

            var questionId = _repository.AddTurn(SelectedSession.Id, question.Question, expectedContextJson, graphResult, vectorResult);

            Turns.Add(new TurnViewModel
            {
                Question = question.Question,
                Graph = ToAnswerViewModel(questionId, graphResult, "Graph"),
                Vector = ToAnswerViewModel(questionId, vectorResult, $"Vector ({vectorResult.VectorBackend})"),
            });

            if (IsStatsVisible)
                RefreshAggregateStats();
        }
        catch (Exception ex)
        {
            StatusText = $"Couldn't get an answer: {ex.Message}";
        }
        finally
        {
            IsSending = false;
        }
    }

    private AnswerViewModel ToAnswerViewModel(string questionId, ExperimentResult result, string methodLabel) => new(_repository, questionId, result.Method)
    {
        MethodLabel = methodLabel,
        RetrievedSources = result.RetrievedSources,
        ContextTokens = result.ContextTokens,
        LatencyMs = result.LatencyMs,
        Answer = result.Answer,
        FilePrecision = result.FilePrecision,
        FileRecall = result.FileRecall,
        SymbolRecall = result.SymbolRecall,
        Score = result.Score,
    };

    // Setting Score here (when non-null) re-triggers AnswerViewModel's own
    // persist-on-change logic, writing back a score that was just read from
    // the same row — harmless (idempotent) but a real, known redundant
    // write on every reopen of an already-scored session. Not worth a
    // bypass mechanism for a research tool's minor inefficiency.
    private AnswerViewModel ToAnswerViewModel(string questionId, SavedAnswer saved) => new(_repository, questionId, saved.Method)
    {
        MethodLabel = saved.Method == "Graph" ? "Graph" : $"Vector ({saved.VectorBackend})",
        RetrievedSources = saved.Sources,
        ContextTokens = saved.ContextTokens,
        LatencyMs = saved.LatencyMs,
        Answer = saved.Answer,
        FilePrecision = saved.FilePrecision,
        FileRecall = saved.FileRecall,
        SymbolRecall = saved.SymbolRecall,
        Score = saved.Score,
    };
}
