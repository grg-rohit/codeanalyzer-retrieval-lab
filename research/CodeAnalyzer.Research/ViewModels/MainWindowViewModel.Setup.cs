using System;
using System.Diagnostics;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Services;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace CodeAnalyzer.Research.ViewModels;

public partial class MainWindowViewModel
{
    [ObservableProperty] private bool _isDependencySetupVisible = true;
    [ObservableProperty] private bool _isCheckingDependencies;
    [ObservableProperty] private bool _isInstallingGraphify;
    [ObservableProperty] private string _ollamaSetupStatus = "Checking Ollama...";
    [ObservableProperty] private string _graphifySetupStatus = "Checking Graphify...";
    [ObservableProperty] private string _dependencySetupMessage = string.Empty;
    private bool _dependenciesReady;

    [RelayCommand]
    private void ShowDependencySetup() => IsDependencySetupVisible = !IsDependencySetupVisible;

    [RelayCommand]
    private async Task CheckDependenciesAsync()
    {
        if (IsCheckingDependencies) return;
        IsCheckingDependencies = true;
        try
        {
            var graph = await DependencySetup.RunAsync("graphify", ["--version"], TimeSpan.FromSeconds(10));
            GraphifySetupStatus = graph.Success ? "Graphify: ready" : "Graphify: missing or unable to run";
            bool ollamaReady;
            try
            {
                using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(3) };
                using var response = await client.GetAsync("http://localhost:11434/api/tags");
                ollamaReady = response.IsSuccessStatusCode;
            }
            catch (Exception ex) when (ex is HttpRequestException or OperationCanceledException)
            { ollamaReady = false; }
            OllamaSetupStatus = ollamaReady ? "Ollama: running" : "Ollama: install or start the application";
            _dependenciesReady = graph.Success && ollamaReady;
            if (!_dependenciesReady) { IsDependencySetupVisible = true; SelectedPage = "Settings"; }
            OnPropertyChanged(nameof(DependencySummary));
            if (_dependenciesReady) await CheckAnswerModelInstalledAsync();
        }
        finally { IsCheckingDependencies = false; }
    }

    [RelayCommand]
    private void InstallOllama() => OpenSetupPage("https://ollama.com/download");

    [RelayCommand]
    private void InstallUv() => OpenSetupPage("https://docs.astral.sh/uv/getting-started/installation/");

    private void OpenSetupPage(string url)
    {
        try
        {
            Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
            DependencySetupMessage = "Complete installation, start Ollama if needed, then select Recheck dependencies.";
        }
        catch (Exception ex) { DependencySetupMessage = ex.Message; }
    }

    [RelayCommand]
    private async Task InstallGraphifyAsync()
    {
        if (IsInstallingGraphify) return;
        IsInstallingGraphify = true;
        try
        {
            var uv = await DependencySetup.RunAsync("uv", ["--version"], TimeSpan.FromSeconds(5));
            if (!uv.Success)
            {
                DependencySetupMessage = "Install uv using the uv installation button, then select Install Graphify again.";
                return;
            }
            DependencySetupMessage = "Installing Graphify using uv...";
            var result = await DependencySetup.RunAsync("uv", ["tool", "install", "graphifyy"], TimeSpan.FromMinutes(10));
            DependencySetupMessage = result.Success ? "Graphify installation finished." : result.Output;
            await CheckDependenciesAsync();
        }
        finally { IsInstallingGraphify = false; }
    }
}
