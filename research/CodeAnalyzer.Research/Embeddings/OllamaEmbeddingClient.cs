using System.Collections.Generic;
using System.Net.Http;
using System.Net.Http.Json;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Services.Providers;

namespace CodeAnalyzer.Research.Embeddings;

/// <summary>
/// Wraps Ollama's real /api/embed endpoint. Verified directly against a
/// live Ollama instance before writing this (not assumed from docs): POST
/// {model, input}, where input can be a single string or an array for
/// batching; response is {embeddings: [[float,...], ...], ...} — one
/// vector per input, in order.
/// </summary>
public sealed class OllamaEmbeddingClient(HttpClient httpClient, string model, string baseUrl = "http://localhost:11434")
{
    public async Task<IReadOnlyList<float[]>> EmbedAsync(IReadOnlyList<string> texts, CancellationToken cancellationToken = default)
    {
        var response = await httpClient.PostAsJsonAsync(
            $"{baseUrl}/api/embed", new { model, input = texts }, cancellationToken);
        await HttpErrorDetail.EnsureSuccessOrThrowWithDetailAsync(response, "Ollama /api/embed", cancellationToken);

        using var document = JsonDocument.Parse(await response.Content.ReadAsStreamAsync(cancellationToken));
        var embeddingsProp = document.RootElement.GetProperty("embeddings");

        var results = new List<float[]>(embeddingsProp.GetArrayLength());
        foreach (var vectorElement in embeddingsProp.EnumerateArray())
        {
            var vector = new float[vectorElement.GetArrayLength()];
            var i = 0;
            foreach (var component in vectorElement.EnumerateArray())
                vector[i++] = component.GetSingle();
            results.Add(vector);
        }
        return results;
    }

    public async Task<float[]> EmbedOneAsync(string text, CancellationToken cancellationToken = default)
    {
        var results = await EmbedAsync([text], cancellationToken);
        return results[0];
    }
}
