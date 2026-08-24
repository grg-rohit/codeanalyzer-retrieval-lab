using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Models;
using CodeAnalyzer.Research.Services.Providers;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>
/// Method C — no Graphify, no vector index, no pre-built index of any
/// kind. The answer model explores the repository itself through
/// grep/glob/read tool calls, one action per round, the same primitives a
/// coding agent (like Claude Code) actually uses — so this tool can
/// compare Graph/Vector RAG against that "no retrieval infrastructure at
/// all" baseline, not just against each other.
///
/// Deliberately not using each provider's native function-calling API —
/// support and reliability vary too much across Ollama/Gemini/OpenRouter/
/// xAI and whatever specific model is selected for answering. Instead a
/// plain-text ReAct-style loop: the system prompt gives the exact ACTION
/// syntax, the reply is parsed for one ACTION line, the real operation
/// runs against the repository, and the result comes back as an
/// OBSERVATION for the next round — bounded by MaxRounds so a model that
/// never stops exploring can't run forever.
///
/// IndexRepositoryAsync is a genuine no-op — zero indexing cost is itself
/// a real, meaningful number for this method in the comparison.
/// </summary>
public sealed class GrepGlobReadRetrievalStrategy(ILLMProvider chatProvider, string chatModel) : IRetrievalStrategy
{
    private const int MaxRounds = 6;
    private const int MaxGrepMatches = 20;
    private const int MaxGrepLineLength = 200;
    private const int MaxReadLines = 200;
    private const int MaxInitialListingFiles = 60;

    private static readonly HashSet<string> ExcludedDirectoryNames = new(StringComparer.OrdinalIgnoreCase)
    {
        "bin", "obj", "node_modules", ".git", "dist", "build", "venv", ".venv", "__pycache__", "graphify-out",
    };

    private string? _repositoryPath;
    private IReadOnlyList<string> _lastSources = [];

    public string Name => "Direct";

    public Task IndexRepositoryAsync(string repositoryPath, CancellationToken cancellationToken = default)
    {
        _repositoryPath = repositoryPath;
        return Task.CompletedTask;
    }

    public async Task<string> RetrieveContextAsync(string question, CancellationToken cancellationToken = default)
    {
        if (_repositoryPath is null)
            throw new InvalidOperationException("IndexRepositoryAsync must run before RetrieveContextAsync.");

        var touchedFiles = new SortedSet<string>(StringComparer.OrdinalIgnoreCase);
        var transcript = new StringBuilder();
        var messages = new List<ChatMessage>
        {
            new() { Role = "system", Content = BuildSystemPrompt() },
            new() { Role = "user", Content = $"Question: {question}\n\nStart exploring." },
        };

        // A weaker answer model can understand "explore before grepping"
        // conceptually but still fail to format its OWN first glob as a
        // parseable ACTION line — found via a real run where the model's
        // reply literally described running "glob **/*" in prose instead
        // of issuing it, so the loop ended after round 1 with zero real
        // files touched and a fully hallucinated answer. Auto-running one
        // real, unprompted file listing before the model gets a turn
        // removes that formatting-reliability dependency for the one step
        // (getting oriented) every reasonable agent does regardless of
        // skill — the model still decides everything from there itself.
        // These files aren't recorded as "touched" — seeing a name in a
        // listing isn't the same as the model choosing to investigate it.
        var initialListing = ListInitialFiles();
        transcript.Append($"[auto] glob **/*\n{initialListing}\n\n");
        messages.Add(new ChatMessage { Role = "user", Content = $"OBSERVATION (repository file listing, provided automatically before your first move):\n{initialListing}" });

        for (var round = 0; round < MaxRounds; round++)
        {
            var reply = await chatProvider.GenerateAsync(chatModel, messages, cancellationToken);
            messages.Add(new ChatMessage { Role = "assistant", Content = reply });

            var action = ParseAction(reply);
            if (action is null)
            {
                // No ACTION line — the model considers itself done exploring;
                // its own reply text becomes part of the gathered context.
                transcript.Append(reply).Append('\n');
                break;
            }

            var observation = ExecuteAction(action.Value, touchedFiles);
            transcript.Append($"ACTION: {action.Value.Raw}\n{observation}\n\n");
            messages.Add(new ChatMessage { Role = "user", Content = $"OBSERVATION:\n{observation}" });
        }

        _lastSources = touchedFiles.ToList();
        return transcript.ToString();
    }

