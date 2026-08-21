using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;
using CodeAnalyzer.Desktop.Services.Credentials;
using CodeAnalyzer.Desktop.Services.Graphify;
using CodeAnalyzer.Desktop.Services.Providers;
using CodeAnalyzer.Desktop.Services.Repositories;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace CodeAnalyzer.Desktop.ViewModels;

/// <summary>
/// Chat-session management plus, as of Phase 8, the RAG pipeline itself:
/// retrieve graph context for the active snapshot via `graphify query`,
/// build a grounded prompt, stream the answer from the active LLM
/// provider, and persist the finished message with its retrieval
/// metadata. See phases.md's Phase 8 "Request flow".
/// </summary>
public partial class ChatViewModel : ObservableObject
{
    private readonly IChatSessionRepository _sessionRepository;
    private readonly IChatMessageRepository _messageRepository;
    private readonly IGraphifyService _graphifyService;
    private readonly ISourceTextIndexRepository _sourceTextIndexRepository;
    private readonly IAppSettingsStore _settingsStore;
    private readonly ICredentialStore _credentialStore;
    private readonly ILlmConfigurationStore _llmConfigurationStore;
    private readonly HttpClient _httpClient;

    private string? _repositoryId;
    private string _repositoryDisplayName = "this repository";
    private string? _snapshotId;
    private string? _graphJsonPath;

    public ChatViewModel(
        IChatSessionRepository sessionRepository,
        IChatMessageRepository messageRepository,
        IGraphifyService graphifyService,
        ISourceTextIndexRepository sourceTextIndexRepository,
        IAppSettingsStore settingsStore,
        ICredentialStore credentialStore,
        ILlmConfigurationStore llmConfigurationStore,
        HttpClient httpClient)
    {
        _sessionRepository = sessionRepository;
        _messageRepository = messageRepository;
        _graphifyService = graphifyService;
        _sourceTextIndexRepository = sourceTextIndexRepository;
        _settingsStore = settingsStore;
        _credentialStore = credentialStore;
        _llmConfigurationStore = llmConfigurationStore;
        _httpClient = httpClient;
    }

    public ObservableCollection<ChatSession> Sessions { get; } = [];

    public ObservableCollection<ChatMessageRecord> Messages { get; } = [];

