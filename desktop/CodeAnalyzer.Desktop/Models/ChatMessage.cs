namespace CodeAnalyzer.Desktop.Models;

public sealed class ChatMessage
{
    public required string Role { get; init; } // "user" | "assistant" | "system"

    public required string Content { get; init; }
}
