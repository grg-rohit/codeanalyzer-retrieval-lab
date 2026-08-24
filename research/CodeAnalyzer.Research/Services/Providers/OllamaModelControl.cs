using System;
using System.IO;
using System.Net.Http;
using System.Net.Http.Json;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace CodeAnalyzer.Research.Services.Providers;

/// <summary>
/// Explicit model unload/install, so a stuck/leftover Ollama runner can be
/// cleared and a missing model can be pulled from within the app instead
/// of requiring a terminal. Verified directly before writing this:
/// - Unload: POST /api/generate with keep_alive:0 and no prompt returns
///   {"done_reason":"unload"}, and `ollama ps` immediately shows the model
///   transition to "Stopping...".
/// - Pull: POST /api/pull with {model, stream:true} streams NDJSON lines
///   shaped {"status": "pulling manifest"}, then repeated
///   {"status": "pulling <digest>", "digest", "total", "completed"} lines
///   as each layer downloads, then {"status": "verifying sha256 digest"},
///   {"status": "writing manifest"}, and finally {"status": "success"}.
/// </summary>
public static class OllamaModelControl
{
    public static async Task UnloadAsync(
        HttpClient httpClient, string model, string baseUrl = "http://localhost:11434", CancellationToken cancellationToken = default)
    {
        var response = await httpClient.PostAsJsonAsync(
            $"{baseUrl}/api/generate", new { model, keep_alive = 0 }, cancellationToken);
        await HttpErrorDetail.EnsureSuccessOrThrowWithDetailAsync(response, "Ollama /api/generate (unload)", cancellationToken);
    }

    public static async Task PullAsync(
        HttpClient httpClient, string model, IProgress<PullProgress>? progress = null,
        string baseUrl = "http://localhost:11434", CancellationToken cancellationToken = default)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, $"{baseUrl}/api/pull")
        {
            Content = JsonContent.Create(new { model, stream = true }),
        };

        using var response = await httpClient.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, cancellationToken);
        await HttpErrorDetail.EnsureSuccessOrThrowWithDetailAsync(response, "Ollama /api/pull", cancellationToken);

        await using var stream = await response.Content.ReadAsStreamAsync(cancellationToken);
        using var reader = new StreamReader(stream);

        while (await reader.ReadLineAsync(cancellationToken) is { } line)
        {
            if (string.IsNullOrWhiteSpace(line))
                continue;

            using var document = JsonDocument.Parse(line);
            var root = document.RootElement;

            if (root.TryGetProperty("error", out var errorProp))
                throw new InvalidOperationException($"Ollama pull failed: {errorProp.GetString()}");

            var status = root.TryGetProperty("status", out var statusProp) ? statusProp.GetString() : null;
            if (status is null)
                continue;

            if (root.TryGetProperty("total", out var totalProp) && root.TryGetProperty("completed", out var completedProp)
                && totalProp.TryGetInt64(out var total) && total > 0 && completedProp.TryGetInt64(out var completed))
            {
                var percent = (double)completed / total * 100;
                progress?.Report(new PullProgress(
                    $"{status}: {percent:F0}% ({completed / 1_000_000}MB / {total / 1_000_000}MB)", percent));
            }
            else
            {
                // No total/completed on this line (e.g. "pulling manifest",
                // "verifying sha256 digest") — nothing to compute a real
                // percentage from, so the caller should show an
                // indeterminate indicator instead of a stuck/wrong number.
                progress?.Report(new PullProgress(status, null));
            }

            if (status == "success")
                return;
        }
    }
}

/// <summary>One line of /api/pull progress. Percent is null when the current status has no byte total to compute one from (show an indeterminate indicator instead).</summary>
public readonly record struct PullProgress(string StatusText, double? Percent);
