using System.Diagnostics;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;
using CodeAnalyzer.Desktop.Services;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace CodeAnalyzer.Desktop.ViewModels;

public partial class SetupWizardViewModel : ObservableObject
{
    private readonly IDependencyService _dependencyService;

    public SetupWizardViewModel(IDependencyService dependencyService)
    {
        _dependencyService = dependencyService;
    }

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
