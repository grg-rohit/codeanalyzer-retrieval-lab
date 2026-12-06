using System;
using System.Collections.ObjectModel;
using System.ComponentModel;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace CodeAnalyzer.Research.ViewModels;

public partial class MainWindowViewModel
{
    [ObservableProperty] private string _selectedPage = "Research";
    [ObservableProperty] private bool _isSidebarExpanded = true;
    [ObservableProperty] private bool _isInspectorOpen = true;
    [ObservableProperty] private CodeAnalyzer.Research.Persistence.ChatSessionSummary? _sessionListSelection;
    [ObservableProperty] private string _sessionSearchText = string.Empty;
    [ObservableProperty] private string? _activeConfiguration;
    [ObservableProperty] private string? _activeConfigurationKey;
    [ObservableProperty] private DateTimeOffset? _lastIndexCompletedAt;
    [ObservableProperty] private bool _isBenchmarkRunning;
    [ObservableProperty] private string _benchmarkFileName = "No benchmark loaded";
    [ObservableProperty] private int _benchmarkTotal;
    [ObservableProperty] private int _benchmarkCompleted;
    [ObservableProperty] private int _benchmarkFailed;
    [ObservableProperty] private string _benchmarkStatus = "Ready";
    public ObservableCollection<CodeAnalyzer.Research.Persistence.ChatSessionSummary> FilteredSessions { get; } = [];
    public Func<string, string, Task<bool>>? ConfirmAsync { get; set; }

    public bool IsResearchPage => SelectedPage == "Research";
    public bool IsRepositoryPage => SelectedPage == "Repository";
    public bool IsSettingsPage => SelectedPage == "Settings";
    public bool IsStatisticsPage => SelectedPage == "Statistics";
    public bool IsBenchmarksPage => SelectedPage == "Benchmarks";
    public bool IsGraphPage => SelectedPage == "Graph";
    public string PageTitle => SelectedPage switch { "Research" => "Research workspace", "Graph" => "Graph explorer", _ => SelectedPage };
    public string RepositoryName => RepositoryPath is null ? "Select a repository" : Path.GetFileName(Path.TrimEndingDirectorySeparator(RepositoryPath));
    public bool IsOperationBusy => IsIndexing || Chat.IsSending || IsBenchmarkRunning || IsInstallingAnswerModel || IsInstallingGraphify || IsTestingAnswerConnection;
    public bool CanConfigure => !IsOperationBusy;
    public bool HasPendingConfiguration => ActiveConfigurationKey is not null && ActiveConfigurationKey != ConfigurationKey;
    public string ActiveConfigurationDisplay => ActiveConfiguration ?? "No active runner";
    public string ConfigurationNotice => HasPendingConfiguration ? "Configuration changed. Continue Index to apply before sending." : string.Empty;
    public string LastIndexedDisplay => LastIndexCompletedAt is { } time ? $"Last preparation: {time.LocalDateTime:g}. Source freshness is not automatically checked." : "No successful preparation in this launch.";
    public string DependencySummary => _dependenciesReady ? "Dependencies ready" : "Dependencies need attention";
    public int BenchmarkProcessed => BenchmarkCompleted + BenchmarkFailed;
    partial void OnBenchmarkCompletedChanged(int value) => OnPropertyChanged(nameof(BenchmarkProcessed));
    partial void OnBenchmarkFailedChanged(int value) => OnPropertyChanged(nameof(BenchmarkProcessed));
    partial void OnSessionListSelectionChanged(CodeAnalyzer.Research.Persistence.ChatSessionSummary? value)
    {
        if (value is not null && !IsOperationBusy) Chat.SelectedSession = value;
    }
    public double MaxStatsLatency => Math.Max(1, Chat.AggregateStats.Select(s => s.AvgLatencyMs).DefaultIfEmpty(1).Max());
    public double MaxStatsWords => Math.Max(1, Chat.AggregateStats.Select(s => s.AvgContextTokens).DefaultIfEmpty(1).Max());
    public int ProviderIndex
    {
        get => IsGeminiAnswerSelected ? 1 : IsOpenRouterAnswerSelected ? 2 : IsXaiAnswerSelected ? 3 : 0;
        set { if (value == 0) IsOllamaAnswerSelected = true; else if (value == 1) IsGeminiAnswerSelected = true; else if (value == 2) IsOpenRouterAnswerSelected = true; else if (value == 3) IsXaiAnswerSelected = true; }
    }
    private string ConfigurationKey => $"{RepositoryPath}|{AnswerProviderName}|{AnswerModel}|{EmbeddingModel}|{IsInMemoryBackendSelected}|{IsSqliteVecBackendSelected}|{IsFaissBackendSelected}|{IsLangChainBackendSelected}|{Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(AnswerApiKey)))}";

