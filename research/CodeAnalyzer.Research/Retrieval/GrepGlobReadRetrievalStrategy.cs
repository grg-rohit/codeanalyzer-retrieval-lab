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
    private List<string> _lastLog = [];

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
        _lastSources = [];
        _lastLog = [];
        var log = _lastLog;
        var stopReason = $"Round budget exhausted ({MaxRounds}).";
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
        log.Add($"[AUTO LISTING — filenames only, not file reads]\n{ObservationLog.Preview(initialListing)}");
        transcript.Append($"[auto] glob **/*\n{initialListing}\n\n");
        messages.Add(new ChatMessage { Role = "user", Content = $"OBSERVATION (repository file listing, provided automatically before your first move):\n{initialListing}" });

        // Real bug found via live testing (fastapi_signin, login-flow and
        // data-models questions): touchedFiles.Count == 0 alone isn't
        // enough to catch every "answering without real grounding" case —
        // a model can glob its way to the exact right filename, see it
        // genuinely exists (which adds it to touchedFiles), and then answer
        // anyway with "the file contents aren't shown" without ever
        // grepping or reading it. That's a real regression from the same
        // family as the zero-action bug below, just one step further:
        // finding a file's NAME isn't the same as having looked at its
        // CONTENT. Tracked separately from touchedFiles, which a bare glob
        // hit already populates.
        var hasSeenContent = false;

        for (var round = 0; round < MaxRounds; round++)
        {
            var reply = await chatProvider.GenerateAsync(chatModel, messages, cancellationToken);
            messages.Add(new ChatMessage { Role = "assistant", Content = reply });

            var action = ParseAction(reply);
            log.Add($"[ROUND {round + 1}] Parsed action: {(action is null ? "(none)" : action.Value.Raw)}");
            if (action is null)
            {
                log.Add($"[MODEL REPLY — not an executed tool]\n{ObservationLog.Preview(reply, 1000)}");
                // Real bug found via live testing: a model can produce a
                // confident, well-formatted answer on round 0 using only the
                // auto-injected file *listing* (names, no content) — e.g.
                // guessing what a file does from its name alone — without
                // ever verifying anything with a real grep/glob/read.
                // (Confirmed with a real example: a model claimed
                // "commands.txt contains commands to retry a failed ffmpeg
                // conversion" purely from the filename; the real file was
                // two unrelated docker compose commands.) Refuse to treat a
                // no-ACTION reply as final until real code content has
                // actually been seen — but only up to the second-to-last
                // round, so a model that keeps refusing to act still gets a
                // real answer out of the final round instead of none at all.
                if (!hasSeenContent && round < MaxRounds - 1)
                {
                    var correction = touchedFiles.Count == 0
                        ? "You haven't used a real ACTION yet. Your answer must be grounded in file content you actually looked at, not guessed from filenames. Issue exactly one ACTION line (grep/glob/read) before answering."
                        : "You've found file names via glob but haven't actually looked at any real code content yet. A filename alone tells you nothing about what's inside it. Issue a real grep or read on one of the files you found before answering.";
                    transcript.Append($"[system] {correction}\n\n");
                    log.Add($"[CORRECTION] {correction}");
                    messages.Add(new ChatMessage { Role = "user", Content = correction });
                    continue;
                }

                // No ACTION line — the model considers itself done exploring;
                // its own reply text becomes part of the gathered context.
                transcript.Append(reply).Append('\n');
                stopReason = "Accepted a no-ACTION reply; exploration ended.";
                break;
            }

            var observation = ExecuteAction(action.Value, touchedFiles, question);
            log.Add($"[EXECUTED] {action.Value.Raw}\n[OBSERVATION]\n{ObservationLog.Preview(observation)}");
            if (action.Value.Verb == "grep" && !observation.StartsWith("No matches for", StringComparison.Ordinal))
                hasSeenContent = true;
            else if (action.Value.Verb == "read" && IsRealReadContent(observation))
                hasSeenContent = true;
            transcript.Append($"ACTION: {action.Value.Raw}\n{observation}\n\n");
            messages.Add(new ChatMessage { Role = "user", Content = $"OBSERVATION:\n{observation}" });
        }

        _lastSources = touchedFiles.ToList();
        log.Add($"[STOP] {stopReason} Content observed={hasSeenContent}; reported sources={_lastSources.Count}. Glob matches do not establish that file contents were read.");
        return transcript.ToString();
    }

    public IReadOnlyList<string> GetRetrievedSources() => _lastSources;
    public IReadOnlyList<string> GetExecutionLog() => _lastLog;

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
        an unfamiliar codebase before searching it. When you do grep, search for syntax you'd expect the
        CODE itself to contain — a function/class definition (`def `, `class `), an import (`import `,
        `from `), a decorator (`@app.`, `@router.`), a framework/library keyword, or a filename you
        noticed from your glob. Never grep for the question's own wording verbatim (e.g. "validate",
        "access token", "architecture") — that's a description of what you're looking for, not something
        the code actually contains, and it will find nothing.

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
            var args = StripWrappingQuotes(rest[(spaceIndex + 1)..].Trim());
            if (verb is "grep" or "glob" or "read" && args.Length > 0)
                return (rest, verb, args);
        }

        return null;
    }

    /// <summary>
    /// Models very commonly quote their own search terms (e.g. `ACTION: grep "architecture"`,
    /// matching normal shell/grep conventions) — confirmed via a real run of HybridRetrievalStrategy's
    /// identical ACTION-parsing pattern, where every quoted grep/glob silently matched nothing
    /// because the literal quote characters were part of the pattern. Strip one layer of symmetric
    /// wrapping quotes before using the argument.
    /// </summary>
    private static string StripWrappingQuotes(string args) =>
        args.Length >= 2 && ((args[0] == '"' && args[^1] == '"') || (args[0] == '\'' && args[^1] == '\''))
            ? args[1..^1]
            : args;

    /// <summary>
    /// Models also commonly format grep like a real shell command, with a leading flag
    /// (e.g. `ACTION: grep -i "ffmpeg"`) — confirmed via a real run where "-i \"ffmpeg\""
    /// was searched for literally, five times in a row, all failing, since grep/glob here
    /// are already case-insensitive substring search and have no flags to honor. Strips one
    /// leading flag-shaped token ("-i", "--ignore-case", etc.) before the pattern, then
    /// re-applies quote-stripping to whatever's left.
    /// </summary>
    private static string CleanSearchPattern(string args)
    {
        var spaceIndex = args.IndexOf(' ');
        if (spaceIndex > 0)
        {
            var firstToken = args[..spaceIndex];
            if (firstToken.Length is >= 2 and <= 15 && firstToken[0] == '-' && firstToken[1..].All(c => char.IsLetter(c) || c == '-'))
                args = args[(spaceIndex + 1)..].TrimStart();
        }
        return StripWrappingQuotes(args);
    }

    private string ExecuteAction((string Raw, string Verb, string Args) action, SortedSet<string> touchedFiles, string question)
    {
        try
        {
            return action.Verb switch
            {
                "grep" => Grep(CleanSearchPattern(action.Args), touchedFiles, question),
                "glob" => Glob(CleanSearchPattern(action.Args), touchedFiles),
                "read" => Read(action.Args, touchedFiles),
                _ => "Unknown action.",
            };
        }
        catch (Exception ex)
        {
            return $"Error: {ex.Message}";
        }
    }

    /// <summary>
    /// Real bug found via live testing (fastapi_signin, "how does the app
    /// validate an access token" question): the system prompt already says
    /// not to grep the question's own wording verbatim, but a real run
    /// still greped "validate" and "access token" literally, found nothing
    /// (the real code says decode_access_token/get_current_user), and
    /// confidently reported "this repository doesn't implement that" — a
    /// real confound for the research comparison itself, not a genuine
    /// finding about the repository (see docs/research-methodology.md).
    /// Prompt wording alone already failed once; this is a deterministic
    /// backstop that only fires when BOTH the grep found nothing AND the
    /// pattern was lifted straight from the question — a pattern that's
    /// also a real code identifier still succeeds normally and never
    /// reaches this branch.
    /// </summary>
    private static bool LooksLikeQuestionEcho(string pattern, string question) =>
        pattern.Length >= 4 && question.Contains(pattern, StringComparison.OrdinalIgnoreCase);

    /// <summary>Distinguishes a real Read() success from its own usage/error/out-of-range messages — used to drive the "seen real content" guard, not just "an action ran."</summary>
    private static bool IsRealReadContent(string observation) =>
        !observation.StartsWith("Usage:", StringComparison.Ordinal)
        && !observation.StartsWith("Refused:", StringComparison.Ordinal)
        && !observation.StartsWith("File not found:", StringComparison.Ordinal)
        && !observation.Contains(" only has ", StringComparison.Ordinal);

    private string Grep(string pattern, SortedSet<string> touchedFiles, string question)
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
                    touchedFiles.Add(NormalizeSeparators(relativePath));
                }
            }
        }

        if (matches.Count > 0)
            return string.Join('\n', matches) + (matches.Count >= MaxGrepMatches ? "\n(truncated)" : string.Empty);

        return LooksLikeQuestionEcho(pattern, question)
            ? $"No matches for \"{pattern}\" — that's wording from the question itself, not a code identifier. Search for something the CODE would actually contain instead: a function/class name, an import, a decorator, or a filename pattern."
            : $"No matches for \"{pattern}\".";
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
            touchedFiles.Add(NormalizeSeparators(relativePath));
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

        var relativePath = StripWrappingQuotes(string.Join(' ', parts[..^2]));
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

        // Real bug found via live testing, in two stages. First: Read()
        // used to add whatever raw path string the model typed in its own
        // ACTION line, unnormalized, while Grep/Glob added the native
        // Path.GetRelativePath separator (backslash on Windows) — a
        // model-typed forward-slash read of a file Grep/Glob had already
        // touched showed up as two separate "files touched" entries.
        // Fixing only Read() (this line) turned out to be incomplete: it
        // just moved which two conventions collided, since Grep/Glob still
        // added the unnormalized native separator — confirmed on a real
        // follow-up run where "app/routers/auth.py" (from this line) and
        // "app\routers\auth.py" (from Grep/Glob, still unnormalized) were
        // both listed for the same file. All three of Grep/Glob/Read now
        // call NormalizeSeparators before adding, so there's one real
        // convention throughout, not two competing partial fixes.
        touchedFiles.Add(NormalizeSeparators(relativePath));
        var sb = new StringBuilder();
        for (var i = clampedStart; i <= clampedEnd; i++)
            sb.AppendLine($"{i}: {lines[i - 1]}");
        return sb.ToString();
    }

    private static string NormalizeSeparators(string path) => path.Replace('\\', '/');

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
