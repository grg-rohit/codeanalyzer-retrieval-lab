using System;
using System.IO;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;
using CodeAnalyzer.Desktop.Services;
using CodeAnalyzer.Desktop.Services.Graphify;
using CodeAnalyzer.Desktop.Services.Repositories;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace CodeAnalyzer.Desktop.ViewModels;

public partial class MainWindowViewModel : ObservableObject
{
    private readonly IFilePickerService _filePicker;
    private readonly IAppSettingsStore _settingsStore;
    private readonly IRepositoryRepository _repositoryRepository;
    private readonly ISnapshotRepository _snapshotRepository;
    private readonly IGraphifyService _graphifyService;
    private readonly ISourceTextIndexRepository _sourceTextIndexRepository;

    private RepositoryRecord? _currentRepository;
    private RepositorySnapshot? _currentSnapshot;

    public ChatViewModel Chat { get; }

    public MainWindowViewModel(
        IFilePickerService filePicker,
        IAppSettingsStore settingsStore,
        IRepositoryRepository repositoryRepository,
        ISnapshotRepository snapshotRepository,
        IGraphifyService graphifyService,
        ISourceTextIndexRepository sourceTextIndexRepository,
        ChatViewModel chat)
    {
        _filePicker = filePicker;
        _settingsStore = settingsStore;
        _repositoryRepository = repositoryRepository;
        _snapshotRepository = snapshotRepository;
        _graphifyService = graphifyService;
        _sourceTextIndexRepository = sourceTextIndexRepository;
        Chat = chat;
    }

