using System.Diagnostics;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;
using CodeAnalyzer.Desktop.Services;
using CodeAnalyzer.Desktop.Services.Repositories;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace CodeAnalyzer.Desktop.ViewModels;

public partial class SetupWizardViewModel : ObservableObject
{
    private readonly IDependencyService _dependencyService;
    private readonly IAppDependencyStatusStore? _statusStore;

    public SetupWizardViewModel(IDependencyService dependencyService, IAppDependencyStatusStore? statusStore = null)
    {
        _dependencyService = dependencyService;
        _statusStore = statusStore;
    }

    /// <summary>
    /// Paints last-known status (from app_dependencies) immediately, before
    /// the real, possibly-slow live check finishes — so "Check Again" (and
    /// the wizard's first paint) feels instant rather than blank. Purely
    /// cosmetic: CheckAsync always runs after this and is authoritative.
    /// </summary>
    public async Task LoadCachedStatusAsync()
    {
        if (_statusStore is null)
            return;

        var graphify = await _statusStore.GetAsync("Graphify");
        if (graphify is not null)
            GraphifyStatus = ToDependencyStatus(graphify);

        var ollama = await _statusStore.GetAsync("Ollama");
        if (ollama is not null)
            OllamaStatus = ToDependencyStatus(ollama);
    }

    private static DependencyStatus ToDependencyStatus(CachedDependencyStatus cached) => new()
    {
        Name = cached.DependencyName,
        Installed = cached.Status == "OK",
        Version = cached.Version,
        Location = cached.Path,
        ErrorMessage = cached.Status == "OK" ? null : $"Last checked {cached.LastCheckedAt.LocalDateTime:g} — refreshing…",
    };

    [ObservableProperty]
    private DependencyStatus? _graphifyStatus;

    [ObservableProperty]
    private DependencyStatus? _ollamaStatus;

    [ObservableProperty]
    private DependencyStatus? _modelsStatus;

    [ObservableProperty]
    private bool _isChecking;

    /// <summary>
    /// Ollama/models are soft-required — missing them blocks chat (Phase 8)
    /// later, not repository analysis, so only Graphify gates Continue.
    /// </summary>
    [ObservableProperty]
    private bool _canContinue;

    public async Task CheckAsync()
    {
        IsChecking = true;
        try
        {
            var diagnostics = await _dependencyService.RunSetupDiagnosticsAsync();
            GraphifyStatus = diagnostics.Graphify;
            OllamaStatus = diagnostics.Ollama;
            ModelsStatus = diagnostics.Models;
            CanContinue = diagnostics.CanProceed;
        }
        finally
        {
            IsChecking = false;
        }
    }

    [RelayCommand]
    private Task CheckAgainAsync() => CheckAsync();

    [RelayCommand]
    private void OpenGraphifyHelp() => OpenUrl("https://github.com/Graphify-Labs/graphify");

    [RelayCommand]
    private void OpenOllamaHelp() => OpenUrl("https://ollama.com/download");

    private static void OpenUrl(string url)
    {
        try
        {
            Process.Start(new ProcessStartInfo { FileName = url, UseShellExecute = true });
        }
        catch
        {
            // Best-effort — if the default browser can't be launched, the
            // wizard's text already shows the URL for the user to copy.
        }
    }
}
