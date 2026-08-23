using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Models;

namespace CodeAnalyzer.Research.Services.Providers;

/// <summary>
/// Common interface over Ollama and any OpenAI-compatible hosted provider —
/// ported standalone from the product app's own ILLMProvider (same shape,
/// no ProjectReference) so the research tool can offer the same
/// provider/model choice for answer generation. See
/// docs/architecture.md's "LLM provider abstraction" for the original.
/// </summary>
public interface ILLMProvider
{
    Task<ProviderConnectionResult> TestConnectionAsync(CancellationToken cancellationToken = default);

    /// <summary>The provider runtime's own version, when it has one; null for hosted providers. Never throws.</summary>
    Task<string?> GetVersionAsync(CancellationToken cancellationToken = default);

    Task<IReadOnlyList<string>> GetModelsAsync(CancellationToken cancellationToken = default);

    /// <summary>Yields response text chunks as they stream in.</summary>
    IAsyncEnumerable<string> StreamChatAsync(
        string model, IReadOnlyList<ChatMessage> messages, CancellationToken cancellationToken = default);
}