    public IReadOnlyList<string> GetRetrievedSources() => _lastSources;

    private string BuildSystemPrompt() => $"""
        You are exploring a code repository named "{Path.GetFileName(_repositoryPath!.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar))}"
        to answer a question about it. You have no pre-built index, graph, or embeddings — you must find
        relevant code yourself using these actions, one per response, in exactly this format (the ACTION
        line and nothing else):

          ACTION: grep <text>              - case-insensitive substring search across the repository
          ACTION: glob <pattern>           - list files matching a wildcard, e.g. *.py or **/*.tsx
          ACTION: read <path> <start> <end> - read lines <start>-<end> of a file (repository-relative path)

        You don't know this repository's layout yet — start with a glob (e.g. "glob **/*" or "glob *.py")
        to see what files actually exist before you grep for anything, the same way you'd get oriented in
        an unfamiliar codebase before searching it. When you do grep, search for terms likely to appear in
        the CODE itself — class names, function names, framework/library keywords, filenames you noticed
        from your glob — not by repeating words from the question verbatim; grepping the question's own
        wording (e.g. grepping "architecture" because the question asks about architecture) will usually
        find nothing, since that's not how code is written.

        Issue exactly one ACTION per response. Once you have enough context to answer (or after a few
        rounds), respond with your answer as plain text with no ACTION line.
        """;

    private static (string Raw, string Verb, string Args)? ParseAction(string reply)
    {
        foreach (var line in reply.Split('\n'))
        {
            var trimmed = line.Trim();
            if (!trimmed.StartsWith("ACTION:", StringComparison.OrdinalIgnoreCase))
                continue;

            var rest = trimmed["ACTION:".Length..].Trim();
            var spaceIndex = rest.IndexOf(' ');
            if (spaceIndex < 0)
                continue;

            var verb = rest[..spaceIndex].Trim().ToLowerInvariant();
            var args = rest[(spaceIndex + 1)..].Trim();
            if (verb is "grep" or "glob" or "read" && args.Length > 0)
                return (rest, verb, args);
        }

        return null;
    }

    private string ExecuteAction((string Raw, string Verb, string Args) action, SortedSet<string> touchedFiles)
    {
        try
        {
            return action.Verb switch
            {
                "grep" => Grep(action.Args, touchedFiles),
                "glob" => Glob(action.Args, touchedFiles),
                "read" => Read(action.Args, touchedFiles),
                _ => "Unknown action.",
            };
        }
        catch (Exception ex)
        {
            return $"Error: {ex.Message}";
        }
    }

    private string Grep(string pattern, SortedSet<string> touchedFiles)
    {
        var matches = new List<string>();
        foreach (var file in EnumerateFiles(_repositoryPath!))
        {
            if (matches.Count >= MaxGrepMatches)
                break;

            string[] lines;
            try
            {
                lines = File.ReadAllLines(file);
            }
            catch (IOException)
            {
                continue;
            }

            var relativePath = Path.GetRelativePath(_repositoryPath!, file);
            for (var i = 0; i < lines.Length && matches.Count < MaxGrepMatches; i++)
            {
                if (lines[i].Contains(pattern, StringComparison.OrdinalIgnoreCase))
                {
                    var text = lines[i].Length > MaxGrepLineLength ? lines[i][..MaxGrepLineLength] + "…" : lines[i];
                    matches.Add($"{relativePath}:{i + 1}: {text}");
                    touchedFiles.Add(relativePath);
                }
            }
        }

        return matches.Count == 0
            ? $"No matches for \"{pattern}\"."
            : string.Join('\n', matches) + (matches.Count >= MaxGrepMatches ? "\n(truncated)" : string.Empty);
    }

