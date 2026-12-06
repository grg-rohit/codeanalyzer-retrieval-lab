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
/// Chat-session management plus the multi-retrieval RAG pipeline itself —
/// mirrors the product app's own ChatViewModel closely (same session-list/
/// message-flow shape), except every "message" runs every configured
/// retrieval method (Graph, Vector, and — since it's a no-op indexing
/// strategy, always available — Direct) and shows all their answers side
/// by side instead of one.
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

    [RelayCommand]
    private void DismissStatus() => StatusText = string.Empty;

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
    private bool _isCurrentChatStatsSelected = true;

    partial void OnIsCurrentChatStatsSelectedChanged(bool value)
    {
        if (value)
        {
            IsRepositoryStatsSelected = false;
            RefreshAggregateStats();
        }
    }

    [ObservableProperty]
    private bool _isRepositoryStatsSelected;

    partial void OnIsRepositoryStatsSelectedChanged(bool value)
    {
        if (value)
        {
            IsCurrentChatStatsSelected = false;
            RefreshAggregateStats();
        }
    }

    [ObservableProperty]
    private IndexingStats? _indexingStats;

    public ObservableCollection<AggregateMethodStats> AggregateStats { get; } = [];

    private void RefreshAggregateStats()
    {
        AggregateStats.Clear();
        if (SelectedSession is null)
            return;

        var statsList = IsRepositoryStatsSelected
            ? _repository.GetAggregateStatsForRepository(SelectedSession.Repository)
            : _repository.GetAggregateStatsForSession(SelectedSession.Id);

        foreach (var stats in statsList)
            AggregateStats.Add(stats);
    }

    /// <summary>
    /// Fresh, non-cached aggregate stats, scoped the same way the Stats
    /// panel is currently scoped (this session or the whole repository, per
    /// IsRepositoryStatsSelected) — recomputed directly from research.db,
    /// deliberately bypassing the AggregateStats collection above (which
    /// only refreshes when the Stats panel is opened, or after a turn if it
    /// was already open). Real bug found via a real export: ExportReportAsync
    /// used to read the cached AggregateStats directly, so a report exported
    /// without Stats having been (re)opened after later turns wrote out
    /// numbers computed from however many turns existed at the last
    /// refresh, while the same report's per-turn section always lists every
    /// turn — a visible mismatch (e.g. "Turns: 2" next to 7 real per-turn
    /// entries). Export should never be stale relative to what's actually
    /// in the database.
    /// </summary>
    public IReadOnlyList<AggregateMethodStats> GetFreshAggregateStats()
    {
        if (SelectedSession is null)
            return [];

        return IsRepositoryStatsSelected
            ? _repository.GetAggregateStatsForRepository(SelectedSession.Repository)
            : _repository.GetAggregateStatsForSession(SelectedSession.Id);
    }

    /// <summary>
    /// Called once, right after construction — Sessions spans every
    /// repository ever indexed here (not just whichever one happens to be
    /// currently selected), so the session list behaves like a normal chat
    /// app's conversation list: every past conversation is always visible
    /// and clickable, regardless of which repo is currently loaded.
    /// </summary>
    public void LoadAllSessions()
    {
        Sessions.Clear();
        foreach (var session in _repository.GetAllSessions())
            Sessions.Add(session);
    }

    /// <summary>
    /// A repository was explicitly selected by hand (Select Folder) —
    /// resets indexing state and, if this repository already has a
    /// session, selects its most recent one; otherwise clears the
    /// selection entirely (ready for New Chat). Sessions itself is never
    /// touched here — it's global, loaded once by LoadAllSessions.
    /// </summary>
    public void LoadForRepository(string repositoryPath)
    {
        PrepareForRepositorySwitch(repositoryPath);
        SelectedSession = Sessions.FirstOrDefault(s => s.Repository == repositoryPath);
    }

    /// <summary>
    /// A session for a DIFFERENT repository than the currently active one
    /// was just selected (see MainWindowViewModel's own handling of
    /// SelectedSession changes) — resets indexing state only, deliberately
    /// leaving Sessions/SelectedSession/Turns untouched so the click that
    /// triggered this doesn't get its own selection or just-loaded history
    /// clobbered out from under it.
    /// </summary>
    public void PrepareForRepositorySwitch(string repositoryPath)
    {
        _repositoryPath = repositoryPath;
        _runner = null;
        IsIndexed = false;
        IndexingStats = null;
        IsCurrentChatStatsSelected = true;
        AggregateStats.Clear();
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
        SelectedTurn = null;
        if (SelectedSession is null)
            return;

        foreach (var saved in _repository.GetTurnsForSession(SelectedSession.Id))
        {
            var turnVm = new TurnViewModel { Question = saved.Question, IsLoading = false };
            foreach (var answer in saved.Answers)
                turnVm.Answers.Add(ObserveAnswer(ToAnswerViewModel(saved.QuestionId, answer)));
            Turns.Add(turnVm);
            SelectedTurn = turnVm;
        }

        if (IsStatsVisible)
            RefreshAggregateStats();
    }

    [RelayCommand(CanExecute = nameof(CanManageSessions))]
    private void NewChat()
    {
        if (_repositoryPath is null)
            return;

        var name = $"Chat {DateTime.Now:g}";
        var id = _repository.CreateSession(_repositoryPath, name);
        Sessions.Insert(0, new ChatSessionSummary(id, name, _repositoryPath, DateTimeOffset.Now));
        SelectedSession = Sessions[0];
    }

    private bool CanManageSessions() => !SessionActionsLocked;
    private bool HasSelectedSession() => SelectedSession is not null && !SessionActionsLocked;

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

    private bool CanSend() => IsIndexed && !IsSending && !InputsLocked && !string.IsNullOrWhiteSpace(NewMessageText);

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

    /// <summary>
    /// Runs one question through every configured retrieval strategy and
    /// persists the turn — used by SendAsync (typed questions) and by
    /// "Load Benchmark" (auto-sent questions with ground truth). The
    /// question appears in Turns immediately (IsLoading true, Answers
    /// empty) rather than only once every method finishes, matching a
    /// normal chat UI. Each method adds its complete answer while later
    /// methods are still running; saving and scoring follow run completion.
    /// </summary>
    public async Task<bool> RunTurnAsync(BenchmarkQuestion question)
    {
        if (_runner is null || SelectedSession is null || IsSending)
            return false;

        var sessionId = SelectedSession.Id;
        IsSending = true;
        var pendingTurn = new TurnViewModel { Question = question.Question };
        Turns.Add(pendingTurn);
        SelectedTurn = pendingTurn;
        var completed = new List<ExperimentResult>();
        try
        {
            Exception? generationError = null;
            try
            {
                await _runner.RunQuestionAsync(question, onMethodCompleted: result =>
                {
                    completed.Add(result);
                    pendingTurn.Answers.Add(ObserveAnswer(ToAnswerViewModel(string.Empty, result, MethodLabelFor(result.Method, result.VectorBackend))));
                    pendingTurn.ExecutionStatus = $"{completed.Count} method(s) complete. {result.Method} is ready; remaining methods are running.";
                });
            }
            catch (Exception ex) { generationError = ex; }

            if (completed.Count == 0)
            {
                Turns.Remove(pendingTurn);
                SelectedTurn = Turns.LastOrDefault();
                if (generationError is not null) StatusText = $"Couldn't get an answer: {generationError.Message}";
                return false;
            }

            var expectedContextJson = question.ExpectedFiles.Count > 0 || question.ExpectedSymbols.Count > 0
                ? System.Text.Json.JsonSerializer.Serialize(new { question.ExpectedFiles, question.ExpectedSymbols, question.Difficulty })
                : null;

            var questionId = _repository.AddTurn(sessionId, question.Question, expectedContextJson, completed);

            foreach (var answer in pendingTurn.Answers) answer.AttachToSavedQuestion(questionId);
            pendingTurn.IsLoading = false;
            pendingTurn.ExecutionStatus = generationError is null
                ? $"Completed {completed.Count} methods."
                : $"Stopped after {completed.Count} completed methods.";
            if (generationError is not null)
                StatusText = $"A later method failed: {generationError.Message}. Completed answers were saved.";

            if (IsStatsVisible)
                RefreshAggregateStats();
            return generationError is null;
        }
        catch (Exception ex)
        {
            if (completed.Count == 0)
            {
                Turns.Remove(pendingTurn);
                SelectedTurn = Turns.LastOrDefault();
            }
            pendingTurn.IsLoading = false;
            pendingTurn.ExecutionStatus = "Completed answers could not be saved.";
            StatusText = $"Couldn't save the turn: {ex.Message}. Visible answers are not saved; scoring is unavailable.";
            return false;
        }
        finally
        {
            IsSending = false;
        }
    }

    /// <summary>"Graph" / "Direct" show as-is; "Vector" gets its backend appended, since which vector index ran is itself part of the comparison.</summary>
    private AnswerViewModel ObserveAnswer(AnswerViewModel answer)
    {
        answer.ScoreChanged += (_, _) => { if (IsStatsVisible) RefreshAggregateStats(); };
        return answer;
    }

    private static string MethodLabelFor(string method, string? vectorBackend) =>
        method == "Vector" ? $"Vector ({vectorBackend})" : method;

    private AnswerViewModel ToAnswerViewModel(string questionId, ExperimentResult result, string methodLabel) => new(_repository, questionId, result.Method, result.Score)
    {
        MethodLabel = methodLabel,
        RetrievedSources = result.RetrievedSources,
        ContextTokens = result.ContextTokens,
        LatencyMs = result.LatencyMs,
        Answer = result.Answer,
        FilePrecision = result.FilePrecision,
        FileRecall = result.FileRecall,
        SymbolRecall = result.SymbolRecall,
        ExecutionLog = result.ExecutionLog,
    };

    // Hydration preserves zero versus null without writing scores back on reopen.
    private AnswerViewModel ToAnswerViewModel(string questionId, SavedAnswer saved) => new(_repository, questionId, saved.Method, saved.Score)
    {
        MethodLabel = MethodLabelFor(saved.Method, saved.VectorBackend),
        RetrievedSources = saved.Sources,
        ContextTokens = saved.ContextTokens,
        LatencyMs = saved.LatencyMs,
        Answer = saved.Answer,
        FilePrecision = saved.FilePrecision,
        FileRecall = saved.FileRecall,
        SymbolRecall = saved.SymbolRecall,
        ExecutionLog = saved.ExecutionLog,
    };
}
