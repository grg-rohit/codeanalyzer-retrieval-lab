using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Evaluation;
using CodeAnalyzer.Research.Models;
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

    public MainWindowViewModel(IFilePickerService filePicker)
    {
        _filePicker = filePicker;
        Chat = new ResearchChatViewModel();
        _ = LoadAnswerProviderStateAsync();
    }

    public ResearchChatViewModel Chat { get; }

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(IndexRepositoryCommand))]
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

    private IVectorIndex BuildVectorIndex() => this switch
    {
        { IsSqliteVecBackendSelected: true } => new SqliteVecIndex(),
        { IsFaissBackendSelected: true } => new FaissVectorIndex(),
        { IsLangChainBackendSelected: true } => new LangChainVectorIndex(),
        _ => new InMemoryVectorIndex(),
    };

    // --- Answer model: which provider actually writes both the Graph and
    // Vector answer for every turn. One provider for both sides, always —
    // see ExperimentRunner's own doc comment for why mixing LLMs would
    // break the comparison this tool exists to make. ---

    [ObservableProperty] private bool _isOllamaAnswerSelected = true;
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

    [ObservableProperty]
    private string _answerModel = "medgemma:latest";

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
        AnswerApiKey = credentialKey is null ? string.Empty : await _credentialStore.GetAsync(credentialKey) ?? string.Empty;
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
    [NotifyCanExecuteChangedFor(nameof(IndexRepositoryCommand))]
    [NotifyCanExecuteChangedFor(nameof(LoadBenchmarkCommand))]
    private bool _isIndexing;

    [ObservableProperty]
    private string _indexStatusText = "Not indexed";

    [ObservableProperty]
    private string _progressLog = string.Empty;

    /// <summary>
    /// Repurposed from a `graphify --help` dependency ping (which duplicated
    /// what Index Repository's own failure message already says) into
    /// something actually useful: hands the just-built graph.html to the
    /// OS's default handler, same as double-clicking it in a file browser.
    /// No embedded WebView — that's a separately-flagged, larger scope
    /// decision this tool deliberately isn't taking on.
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

    [RelayCommand]
    private async Task SelectRepositoryAsync()
    {
        var path = await _filePicker.PickFolderAsync("Select a repository folder to evaluate");
        if (path is null)
            return;

        if (!Directory.Exists(path))
        {
            IndexStatusText = $"Selected folder no longer exists: {path}";
            return;
        }

        RepositoryPath = path;
        RepositoryPathDisplay = path;
        IndexStatusText = "Not indexed";
        Chat.LoadForRepository(path);
    }

    private bool CanIndexRepository() => !IsIndexing && RepositoryPath is not null;

    [RelayCommand(CanExecute = nameof(CanIndexRepository))]
    private async Task IndexRepositoryAsync()
    {
        if (RepositoryPath is null)
            return;

        IsIndexing = true;
        ProgressLog = string.Empty;
        IndexStatusText = "Indexing…";

        try
        {
            var credentialKey = AnswerCredentialKey;
            if (credentialKey is not null && !string.IsNullOrWhiteSpace(AnswerApiKey))
                await _credentialStore.SaveAsync(credentialKey, AnswerApiKey);

            _httpClient?.Dispose();
            _httpClient = new HttpClient { Timeout = TimeSpan.FromMinutes(10) };

            var vectorIndex = BuildVectorIndex();
            var vectorStrategy = new VectorRetrievalStrategy(EmbeddingModel, _httpClient, vectorIndex);

            IReadOnlyList<IRetrievalStrategy> strategies = [new GraphRetrievalStrategy(), vectorStrategy];
            var answerProvider = BuildAnswerProvider(_httpClient);
            var runner = new ExperimentRunner(strategies, answerProvider, AnswerModel);

            var progress = new Progress<string>(line => ProgressLog += line + "\n");
            var stats = await runner.IndexAsync(RepositoryPath, progress);

            Chat.SetActiveRunner(runner);
            Chat.SetIndexingStats(stats);
            IndexStatusText = $"Indexed (updated {DateTime.Now:g}). Graph via graphify, Vector via {vectorIndex.BackendName}.";
        }
        catch (Exception ex)
        {
            IndexStatusText = $"Indexing failed: {ex.Message}";
        }
        finally
        {
            IsIndexing = false;
        }
    }

    private bool CanLoadBenchmark() => !IsIndexing && RepositoryPath is not null;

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
        if (path is null)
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
        foreach (var question in questions)
            await Chat.RunTurnAsync(question);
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
            report.AppendLine();
        }

        var graphAggregate = Chat.AggregateStats.FirstOrDefault(s => s.Method == "Graph");
        var vectorAggregate = Chat.AggregateStats.FirstOrDefault(s => s.Method == "Vector");
        if (graphAggregate is not null || vectorAggregate is not null)
        {
            report.AppendLine("## Comparison averages");
            report.AppendLine();
            report.AppendLine("| | Graph | Vector |");
            report.AppendLine("|---|---|---|");
            report.AppendLine($"| Turns | {graphAggregate?.TurnCount ?? 0} | {vectorAggregate?.TurnCount ?? 0} |");
            report.AppendLine($"| Avg latency (ms) | {FormatOrDash(graphAggregate?.AvgLatencyMs)} | {FormatOrDash(vectorAggregate?.AvgLatencyMs)} |");
            report.AppendLine($"| Avg context tokens | {FormatOrDash(graphAggregate?.AvgContextTokens)} | {FormatOrDash(vectorAggregate?.AvgContextTokens)} |");
            report.AppendLine($"| Avg file precision | {FormatOrDash(graphAggregate?.AvgFilePrecision)} | {FormatOrDash(vectorAggregate?.AvgFilePrecision)} |");
            report.AppendLine($"| Avg file recall | {FormatOrDash(graphAggregate?.AvgFileRecall)} | {FormatOrDash(vectorAggregate?.AvgFileRecall)} |");
            report.AppendLine($"| Avg symbol recall | {FormatOrDash(graphAggregate?.AvgSymbolRecall)} | {FormatOrDash(vectorAggregate?.AvgSymbolRecall)} |");
            report.AppendLine($"| Avg score (0-3) | {FormatOrDash(graphAggregate?.AvgScore)} | {FormatOrDash(vectorAggregate?.AvgScore)} |");
            report.AppendLine();
        }

        report.AppendLine("## Per-turn detail");
        foreach (var turn in Chat.Turns)
        {
            report.AppendLine();
            report.AppendLine($"### {turn.Question}");
            report.AppendLine();
            report.AppendLine($"**Graph** — {turn.Graph.LatencyMs}ms, {turn.Graph.ContextTokens} tokens, files touched: {turn.Graph.SourcesDisplay}");
            report.AppendLine();
            report.AppendLine(turn.Graph.Answer);
            report.AppendLine();
            report.AppendLine($"**Vector** — {turn.Vector.LatencyMs}ms, {turn.Vector.ContextTokens} tokens, files touched: {turn.Vector.SourcesDisplay}");
            report.AppendLine();
            report.AppendLine(turn.Vector.Answer);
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
