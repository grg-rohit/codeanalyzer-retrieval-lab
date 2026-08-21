namespace CodeAnalyzer.Desktop.Services.Credentials;

/// <summary>Well-known keys for <see cref="ICredentialStore"/> — API keys only, never app_settings.</summary>
public static class CredentialKeys
{
    public const string OpenRouterApiKey = "openrouter_api_key";
    public const string XaiApiKey = "xai_api_key";
    public const string GeminiApiKey = "gemini_api_key";
}
