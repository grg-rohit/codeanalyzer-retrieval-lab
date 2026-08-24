using System;
using System.Net.Http;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace CodeAnalyzer.Research.Services.Providers;

/// <summary>
/// A bare EnsureSuccessStatusCode() discards whatever error body a
/// provider actually sent back — real, specific reasons (a model that
/// doesn't exist, a rate limit, a bad request) get flattened into an
/// undiagnosable "429 (TooManyRequests)" with no detail, exactly what
/// happened with a real 429 from Ollama's /api/chat during this branch's
/// own development. This reads the body and pulls out a human-readable
/// reason before throwing, shared by every provider (Ollama's
/// {"error": "..."}, OpenAI-compatible/Gemini's {"error": {"message": "..."}}).
/// </summary>
internal static class HttpErrorDetail
{
    public static async Task EnsureSuccessOrThrowWithDetailAsync(
        HttpResponseMessage response, string endpointDescription, CancellationToken cancellationToken)
    {
        if (response.IsSuccessStatusCode)
            return;

        var body = await response.Content.ReadAsStringAsync(cancellationToken);
        var detail = TryExtractErrorDetail(body);

        throw new InvalidOperationException(
            $"{endpointDescription} returned {(int)response.StatusCode} ({response.StatusCode})"
            + (string.IsNullOrWhiteSpace(detail) ? $": {body}" : $": {detail}"));
    }

    private static string? TryExtractErrorDetail(string body)
    {
        try
        {
            using var document = JsonDocument.Parse(body);
            var root = document.RootElement;

            if (root.TryGetProperty("error", out var errorProp))
            {
                if (errorProp.ValueKind == JsonValueKind.String)
                    return errorProp.GetString();
                if (errorProp.ValueKind == JsonValueKind.Object && errorProp.TryGetProperty("message", out var messageProp))
                    return messageProp.GetString();
            }
        }
        catch (JsonException)
        {
            // Body wasn't JSON (or wasn't the expected shape) — the caller falls back to the raw body text.
        }
        return null;
    }
}
