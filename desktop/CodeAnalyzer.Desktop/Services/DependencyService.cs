using System;
using System.Net.Http;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;
using CodeAnalyzer.Desktop.Services.Graphify;
using CodeAnalyzer.Desktop.Services.Repositories;

namespace CodeAnalyzer.Desktop.Services;

public sealed class DependencyService(
    IGraphifyService graphifyService, HttpClient httpClient, IAppDependencyStatusStore? statusStore = null)
    : IDependencyService
{
    private const string OllamaBaseUrl = "http://localhost:11434";

    public async Task<DependencyStatus> CheckGraphifyAsync(CancellationToken cancellationToken = default)
    {
        var version = await graphifyService.GetVersionAsync(cancellationToken);
        var status = version is null
            ? new DependencyStatus
            {
                Name = "Graphify",
                Installed = false,
                ErrorMessage = "The 'graphify' command isn't on PATH. Install it with: uv tool install graphifyy",
            }
            : new DependencyStatus { Name = "Graphify", Installed = true, Version = version };

        await CacheStatusAsync("Graphify", status, path: null);
        return status;
    }

    public async Task<DependencyStatus> CheckOllamaAsync(CancellationToken cancellationToken = default)
    {
        try
        {
            using var cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            cts.CancelAfter(TimeSpan.FromSeconds(3));

            var response = await httpClient.GetAsync($"{OllamaBaseUrl}/api/tags", cts.Token);
            if (!response.IsSuccessStatusCode)
            {
                return new DependencyStatus
                {
                    Name = "Ollama",
                    Installed = false,
                    ErrorMessage = $"Ollama responded with {(int)response.StatusCode} {response.StatusCode}",
                };
            }

            var version = await TryGetOllamaVersionAsync(cancellationToken);
            var status = new DependencyStatus
            {
                Name = "Ollama",
                Installed = true,
                Location = OllamaBaseUrl,
                Version = version,
                CompatibilityWarning = Providers.OllamaCompatibility.CheckCompatibility(version),
            };
            await CacheStatusAsync("Ollama", status, OllamaBaseUrl);
            return status;
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or OperationCanceledException)
        {
            var status = new DependencyStatus
            {
                Name = "Ollama",
                Installed = false,
                ErrorMessage = "Ollama isn't running or isn't installed (no response from localhost:11434).",
            };
            await CacheStatusAsync("Ollama", status, path: null);
            return status;
        }
    }

    private Task CacheStatusAsync(string dependencyName, DependencyStatus status, string? path) =>
        statusStore?.SaveAsync(dependencyName, status.Version, path, status.Installed ? "OK" : "Missing")
            ?? Task.CompletedTask;

    /// <summary>
    /// Best-effort: an older Ollama or a proxy in front of it might not
    /// expose /api/version at all — that's not a reason to report Ollama as
    /// unreachable when /api/tags above already succeeded, so a failure
    /// here just means no version to display, not a dependency failure.
    /// </summary>
    private async Task<string?> TryGetOllamaVersionAsync(CancellationToken cancellationToken)
    {
        try
        {
            using var cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            cts.CancelAfter(TimeSpan.FromSeconds(3));

            var response = await httpClient.GetAsync($"{OllamaBaseUrl}/api/version", cts.Token);
            if (!response.IsSuccessStatusCode)
                return null;

            using var document = JsonDocument.Parse(await response.Content.ReadAsStringAsync(cts.Token));
            return document.RootElement.TryGetProperty("version", out var v) ? v.GetString() : null;
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or OperationCanceledException or JsonException)
        {
            return null;
        }
    }

    public async Task<DependencyStatus> CheckModelsAsync(CancellationToken cancellationToken = default)
    {
        try
        {
            using var cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            cts.CancelAfter(TimeSpan.FromSeconds(3));

            var response = await httpClient.GetAsync($"{OllamaBaseUrl}/api/tags", cts.Token);
            if (!response.IsSuccessStatusCode)
            {
                return new DependencyStatus
                {
                    Name = "AI model",
                    Installed = false,
                    ErrorMessage = "Can't check models — Ollama isn't reachable.",
                };
            }

            await using var stream = await response.Content.ReadAsStreamAsync(cts.Token);
            using var document = await JsonDocument.ParseAsync(stream, cancellationToken: cts.Token);

            if (!document.RootElement.TryGetProperty("models", out var models) || models.GetArrayLength() == 0)
            {
                return new DependencyStatus
                {
                    Name = "AI model",
                    Installed = false,
                    ErrorMessage = "No model installed. Recommended: ollama pull llama3.1:8b",
                };
            }

            var firstModelName = models[0].TryGetProperty("name", out var nameProp) ? nameProp.GetString() : null;
            return new DependencyStatus { Name = "AI model", Installed = true, Version = firstModelName };
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or OperationCanceledException or JsonException)
        {
            return new DependencyStatus
            {
                Name = "AI model",
                Installed = false,
                ErrorMessage = "Can't check models — Ollama isn't reachable.",
            };
        }
    }

    public async Task<SetupDiagnostics> RunSetupDiagnosticsAsync(CancellationToken cancellationToken = default)
    {
        var graphify = await CheckGraphifyAsync(cancellationToken);
        var ollama = await CheckOllamaAsync(cancellationToken);
        var models = ollama.Installed
            ? await CheckModelsAsync(cancellationToken)
            : new DependencyStatus { Name = "AI model", Installed = false, ErrorMessage = "Ollama isn't reachable." };

        return new SetupDiagnostics { Graphify = graphify, Ollama = ollama, Models = models };
    }
}