    // ── Primary source: repository folder (always required) ────────────────────

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(BuildGraphCommand))]
    private string? _selectedPath;

    [ObservableProperty]
    private string _selectedPathDisplay = "No repository selected";

    [RelayCommand]
    private async Task SelectFolderAsync()
    {
        var path = await _filePicker.PickFolderAsync("Select a repository folder");
        if (path is null)
            return;

        if (!Directory.Exists(path))
        {
            StatusText = $"Selected folder no longer exists: {path}";
            return;
        }

        SelectedPath = path;
        SelectedPathDisplay = path;
        StatusText = string.Empty;
        IsGraphVisible = false;
        GraphSource = null;

        await _settingsStore.SetAsync(AppSettingsKeys.LastSelectedPath, path);
        await LoadRepositoryAndCachedSnapshotAsync(path);
    }

    // ── Additional source: an optional database, attached to the same build ────
    // Not a separate mode — Graphify's extract always operates on the
    // repository folder above; a database is extra input layered onto that.

    [ObservableProperty]
    private bool _includeDatabaseSource;

    [ObservableProperty]
    private bool _isSqlSchemaFileType = true;

    [ObservableProperty]
    private bool _isPostgresConnectionType;

    partial void OnIsSqlSchemaFileTypeChanged(bool value)
    {
        if (!value) return;
        IsPostgresConnectionType = false;
    }

    partial void OnIsPostgresConnectionTypeChanged(bool value)
    {
        if (!value) return;
        IsSqlSchemaFileType = false;
    }

    [ObservableProperty]
    private string? _databaseSchemaFilePath;

    [ObservableProperty]
    private string _databaseSchemaFilePathDisplay = "No file selected";

    [RelayCommand]
    private async Task SelectDatabaseSchemaFileAsync()
    {
        var path = await _filePicker.PickFileAsync("Select a SQL schema file", new[] { "sql" });
        if (path is null)
            return;

        DatabaseSchemaFilePath = path;
        DatabaseSchemaFilePathDisplay = path;
    }

    /// <summary>
    /// Deliberately NOT persisted to app_settings — it may carry a
    /// password, and there's no secure credential store yet (that's
    /// Phase 6). Re-entered each session until then.
    /// </summary>
    [ObservableProperty]
    private string? _databaseConnectionString;

    // ── Index state and status ──────────────────────────────────────────────────

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(OpenGraphCommand))]
    [NotifyCanExecuteChangedFor(nameof(UpdateIndexCommand))]
    private RepositoryIndexState _indexState = RepositoryIndexState.NotIndexed;

    [ObservableProperty]
    private string _buildGraphButtonLabel = "Build Graph";

    [ObservableProperty]
    private string _statusText = string.Empty;

    [ObservableProperty]
    private string _progressLog = string.Empty;

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(BuildGraphCommand))]
    [NotifyCanExecuteChangedFor(nameof(OpenGraphCommand))]
    [NotifyCanExecuteChangedFor(nameof(UpdateIndexCommand))]
    private bool _isBuilding;

    [ObservableProperty]
    private bool _isGraphVisible;

    [ObservableProperty]
    private Uri? _graphSource;

    /// <summary>
    /// Loads the last-used repository path from app_settings, called once
    /// from the View after construction (Window.Loaded) — kept out of the
    /// constructor since it's async.
    /// </summary>
    public async Task InitializeAsync()
    {
        var lastPath = await _settingsStore.GetAsync(AppSettingsKeys.LastSelectedPath);

        if (!string.IsNullOrEmpty(lastPath) && Directory.Exists(lastPath))
        {
            SelectedPath = lastPath;
            SelectedPathDisplay = lastPath;
        }
        else if (!string.IsNullOrEmpty(lastPath))
        {
            StatusText = $"Previously selected folder no longer exists: {lastPath}";
        }

        if (SelectedPath is not null)
            await LoadRepositoryAndCachedSnapshotAsync(SelectedPath);
    }

    /// <summary>
    /// Establishes the repository's stable identity, computes its index
    /// state (Phase 5 "Change detection"), and — when a valid cached
    /// snapshot exists — loads it directly. Never calls Graphify: opening
    /// a repository is not the same as indexing one.
    /// </summary>
    private async Task LoadRepositoryAndCachedSnapshotAsync(string path)
    {
        _currentRepository = await _repositoryRepository.FindOrCreateAsync(path);
        _currentSnapshot = await _snapshotRepository.GetLatestAsync(_currentRepository.Id);

        // Chat sessions belong to the repository, not to any one snapshot —
        // load them regardless of whether a graph has been built yet.
        await Chat.LoadForRepositoryAsync(_currentRepository.Id, _currentRepository.Name ?? path);
        Chat.SetActiveSnapshot(_currentSnapshot?.Id, _currentSnapshot?.GraphJsonPath);

        IndexState = ComputeIndexState(_currentSnapshot, path);
        BuildGraphButtonLabel = IndexState == RepositoryIndexState.NotIndexed ? "Build Graph" : "Rebuild Index";

        if (IndexState is RepositoryIndexState.NotIndexed or RepositoryIndexState.IndexUnavailable)
        {
            IsGraphVisible = false;
            GraphSource = null;
            StatusText = IndexState == RepositoryIndexState.NotIndexed
                ? "No graph has been built for this repository yet."
                : "This repository was indexed before, but the cached graph is missing or corrupt. Use Rebuild Index.";
            return;
        }

        GraphSource = new Uri(_currentSnapshot!.GraphHtmlPath!);
        IsGraphVisible = true;
        StatusText = IndexState == RepositoryIndexState.ModifiedSinceIndex
            ? $"Modified since index (last indexed {_currentSnapshot.IndexedAt.LocalDateTime:g}). Showing the cached graph — use Update Index to refresh."
            : $"Indexed ({_currentSnapshot.IndexedAt.LocalDateTime:g}).";
    }

    /// <summary>
    /// Git repositories: compares HEAD and working-tree cleanliness against
    /// what the snapshot recorded. Non-Git folders: no cheap staleness
    /// check yet (deferred — matches architecture.md's "exact fingerprint
    /// implementation can evolve later"), so an existing valid snapshot is
    /// trusted as still current.
    /// </summary>
    private static RepositoryIndexState ComputeIndexState(RepositorySnapshot? snapshot, string path)
    {
        if (snapshot is null)
            return RepositoryIndexState.NotIndexed;

        if (snapshot.GraphHtmlPath is null || !File.Exists(snapshot.GraphHtmlPath))
            return RepositoryIndexState.IndexUnavailable;

        var currentCommit = GitInfo.TryGetHeadCommit(path);
        if (currentCommit is not null)
        {
            if (currentCommit != snapshot.GitCommit)
                return RepositoryIndexState.ModifiedSinceIndex;
            if (GitInfo.IsWorkingTreeDirty(path))
                return RepositoryIndexState.ModifiedSinceIndex;
        }

        return RepositoryIndexState.Indexed;
    }

    // ── Actions ──────────────────────────────────────────────────────────────

    private bool CanBuildGraph() => !string.IsNullOrEmpty(SelectedPath) && !IsBuilding;

    /// <summary>Build Graph (first time) or Rebuild Index (forces a full rebuild) — same operation either way.</summary>
    [RelayCommand(CanExecute = nameof(CanBuildGraph))]
    private async Task BuildGraphAsync()
    {
        if (SelectedPath is null || _currentRepository is null)
            return;

        string? postgresDsn = null;
        string? sqlSchemaFilePath = null;
        var databaseDescriptor = "none";

        if (IncludeDatabaseSource)
        {
            if (IsPostgresConnectionType)
            {
                if (string.IsNullOrWhiteSpace(DatabaseConnectionString))
                {
                    StatusText = "Enter a PostgreSQL connection string, or turn off the database source.";
                    return;
                }
                postgresDsn = DatabaseConnectionString;
                databaseDescriptor = "postgres:" + DescribeDsnTarget(postgresDsn);
            }
            else
            {
                if (string.IsNullOrWhiteSpace(DatabaseSchemaFilePath))
                {
                    StatusText = "Select a SQL schema file, or turn off the database source.";
                    return;
                }
                sqlSchemaFilePath = DatabaseSchemaFilePath;
                databaseDescriptor = "sqlfile:" + Path.GetFileName(sqlSchemaFilePath);
            }
        }

        IndexState = RepositoryIndexState.Indexing;
        IsBuilding = true;
        ProgressLog = string.Empty;
        StatusText = "Building graph…";

        try
        {
            var snapshotId = Guid.NewGuid().ToString("n");
            var destinationDirectory = Services.Persistence.AppDataPaths.GetSnapshotDirectory(_currentRepository.Id, snapshotId);

            var progress = new Progress<string>(line => ProgressLog += line + "\n");

            var result = await _graphifyService.BuildGraphAsync(
                SelectedPath, destinationDirectory, progress, postgresDsn, sqlSchemaFilePath);

            if (!result.Success)
            {
                IndexState = RepositoryIndexState.IndexFailed;
                StatusText = $"Build failed ({result.ErrorCode}): {result.ErrorMessage}";
                return;
            }

            var gitCommit = GitInfo.TryGetHeadCommit(SelectedPath);
            var graphifyVersion = await _graphifyService.GetVersionAsync();
            var fingerprint = ContentFingerprint.Compute(SelectedPath, databaseDescriptor, gitCommit, graphifyVersion);

            _currentSnapshot = await _snapshotRepository.CreateAsync(
                _currentRepository.Id,
                gitCommit,
                fingerprint,
                databaseDescriptor,
                result.GraphJsonPath!,
                result.GraphHtmlPath!,
                string.IsNullOrEmpty(result.GraphReportPath) ? null : result.GraphReportPath);
            Chat.SetActiveSnapshot(_currentSnapshot.Id, _currentSnapshot.GraphJsonPath);
            await _sourceTextIndexRepository.ReplaceForSnapshotAsync(_currentSnapshot.Id, SelectedPath);

            GraphSource = new Uri(_currentSnapshot.GraphHtmlPath!);
            IsGraphVisible = true;
            IndexState = RepositoryIndexState.Indexed;
            BuildGraphButtonLabel = "Rebuild Index";
            StatusText = $"Graph built successfully (indexed {_currentSnapshot.IndexedAt.LocalDateTime:g}).";
        }
        finally
        {
            IsBuilding = false;
        }
    }

    private bool CanOpenOrUpdate() =>
        !IsBuilding && IndexState is RepositoryIndexState.Indexed or RepositoryIndexState.ModifiedSinceIndex;

    /// <summary>Loads the existing cached snapshot. No Graphify call.</summary>
    [RelayCommand(CanExecute = nameof(CanOpenOrUpdate))]
    private void OpenGraph()
    {
        if (_currentSnapshot?.GraphHtmlPath is null || !File.Exists(_currentSnapshot.GraphHtmlPath))
        {
            IndexState = RepositoryIndexState.IndexUnavailable;
            StatusText = "Cached graph is missing or corrupt. Use Rebuild Index.";
            return;
        }

        GraphSource = new Uri(_currentSnapshot.GraphHtmlPath);
        IsGraphVisible = true;
        StatusText = $"Opened cached graph (indexed {_currentSnapshot.IndexedAt.LocalDateTime:g}).";
    }

    /// <summary>
    /// Re-runs Graphify's incremental `update` (code changes only — it
    /// doesn't refresh a live database source; use Rebuild Index for that).
    /// </summary>
    [RelayCommand(CanExecute = nameof(CanOpenOrUpdate))]
    private async Task UpdateIndexAsync()
    {
        if (SelectedPath is null || _currentRepository is null || _currentSnapshot?.GraphJsonPath is null)
            return;

        IndexState = RepositoryIndexState.Indexing;
        IsBuilding = true;
        ProgressLog = string.Empty;
        StatusText = "Updating index…";

        try
        {
            var snapshotId = Guid.NewGuid().ToString("n");
            var destinationDirectory = Services.Persistence.AppDataPaths.GetSnapshotDirectory(_currentRepository.Id, snapshotId);

            var progress = new Progress<string>(line => ProgressLog += line + "\n");

            var result = await _graphifyService.UpdateGraphAsync(
                SelectedPath, _currentSnapshot.GraphJsonPath, destinationDirectory, progress);

            if (!result.Success)
            {
                IndexState = RepositoryIndexState.IndexFailed;
                StatusText = $"Update failed ({result.ErrorCode}): {result.ErrorMessage}";
                return;
            }

            var gitCommit = GitInfo.TryGetHeadCommit(SelectedPath);
            var graphifyVersion = await _graphifyService.GetVersionAsync();
            // Update only ever touches code, so the database descriptor carries
            // forward unchanged from whatever the snapshot being updated had.
            var fingerprint = ContentFingerprint.Compute(
                SelectedPath, _currentSnapshot.DatabaseDescriptor, gitCommit, graphifyVersion);

            _currentSnapshot = await _snapshotRepository.CreateAsync(
                _currentRepository.Id,
                gitCommit,
                fingerprint,
                _currentSnapshot.DatabaseDescriptor,
                result.GraphJsonPath!,
                result.GraphHtmlPath!,
                string.IsNullOrEmpty(result.GraphReportPath) ? null : result.GraphReportPath);
            Chat.SetActiveSnapshot(_currentSnapshot.Id, _currentSnapshot.GraphJsonPath);
            await _sourceTextIndexRepository.ReplaceForSnapshotAsync(_currentSnapshot.Id, SelectedPath);

            GraphSource = new Uri(_currentSnapshot.GraphHtmlPath!);
            IsGraphVisible = true;
            IndexState = RepositoryIndexState.Indexed;
            StatusText = $"Index updated (indexed {_currentSnapshot.IndexedAt.LocalDateTime:g}).";
        }
        finally
        {
            IsBuilding = false;
        }
    }

    /// <summary>Non-secret host/database name for the fingerprint — never the password.</summary>
    private static string DescribeDsnTarget(string dsn)
    {
        try
        {
            var uri = new Uri(dsn.Replace("postgresql://", "http://").Replace("postgres://", "http://"));
            return $"{uri.Host}{uri.AbsolutePath}";
        }
        catch
        {
            return "unknown";
        }
    }
}
