namespace CodeAnalyzer.Research.Services.Credentials;

/// <summary>
/// Same key strings as the product app's own CredentialKeys, deliberately —
/// see WindowsCredentialStore's doc comment for why sharing these (not
/// research.db-style isolation) is the right call for OS-level secrets.
/// </summary>
public static class CredentialKeys
{
    public const string OpenRouterApiKey = "openrouter_api_key";
    public const string XaiApiKey = "xai_api_key";
    public const string GeminiApiKey = "gemini_api_key";
}
