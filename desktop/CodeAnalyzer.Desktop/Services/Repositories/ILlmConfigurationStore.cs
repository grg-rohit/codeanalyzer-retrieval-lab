using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services.Repositories;

/// <summary>
/// Data access for the <c>llm_configuration</c> table — each provider
/// ("Ollama", "OpenRouter", "xAI") remembers its own model/endpoint choice
/// independently, so switching the active provider in Settings doesn't
/// forget what was configured for the others.
/// </summary>
public interface ILlmConfigurationStore
{
    Task<LlmConfiguration?> GetAsync(string provider);

    /// <summary>Upserts the model/endpoint choice. Leaves <c>last_verified_at</c> untouched.</summary>
    Task SaveAsync(string provider, string? modelName, string? endpoint);

    /// <summary>Stamps <c>last_verified_at</c> to now, after a successful TestConnectionAsync.</summary>
    Task MarkVerifiedAsync(string provider);
}
