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

    // Guards against re-persisting settings while InitializeAsync is
    // applying values it just loaded from those same settings.
    private bool _isInitializing;

    private RepositoryRecord? _currentRepository;

    public MainWindowViewModel(
        IFilePickerService filePicker,
        IAppSettingsStore settingsStore,
        IRepositoryRepository repositoryRepository,
        ISnapshotRepository snapshotRepository,
        IGraphifyService graphifyService)
    {
        _filePicker = filePicker;
        _settingsStore = settingsStore;
        _repositoryRepository = repositoryRepository;
        _snapshotRepository = snapshotRepository;
        _graphifyService = graphifyService;
    }

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(BuildGraphCommand))]
    private string? _selectedPath;

    [ObservableProperty]
    private string _selectedPathDisplay = "No source selected";

    [ObservableProperty]
    private SourceScope _selectedScope = SourceScope.Files;

    // Three mutually-exclusive bools instead of a value converter, so the
    // RadioButtons in MainWindow.axaml can bind IsChecked directly.
    [ObservableProperty]
    private bool _isFilesScope = true;

    [ObservableProperty]
    private bool _isDatabaseScope;

    [ObservableProperty]
    private bool _isCombinedScope;

    partial void OnIsFilesScopeChanged(bool value)
    {
        if (!value) return;
        SelectedScope = SourceScope.Files;
        IsDatabaseScope = false;
        IsCombinedScope = false;
        PersistScopeIfReady();
    }

    partial void OnIsDatabaseScopeChanged(bool value)
    {
        if (!value) return;
        SelectedScope = SourceScope.Database;
        IsFilesScope = false;
        IsCombinedScope = false;
        PersistScopeIfReady();
    }

    partial void OnIsCombinedScopeChanged(bool value)
    {
        if (!value) return;
        SelectedScope = SourceScope.FilesAndDatabase;
        IsFilesScope = false;
        IsDatabaseScope = false;
        PersistScopeIfReady();
    }

    [ObservableProperty]
    private string _statusText = string.Empty;

    [ObservableProperty]
    private string _progressLog = string.Empty;

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(BuildGraphCommand))]
    private bool _isBuilding;

    [ObservableProperty]
    private bool _isGraphVisible;

    [ObservableProperty]
    private Uri? _graphSource;

    /// <summary>
    /// Loads the last-used path/scope from app_settings, called once from
    /// the View after construction (Window.Loaded) — kept out of the
    /// constructor since it's async.
    /// </summary>
    public async Task InitializeAsync()
    {
        _isInitializing = true;
        try
        {
            var lastPath = await _settingsStore.GetAsync(AppSettingsKeys.LastSelectedPath);
            var lastScope = await _settingsStore.GetAsync(AppSettingsKeys.LastSelectedScope);

            if (lastScope is not null && Enum.TryParse<SourceScope>(lastScope, out var scope))
            {
                IsFilesScope = scope == SourceScope.Files;
                IsDatabaseScope = scope == SourceScope.Database;
                IsCombinedScope = scope == SourceScope.FilesAndDatabase;
            }

            if (!string.IsNullOrEmpty(lastPath) && (Directory.Exists(lastPath) || File.Exists(lastPath)))
            {
                SelectedPath = lastPath;
                SelectedPathDisplay = lastPath;
            }
            else if (!string.IsNullOrEmpty(lastPath))
            {
                StatusText = $"Previously selected path no longer exists: {lastPath}";
            }
        }
        finally
        {
            _isInitializing = false;
        }

        if (SelectedPath is not null)
            await LoadRepositoryAndCachedSnapshotAsync(SelectedPath);
    }

    [RelayCommand]
    private async Task SelectFolderAsync()
    {
        var path = await _filePicker.PickFolderAsync("Select a repository folder");
        if (path is null)
            return;

        await ApplySelectionAsync(path);
    }

    [RelayCommand]
    private async Task SelectFileAsync()
    {
        // SQL schema files are the only file-based source today; more
        // single-file inputs may be added as Phase 4 (database scope)
        // confirms Graphify's real capabilities.
        var path = await _filePicker.PickFileAsync("Select a file", new[] { "sql" });
        if (path is null)
            return;

        await ApplySelectionAsync(path);
    }

    private async Task ApplySelectionAsync(string path)
    {
        var exists = Directory.Exists(path) || File.Exists(path);
        if (!exists)
        {
            StatusText = $"Selected path no longer exists: {path}";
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

    /// <summary>
    /// Establishes the repository's stable identity, then — per Phase 3's
    /// "cached startup behavior" — checks for an existing snapshot and
    /// opens it directly rather than re-running Graphify.
    /// </summary>
    private async Task LoadRepositoryAndCachedSnapshotAsync(string path)
    {
        _currentRepository = await _repositoryRepository.FindOrCreateAsync(path);

        var snapshot = await _snapshotRepository.GetLatestAsync(_currentRepository.Id);
        if (snapshot?.GraphHtmlPath is null || !File.Exists(snapshot.GraphHtmlPath))
        {
            StatusText = "No graph has been built for this repository yet.";
            return;
        }

        GraphSource = new Uri(snapshot.GraphHtmlPath);
        IsGraphVisible = true;
        StatusText = $"Cached graph available (indexed {snapshot.IndexedAt.LocalDateTime:g}).";
    }

    private void PersistScopeIfReady()
    {
        if (_isInitializing)
            return;

        _ = _settingsStore.SetAsync(AppSettingsKeys.LastSelectedScope, SelectedScope.ToString());
    }

    private bool CanBuildGraph() => !string.IsNullOrEmpty(SelectedPath) && !IsBuilding;

    [RelayCommand(CanExecute = nameof(CanBuildGraph))]
    private async Task BuildGraphAsync()
    {
        if (SelectedPath is null || _currentRepository is null)
            return;

        if (SelectedScope != SourceScope.Files)
        {
            StatusText = $"{SelectedScope} scope isn't wired up yet (Phase 4). Only Files works right now.";
            return;
        }

        IsBuilding = true;
        ProgressLog = string.Empty;
        StatusText = "Building graph…";

        try
        {
            var snapshotId = Guid.NewGuid().ToString("n");
            var destinationDirectory = Services.Persistence.AppDataPaths.GetSnapshotDirectory(_currentRepository.Id, snapshotId);

            var progress = new Progress<string>(line => ProgressLog += line + "\n");

            var result = await _graphifyService.BuildGraphAsync(SelectedPath, destinationDirectory, progress);

            if (!result.Success)
            {
                StatusText = $"Build failed ({result.ErrorCode}): {result.ErrorMessage}";
                return;
            }

            var gitCommit = GitInfo.TryGetHeadCommit(SelectedPath);
            var graphifyVersion = await _graphifyService.GetVersionAsync();
            var fingerprint = ContentFingerprint.Compute(SelectedPath, SelectedScope, gitCommit, graphifyVersion);

            var snapshot = await _snapshotRepository.CreateAsync(
                _currentRepository.Id,
                gitCommit,
                fingerprint,
                result.GraphJsonPath!,
                result.GraphHtmlPath!,
                string.IsNullOrEmpty(result.GraphReportPath) ? null : result.GraphReportPath);

            GraphSource = new Uri(snapshot.GraphHtmlPath!);
            IsGraphVisible = true;
            StatusText = $"Graph built successfully (indexed {snapshot.IndexedAt.LocalDateTime:g}).";
        }
        finally
        {
            IsBuilding = false;
        }
    }
}
