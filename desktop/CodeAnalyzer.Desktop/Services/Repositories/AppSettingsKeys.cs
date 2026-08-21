namespace CodeAnalyzer.Desktop.Services.Repositories;

/// <summary>Well-known keys for <see cref="IAppSettingsStore"/>.</summary>
public static class AppSettingsKeys
{
    public const string LastSelectedPath = "last_selected_path";
    public const string LastSelectedScope = "last_selected_scope";

    /// <summary>Optional override for the Graphify executable, when it isn't on PATH.</summary>
    public const string GraphifyPath = "graphify_path";

    /// <summary>"Ollama" | "OpenRouter" | "xAI".</summary>
    public const string ActiveProvider = "active_provider";
    public const string SelectedModel = "selected_model";

    /// <summary>Override for Ollama's base URL; unused for hosted providers (fixed URLs).</summary>
    public const string OllamaBaseUrl = "ollama_base_url";
}
