using System;
using System.Net.Http;
using System.Text.Json;

namespace CodeAnalyzer.Research.Services.Providers;

public sealed class OpenRouterProvider(HttpClient httpClient, string apiKey)
    : OpenAiCompatibleProvider(httpClient, "https://openrouter.ai/api/v1", apiKey, "OpenRouter", keyCheckPath: "/key")
{
    protected override bool IncludeListedModel(JsonElement model)
    {
        if (!base.IncludeListedModel(model))
            return false;

        return model.TryGetProperty("id", out var id) &&
               id.ValueKind == JsonValueKind.String &&
               id.GetString()?.EndsWith(":free", StringComparison.OrdinalIgnoreCase) == true;
    }
}
