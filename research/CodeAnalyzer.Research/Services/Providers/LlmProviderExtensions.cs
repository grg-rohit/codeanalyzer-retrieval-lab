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
    public static async Task<string> GenerateAsync(
        this ILLMProvider provider, string model, string prompt, CancellationToken cancellationToken = default)
    {
        var builder = new StringBuilder();
        var messages = new[] { new ChatMessage { Role = "user", Content = prompt } };

        await foreach (var chunk in provider.StreamChatAsync(model, messages, cancellationToken))
            builder.Append(chunk);

        return builder.ToString();
    }
}
