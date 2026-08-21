using System;
using System.Collections.Generic;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Runtime.CompilerServices;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services.Providers;

/// <summary>
/// Shared implementation for any provider exposing an OpenAI-compatible
/// chat completions API (OpenRouter, xAI/Grok) — same request/response
/// shape, same SSE streaming format, only the base URL and API key differ.
/// </summary>
public class OpenAiCompatibleProvider(
    HttpClient httpClient, string baseUrl, string apiKey, string providerDisplayName, string keyCheckPath)
    : ILLMProvider
{
    public async Task<ProviderConnectionResult> TestConnectionAsync(CancellationToken cancellationToken = default)
    {
        // Deliberately not /models here — verified empirically that it's a
        // public, unauthenticated endpoint on both OpenRouter and xAI, so it
        // accepts a garbage key. keyCheckPath is each provider's actual
        // key-introspection endpoint (OpenRouter: /key, xAI: /api-key).
        try
        {
            using var request = new HttpRequestMessage(HttpMethod.Get, $"{baseUrl}{keyCheckPath}");
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", apiKey);

            using var cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            cts.CancelAfter(TimeSpan.FromSeconds(10));

            var response = await httpClient.SendAsync(request, cts.Token);

            if (response.StatusCode is HttpStatusCode.Unauthorized or HttpStatusCode.Forbidden)
                return ProviderConnectionResult.Failure(ProviderErrorCodes.BadKey, $"{providerDisplayName} rejected the API key.");

            if (response.StatusCode == HttpStatusCode.PaymentRequired)
                return ProviderConnectionResult.Failure(
                    ProviderErrorCodes.ProviderError, $"{providerDisplayName} key is valid, but its credit/limit is exhausted.");

            if (!response.IsSuccessStatusCode)
                return ProviderConnectionResult.Failure(
                    ProviderErrorCodes.ProviderError, $"{providerDisplayName} responded with {(int)response.StatusCode}.");

            return ProviderConnectionResult.Ok();
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or OperationCanceledException)
        {
            return ProviderConnectionResult.Failure(
                ProviderErrorCodes.Unreachable, $"{providerDisplayName} isn't reachable at {baseUrl}.");
        }
    }

    /// <summary>Hosted APIs have no client-visible runtime version — there's nothing to detect or compare.</summary>
    public Task<string?> GetVersionAsync(CancellationToken cancellationToken = default) => Task.FromResult<string?>(null);

    public async Task<IReadOnlyList<string>> GetModelsAsync(CancellationToken cancellationToken = default)
    {
        // Short explicit bound, same reasoning as OllamaProvider.GetModelsAsync
        // — a metadata listing call should fail fast, not inherit the shared
        // HttpClient's long timeout (there for genuinely slow chat streaming).
        using var cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        cts.CancelAfter(TimeSpan.FromSeconds(10));

        using var request = new HttpRequestMessage(HttpMethod.Get, $"{baseUrl}/models");
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", apiKey);

        var response = await httpClient.SendAsync(request, cts.Token);
        response.EnsureSuccessStatusCode();

        using var document = JsonDocument.Parse(await response.Content.ReadAsStringAsync(cts.Token));
        if (!document.RootElement.TryGetProperty("data", out var data))
            return [];

        return data.EnumerateArray()
            .Where(IncludeListedModel)
            .Select(m => m.TryGetProperty("id", out var id) ? id.GetString() : null)
            .Where(id => id is not null)
            .Select(id => id!)
            .ToList();
    }

    protected virtual bool IncludeListedModel(JsonElement model)
    {
        return SupportsTextModality(model, "input_modalities") &&
               SupportsTextModality(model, "output_modalities");
    }

    private static bool SupportsTextModality(JsonElement model, string propertyName)
    {
        if (!model.TryGetProperty("architecture", out var architecture) ||
            !architecture.TryGetProperty(propertyName, out var modalities) ||
            modalities.ValueKind != JsonValueKind.Array)
        {
            return true;
        }

        return modalities.EnumerateArray().Any(modality =>
            modality.ValueKind == JsonValueKind.String &&
            modality.GetString() == "text");
    }

    public async IAsyncEnumerable<string> StreamChatAsync(
        string model, IReadOnlyList<ChatMessage> messages, [EnumeratorCancellation] CancellationToken cancellationToken = default)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, $"{baseUrl}/chat/completions")
        {
            Content = JsonContent.Create(new
            {
                model,
                messages = messages.Select(m => new { role = m.Role, content = m.Content }),
                stream = true,
                max_tokens = 2048,
            }),
        };
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", apiKey);

        using var response = await httpClient.SendAsync(
            request, HttpCompletionOption.ResponseHeadersRead, cancellationToken);
        response.EnsureSuccessStatusCode();

        await using var stream = await response.Content.ReadAsStreamAsync(cancellationToken);
        using var reader = new System.IO.StreamReader(stream);

        // Server-sent events: "data: <json>" per line, blank lines between
        // events, terminated by the literal "data: [DONE]".
        while (await reader.ReadLineAsync(cancellationToken) is { } line)
        {
            if (!line.StartsWith("data: ", StringComparison.Ordinal))
                continue;

            var payload = line["data: ".Length..];
            if (payload == "[DONE]")
                yield break;

            using var document = JsonDocument.Parse(payload);
            if (!document.RootElement.TryGetProperty("choices", out var choices) || choices.GetArrayLength() == 0)
                continue;

            var delta = choices[0].TryGetProperty("delta", out var d) ? d : default;
            if (delta.ValueKind == JsonValueKind.Object &&
                delta.TryGetProperty("content", out var content) &&
                content.ValueKind == JsonValueKind.String)
            {
                var text = content.GetString();
                if (!string.IsNullOrEmpty(text))
                    yield return text;
            }
        }
    }
}