    /// <summary>Real, unprompted file listing run automatically before the model's first turn — see RetrieveContextAsync's own comment for why. Not recorded as "touched" (a listing isn't an investigation).</summary>
    private string ListInitialFiles()
    {
        var relativePaths = EnumerateFiles(_repositoryPath!)
            .Select(f => Path.GetRelativePath(_repositoryPath!, f))
            .Take(MaxInitialListingFiles)
            .ToList();

        return relativePaths.Count == 0
            ? "(no indexable files found)"
            : string.Join('\n', relativePaths) + (relativePaths.Count >= MaxInitialListingFiles ? "\n(truncated)" : string.Empty);
    }

    private string Glob(string pattern, SortedSet<string> touchedFiles)
    {
        // Deliberately simple — always recursive, and only the filename
        // portion of the pattern is matched (a "**/" prefix is accepted
        // and ignored rather than rejected). Good enough for a bounded
        // exploration tool, not a full glob implementation.
        var filePattern = pattern.StartsWith("**/", StringComparison.Ordinal) ? pattern[3..] : pattern;

        var matches = new List<string>();
        foreach (var file in EnumerateFiles(_repositoryPath!, filePattern))
        {
            var relativePath = Path.GetRelativePath(_repositoryPath!, file);
            matches.Add(relativePath);
            touchedFiles.Add(relativePath);
            if (matches.Count >= MaxGrepMatches)
                break;
        }

        return matches.Count == 0 ? $"No files match \"{pattern}\"." : string.Join('\n', matches);
    }

    private string Read(string args, SortedSet<string> touchedFiles)
    {
        var parts = args.Split(' ', StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length < 3 || !int.TryParse(parts[^2], out var start) || !int.TryParse(parts[^1], out var end))
            return "Usage: read <path> <start> <end>";

        var relativePath = string.Join(' ', parts[..^2]);
        var fullPath = ResolveSafePath(relativePath);
        if (fullPath is null)
            return $"Refused: \"{relativePath}\" is outside the repository.";

        if (!File.Exists(fullPath))
            return $"File not found: {relativePath}";

        var lines = File.ReadAllLines(fullPath);
        var clampedStart = Math.Max(1, start);
        var clampedEnd = Math.Min(lines.Length, Math.Min(end, clampedStart + MaxReadLines - 1));
        if (clampedStart > lines.Length)
            return $"{relativePath} only has {lines.Length} lines.";

        touchedFiles.Add(relativePath);
        var sb = new StringBuilder();
        for (var i = clampedStart; i <= clampedEnd; i++)
            sb.AppendLine($"{i}: {lines[i - 1]}");
        return sb.ToString();
    }

    /// <summary>Rejects any path that resolves outside the repository — the model's own tool arguments aren't trusted input.</summary>
    private string? ResolveSafePath(string relativePath)
    {
        var repoFullPath = Path.GetFullPath(_repositoryPath!);
        var candidate = Path.GetFullPath(Path.Combine(repoFullPath, relativePath));
        return candidate.StartsWith(repoFullPath, StringComparison.OrdinalIgnoreCase) ? candidate : null;
    }

    private static IEnumerable<string> EnumerateFiles(string root, string filePattern = "*")
    {
        var stack = new Stack<string>();
        stack.Push(root);

        while (stack.Count > 0)
        {
            var dir = stack.Pop();
            IEnumerable<string> subDirectories;
            IEnumerable<string> files;
            try
            {
                subDirectories = Directory.EnumerateDirectories(dir);
                files = Directory.EnumerateFiles(dir, filePattern);
            }
            catch (Exception ex) when (ex is UnauthorizedAccessException or IOException)
            {
                continue;
            }

            foreach (var subDirectory in subDirectories)
            {
                if (!ExcludedDirectoryNames.Contains(Path.GetFileName(subDirectory)))
                    stack.Push(subDirectory);
            }

            foreach (var file in files)
                yield return file;
        }
    }
}
