using System;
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
    private readonly IAppSettingsStore _settingsStore;
    private readonly ICredentialStore _credentialStore;
    private readonly HttpClient _httpClient;

    public SettingsViewModel(IAppSettingsStore settingsStore, ICredentialStore credentialStore, HttpClient httpClient)
    {
        _settingsStore = settingsStore;
        _credentialStore = credentialStore;
        _httpClient = httpClient;
    }

    [ObservableProperty]
    private bool _isOllamaSelected = true;

    [ObservableProperty]
    private bool _isOpenRouterSelected;

    [ObservableProperty]
    private bool _isXaiSelected;

    partial void OnIsOllamaSelectedChanged(bool value)
    {
        if (!value) return;
        IsOpenRouterSelected = false;
        IsXaiSelected = false;
        _ = LoadApiKeyForCurrentProviderAsync();
    }

    partial void OnIsOpenRouterSelectedChanged(bool value)
    {
        if (!value) return;
        IsOllamaSelected = false;
        IsXaiSelected = false;
        _ = LoadApiKeyForCurrentProviderAsync();
    }

    partial void OnIsXaiSelectedChanged(bool value)
    {
        if (!value) return;
        IsOllamaSelected = false;
        IsOpenRouterSelected = false;
        _ = LoadApiKeyForCurrentProviderAsync();
    }

    [ObservableProperty]
    private string _model = string.Empty;

    [ObservableProperty]
    private string _ollamaBaseUrl = "http://localhost:11434";

    /// <summary>Hosted providers only — loaded from/saved to ICredentialStore, never app_settings.</summary>
    [ObservableProperty]
    private string _apiKey = string.Empty;

    [ObservableProperty]
    private string _testResultText = string.Empty;

    [ObservableProperty]
    private bool _isTesting;

    public async Task InitializeAsync()
    {
        var provider = await _settingsStore.GetAsync(AppSettingsKeys.ActiveProvider) ?? "Ollama";
        IsOllamaSelected = provider == "Ollama";
        IsOpenRouterSelected = provider == "OpenRouter";
        IsXaiSelected = provider == "xAI";

        Model = await _settingsStore.GetAsync(AppSettingsKeys.SelectedModel) ?? string.Empty;
        OllamaBaseUrl = await _settingsStore.GetAsync(AppSettingsKeys.OllamaBaseUrl) ?? "http://localhost:11434";

        await LoadApiKeyForCurrentProviderAsync();
    }

    private async Task LoadApiKeyForCurrentProviderAsync()
    {
        var key = CurrentCredentialKey();
        ApiKey = key is null ? string.Empty : await _credentialStore.GetAsync(key) ?? string.Empty;
    }

    private string? CurrentCredentialKey() => this switch
    {
        { IsOpenRouterSelected: true } => CredentialKeys.OpenRouterApiKey,
        { IsXaiSelected: true } => CredentialKeys.XaiApiKey,
        _ => null, // Ollama needs no credential — it's a local, unauthenticated API
    };

    private ILLMProvider BuildCurrentProvider() => this switch
    {
        { IsOpenRouterSelected: true } => new OpenRouterProvider(_httpClient, ApiKey),
        { IsXaiSelected: true } => new XaiProvider(_httpClient, ApiKey),
        _ => new OllamaProvider(_httpClient, OllamaBaseUrl),
    };

    [RelayCommand]
    private async Task TestConnectionAsync()
    {
        IsTesting = true;
        TestResultText = "Testing…";
        try
        {
            var provider = BuildCurrentProvider();
            var result = await provider.TestConnectionAsync();
            TestResultText = result.Success
                ? "Connected successfully."
                : $"Failed ({result.ErrorCode}): {result.ErrorMessage}";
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
        var providerName = this switch
        {
            { IsOpenRouterSelected: true } => "OpenRouter",
            { IsXaiSelected: true } => "xAI",
            _ => "Ollama",
        };

        await _settingsStore.SetAsync(AppSettingsKeys.ActiveProvider, providerName);
        await _settingsStore.SetAsync(AppSettingsKeys.SelectedModel, Model);
        await _settingsStore.SetAsync(AppSettingsKeys.OllamaBaseUrl, OllamaBaseUrl);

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
