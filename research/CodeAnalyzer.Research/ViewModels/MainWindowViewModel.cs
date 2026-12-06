using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Evaluation;
using CodeAnalyzer.Research.Models;
using CodeAnalyzer.Research.Persistence;
using CodeAnalyzer.Research.Retrieval;
using CodeAnalyzer.Research.Services;
using CodeAnalyzer.Research.Services.Credentials;
using CodeAnalyzer.Research.Services.Providers;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace CodeAnalyzer.Research.ViewModels;

public partial class MainWindowViewModel : ObservableObject
{
    private readonly IFilePickerService _filePicker;
    private readonly ICredentialStore _credentialStore = CredentialStoreFactory.Create();
    private HttpClient? _httpClient;
    private IVectorIndex? _currentVectorIndex;
    private string? _currentVectorIndexEmbeddingModel; // which EmbeddingModel _currentVectorIndex was built for — a same-session retry only reuses it when this still matches

    public MainWindowViewModel(IFilePickerService filePicker, bool initialize = true)
    {
        _filePicker = filePicker;
        Chat = new ResearchChatViewModel();
        InitializeWorkbench();
        Chat.PropertyChanged += OnChatPropertyChanged;
        if (initialize)
        {
            _ = LoadAnswerProviderStateAsync();
            _ = InitializeAsync();
        }
    }

    public ResearchChatViewModel Chat { get; }

    /// <summary>
    /// Loads every past session (across every repository) up front, then
    /// auto-selects the most recent one — Sessions is ordered newest-first,
    /// so this is "reopen where you left off" the same way the product app
    /// remembers and reopens its last repository on startup, except here
    /// each session already carries its own repository, so selecting it
    /// (handled by OnChatPropertyChanged below) naturally restores both the
    /// conversation and its repo/index state together.
    /// </summary>
    private async Task InitializeAsync()
    {
        await CheckDependenciesAsync();
        IsDependencySetupVisible = !_dependenciesReady;
        Chat.LoadAllSessions();
        if (Chat.Sessions.Count > 0)
            Chat.SelectedSession = Chat.Sessions[0];
    }

