using System;
using System.Collections.Generic;
using System.Linq;
using System.Net.Http;
using System.Net.Http.Json;
using System.Runtime.CompilerServices;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services.Providers;

public sealed class OllamaProvider(HttpClient httpClient, string baseUrl = "http://localhost:11434") : ILLMProvider
{
    public async Task<ProviderConnectionResult> TestConnectionAsync(CancellationToken cancellationToken = default)
    {
        try
        {
            using var cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            cts.CancelAfter(TimeSpan.FromSeconds(5));

            var response = await httpClient.GetAsync($"{baseUrl}/api/tags", cts.Token);
            return response.IsSuccessStatusCode
                ? ProviderConnectionResult.Ok()
                : ProviderConnectionResult.Failure(
                    ProviderErrorCodes.ProviderError, $"Ollama responded with {(int)response.StatusCode}.");
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or OperationCanceledException)
        {
            return ProviderConnectionResult.Failure(
                ProviderErrorCodes.Unreachable, $"Ollama isn't reachable at {baseUrl}.");
        }
    }

    public async Task<string?> GetVersionAsync(CancellationToken cancellationToken = default)
    {
        try
        {
            using var cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            cts.CancelAfter(TimeSpan.FromSeconds(5));

            var response = await httpClient.GetAsync($"{baseUrl}/api/version", cts.Token);
            if (!response.IsSuccessStatusCode)
                return null;

            using var document = JsonDocument.Parse(await response.Content.ReadAsStringAsync(cts.Token));
            return document.RootElement.TryGetProperty("version", out var version) ? version.GetString() : null;
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or OperationCanceledException or JsonException)
        {
            return null;
        }
    }

    public async Task<IReadOnlyList<string>> GetModelsAsync(CancellationToken cancellationToken = default)
    {
        // A short explicit bound, same as TestConnectionAsync/GetVersionAsync —
        // listing installed models is metadata-only (no model load), so it
        // should fail fast rather than inherit the shared HttpClient's long
        // timeout (which exists for the genuinely slow StreamChatAsync case).
        using var cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        cts.CancelAfter(TimeSpan.FromSeconds(10));

        var response = await httpClient.GetAsync($"{baseUrl}/api/tags", cts.Token);
        response.EnsureSuccessStatusCode();

        using var document = JsonDocument.Parse(await response.Content.ReadAsStringAsync(cts.Token));
        if (!document.RootElement.TryGetProperty("models", out var models))
            return [];

        return models.EnumerateArray()
            .Select(m => m.TryGetProperty("name", out var name) ? name.GetString() : null)
            .Where(name => name is not null)
            .Select(name => name!)
            .ToList();
    }

    public async IAsyncEnumerable<string> StreamChatAsync(
        string model, IReadOnlyList<ChatMessage> messages, [EnumeratorCancellation] CancellationToken cancellationToken = default)
    {
        var request = new HttpRequestMessage(HttpMethod.Post, $"{baseUrl}/api/chat")
        {
            Content = JsonContent.Create(new
            {
                model,
                messages = messages.Select(m => new { role = m.Role, content = m.Content }),
                stream = true,
                options = new
                {
                    num_predict = 2048,
                },
            }),
        };

        using var response = await httpClient.SendAsync(
            request, HttpCompletionOption.ResponseHeadersRead, cancellationToken);
        response.EnsureSuccessStatusCode();

        await using var stream = await response.Content.ReadAsStreamAsync(cancellationToken);
        using var reader = new System.IO.StreamReader(stream);

        // Ollama's /api/chat streams newline-delimited JSON objects, one
        // per token/chunk, terminated by a final object with "done": true.
        while (await reader.ReadLineAsync(cancellationToken) is { } line)
        {
            if (string.IsNullOrWhiteSpace(line))
                continue;

            using var document = JsonDocument.Parse(line);
            if (document.RootElement.TryGetProperty("message", out var message) &&
                message.TryGetProperty("content", out var content))
            {
                var text = content.GetString();
                if (!string.IsNullOrEmpty(text))
                    yield return text;
            }

            if (document.RootElement.TryGetProperty("done", out var done) && done.GetBoolean())
                yield break;
        }
    }
}
