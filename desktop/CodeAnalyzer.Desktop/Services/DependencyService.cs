using System;
using System.Net.Http;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;
using CodeAnalyzer.Desktop.Services.Graphify;

namespace CodeAnalyzer.Desktop.Services;

public sealed class DependencyService(IGraphifyService graphifyService, HttpClient httpClient) : IDependencyService
{
    private const string OllamaBaseUrl = "http://localhost:11434";

    public async Task<DependencyStatus> CheckGraphifyAsync(CancellationToken cancellationToken = default)
    {
        var version = await graphifyService.GetVersionAsync(cancellationToken);
        return version is null
            ? new DependencyStatus
            {
                Name = "Graphify",
                Installed = false,
                ErrorMessage = "The 'graphify' command isn't on PATH. Install it with: uv tool install graphifyy",
            }
            : new DependencyStatus { Name = "Graphify", Installed = true, Version = version };
    }

    public async Task<DependencyStatus> CheckOllamaAsync(CancellationToken cancellationToken = default)
    {
        try
        {
            using var cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            cts.CancelAfter(TimeSpan.FromSeconds(3));

            var response = await httpClient.GetAsync($"{OllamaBaseUrl}/api/tags", cts.Token);
            return response.IsSuccessStatusCode
                ? new DependencyStatus { Name = "Ollama", Installed = true, Location = OllamaBaseUrl }
                : new DependencyStatus
                {
                    Name = "Ollama",
                    Installed = false,
                    ErrorMessage = $"Ollama responded with {(int)response.StatusCode} {response.StatusCode}",
                };
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or OperationCanceledException)
        {
            return new DependencyStatus
            {
                Name = "Ollama",
                Installed = false,
                ErrorMessage = "Ollama isn't running or isn't installed (no response from localhost:11434).",
            };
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
