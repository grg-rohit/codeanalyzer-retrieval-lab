using System.Collections.Generic;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Models;

namespace CodeAnalyzer.Research.Services.Providers;

/// <summary>
/// The research pipeline needs one complete answer string to persist to
/// research.db, not a live token stream for a UI — this collects
/// ILLMProvider.StreamChatAsync's chunks into a single string so every
/// provider (Ollama/Gemini/OpenRouter/xAI) can be used identically as the
/// research tool's answer-generation model.
/// </summary>
public static class LlmProviderExtensions
{
    public static Task<string> GenerateAsync(
        this ILLMProvider provider, string model, string prompt, CancellationToken cancellationToken = default) =>
        provider.GenerateAsync(model, new[] { new ChatMessage { Role = "user", Content = prompt } }, cancellationToken);

    /// <summary>Multi-turn overload — needed by GrepGlobReadRetrievalStrategy's ReAct loop, which must preserve conversation history across rounds.</summary>
    public static async Task<string> GenerateAsync(
        this ILLMProvider provider, string model, IReadOnlyList<ChatMessage> messages, CancellationToken cancellationToken = default)
    {
        var builder = new StringBuilder();
        await foreach (var chunk in provider.StreamChatAsync(model, messages, cancellationToken))
            builder.Append(chunk);

        return builder.ToString();
    }
}