    private void InitializeWorkbench()
    {
        PropertyChanged += (_, e) => UpdateWorkbench(e.PropertyName);
        Chat.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName is nameof(Chat.IsSending) or nameof(Chat.IsIndexed)) UpdateWorkbench(null);
            if (e.PropertyName == nameof(Chat.SelectedSession)) SessionListSelection = Chat.SelectedSession;
        };
        Chat.Sessions.CollectionChanged += (_, _) => FilterSessions();
        Chat.AggregateStats.CollectionChanged += (_, _) => { OnPropertyChanged(nameof(MaxStatsLatency)); OnPropertyChanged(nameof(MaxStatsWords)); };
    }

    private void UpdateWorkbench(string? property)
    {
        if (property is nameof(IsOperationBusy) or nameof(CanConfigure) or nameof(HasPendingConfiguration)
            or nameof(ActiveConfigurationDisplay) or nameof(ConfigurationNotice) or nameof(LastIndexedDisplay)
            or nameof(RepositoryName) or nameof(DependencySummary) or nameof(ProviderIndex)) return;
        if (property is nameof(IsOllamaAnswerSelected) or nameof(IsGeminiAnswerSelected) or nameof(IsOpenRouterAnswerSelected) or nameof(IsXaiAnswerSelected)) OnPropertyChanged(nameof(ProviderIndex));
        if (property == nameof(RepositoryPath))
        {
            ActiveConfiguration = null;
            ActiveConfigurationKey = null;
            LastIndexCompletedAt = null;
        }
        foreach (var name in new[] { nameof(IsOperationBusy), nameof(CanConfigure), nameof(HasPendingConfiguration), nameof(ActiveConfigurationDisplay), nameof(ConfigurationNotice), nameof(LastIndexedDisplay), nameof(RepositoryName), nameof(DependencySummary) }) OnPropertyChanged(name);
        Chat.InputsLocked = IsIndexing || IsBenchmarkRunning || IsInstallingAnswerModel || IsInstallingGraphify || IsTestingAnswerConnection || HasPendingConfiguration;
        Chat.SessionActionsLocked = IsOperationBusy;
        IndexRepositoryCommand.NotifyCanExecuteChanged();
        RebuildIndexCommand.NotifyCanExecuteChanged();
        LoadBenchmarkCommand.NotifyCanExecuteChanged();
        SelectRepositoryCommand.NotifyCanExecuteChanged();
        InstallAnswerModelCommand.NotifyCanExecuteChanged();
        DeleteSessionCommand.NotifyCanExecuteChanged();
    }

    private void FilterSessions()
    {
        var selected = Chat.SelectedSession;
        FilteredSessions.Clear();
        foreach (var session in Chat.Sessions.Where(s => string.IsNullOrWhiteSpace(SessionSearchText)
                     || s.Name.Contains(SessionSearchText, StringComparison.OrdinalIgnoreCase)
                     || s.Repository.Contains(SessionSearchText, StringComparison.OrdinalIgnoreCase))) FilteredSessions.Add(session);
        SessionListSelection = selected;
    }
    partial void OnSessionSearchTextChanged(string value) => FilterSessions();
    partial void OnSelectedPageChanged(string value)
    {
        foreach (var name in new[] { nameof(IsResearchPage), nameof(IsRepositoryPage), nameof(IsSettingsPage), nameof(IsStatisticsPage), nameof(IsBenchmarksPage), nameof(IsGraphPage), nameof(PageTitle) }) OnPropertyChanged(name);
        Chat.IsStatsVisible = IsStatisticsPage;
    }
    [RelayCommand] private void Navigate(string page) => SelectedPage = page;
    [RelayCommand] private void ToggleSidebar() => IsSidebarExpanded = !IsSidebarExpanded;
    [RelayCommand] private void ToggleInspector() => IsInspectorOpen = !IsInspectorOpen;
    [RelayCommand] private void CloseGraph()
    {
        if (IsGraphPage) SelectedPage = "Research";
        else IsInspectorOpen = false;
    }
    private bool CanDeleteSession() => !IsOperationBusy && Chat.SelectedSession is not null;
    [RelayCommand(CanExecute = nameof(CanDeleteSession))] private async Task DeleteSessionAsync()
    {
        if (!IsOperationBusy && Chat.SelectedSession is { } session && ConfirmAsync is not null
            && await ConfirmAsync("Delete session?", $"Delete '{session.Name}' and its saved answers and scores? This cannot be undone.")
            && !IsOperationBusy && Chat.SelectedSession?.Id == session.Id) Chat.DeleteCommand.Execute(null);
    }
}
