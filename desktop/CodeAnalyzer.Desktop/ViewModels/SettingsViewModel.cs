using System;
using System.Collections.ObjectModel;
using System.Net.Http;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Services.Credentials;
using CodeAnalyzer.Desktop.Services.Providers;
using CodeAnalyzer.Desktop.Services.Repositories;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace CodeAnalyzer.Desktop.ViewModels;

public partial class SettingsViewModel : ObservableObject
{
    public const string AutoModelOption = "Auto";

    private readonly IAppSettingsStore _settingsStore;
    private readonly ICredentialStore _credentialStore;
    private readonly ILlmConfigurationStore _llmConfigurationStore;
    private readonly HttpClient _httpClient;

    public SettingsViewModel(
        IAppSettingsStore settingsStore, ICredentialStore credentialStore,
        ILlmConfigurationStore llmConfigurationStore, HttpClient httpClient)
    {
        _settingsStore = settingsStore;
        _credentialStore = credentialStore;
        _llmConfigurationStore = llmConfigurationStore;
        _httpClient = httpClient;
    }

    [ObservableProperty]
    private bool _isOllamaSelected = true;

    [ObservableProperty]
    private bool _isOpenRouterSelected;

    [ObservableProperty]
    private bool _isXaiSelected;

    [ObservableProperty]
    private bool _isGeminiSelected;

    partial void OnIsOllamaSelectedChanged(bool value)
    {
        if (!value) return;
        IsOpenRouterSelected = false;
        IsXaiSelected = false;
        IsGeminiSelected = false;
        _ = LoadProviderStateAsync();
    }

    partial void OnIsOpenRouterSelectedChanged(bool value)
    {
        if (!value) return;
        IsOllamaSelected = false;
        IsXaiSelected = false;
        IsGeminiSelected = false;
        _ = LoadProviderStateAsync();
    }

    partial void OnIsXaiSelectedChanged(bool value)
    {
        if (!value) return;
        IsOllamaSelected = false;
        IsOpenRouterSelected = false;
        IsGeminiSelected = false;
        _ = LoadProviderStateAsync();
    }

    partial void OnIsGeminiSelectedChanged(bool value)
    {
        if (!value) return;
        IsOllamaSelected = false;
        IsOpenRouterSelected = false;
        IsXaiSelected = false;
        _ = LoadProviderStateAsync();
    }

    [ObservableProperty]
    private string _model = string.Empty;

    [ObservableProperty]
    private string _ollamaBaseUrl = "http://localhost:11434";

    /// <summary>
    /// Auto-fetched whenever a provider is selected (Ollama needs no key,
    /// so this needs no explicit Test Connection click for it to work) — an
    /// AutoCompleteBox in the view offers these as suggestions while still
    /// allowing free-text entry, since a freshly-released model might not
    /// be in the list yet.
    /// </summary>
    public ObservableCollection<string> AvailableModels { get; } = [];

    /// <summary>Hosted providers only — loaded from/saved to ICredentialStore, never app_settings.</summary>
    [ObservableProperty]
    private string _apiKey = string.Empty;

    [ObservableProperty]
    private string _testResultText = string.Empty;

    /// <summary>Status line under the Model field — "12 models found", "Could not list models — type one manually", etc.</summary>
    [ObservableProperty]
    private string _modelsHintText = string.Empty;

    [ObservableProperty]
    private bool _isTesting;

    public async Task InitializeAsync()
    {
        var provider = await _settingsStore.GetAsync(AppSettingsKeys.ActiveProvider) ?? "Ollama";
        IsOllamaSelected = provider == "Ollama";
        IsOpenRouterSelected = provider == "OpenRouter";
        IsXaiSelected = provider == "xAI";
        IsGeminiSelected = provider == "Gemini";

        // The Is*Selected setters above only fire OnIs*Changed when the
        // value actually flips — the "Ollama" default case leaves
        // IsOllamaSelected already true, so nothing would load without this
        // explicit call (same reasoning IsChecked-driven radio buttons
        // always need on first paint).
        await LoadProviderStateAsync();
    }

    /// <summary>
    /// Reloads everything specific to whichever provider is now selected:
    /// its API key, remembered model/endpoint, and available-models list —
    /// then, if no model has ever been chosen for this provider, auto-picks
    /// the first one Ollama/the hosted API reports rather than leaving the
    /// field blank and making the user type a model id by hand.
    /// </summary>
    private async Task LoadProviderStateAsync()
    {
        await LoadApiKeyForCurrentProviderAsync();

        var config = await _llmConfigurationStore.GetAsync(CurrentProviderName());
        OllamaBaseUrl = config?.Endpoint ?? "http://localhost:11434";

        await RefreshAvailableModelsAsync(config?.ModelName);

        Model = !string.IsNullOrWhiteSpace(config?.ModelName)
            ? config.ModelName
            : AutoModelOption;
    }