    // HasSelectedSession reads SelectedSession, but RelayCommand only
    // re-evaluates CanExecute for properties explicitly listed here —
    // without this, Rename/Archive/Delete get cached disabled at
    // construction (SelectedSession is null then) and never re-enable, no
    // matter what the user actually selects afterward. Real bug, found via
    // real UI use — every prior test drove these commands directly via
    // ExecuteAsync(), which bypasses the CanExecute gate a real click
    // respects. SendCommand deliberately isn't listed here — CanSend no
    // longer depends on SelectedSession (see its own comment).
    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(RenameCommand))]
    [NotifyCanExecuteChangedFor(nameof(ArchiveCommand))]
    [NotifyCanExecuteChangedFor(nameof(DeletePermanentlyCommand))]
    private ChatSession? _selectedSession;

    partial void OnSelectedSessionChanged(ChatSession? value)
    {
        RenameText = value?.Title ?? string.Empty;
        _ = LoadMessagesAsync();
    }

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(SendCommand))]
    private string _newMessageText = string.Empty;

    [ObservableProperty]
    private string _renameText = string.Empty;

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(SendCommand))]
    private bool _isSending;

    public async Task LoadForRepositoryAsync(string repositoryId, string repositoryDisplayName)
    {
        _repositoryId = repositoryId;
        _repositoryDisplayName = repositoryDisplayName;
        await ReloadSessionsAsync();
    }

    /// <summary>
    /// Called by MainWindowViewModel whenever the active snapshot changes
    /// (repository opened, graph built, index updated) — chat questions
    /// always retrieve against the snapshot currently shown, never a stale
    /// one. Null when no graph has been built yet; SendAsync then answers
    /// without repository context instead of failing.
    /// </summary>
    public void SetActiveSnapshot(string? snapshotId, string? graphJsonPath)
    {
        _snapshotId = snapshotId;
        _graphJsonPath = graphJsonPath;
    }

    private async Task ReloadSessionsAsync()
    {
        var previouslySelectedId = SelectedSession?.Id;
        Sessions.Clear();
        Messages.Clear();

        if (_repositoryId is null)
            return;

        foreach (var session in await _sessionRepository.GetActiveForRepositoryAsync(_repositoryId))
            Sessions.Add(session);

        SelectedSession = Sessions.FirstOrDefault(s => s.Id == previouslySelectedId) ?? Sessions.FirstOrDefault();
    }

    private async Task LoadMessagesAsync()
    {
        Messages.Clear();
        if (SelectedSession is null)
            return;

        foreach (var message in await _messageRepository.GetForSessionAsync(SelectedSession.Id))
            Messages.Add(message);
    }

    [RelayCommand]
    private async Task NewChatAsync()
    {
        if (_repositoryId is null)
            return;

        var session = await _sessionRepository.CreateAsync(_repositoryId, $"Chat {DateTime.Now:g}");
        await ReloadSessionsAsync();
        SelectedSession = Sessions.FirstOrDefault(s => s.Id == session.Id);
    }

    private bool HasSelectedSession() => SelectedSession is not null;

    [RelayCommand(CanExecute = nameof(HasSelectedSession))]
    private async Task RenameAsync()
    {
        if (SelectedSession is null || string.IsNullOrWhiteSpace(RenameText))
            return;

        await _sessionRepository.RenameAsync(SelectedSession.Id, RenameText.Trim());
        await ReloadSessionsAsync();
    }

    [RelayCommand(CanExecute = nameof(HasSelectedSession))]
    private async Task ArchiveAsync()
    {
        if (SelectedSession is null)
            return;

        await _sessionRepository.ArchiveAsync(SelectedSession.Id);
        SelectedSession = null;
        await ReloadSessionsAsync();
    }

    [RelayCommand(CanExecute = nameof(HasSelectedSession))]
    private async Task DeletePermanentlyAsync()
    {
        if (SelectedSession is null)
            return;

        await _sessionRepository.DeleteImmediatelyAsync(SelectedSession.Id);
        SelectedSession = null;
        await ReloadSessionsAsync();
    }

    // Deliberately does NOT require SelectedSession — the composer is
    // always visible/usable (matches the reference chat UX this pane was
    // redesigned after), so requiring a separate "New Chat" click first is
    // a trap: nothing in the UI signals that requirement, and it silently
    // disables Send with no visible reason. SendAsync below auto-starts a
    // session instead when none is selected yet.
    private bool CanSend() => !IsSending && !string.IsNullOrWhiteSpace(NewMessageText);

    [RelayCommand(CanExecute = nameof(CanSend))]
    private async Task SendAsync()
    {
        if (string.IsNullOrWhiteSpace(NewMessageText))
            return;

        if (SelectedSession is null)
            await NewChatAsync();

        // Still null means there's no repository open at all yet (NewChatAsync
        // no-ops without one) — genuinely nothing to send a message into.
        if (SelectedSession is null)
            return;

        var sessionId = SelectedSession.Id;
        var question = NewMessageText.Trim();
        NewMessageText = string.Empty;

        IsSending = true;
        ChatMessageRecord? draft = null;
        var answer = new StringBuilder();
        try
        {
            // Persisting the user's own message can throw too (found for
            // real: a stale in-memory snapshot id no longer present in the
            // database violates chat_messages' FK constraint) — this used
            // to happen before the try/catch below, so a failure here
            // silently vanished (AsyncRelayCommand swallows an unhandled
            // fault by default) rather than showing anything or resetting
            // IsSending, leaving Send looking permanently broken.
            Messages.Add(await _messageRepository.AddAsync(sessionId, "user", question, _snapshotId));

            // ── Retrieval: graphify query (structural) + FTS5 (lexical) against
            // the active snapshot. Verified (see phases.md Phase 9) that these
            // catch different gaps — Graphify has no node at all for a string
            // literal or comment, so a question phrased around text rather
            // than a symbol name can return nothing from graph traversal alone.
            // A missing snapshot or a failed lookup on either side is not
            // fatal — fall back to whatever context is available rather than
            // blocking the message.
            string? graphContext = null;
            if (_graphJsonPath is not null)
            {
                var queryResult = await _graphifyService.QueryAsync(_graphJsonPath, question);
                if (queryResult.Success)
                    graphContext = queryResult.ContextText;
            }

            IReadOnlyList<SourceTextHit> lexicalHits = [];
            if (_snapshotId is not null)
                lexicalHits = await _sourceTextIndexRepository.SearchAsync(_snapshotId, question);

            var contextText = BuildContextText(graphContext, lexicalHits);

            var provider = await BuildActiveProviderAsync();
            if (provider is null)
            {
                Messages.Add(await _messageRepository.AddAsync(
                    sessionId, "assistant",
                    "No LLM provider is configured yet. Open Settings to choose a provider and model.",
                    _snapshotId));
                return;
            }

            var (llmProvider, model) = provider.Value;
            var promptMessages = BuildPromptMessages(contextText);

            draft = new ChatMessageRecord
            {
                Id = -1,
                SessionId = sessionId,
                SnapshotId = _snapshotId,
                Role = "assistant",
                CreatedAt = DateTimeOffset.UtcNow,
            };
            Messages.Add(draft);

            await foreach (var chunk in llmProvider.StreamChatAsync(model, promptMessages))
            {
                answer.Append(chunk);
                draft.Content = answer.ToString();
            }

            var retrievedContextJson = contextText is null
                ? null
                : JsonSerializer.Serialize(new
                {
                    query = question,
                    graphContext,
                    lexicalHits = lexicalHits.Select(h => new { h.FilePath, h.Snippet }),
                });

            var persisted = await _messageRepository.AddAsync(
                sessionId, "assistant", answer.ToString(), _snapshotId, retrievedContextJson);

            var index = Messages.IndexOf(draft);
            if (index >= 0)
                Messages[index] = persisted;
        }
        catch (Exception ex)
        {
            // A retrieval, provider, or persistence failure must never
            // corrupt chat history or leave Send looking silently broken —
            // record a visible failure as the reply instead.
            try
            {
                if (draft is not null && answer.Length > 0)
                {
                    var partialText = answer + "\n\n[Response stopped early: " + ex.Message + "]";
                    draft.Content = partialText;

                    var persistedPartial = await _messageRepository.AddAsync(
                        sessionId, "assistant", partialText, _snapshotId);

                    var index = Messages.IndexOf(draft);
                    if (index >= 0)
                        Messages[index] = persistedPartial;

                    return;
                }

                if (draft is not null)
                    Messages.Remove(draft);

                Messages.Add(await _messageRepository.AddAsync(
                    sessionId, "assistant", $"Couldn't get a response: {ex.Message}", _snapshotId));
            }
            catch
            {
                // Persisting even the error reply failed — nothing more to
                // do safely here. finally below still resets IsSending, so
                // the UI doesn't get stuck disabled.
            }
        }
        finally
        {
            IsSending = false;
        }
    }

    /// <summary>Merges structural (Graphify) and lexical (FTS5) retrieval into one context block for the prompt.</summary>
    private static string? BuildContextText(string? graphContext, IReadOnlyList<SourceTextHit> lexicalHits)
    {
        if (string.IsNullOrEmpty(graphContext) && lexicalHits.Count == 0)
            return null;

        var text = new StringBuilder();
        if (!string.IsNullOrEmpty(graphContext))
        {
            text.AppendLine("Structural context (code graph):");
            text.AppendLine(graphContext);
        }

        if (lexicalHits.Count > 0)
        {
            if (text.Length > 0)
                text.AppendLine();
            text.AppendLine("Lexical matches (source text search):");
            foreach (var hit in lexicalHits)
                text.AppendLine($"{hit.FilePath}: {hit.Snippet}");
        }

        return text.ToString();
    }

    /// <summary>
    /// System message grounding the conversation (question, repository,
    /// snapshot identity, retrieved context, anti-hallucination
    /// instruction) followed by the full visible history — the just-added
    /// user question is already the last item in <see cref="Messages"/> at
    /// this point, so it doesn't need to be added again.
    /// </summary>
    private List<ChatMessage> BuildPromptMessages(string? contextText)
    {
        var system = new StringBuilder();
        system.AppendLine($"You are CodeAnalyzer's assistant for the repository \"{_repositoryDisplayName}\".");
        system.AppendLine(_snapshotId is null
            ? "No indexed snapshot is active for this repository yet."
            : $"Active indexed snapshot: {_snapshotId}.");

        if (contextText is { Length: > 0 })
        {
            system.AppendLine("Relevant context retrieved from the repository's code graph:");
            system.AppendLine(contextText);
        }
        else
        {
            system.AppendLine("No repository graph context could be retrieved for this question.");
        }

        system.AppendLine("Answer using only the retrieved context and the conversation history below. " +
                           "If they don't support an answer, say so explicitly rather than guessing.");

        var messages = new List<ChatMessage> { new() { Role = "system", Content = system.ToString() } };
        messages.AddRange(Messages
            .Where(m => m.Role is "user" or "assistant")
            .Select(m => new ChatMessage { Role = m.Role, Content = m.Content }));
        return messages;
    }

    /// <summary>
    /// Mirrors SettingsViewModel.BuildCurrentProvider() — reads Phase 6/10's
    /// persisted settings/credentials/llm_configuration fresh on every
    /// send, so a provider change in Settings takes effect on the very next
    /// message. "Auto" resolves against the provider's current model list.
    /// </summary>
    private async Task<(ILLMProvider Provider, string Model)?> BuildActiveProviderAsync()
    {
        var providerName = await _settingsStore.GetAsync(AppSettingsKeys.ActiveProvider) ?? "Ollama";

        var config = await _llmConfigurationStore.GetAsync(providerName);

        ILLMProvider provider = providerName switch
        {
            "OpenRouter" => new OpenRouterProvider(
                _httpClient, await _credentialStore.GetAsync(CredentialKeys.OpenRouterApiKey) ?? string.Empty),
            "xAI" => new XaiProvider(
                _httpClient, await _credentialStore.GetAsync(CredentialKeys.XaiApiKey) ?? string.Empty),
            "Gemini" => new GeminiProvider(
                _httpClient, await _credentialStore.GetAsync(CredentialKeys.GeminiApiKey) ?? string.Empty),
            _ => new OllamaProvider(_httpClient, config?.Endpoint ?? "http://localhost:11434"),
        };

        var model = config?.ModelName;
        var shouldAutoPick = string.IsNullOrWhiteSpace(model) || model == SettingsViewModel.AutoModelOption;
        if (shouldAutoPick)
        {
            var models = await provider.GetModelsAsync();
            model = models.FirstOrDefault();
        }
        else
        {
            var models = await provider.GetModelsAsync();
            if (!models.Contains(model))
                model = models.FirstOrDefault();
        }

        if (string.IsNullOrWhiteSpace(model))
            return null;

        return (provider, model);
    }
}
