using System;
using System.Collections.Generic;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Net.Http.Json;
using System.Runtime.CompilerServices;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services.Providers;

/// <summary>
/// Google's Gemini API — unlike OpenRouter/xAI, this is not OpenAI-shaped
/// (no /chat/completions, no Bearer header, "model" instead of "assistant"
/// as the reply role, a separate systemInstruction field instead of a
/// "system" message in the array), so it can't extend
/// <see cref="OpenAiCompatibleProvider"/> and is implemented standalone
/// instead, the same way <see cref="OllamaProvider"/> is. Confirmed against
/// Google's own API docs, not assumed: https://ai.google.dev/api.
/// </summary>
public sealed class GeminiProvider(HttpClient httpClient, string apiKey) : ILLMProvider
{
    private const string BaseUrl = "https://generativelanguage.googleapis.com/v1beta";

    public async Task<ProviderConnectionResult> TestConnectionAsync(CancellationToken cancellationToken = default)
    {
        try
        {
            using var cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            cts.CancelAfter(TimeSpan.FromSeconds(10));

            var response = await httpClient.GetAsync(ModelsUrl(), cts.Token);

            // Confirmed via Gemini's own docs/support forum: an invalid or
            // missing key returns HTTP 400 (INVALID_ARGUMENT /
            // API_KEY_INVALID), not 401/403 like most hosted APIs — a real,
            // documented quirk, not an assumption carried over from
            // OpenRouter/xAI's Bearer-auth shape.
            if (response.StatusCode == HttpStatusCode.BadRequest)
                return ProviderConnectionResult.Failure(ProviderErrorCodes.BadKey, "Gemini rejected the API key.");

            if (!response.IsSuccessStatusCode)
                return ProviderConnectionResult.Failure(
                    ProviderErrorCodes.ProviderError, $"Gemini responded with {(int)response.StatusCode}.");

            return ProviderConnectionResult.Ok();
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or OperationCanceledException)
        {
            return ProviderConnectionResult.Failure(ProviderErrorCodes.Unreachable, "Gemini isn't reachable.");
        }
    }

    /// <summary>Hosted API — no client-visible runtime version, same as OpenRouter/xAI.</summary>
    public Task<string?> GetVersionAsync(CancellationToken cancellationToken = default) => Task.FromResult<string?>(null);

    public async Task<IReadOnlyList<string>> GetModelsAsync(CancellationToken cancellationToken = default)
    {
        using var cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        cts.CancelAfter(TimeSpan.FromSeconds(10));

        var response = await httpClient.GetAsync(ModelsUrl(), cts.Token);
        response.EnsureSuccessStatusCode();

        using var document = JsonDocument.Parse(await response.Content.ReadAsStringAsync(cts.Token));
        if (!document.RootElement.TryGetProperty("models", out var models))
            return [];

        // Each entry's "name" is e.g. "models/gemini-2.0-flash" — strip the
        // prefix so what's shown/selected matches what streamGenerateContent's
        // URL expects as {model}.
        return models.EnumerateArray()
            .Where(SupportsGenerateContent)
            .Select(m => m.TryGetProperty("name", out var name) ? name.GetString() : null)
            .Where(name => name is not null)
            .Select(name => StripModelsPrefix(name!))
            .ToList();
    }

    public async IAsyncEnumerable<string> StreamChatAsync(
        string model, IReadOnlyList<ChatMessage> messages, [EnumeratorCancellation] CancellationToken cancellationToken = default)
    {
        // Gemini's `contents` array has no "system" role — a leading system
        // message goes into the separate `systemInstruction` field instead.
        // Everything else maps "assistant" -> "model" ("user" stays "user").
        string? systemInstruction = null;
        var contents = new List<object>();
        foreach (var message in messages)
        {
            if (message.Role == "system")
            {
                systemInstruction = message.Content;
                continue;
            }

            contents.Add(new
            {
                role = message.Role == "assistant" ? "model" : "user",
                parts = new[] { new { text = message.Content } },
            });
        }

        var generationConfig = new { maxOutputTokens = 2048 };
        object requestBody = systemInstruction is null
            ? new { contents, generationConfig }
            : new { contents, systemInstruction = new { parts = new[] { new { text = systemInstruction } } }, generationConfig };

        var url = $"{BaseUrl}/models/{StripModelsPrefix(model)}:streamGenerateContent?alt=sse&key={Uri.EscapeDataString(apiKey)}";
        using var request = new HttpRequestMessage(HttpMethod.Post, url) { Content = JsonContent.Create(requestBody) };

        using var response = await httpClient.SendAsync(
            request, HttpCompletionOption.ResponseHeadersRead, cancellationToken);
        response.EnsureSuccessStatusCode();

        await using var stream = await response.Content.ReadAsStreamAsync(cancellationToken);
        using var reader = new System.IO.StreamReader(stream);

        // alt=sse: "data: <json>" lines, each a partial GenerateContentResponse.
        while (await reader.ReadLineAsync(cancellationToken) is { } line)
        {
            if (!line.StartsWith("data: ", StringComparison.Ordinal))
                continue;

            using var document = JsonDocument.Parse(line["data: ".Length..]);
            if (!document.RootElement.TryGetProperty("candidates", out var candidates) || candidates.GetArrayLength() == 0)
                continue;

            if (!candidates[0].TryGetProperty("content", out var content) ||
                !content.TryGetProperty("parts", out var parts))
                continue;

            foreach (var part in parts.EnumerateArray())
            {
                if (!part.TryGetProperty("text", out var textProp) || textProp.ValueKind != JsonValueKind.String)
                    continue;

                var text = textProp.GetString();
                if (!string.IsNullOrEmpty(text))
                    yield return text;
            }
        }
    }

    private string ModelsUrl() => $"{BaseUrl}/models?key={Uri.EscapeDataString(apiKey)}";

    private static bool SupportsGenerateContent(JsonElement model)
    {
        if (!model.TryGetProperty("supportedGenerationMethods", out var methods) ||
            methods.ValueKind != JsonValueKind.Array)
        {
            return false;
        }

        return methods.EnumerateArray().Any(method =>
            method.ValueKind == JsonValueKind.String &&
            method.GetString() == "generateContent");
    }

    private static string StripModelsPrefix(string name) =>
        name.StartsWith("models/", StringComparison.Ordinal) ? name["models/".Length..] : name;
}
