using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services.Providers;

/// <summary>
/// Common interface over Ollama and any OpenAI-compatible hosted provider
/// (OpenRouter, xAI/Grok) — the chat layer never depends on
/// provider-specific HTTP details. See architecture.md's
/// "LLM provider abstraction".
/// </summary>
public interface ILLMProvider
{
    Task<ProviderConnectionResult> TestConnectionAsync(CancellationToken cancellationToken = default);

    /// <summary>
    /// The provider runtime's own version, when it has one — meaningful for
    /// Ollama (a locally-running, independently-upgradeable service); null
    /// for hosted providers (OpenRouter/xAI have no client-visible "version"
    /// to report). Never throws — a failed lookup returns null, the same as
    /// "no version information available."
    /// </summary>
    Task<string?> GetVersionAsync(CancellationToken cancellationToken = default);

    Task<IReadOnlyList<string>> GetModelsAsync(CancellationToken cancellationToken = default);

    /// <summary>Yields response text chunks as they stream in.</summary>
    IAsyncEnumerable<string> StreamChatAsync(
        string model, IReadOnlyList<ChatMessage> messages, CancellationToken cancellationToken = default);
}