    /// <summary>
    /// Clicking a session for a repository other than the currently active
    /// one — whether by hand or via InitializeAsync's own startup
    /// selection above — should load that repository and get it indexed
    /// automatically, matching a normal chat app (open a conversation, it
    /// just works) instead of requiring a manual Select Folder + Index
    /// Repository first. Ignores every other property change; only reacts
    /// to SelectedSession.
    /// </summary>
    private async void OnChatPropertyChanged(object? sender, System.ComponentModel.PropertyChangedEventArgs e)
    {
        if (e.PropertyName != nameof(ResearchChatViewModel.SelectedSession))
            return;

        var session = Chat.SelectedSession;
        if (session is null || session.Repository == RepositoryPath)
            return;

        if (!Directory.Exists(session.Repository))
        {
            IndexStatusText = $"Repository no longer exists: {session.Repository}";
            return;
        }

        _currentVectorIndex?.Dispose();
        _currentVectorIndex = null;
        _currentVectorIndexEmbeddingModel = null;
        GraphSource = null;
        IsGraphVisible = false;

        RepositoryPath = session.Repository;
        RepositoryPathDisplay = session.Repository;
        Chat.PrepareForRepositorySwitch(session.Repository);

        if (IndexRepositoryCommand.CanExecute(null))
            await IndexRepositoryCommand.ExecuteAsync(null);
    }

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(IndexRepositoryCommand))]
    [NotifyCanExecuteChangedFor(nameof(RebuildIndexCommand))]
    [NotifyCanExecuteChangedFor(nameof(LoadBenchmarkCommand))]
    [NotifyCanExecuteChangedFor(nameof(OpenGraphifyCommand))]
    private string? _repositoryPath;

    [ObservableProperty]
    private string _repositoryPathDisplay = "No repository selected";

    [ObservableProperty]
    private string _embeddingModel = "embeddinggemma:latest";

    [ObservableProperty]
    private bool _isInMemoryBackendSelected = true;

    [ObservableProperty]
    private bool _isSqliteVecBackendSelected;

    [ObservableProperty]
    private bool _isFaissBackendSelected;

    [ObservableProperty]
    private bool _isLangChainBackendSelected;

    partial void OnIsInMemoryBackendSelectedChanged(bool value) { if (value) ClearOtherVectorBackends(inMemory: true); }
    partial void OnIsSqliteVecBackendSelectedChanged(bool value) { if (value) ClearOtherVectorBackends(sqliteVec: true); }
    partial void OnIsFaissBackendSelectedChanged(bool value) { if (value) ClearOtherVectorBackends(faiss: true); }
    partial void OnIsLangChainBackendSelectedChanged(bool value) { if (value) ClearOtherVectorBackends(langChain: true); }

    private void ClearOtherVectorBackends(bool inMemory = false, bool sqliteVec = false, bool faiss = false, bool langChain = false)
    {
        if (!inMemory) IsInMemoryBackendSelected = false;
        if (!sqliteVec) IsSqliteVecBackendSelected = false;
        if (!faiss) IsFaissBackendSelected = false;
        if (!langChain) IsLangChainBackendSelected = false;
    }

    /// <summary>
    /// sqlite-vec and LangChain are pointed at a real on-disk cache file
    /// (keyed by repository + embedding model + backend) instead of
    /// ":memory:" when a repository is selected, so a repeat "Index
    /// Repository" — including after an app restart — can reuse existing
    /// embeddings instead of recomputing them; VectorRetrievalStrategy
    /// skips re-embedding automatically once it sees Count > 0. In-memory
    /// and FAISS stay session-only by deliberate choice (see
    /// docs/research-architecture.md) — no cache file, no reuse.
    /// </summary>
    private IVectorIndex BuildVectorIndex()
    {
        if (RepositoryPath is null)
            return new InMemoryVectorIndex(); // shouldn't happen — CanIndexRepository requires a path — but never construct a cache path from null.

        if (IsSqliteVecBackendSelected)
        {
            var dbPath = VectorIndexCache.GetDatabasePath(RepositoryPath, EmbeddingModel, "sqlite-vec");
            return new SqliteVecIndex(dbPath);
        }

        if (IsLangChainBackendSelected)
        {
            var dbPath = VectorIndexCache.GetDatabasePath(RepositoryPath, EmbeddingModel, "langchain");
            var manifest = VectorIndexCache.TryReadManifest(RepositoryPath, EmbeddingModel, "langchain");
            return new LangChainVectorIndex(dbPath, manifest?.ChunkCount);
        }

        if (IsFaissBackendSelected)
            return new FaissVectorIndex();

        return new InMemoryVectorIndex();
    }

    private void WriteVectorCacheManifestIfApplicable(IVectorIndex vectorIndex)
    {
        if (RepositoryPath is null || vectorIndex.Count == 0)
            return;

        if (vectorIndex.BackendName is not ("sqlite-vec" or "langchain"))
            return; // in-memory/FAISS are never cached to disk.

        VectorIndexCache.WriteManifest(new VectorIndexCacheManifest(
            RepositoryPath, EmbeddingModel, vectorIndex.BackendName, vectorIndex.Count, DateTimeOffset.Now));
    }

    // --- Answer model: which provider actually writes both the Graph and
    // Vector answer for every turn. One provider for both sides, always —
    // see ExperimentRunner's own doc comment for why mixing LLMs would
    // break the comparison this tool exists to make. ---

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(StopAnswerModelCommand))]
    [NotifyCanExecuteChangedFor(nameof(InstallAnswerModelCommand))]
    private bool _isOllamaAnswerSelected = true;
    [ObservableProperty] private bool _isGeminiAnswerSelected;
    [ObservableProperty] private bool _isOpenRouterAnswerSelected;
    [ObservableProperty] private bool _isXaiAnswerSelected;

    partial void OnIsOllamaAnswerSelectedChanged(bool value) { if (value) { ClearOtherAnswerProviders(ollama: true); _ = LoadAnswerProviderStateAsync(); } }
    partial void OnIsGeminiAnswerSelectedChanged(bool value) { if (value) { ClearOtherAnswerProviders(gemini: true); _ = LoadAnswerProviderStateAsync(); } }
    partial void OnIsOpenRouterAnswerSelectedChanged(bool value) { if (value) { ClearOtherAnswerProviders(openRouter: true); _ = LoadAnswerProviderStateAsync(); } }
    partial void OnIsXaiAnswerSelectedChanged(bool value) { if (value) { ClearOtherAnswerProviders(xai: true); _ = LoadAnswerProviderStateAsync(); } }

    private void ClearOtherAnswerProviders(bool ollama = false, bool gemini = false, bool openRouter = false, bool xai = false)
    {
        if (!ollama) IsOllamaAnswerSelected = false;
        if (!gemini) IsGeminiAnswerSelected = false;
        if (!openRouter) IsOpenRouterAnswerSelected = false;
        if (!xai) IsXaiAnswerSelected = false;
    }

    /// <summary>Suggestions for the Ollama answer-model dropdown — a curated list of real, commonly-used code models, not exhaustive. The field stays free-text editable (ComboBox IsEditable) since a freshly-released model won't be in this list yet. Each option tracks its own IsInstalled so the dropdown can show a checkmark per model without requiring you to select each one to find out.</summary>
    public ObservableCollection<OllamaModelOption> AnswerModelOptions { get; } =
    [
        new("qwen3-coder:30b"), new("codestral:22b"), new("deepseek-coder:33b"), new("deepseek-coder-v2:16b"),
        new("qwen2.5-coder:14b"), new("codellama:13b"), new("qwen2.5-coder:7b"), new("qwen3:8b"),
        new("codellama:7b"), new("qwen2.5-coder:1.5b"), new("deepseek-coder:1.3b"),
    ];

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(InstallAnswerModelCommand))]
    private string _answerModel = "medgemma:latest";

    partial void OnAnswerModelChanged(string value)
    {
        if (IsOllamaAnswerSelected)
            _ = CheckAnswerModelInstalledAsync();
    }

    /// <summary>Assumed installed until proven otherwise — avoids flashing an "Install" button on every load/switch before the real check comes back.</summary>
    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(InstallAnswerModelCommand))]
    private bool _isAnswerModelInstalled = true;

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(InstallAnswerModelCommand))]
    [NotifyCanExecuteChangedFor(nameof(CancelInstallCommand))]
    private bool _isInstallingAnswerModel;

    [ObservableProperty]
    private string _installProgressText = string.Empty;

    [ObservableProperty]
    private double _installProgressPercent;

    [ObservableProperty]
    private bool _isInstallProgressIndeterminate = true;

    private System.Threading.CancellationTokenSource? _installCts;

    private async Task CheckAnswerModelInstalledAsync()
    {
        if (!IsOllamaAnswerSelected)
            return;

        try
        {
            using var httpClient = new HttpClient { Timeout = TimeSpan.FromSeconds(10) };
            var installed = await new OllamaProvider(httpClient).GetModelsAsync();

            // One /api/tags call updates both the current field's status
            // and every suggestion's own checkmark, instead of a separate
            // request per dropdown entry.
            foreach (var option in AnswerModelOptions)
                option.IsInstalled = installed.Contains(option.Name, StringComparer.OrdinalIgnoreCase);

            if (!string.IsNullOrWhiteSpace(AnswerModel))
                IsAnswerModelInstalled = installed.Contains(AnswerModel.Trim(), StringComparer.OrdinalIgnoreCase);
        }
        catch
        {
            // Ollama unreachable or the check itself failed — fail open
            // rather than showing a misleading "not installed" prompt for
            // a reason unrelated to whether the model is actually there.
            IsAnswerModelInstalled = true;
        }
    }

    private bool CanInstallAnswerModel() => IsOllamaAnswerSelected && !IsAnswerModelInstalled && !IsOperationBusy;

    [RelayCommand(CanExecute = nameof(CanInstallAnswerModel))]
    private async Task InstallAnswerModelAsync()
    {
        IsInstallingAnswerModel = true;
        IsInstallProgressIndeterminate = true;
        InstallProgressText = "Starting…";
        _installCts = new System.Threading.CancellationTokenSource();
        try
        {
            using var httpClient = new HttpClient { Timeout = System.Threading.Timeout.InfiniteTimeSpan };
            var progress = new Progress<PullProgress>(p =>
            {
                InstallProgressText = p.StatusText;
                IsInstallProgressIndeterminate = p.Percent is null;
                InstallProgressPercent = p.Percent ?? 0;
            });
            await OllamaModelControl.PullAsync(httpClient, AnswerModel, progress, cancellationToken: _installCts.Token);
            InstallProgressText = $"Installed {AnswerModel}.";
            await CheckAnswerModelInstalledAsync();
        }
        catch (OperationCanceledException)
        {
            InstallProgressText = "Install cancelled.";
        }
        catch (Exception ex)
        {
            InstallProgressText = $"Install failed: {ex.Message}";
        }
        finally
        {
            IsInstallingAnswerModel = false;
            _installCts.Dispose();
            _installCts = null;
        }
    }

    private bool CanCancelInstall() => IsInstallingAnswerModel;

    [RelayCommand(CanExecute = nameof(CanCancelInstall))]
    private void CancelInstall() => _installCts?.Cancel();

    /// <summary>Hosted providers only — loaded from/saved to the OS credential store, never research.db. Empty/unused for Ollama.</summary>
    [ObservableProperty]
    private string _answerApiKey = string.Empty;

    [ObservableProperty]
    private string _answerConnectionStatus = string.Empty;

    [ObservableProperty]
    private bool _isTestingAnswerConnection;

    private string AnswerProviderName => this switch
    {
        { IsGeminiAnswerSelected: true } => "Gemini",
        { IsOpenRouterAnswerSelected: true } => "OpenRouter",
        { IsXaiAnswerSelected: true } => "xAI",
        _ => "Ollama",
    };

    private string? AnswerCredentialKey => this switch
    {
        { IsGeminiAnswerSelected: true } => CredentialKeys.GeminiApiKey,
        { IsOpenRouterAnswerSelected: true } => CredentialKeys.OpenRouterApiKey,
        { IsXaiAnswerSelected: true } => CredentialKeys.XaiApiKey,
        _ => null, // Ollama is a local, unauthenticated API
    };

    private static string DefaultModelFor(string providerName) => providerName switch
    {
        "Gemini" => "gemini-2.5-flash",
        "OpenRouter" => "openai/gpt-4o",
        "xAI" => "grok-2-latest",
        _ => "medgemma:latest",
    };

    private ILLMProvider BuildAnswerProvider(HttpClient httpClient) => this switch
    {
        { IsGeminiAnswerSelected: true } => new GeminiProvider(httpClient, AnswerApiKey),
        { IsOpenRouterAnswerSelected: true } => new OpenRouterProvider(httpClient, AnswerApiKey),
        { IsXaiAnswerSelected: true } => new XaiProvider(httpClient, AnswerApiKey),
        _ => new OllamaProvider(httpClient),
    };

    /// <summary>
    /// Loads the saved API key for whichever provider is now selected and
    /// swaps in that provider's default model. Deliberately does not
    /// persist the model choice itself across app restarts (no
    /// llm_configuration-equivalent table) — a research tool doesn't need
    /// that durability, and the field stays editable regardless.
    /// </summary>
    private async Task LoadAnswerProviderStateAsync()
    {
        AnswerConnectionStatus = string.Empty;
        AnswerModel = DefaultModelFor(AnswerProviderName);

        var credentialKey = AnswerCredentialKey;
        var providerName = AnswerProviderName;
        var apiKey = credentialKey is null ? string.Empty : await _credentialStore.GetAsync(credentialKey) ?? string.Empty;
        if (providerName != AnswerProviderName) return;
        AnswerApiKey = apiKey;

        // AnswerModel's own OnChanged only fires when the text actually
        // changes — switching back to a provider whose model name didn't
        // change (e.g. Gemini -> Ollama -> Gemini -> Ollama, always
        // "medgemma:latest") would otherwise skip the installed check.
        if (IsOllamaAnswerSelected)
            await CheckAnswerModelInstalledAsync();
    }

    [RelayCommand]
    private async Task TestAnswerConnectionAsync()
    {
        IsTestingAnswerConnection = true;
        AnswerConnectionStatus = "Testing…";
        try
        {
            var credentialKey = AnswerCredentialKey;
            if (credentialKey is not null && string.IsNullOrWhiteSpace(AnswerApiKey))
            {
                AnswerConnectionStatus = $"Enter a {AnswerProviderName} API key first.";
                return;
            }

            using var httpClient = new HttpClient { Timeout = TimeSpan.FromSeconds(15) };
            var provider = BuildAnswerProvider(httpClient);
            var result = await provider.TestConnectionAsync();

            if (!result.Success)
            {
                AnswerConnectionStatus = $"Failed ({result.ErrorCode}): {result.ErrorMessage}";
                return;
            }

            if (credentialKey is not null)
                await _credentialStore.SaveAsync(credentialKey, AnswerApiKey);

            var version = await provider.GetVersionAsync();
            AnswerConnectionStatus = version is null ? "Connected successfully." : $"Connected successfully (version {version}).";
        }
        catch (Exception ex)
        {
            AnswerConnectionStatus = $"Failed: {ex.Message}";
        }
        finally
        {
            IsTestingAnswerConnection = false;
        }
    }

    [ObservableProperty]
    private string _stopModelStatus = string.Empty;

    /// <summary>
    /// Unloads the Ollama model right now, without needing a terminal or a
    /// full Ollama restart — added after a real runner-subprocess failure
    /// during this branch's own development (a stuck embedding-model
    /// runner returning 400s on every request until Ollama was restarted;
    /// `ollama stop <model>` — or the equivalent HTTP call this uses —
    /// clears the same stuck state without the heavier restart).
    /// </summary>
    private bool CanStopAnswerModel() => IsOllamaAnswerSelected;

    [RelayCommand(CanExecute = nameof(CanStopAnswerModel))]
    private async Task StopAnswerModelAsync()
    {
        StopModelStatus = $"Stopping {AnswerModel}…";
        try
        {
            using var httpClient = new HttpClient { Timeout = TimeSpan.FromSeconds(15) };
            await OllamaModelControl.UnloadAsync(httpClient, AnswerModel);
            StopModelStatus = $"Stopped {AnswerModel}.";
        }
        catch (Exception ex)
        {
            StopModelStatus = $"Couldn't stop {AnswerModel}: {ex.Message}";
        }
    }

    /// <summary>Embedding always runs on Ollama regardless of which answer provider is selected, so this is never gated by IsOllamaAnswerSelected.</summary>
    [RelayCommand]
    private async Task StopEmbeddingModelAsync()
    {
        StopModelStatus = $"Stopping {EmbeddingModel}…";
        try
        {
            using var httpClient = new HttpClient { Timeout = TimeSpan.FromSeconds(15) };
            await OllamaModelControl.UnloadAsync(httpClient, EmbeddingModel);
            StopModelStatus = $"Stopped {EmbeddingModel}.";
        }
        catch (Exception ex)
        {
            StopModelStatus = $"Couldn't stop {EmbeddingModel}: {ex.Message}";
        }
    }

    /// <summary>
    /// Called from MainWindow's Closing handler — unloads whatever Ollama
    /// model(s) are actually loaded so nothing lingers in memory after the
    /// app exits. Deliberately not the StopAnswerModelAsync/
    /// StopEmbeddingModelAsync commands above: those set StopModelStatus for
    /// a visible button click, which is pointless on the way out (no UI
    /// left to see it), and StopAnswerModelAsync is gated behind
    /// RelayCommand's CanExecute machinery, which isn't needed for a direct
    /// call. Bounded to ~3s total via one shared CancellationTokenSource —
    /// closing the window must never hang waiting on an unresponsive Ollama
    /// daemon, and everything here is best-effort (all failures swallowed).
    /// </summary>
    internal async Task UnloadModelsOnExitAsync()
    {
        try
        {
            using var httpClient = new HttpClient { Timeout = TimeSpan.FromSeconds(3) };
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(3));

            var tasks = new List<Task>
            {
                OllamaModelControl.UnloadAsync(httpClient, EmbeddingModel, cancellationToken: cts.Token),
            };
            if (IsOllamaAnswerSelected)
                tasks.Add(OllamaModelControl.UnloadAsync(httpClient, AnswerModel, cancellationToken: cts.Token));

            await Task.WhenAll(tasks);
        }
        catch
        {
            // Best-effort — a failed/timed-out unload must never block the window from closing.
        }
    }

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(IndexRepositoryCommand))]
    [NotifyCanExecuteChangedFor(nameof(RebuildIndexCommand))]
    [NotifyCanExecuteChangedFor(nameof(CancelIndexingCommand))]
    [NotifyCanExecuteChangedFor(nameof(LoadBenchmarkCommand))]
    private bool _isIndexing;

    private CancellationTokenSource? _indexingCts;

    [ObservableProperty]
    private string _indexStatusText = "Not indexed";

    [ObservableProperty]
    private string _progressLog = string.Empty;

    /// <summary>The just-indexed repository's cached graph.html, embedded via the same Avalonia.Controls.WebView the product app uses — set after a successful index, cleared on repository switch or a failed index.</summary>
    [ObservableProperty]
    private Uri? _graphSource;

    [ObservableProperty]
    private bool _isGraphVisible;

    /// <summary>
    /// Originally external-only ("no embedded WebView — a separately-flagged,
    /// larger scope decision this tool deliberately isn't taking on") — that
    /// decision was reversed on request; the graph now embeds in-app via
    /// GraphSource/IsGraphVisible above (same WebView package/pattern as the
    /// product app), and this button still opens the same graph.html in the
    /// OS's default browser as a secondary option for a bigger/detached view.
    /// </summary>
    private bool CanOpenGraphify() => RepositoryPath is not null;

    [RelayCommand(CanExecute = nameof(CanOpenGraphify))]
    private void OpenGraphify()
    {
        if (RepositoryPath is null)
            return;

        var graphHtmlPath = Path.Combine(RepositoryPath, "graphify-out", "graph.html");
        if (!File.Exists(graphHtmlPath))
        {
            IndexStatusText = "No graph built yet — click Index Repository first.";
            return;
        }

        try
        {
            Process.Start(new ProcessStartInfo(graphHtmlPath) { UseShellExecute = true });
        }
        catch (Exception ex)
        {
            IndexStatusText = $"Couldn't open the graph: {ex.Message}";
        }
    }

    [RelayCommand(CanExecute = nameof(CanConfigure))]
    private async Task SelectRepositoryAsync()
    {
        var path = await _filePicker.PickFolderAsync("Select a repository folder to evaluate");
        if (path is null || !CanConfigure)
            return;

        if (!Directory.Exists(path))
        {
            IndexStatusText = $"Selected folder no longer exists: {path}";
            return;
        }

        _currentVectorIndex?.Dispose(); // switching repos would otherwise leave the previous repo's cache file connection open indefinitely
        _currentVectorIndex = null;

        RepositoryPath = path;
        RepositoryPathDisplay = path;
        IndexStatusText = "Not indexed";
        GraphSource = null;
        IsGraphVisible = false;
        Chat.LoadForRepository(path);
    }

    private bool CanIndexRepository() => !IsOperationBusy && RepositoryPath is not null;

    [RelayCommand(CanExecute = nameof(CanIndexRepository))]
    private async Task IndexRepositoryAsync()
    {
        if (RepositoryPath is null)
            return;

        IsIndexing = true;
        Chat.IsIndexed = false;
        ProgressLog = string.Empty;
        IndexStatusText = "Indexing...";
        _indexingCts?.Dispose();
        _indexingCts = new CancellationTokenSource();
        var cancellationToken = _indexingCts.Token;

        try
        {
            await CheckDependenciesAsync();
            if (!_dependenciesReady)
            {
                IndexStatusText = "Complete dependency setup, then retry indexing.";
                SelectedPage = "Settings";
                return;
            }
            var credentialKey = AnswerCredentialKey;
            if (credentialKey is not null && !string.IsNullOrWhiteSpace(AnswerApiKey))
                await _credentialStore.SaveAsync(credentialKey, AnswerApiKey);

            _httpClient?.Dispose();
            _httpClient = new HttpClient { Timeout = TimeSpan.FromMinutes(10) };

            // Real bug found via live testing: indexing needs to spawn a
            // fresh Ollama runner for the embedding model, and this GPU's
            // 8GB VRAM has little headroom — if the answer model (often
            // much larger, e.g. a 14B model) is still resident from a
            // recent chat turn, the embedding runner can fail to spawn
            // with a "dial tcp ... failed to respond" error, and stopping
            // only the embedding model (unrelated runner) doesn't fix it.
            // Unload the answer model first, best-effort — indexing
            // proceeds regardless of whether this succeeds.
            if (IsOllamaAnswerSelected)
            {
                ProgressLog += $"Freeing GPU memory: stopping {AnswerModel}...\n";
                try
                {
                    await OllamaModelControl.UnloadAsync(_httpClient, AnswerModel, cancellationToken: cancellationToken);
                }
                catch
                {
                    // Best-effort — indexing shouldn't fail just because the answer model wasn't loaded or couldn't be stopped.
                }
            }

            // Real bug found via a live embedding failure partway through a
            // large repository: this used to unconditionally dispose and
            // rebuild a fresh vectorIndex on every "Index Repository"
            // click, including a retry right after a failure — throwing
            // away every chunk already embedded (in-memory/FAISS have no
            // file to reload from, so this meant a full restart every
            // time) and, worse, compounding load on an already-struggling
            // Ollama runner. Now reuses the existing instance across a
            // same-session retry when the backend/model haven't changed,
            // so VectorRetrievalStrategy's own resume-from-Count logic
            // (see that file) can pick up where a failed attempt left off
            // instead of starting over. Rebuild Index still forces a fresh
            // instance (it already nulls _currentVectorIndex itself before
            // calling this), and switching repository/embedding
            // model/backend correctly invalidates the old instance too.
            var desiredBackendName = IsSqliteVecBackendSelected ? "sqlite-vec"
                : IsLangChainBackendSelected ? "langchain"
                : IsFaissBackendSelected ? "faiss"
                : "in-memory";
            var canReuseExistingVectorIndex = _currentVectorIndex is not null
                && _currentVectorIndex.BackendName == desiredBackendName
                && _currentVectorIndexEmbeddingModel == EmbeddingModel;

            IVectorIndex vectorIndex;
            if (canReuseExistingVectorIndex)
            {
                vectorIndex = _currentVectorIndex!;
            }
            else
            {
                // sqlite-vec/LangChain both hold a real open SQLite file
                // connection once pointed at a cache file — must dispose the
                // old one before building a new one, or a leftover open
                // connection can cause a real file-lock IOException later
                // (found via a real cross-restart test, not assumed).
                _currentVectorIndex?.Dispose();
                vectorIndex = BuildVectorIndex();
                _currentVectorIndex = vectorIndex;
                _currentVectorIndexEmbeddingModel = EmbeddingModel;
            }
            var vectorStrategy = new VectorRetrievalStrategy(EmbeddingModel, _httpClient, vectorIndex);
            var answerProvider = BuildAnswerProvider(_httpClient);

            IReadOnlyList<IRetrievalStrategy> strategies =
            [
                new GraphRetrievalStrategy(),
                vectorStrategy,
                new GrepGlobReadRetrievalStrategy(answerProvider, AnswerModel),
                new HybridRetrievalStrategy(EmbeddingModel, _httpClient, answerProvider, AnswerModel),
                new GraphSymbolVectorRetrievalStrategy(EmbeddingModel, _httpClient),
            ];
            var runner = new ExperimentRunner(strategies, answerProvider, AnswerModel);

            var progress = new Progress<string>(line => ProgressLog += line + "\n");
            var stats = await runner.IndexAsync(RepositoryPath, progress, cancellationToken);
            WriteVectorCacheManifestIfApplicable(vectorIndex);

            Chat.SetActiveRunner(runner);
            ActiveConfigurationKey = ConfigurationKey;
            ActiveConfiguration = $"{AnswerProviderName} / {AnswerModel} | embeddings: {EmbeddingModel} | Vector: {vectorIndex.BackendName}";
            LastIndexCompletedAt = DateTimeOffset.Now;
            Chat.SetIndexingStats(stats);
            IndexStatusText = $"Indexed (updated {DateTime.Now:g}). Graph via graphify, Vector via {vectorIndex.BackendName}.";

            var graphHtmlPath = Path.Combine(RepositoryPath, "graphify-out", "graph.html");
            if (File.Exists(graphHtmlPath))
            {
                GraphSource = new Uri(graphHtmlPath);
                IsGraphVisible = true;
            }
        }
        catch (OperationCanceledException)
        {
            IndexStatusText = "Indexing cancelled. Continue Index will resume from saved progress.";
            GraphSource = null;
            IsGraphVisible = false;
        }
        catch (Exception ex)
        {
            IndexStatusText = $"Indexing failed: {ex.Message}";
            GraphSource = null;
            IsGraphVisible = false;
        }
        finally
        {
            IsIndexing = false;
            _indexingCts?.Dispose();
            _indexingCts = null;
        }
    }

    private bool CanCancelIndexing() => IsIndexing;

    [RelayCommand(CanExecute = nameof(CanCancelIndexing))]
    private void CancelIndexing()
    {
        IndexStatusText = "Cancelling indexing...";
        _indexingCts?.Cancel();
    }

    /// <summary>
    /// "Index Repository" now reuses an existing graph.json and/or vector
    /// cache file when present. This forces a genuinely fresh index —
    /// deletes graphify-out/ for the repo and the vector cache for
    /// whichever backend is currently selected, then runs the normal
    /// indexing flow. No staleness detection exists (real code changes
    /// since the last index aren't noticed automatically) — this is the
    /// only way to pick those up.
    /// </summary>
    [RelayCommand(CanExecute = nameof(CanIndexRepository))]
    private async Task RebuildIndexAsync()
    {
        if (RepositoryPath is null)
            return;

        var path = RepositoryPath;
        var configuration = ConfigurationKey;
        if (ConfirmAsync is null || !await ConfirmAsync("Fresh index?",
            $"Remove generated artifacts in {Path.Combine(path, "graphify-out")} and the selected persistent vector cache, then rebuild? Saved research sessions and scores are retained.")
            || IsOperationBusy || RepositoryPath != path || ConfigurationKey != configuration) return;
        await CheckDependenciesAsync();
        if (!_dependenciesReady) { SelectedPage = "Settings"; return; }
        if (IsOperationBusy || RepositoryPath != path || ConfigurationKey != configuration) return;

        // Must dispose before deleting — the previous run's vectorIndex
        // (if any) still holds the cache file open otherwise, and deleting
        // an open SQLite file fails with a real IOException (found via a
        // real Rebuild-after-Index test, not assumed).
        _currentVectorIndex?.Dispose();
        _currentVectorIndex = null;
        _currentVectorIndexEmbeddingModel = null;

        var graphifyOutPath = Path.Combine(RepositoryPath, "graphify-out");
        if (Directory.Exists(graphifyOutPath))
            Directory.Delete(graphifyOutPath, recursive: true);

        if (IsSqliteVecBackendSelected)
            VectorIndexCache.DeleteCache(RepositoryPath, EmbeddingModel, "sqlite-vec");
        else if (IsLangChainBackendSelected)
            VectorIndexCache.DeleteCache(RepositoryPath, EmbeddingModel, "langchain");

        await IndexRepositoryAsync();
    }

    private bool CanLoadBenchmark() => !IsOperationBusy && !HasPendingConfiguration && Chat.IsIndexed && RepositoryPath is not null;

    [RelayCommand]
    private async Task GenerateSampleBenchmarkAsync()
    {
        var path = await _filePicker.PickSaveFileAsync("Generate sample benchmark JSON", "sample-benchmark.json", "json");
        if (path is null)
            return;

        var sample = new[]
        {
            new BenchmarkQuestion
            {
                Repository = RepositoryPath ?? string.Empty,
                Question = "What is the architecture of this repository and how do the main modules fit together?",
                ExpectedFiles =
                [
                    "app/main.py",
                    "app/routers/auth.py",
                    "app/service.py",
                    "app/database.py",
                    "requirements.txt",
                ],
                ExpectedSymbols = [],
                Difficulty = "architecture",
            },
            new BenchmarkQuestion
            {
                Repository = RepositoryPath ?? string.Empty,
                Question = "How does the login flow work from route handler to token creation?",
                ExpectedFiles =
                [
                    "app/routers/auth.py",
                    "app/service.py",
                    "app/models.py",
                    "app/schemas.py",
                    "app/config.py",
                ],
                ExpectedSymbols = [],
                Difficulty = "medium",
            },
            new BenchmarkQuestion
            {
                Repository = RepositoryPath ?? string.Empty,
                Question = "Which dependencies does this project use for routing, database access, settings, password hashing, and JWT handling?",
                ExpectedFiles =
                [
                    "requirements.txt",
                    "app/database.py",
                    "app/config.py",
                    "app/service.py",
                ],
                ExpectedSymbols = [],
                Difficulty = "dependency",
            },
            new BenchmarkQuestion
            {
                Repository = RepositoryPath ?? string.Empty,
                Question = "What is a simple code-level behavior in this repository?",
                ExpectedFiles =
                [
                    "app/main.py",
                ],
                ExpectedSymbols = [],
                Difficulty = "easy",
            },
        };

        var json = JsonSerializer.Serialize(sample, new JsonSerializerOptions(JsonSerializerDefaults.Web)
        {
            WriteIndented = true,
        });
        await File.WriteAllTextAsync(path, json);
        IndexStatusText = $"Generated sample benchmark: {Path.GetFileName(path)}";
    }

    /// <summary>
    /// Auto-sends every question from a benchmark JSON file into a new chat
    /// session, one at a time — the same "compare Graph vs Vector with
    /// ground-truth precision/recall" capability the original spec's batch
    /// experiment design had, just running through the same chat pipeline
    /// as a typed question instead of a separate results screen.
    /// </summary>
    [RelayCommand(CanExecute = nameof(CanLoadBenchmark))]
    private async Task LoadBenchmarkAsync()
    {
        var path = await _filePicker.PickFileAsync("Select a benchmark questions JSON file", "json");
        if (path is null || !CanLoadBenchmark())
            return;

        List<BenchmarkQuestion> questions;
        try
        {
            questions = BenchmarkQuestionLoader.LoadFromFile(path);
        }
        catch (Exception ex)
        {
            IndexStatusText = $"Couldn't parse {Path.GetFileName(path)}: {ex.Message}";
            return;
        }

        if (questions.Count == 0)
        {
            IndexStatusText = $"{Path.GetFileName(path)} — no questions found";
            return;
        }

        if (!Chat.IsIndexed)
        {
            IndexStatusText = "Index the repository before loading a benchmark.";
            return;
        }

        Chat.NewChatCommand.Execute(null);
        BenchmarkFileName = Path.GetFileName(path);
        BenchmarkTotal = questions.Count;
        BenchmarkCompleted = BenchmarkFailed = 0;
        IsBenchmarkRunning = true;
        SelectedPage = "Benchmarks";
        try
        {
            for (var i = 0; i < questions.Count; i++)
            {
                BenchmarkStatus = $"Question {i + 1} of {questions.Count}: {questions[i].Question}";
                if (await Chat.RunTurnAsync(questions[i])) BenchmarkCompleted++;
                else BenchmarkFailed++;
            }
            BenchmarkStatus = $"Finished: {BenchmarkCompleted} completed, {BenchmarkFailed} failed.";
        }
        finally { IsBenchmarkRunning = false; }
    }

    /// <summary>
    /// Dumps the current session's real indexing/comparison stats and every
    /// turn's Graph vs Vector answers to a Markdown file — not gated by
    /// CanExecute (Chat.SelectedSession/Turns live on a different
    /// ViewModel, and CommunityToolkit's NotifyCanExecuteChangedFor can't
    /// reach across VMs), so the guard is a plain check inside the command
    /// body instead.
    /// </summary>
    [RelayCommand]
    private async Task ExportReportAsync()
    {
        if (Chat.SelectedSession is null || Chat.Turns.Count == 0)
        {
            IndexStatusText = "Nothing to export yet — chat first.";
            return;
        }

        var suggestedName = $"{SanitizeFileName(Chat.SelectedSession.Name)}_comparison.md";
        var path = await _filePicker.PickSaveFileAsync("Export comparison report", suggestedName, "md");
        if (path is null)
            return;

        await File.WriteAllTextAsync(path, BuildMarkdownReport());
        IndexStatusText = $"Exported report: {Path.GetFileName(path)}";
    }

    private string BuildMarkdownReport()
    {
        var report = new StringBuilder();
        report.AppendLine($"# Research comparison — {Chat.SelectedSession?.Name}");
        report.AppendLine();
        report.AppendLine($"Repository: {RepositoryPath}");
        report.AppendLine();

        if (Chat.IndexingStats is { } stats)
        {
            report.AppendLine("## Indexing");
            report.AppendLine();
            report.AppendLine("| | Graph | Vector |");
            report.AppendLine("|---|---|---|");
            report.AppendLine($"| Nodes / Edges / Communities | {stats.GraphNodes?.ToString() ?? "?"} / {stats.GraphEdges?.ToString() ?? "?"} / {stats.GraphCommunities?.ToString() ?? "?"} | — |");
            report.AppendLine($"| Chunks indexed | — | {stats.VectorChunks} |");
            report.AppendLine($"| Indexing time (ms) | {stats.GraphIndexingMs} | {stats.VectorIndexingMs} |");
            report.AppendLine($"| Backend | graphify | {stats.VectorBackend} |");
            report.AppendLine("| Direct (grep/glob/read) | no pre-built index — 0ms | |");
            report.AppendLine($"| Vector+Graph (Agentic) | indexing time: {stats.HybridIndexingMs}ms — no persisted index | | |");
            report.AppendLine($"| Vector (graph-symbol) | {stats.GraphSymbolChunks} chunks | indexing time: {stats.GraphSymbolIndexingMs}ms — no persisted index | |");
            report.AppendLine();
        }

        // Recomputed fresh from research.db right now, not read from the
        // Stats panel's cached AggregateStats collection — that cache only
        // refreshes when the Stats panel is opened or right after a turn if
        // it was already open, so a report exported later in a session
        // (after more turns ran with Stats closed) would otherwise write out
        // numbers computed from however many turns existed at the last
        // refresh, while the per-turn section below always lists every turn.
        var freshAggregateStats = Chat.GetFreshAggregateStats();
        if (freshAggregateStats.Count > 0)
        {
            report.AppendLine("## Comparison averages");
            report.AppendLine();
            report.AppendLine("| | " + string.Join(" | ", freshAggregateStats.Select(s => s.Method)) + " |");
            report.AppendLine("|---|" + string.Concat(freshAggregateStats.Select(_ => "---|")));
            report.AppendLine("| Turns | " + string.Join(" | ", freshAggregateStats.Select(s => s.TurnCount)) + " |");
            report.AppendLine("| Avg latency (ms) | " + string.Join(" | ", freshAggregateStats.Select(s => FormatOrDash(s.AvgLatencyMs))) + " |");
            report.AppendLine("| Avg context tokens | " + string.Join(" | ", freshAggregateStats.Select(s => FormatOrDash(s.AvgContextTokens))) + " |");
            report.AppendLine("| Avg file precision | " + string.Join(" | ", freshAggregateStats.Select(s => FormatOrDash(s.AvgFilePrecision))) + " |");
            report.AppendLine("| Avg file recall | " + string.Join(" | ", freshAggregateStats.Select(s => FormatOrDash(s.AvgFileRecall))) + " |");
            report.AppendLine("| Avg symbol recall | " + string.Join(" | ", freshAggregateStats.Select(s => FormatOrDash(s.AvgSymbolRecall))) + " |");
            report.AppendLine("| Avg score (0-3) | " + string.Join(" | ", freshAggregateStats.Select(s => FormatOrDash(s.AvgScore))) + " |");
            report.AppendLine();
        }

        report.AppendLine("## Per-turn detail");
        foreach (var turn in Chat.Turns)
        {
            report.AppendLine();
            report.AppendLine($"### {turn.Question}");
            foreach (var answer in turn.Answers)
            {
                report.AppendLine();
                report.AppendLine($"**{answer.MethodLabel}** — {answer.LatencyMs}ms, {answer.ContextTokens} tokens, files touched: {answer.SourcesDisplay}");
                report.AppendLine();
                report.AppendLine(answer.Answer);
                if (answer.HasExecutionLog)
                {
                    report.AppendLine();
                    report.AppendLine("#### Observation log");
                    report.AppendLine();
                    foreach (var entry in answer.ExecutionLog)
                    {
                        report.AppendLine("> " + entry.Replace("\r", string.Empty).Replace("\n", "\n> "));
                        report.AppendLine();
                    }
                }
            }
        }

        return report.ToString();
    }

    private static string FormatOrDash(double? value) =>
        value is null || double.IsNaN(value.Value) ? "—" : value.Value.ToString("F2");

    private static string SanitizeFileName(string name)
    {
        foreach (var invalidChar in Path.GetInvalidFileNameChars())
            name = name.Replace(invalidChar, '_');
        return name.Replace(' ', '_');
    }
}
