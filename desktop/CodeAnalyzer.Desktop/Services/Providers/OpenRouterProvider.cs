using System.Net.Http;

namespace CodeAnalyzer.Desktop.Services.Providers;

public sealed class OpenRouterProvider(HttpClient httpClient, string apiKey)
    : OpenAiCompatibleProvider(httpClient, "https://openrouter.ai/api/v1", apiKey, "OpenRouter", keyCheckPath: "/key");
