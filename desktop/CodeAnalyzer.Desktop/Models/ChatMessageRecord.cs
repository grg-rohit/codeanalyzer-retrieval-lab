using System;
using CommunityToolkit.Mvvm.ComponentModel;

namespace CodeAnalyzer.Desktop.Models;

/// <summary>
/// A persisted chat message. Distinct from <see cref="ChatMessage"/> (the
/// minimal role+content shape sent to an <c>ILLMProvider</c>) — this one
/// carries the identity/provenance a UI and history need.
///
/// <see cref="Content"/> is observable (not init-only) so a streamed
/// assistant reply can be appended to in place and have the bound
/// <c>ItemsControl</c> update live — see ChatViewModel.SendAsync.
/// </summary>
public sealed partial class ChatMessageRecord : ObservableObject
{
    public required long Id { get; init; }

    public required string SessionId { get; init; }

    /// <summary>Which repository snapshot supplied this message's context — Phase 8 sets this; null until then.</summary>
    public string? SnapshotId { get; init; }

    public required string Role { get; init; } // "user" | "assistant" | "system"

    [ObservableProperty]
    private string _content = string.Empty;

    public string? RetrievedContextJson { get; init; }

    public required DateTimeOffset CreatedAt { get; init; }
}