    /// <summary>
    /// Best-effort model discovery — Ollama needs no key so this can run
    /// the moment it's selected; a hosted provider needs a valid, already
    /// saved API key first, so an empty/wrong key here just means an empty
    /// list (silent — TestConnectionAsync is where key errors get reported).
    /// </summary>
    private async Task RefreshAvailableModelsAsync(string? modelToPreserve = null)
    {
        AvailableModels.Clear();
        AvailableModels.Add(AutoModelOption);
        try
        {
            foreach (var m in await BuildCurrentProvider().GetModelsAsync())
            {
                if (!AvailableModels.Contains(m))
                    AvailableModels.Add(m);
            }

            if (!string.IsNullOrWhiteSpace(modelToPreserve) && !AvailableModels.Contains(modelToPreserve))
                AvailableModels.Add(modelToPreserve);

            var discoveredCount = AvailableModels.Count - 1;
            ModelsHintText = discoveredCount switch
            {
                0 => IsOllamaSelected
                    ? "No models found — pull one first, e.g. ollama pull llama3.1:8b"
                    : "Could not list models yet — enter your API key and Test Connection.",
                1 => "1 model found.",
                var n => $"{n} models found.",
            };
        }
        catch
        {
            if (!string.IsNullOrWhiteSpace(modelToPreserve) && !AvailableModels.Contains(modelToPreserve))
                AvailableModels.Add(modelToPreserve);

            ModelsHintText = "Could not list models.";
        }
    }

    /// <summary>Explicit "Auto" action — re-fetches Ollama's model list and picks the first one, overwriting whatever's in Model now.</summary>
    [RelayCommand]
    private async Task AutoPickModelAsync()
    {
        await RefreshAvailableModelsAsync(Model);
        Model = AutoModelOption;
    }

    private async Task LoadApiKeyForCurrentProviderAsync()
    {
        var key = CurrentCredentialKey();
        ApiKey = key is null ? string.Empty : await _credentialStore.GetAsync(key) ?? string.Empty;
    }

    private string CurrentProviderName() => this switch
    {
        { IsOpenRouterSelected: true } => "OpenRouter",
        { IsXaiSelected: true } => "xAI",
        { IsGeminiSelected: true } => "Gemini",
        _ => "Ollama",
    };

    private string? CurrentCredentialKey() => this switch
    {
        { IsOpenRouterSelected: true } => CredentialKeys.OpenRouterApiKey,
        { IsXaiSelected: true } => CredentialKeys.XaiApiKey,
        { IsGeminiSelected: true } => CredentialKeys.GeminiApiKey,
        _ => null, // Ollama needs no credential — it's a local, unauthenticated API
    };

    private bool IsHostedProviderSelected() => CurrentCredentialKey() is not null;

    private ILLMProvider BuildCurrentProvider() => this switch
    {
        { IsOpenRouterSelected: true } => new OpenRouterProvider(_httpClient, ApiKey),
        { IsXaiSelected: true } => new XaiProvider(_httpClient, ApiKey),
        { IsGeminiSelected: true } => new GeminiProvider(_httpClient, ApiKey),
        _ => new OllamaProvider(_httpClient, OllamaBaseUrl),
    };

    [RelayCommand]
    private async Task TestConnectionAsync()
    {
        IsTesting = true;
        TestResultText = "Testing…";
        try
        {
            if (IsHostedProviderSelected() && string.IsNullOrWhiteSpace(ApiKey))
            {
                TestResultText = $"Enter a {CurrentProviderName()} API key first.";
                ModelsHintText = "Enter an API key and Test Connection.";
                return;
            }

            var provider = BuildCurrentProvider();
            var result = await provider.TestConnectionAsync();
            if (!result.Success)
            {
                TestResultText = $"Failed ({result.ErrorCode}): {result.ErrorMessage}";
                return;
            }

            var providerName = CurrentProviderName();
            await _llmConfigurationStore.MarkVerifiedAsync(providerName);

            var version = await provider.GetVersionAsync();
            var compatibilityWarning = OllamaCompatibility.CheckCompatibility(version);

            TestResultText = version is null
                ? "Connected successfully."
                : compatibilityWarning ?? $"Connected successfully (version {version}).";

            // A verified connection is also the right moment to (re-)fetch
            // the model list — e.g. a hosted provider's key just became
            // valid, so its models are reachable for the first time.
            await RefreshAvailableModelsAsync(Model);
        }
        catch (Exception ex)
        {
            TestResultText = $"Failed: {ex.Message}";
        }
        finally
        {
            IsTesting = false;
        }
    }

    [RelayCommand]
    private async Task SaveAsync()
    {
        var providerName = CurrentProviderName();

        await _settingsStore.SetAsync(AppSettingsKeys.ActiveProvider, providerName);
        await _llmConfigurationStore.SaveAsync(
            providerName, Model, providerName == "Ollama" ? OllamaBaseUrl : null);

        var credentialKey = CurrentCredentialKey();
        if (credentialKey is not null)
        {
            if (string.IsNullOrWhiteSpace(ApiKey))
                await _credentialStore.DeleteAsync(credentialKey);
            else
                await _credentialStore.SaveAsync(credentialKey, ApiKey);
        }

        TestResultText = "Saved.";
    }
}
