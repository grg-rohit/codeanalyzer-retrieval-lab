namespace CodeAnalyzer.Desktop.Services.Repositories;

/// <summary>Well-known keys for <see cref="IAppSettingsStore"/>.</summary>
public static class AppSettingsKeys
{
    public const string LastSelectedPath = "last_selected_path";
    public const string LastSelectedScope = "last_selected_scope";

    /// <summary>Optional override for the Graphify executable, when it isn't on PATH.</summary>
    public const string GraphifyPath = "graphify_path";

    /// <summary>
    /// "Ollama" | "OpenRouter" | "xAI" — which provider is active. Each
    /// provider's own model/endpoint choice lives in llm_configuration
    /// (ILlmConfigurationStore), not here, so switching providers doesn't
    /// forget the others' settings.
    /// </summary>
    public const string ActiveProvider = "active_provider";
}
