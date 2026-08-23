using System.Net.Http;

namespace CodeAnalyzer.Research.Services.Providers;

public sealed class XaiProvider(HttpClient httpClient, string apiKey)
    : OpenAiCompatibleProvider(httpClient, "https://api.x.ai/v1", apiKey, "xAI", keyCheckPath: "/api-key");
