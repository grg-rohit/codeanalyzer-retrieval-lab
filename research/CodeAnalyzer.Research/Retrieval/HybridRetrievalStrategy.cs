using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Embeddings;
using CodeAnalyzer.Research.Models;
using CodeAnalyzer.Research.Services.Providers;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>
/// Method D — a 3-tier hybrid: Tier 1 uses Graphify to macro-prune the repo
/// then a throwaway local vector index to score chunks only within that
/// pruned set, producing a small candidate file list and a seed context.
/// Tier 2 hands that seed to a bounded ReAct tool loop (same ACTION
/// protocol as <see cref="GrepGlobReadRetrievalStrategy"/>) whose grep/glob
/// are initially restricted to the candidate files. Tier 3 is that same
/// loop after the model issues "ACTION: escalate" — the restriction lifts
/// and grep/glob become repository-wide, recovering context Tier 1 missed
/// (e.g. an unimported orphan file). Every tool call is logged for the
/// UI's "tool execution log" — see GetExecutionLog().
/// </summary>
public sealed class HybridRetrievalStrategy(
    string embeddingModel, HttpClient httpClient, ILLMProvider chatProvider, string chatModel) : IRetrievalStrategy
{
    private const int MinSeedTopK = 5;
    private const int MaxSeedTopK = 40;
    private const double SeedTopKFraction = 0.01; // same scaling as GraphSymbolVectorRetrievalStrategy.ComputeTopK — a fixed top-5 covered a quarter of an 18-chunk test repo but ~0.2% of a real 2,379-chunk one (REOS), confirmed retrieving a tiny, arbitrary slice on a real "architecture overview" question.
    private const int MaxToolRounds = 6;
    private const int BaseToolLoopSeconds = 10; // wall-clock cap, independent of round count — a real 71s run wasn't caused by too many rounds, it was slow individual LLM round-trips under real load, which MaxToolRounds alone doesn't protect against.
    private const int MaxToolLoopSecondsCeiling = 45;
    private const int NodesPerExtraSecond = 200; // real bug found via live testing: this cap was tuned entirely against a 36-node test repo; a real 4,232-node repo (REOS) gave the agentic loop the same 10 seconds regardless, nowhere near enough to explore a repository two orders of magnitude larger. Scales with the graph's own already-computed node count instead of a constant.
    private const int MinRestrictedMissesBeforeEscalation = 2; // one wrong guess (verified real case: "grep app.run" on a uvicorn app) shouldn't be enough to abandon a correct Tier 1 seed.
    private const int MaxMatches = 20;
    private const int MaxMatchLineLength = 200;
    private const int MaxReadLines = 200;

    private static readonly HashSet<string> ExcludedDirectoryNames = new(StringComparer.OrdinalIgnoreCase)
    {
        "bin", "obj", "node_modules", ".git", "dist", "build", "venv", ".venv", "__pycache__", "graphify-out",
    };

    private readonly GraphRetrievalStrategy _graphStrategy = new();
    private readonly OllamaEmbeddingClient _embeddingClient = new(httpClient, embeddingModel);

    private string? _repositoryPath;
    private IReadOnlyList<string> _lastSources = [];
    private List<string> _lastExecutionLog = [];

    public string Name => "Vector+Graph (Agentic)";

    public async Task IndexRepositoryAsync(string repositoryPath, CancellationToken cancellationToken = default)
    {
        _repositoryPath = repositoryPath;
        await _graphStrategy.IndexRepositoryAsync(repositoryPath, cancellationToken);
    }

    public async Task<string> RetrieveContextAsync(string question, CancellationToken cancellationToken = default)
    {
        if (_repositoryPath is null)
            throw new InvalidOperationException("IndexRepositoryAsync must run before RetrieveContextAsync.");

        var log = new List<string>();
        _lastExecutionLog = log;
        _lastSources = [];
        var stopReason = $"Round budget exhausted ({MaxToolRounds}).";
        var touchedFiles = new SortedSet<string>(StringComparer.OrdinalIgnoreCase);

        // --- Tier 1: Graphify macro-prune, then a throwaway localized vector score ---
        var graphContext = DeduplicateLines(await _graphStrategy.RetrieveContextAsync(question, cancellationToken));
        log.AddRange(_graphStrategy.GetExecutionLog());
        var graphFiles = _graphStrategy.GetRetrievedSources()
            .Select(NormalizePath)
            .ToList();
        foreach (var file in graphFiles)
            touchedFiles.Add(file);

        var (seedFiles, seedContext) = await ScoreCandidateFilesAsync(graphFiles, question, cancellationToken);
        // Real bug found while auditing the same path-separator fix applied
        // to GrepGlobReadRetrievalStrategy: seedFiles' paths come straight
        // from GraphSymbolChunker/CodeChunker's CodeChunk.FilePath (forward
        // slash, Graphify's own convention), never normalized like
        // graphFiles above (NormalizePath, backslash on Windows) — a latent
        // duplicate-entry risk in "files touched" whenever a seed file's
        // relative path has a subdirectory, same shape as the Grep/Glob/Read
        // inconsistency already fixed there, just not yet visibly triggered
        // in a real export. Normalize here too for the same reason.
        foreach (var file in seedFiles)
            touchedFiles.Add(NormalizePath(file));

        log.Add(seedFiles.Count == 0
            ? "[RAG] Graph pruning found no candidate files — starting Tier 2/3 with no restriction."
            : $"[RAG] Isolated {seedFiles.Count} candidate file(s): {string.Join(", ", seedFiles)}");

        // --- Tier 2/3: bounded ReAct tool loop, initially restricted to seedFiles, escalatable to repo-wide ---
        var allowedFiles = seedFiles.Count > 0 ? new HashSet<string>(seedFiles, StringComparer.OrdinalIgnoreCase) : null;
        var hasEscalated = allowedFiles is null; // true immediately if Tier 1 found nothing — already unrestricted from round 0
        var searchedSinceEscalation = false;
        var restrictedMisses = 0;
        var failedActions = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var maxToolLoopSeconds = ComputeMaxToolLoopSeconds(_graphStrategy.GraphStats?.Nodes ?? 0);
        log.Add($"[RAG] Tool-loop time budget: {maxToolLoopSeconds}s (scaled from {_graphStrategy.GraphStats?.Nodes ?? 0} graph nodes).");
        var loopStopwatch = Stopwatch.StartNew();
        var transcript = new StringBuilder();
        var messages = new List<ChatMessage>
        {
            new() { Role = "system", Content = BuildSystemPrompt(seedFiles) },
            new() { Role = "user", Content = $"Question: {question}\n\nStart with the candidate files. Escalate only if they don't contain what you need." },
        };

        for (var round = 0; round < MaxToolRounds; round++)
        {
            // Real bug found via live testing: a wrong-but-plausible single
            // guess (e.g. "grep app.run" on a uvicorn app) could still
            // burn 71 seconds via escalation + repeated searching even
            // though round count never got close to MaxToolRounds — the
            // cost was slow individual LLM round-trips, not round count.
            // This check takes priority over every rule below it,
            // including "must search since escalating": bounding
            // worst-case latency wins when the two conflict.
            if (loopStopwatch.Elapsed.TotalSeconds >= maxToolLoopSeconds)
            {
                stopReason = "Tool-loop time budget reached between rounds.";
                break;
            }

            var reply = await chatProvider.GenerateAsync(chatModel, messages, cancellationToken);
            messages.Add(new ChatMessage { Role = "assistant", Content = reply });

            var action = ParseAction(reply);
            log.Add($"[ROUND {round + 1}] Scope={(allowedFiles is null ? "repository-wide" : "seed files")}; parsed action={(action is null ? "(none)" : action.Value.Raw)}");
            if (action is null)
            {
                log.Add($"[MODEL REPLY — not an executed tool]\n{ObservationLog.Preview(reply, 1000)}");
                // Real bug found via live testing: after escalating, a model
                // can immediately give up with zero repository-wide
                // searching — e.g. Tier 1 seeded a single unhelpful doc
                // file, the one restricted grep against it failed, the
                // model escalated, and its very next reply was a bare "I
                // can't find this," never having actually searched the now-
                // unlocked repository. Escalation exists specifically to
                // recover from a poor Tier 1 seed — refuse to accept "done"
                // until at least one real action has run in the unlocked
                // scope, same spirit as the zero-action fix already applied
                // to GrepGlobReadRetrievalStrategy (Direct).
                if (hasEscalated && !searchedSinceEscalation && round < MaxToolRounds - 1)
                {
                    const string correction = "You escalated to repository-wide search but haven't actually searched yet. Issue at least one real grep/glob/read now — don't give up before trying.";
                    log.Add($"[CORRECTION] {correction}");
                    transcript.Append($"[system] {correction}\n\n");
                    messages.Add(new ChatMessage { Role = "user", Content = correction });
                    continue;
                }

                transcript.Append(reply).Append('\n');
                stopReason = "Accepted a no-ACTION reply; exploration ended.";
                break;
            }

            if (action.Value.Verb == "escalate")
            {
                // Real bug found via live testing: one failed restricted
                // grep was enough to trigger escalation, even when the
                // failure was the model's own wrong guess (a Flask idiom
                // grepped against a FastAPI app) rather than genuine
                // evidence the candidates lack the answer. Require real
                // evidence — at least MinRestrictedMissesBeforeEscalation
                // failed restricted searches — before honoring it, unless
                // Tier 1 found no candidates at all (nothing to try
                // restricted in that case).
                if (seedFiles.Count > 0 && restrictedMisses < MinRestrictedMissesBeforeEscalation)
                {
                    var correction = $"Escalation needs more evidence — {restrictedMisses}/{MinRestrictedMissesBeforeEscalation} failed restricted searches so far. Try a different concrete code signal in the candidate files first.";
                    log.Add($"[CORRECTION] {correction}");
                    transcript.Append($"[system] {correction}\n\n");
                    messages.Add(new ChatMessage { Role = "user", Content = correction });
                    continue;
                }

                allowedFiles = null;
                hasEscalated = true;
                searchedSinceEscalation = false;
                var reason = action.Value.Args;
                log.Add($"[TOOL] Escalating to repository-wide search: {reason}");
                var observation = "Scope unlocked — grep/glob now search the entire repository. Issue a real grep/glob/read next.";
                transcript.Append($"ACTION: {action.Value.Raw}\n{observation}\n\n");
                messages.Add(new ChatMessage { Role = "user", Content = $"OBSERVATION:\n{observation}" });
                continue;
            }

            // Real bug found via live testing (Gemini run): a malformed
            // pattern like "glob \*routes\*" throws a real .NET exception
            // (backslash makes Directory.EnumerateFiles' search pattern
            // look like a rooted/UNC path fragment) — caught, so no crash,
            // but the model then retried the *exact same* broken pattern
            // three times in a row, burning the whole round/time budget on
            // one dead end. Refuse to re-run an action that already failed
            // this call — short-circuit with a nudge instead of repeating
            // doomed work.
            var actionKey = $"{action.Value.Verb}:{CleanSearchPattern(action.Value.Args)}";
            if (action.Value.Verb is "grep" or "glob" && failedActions.Contains(actionKey))
            {
                const string repeatCorrection = "You already tried this exact search and it failed — repeating it won't help. Try a genuinely different pattern, read a file directly, or escalate.";
                log.Add($"[TOOL] {action.Value.Verb} {action.Value.Args} -> (blocked: identical to an already-failed search)");
                transcript.Append($"ACTION: {action.Value.Raw}\n{repeatCorrection}\n\n");
                messages.Add(new ChatMessage { Role = "user", Content = $"OBSERVATION:\n{repeatCorrection}" });
                continue;
            }

            var (result, found) = ExecuteAction(action.Value, allowedFiles, touchedFiles, question);
            if (hasEscalated)
                searchedSinceEscalation = true;
            else if (allowedFiles is not null && !found && action.Value.Verb is "grep" or "glob")
                restrictedMisses++;
            if (!found && action.Value.Verb is "grep" or "glob")
                failedActions.Add(actionKey);
            log.Add($"[TOOL] {action.Value.Verb} {action.Value.Args} -> {Summarize(result)}");
            log.Add($"[OBSERVATION]\n{ObservationLog.Preview(result)}");
            transcript.Append($"ACTION: {action.Value.Raw}\n{result}\n\n");
            messages.Add(new ChatMessage { Role = "user", Content = $"OBSERVATION:\n{result}" });
        }

        _lastSources = touchedFiles.ToList();
        log.Add($"[STOP] {stopReason} Reported sources={_lastSources.Count}; graph references and glob matches do not imply file reads.");
        _lastExecutionLog = log;
        return seedContext + "\n\n" + graphContext + "\n\n" + transcript;
    }

    public IReadOnlyList<string> GetRetrievedSources() => _lastSources;

    public IReadOnlyList<string> GetExecutionLog() => _lastExecutionLog;

    /// <summary>Tier 1b — chunks and embeds ONLY the graph-pruned candidate files, scores them with a throwaway InMemoryVectorIndex, returns the top files and their chunk text as seed context.</summary>
    private async Task<(IReadOnlyList<string> Files, string Context)> ScoreCandidateFilesAsync(
        IReadOnlyList<string> candidateFiles, string question, CancellationToken cancellationToken)
    {
        if (candidateFiles.Count == 0)
        {
            _lastExecutionLog.Add("[SEED] No graph candidate files; vector seed scoring skipped.");
            return ([], string.Empty);
        }

        // Real symbol boundaries instead of arbitrary line windows — same
        // GraphSymbolChunker already verified for Vector (graph-symbol)
        // (real function/class boundaries, _callable-filtered). Falls back
        // to the original line-based chunker if this produces nothing —
        // e.g. the candidate files aren't a language Graphify's AST
        // extraction covers — so this proven Tier 1 path never goes
        // silently empty.
        var candidateSet = new HashSet<string>(candidateFiles, StringComparer.OrdinalIgnoreCase);
        var graphJsonPath = Path.Combine(_repositoryPath!, "graphify-out", "graph.json");
        var candidateChunks = GraphSymbolChunker.ChunkFromGraph(_repositoryPath!, graphJsonPath)
            .Where(c => candidateSet.Contains(c.FilePath))
            .ToList();
        if (candidateChunks.Count == 0)
            candidateChunks = CodeChunker.ChunkFiles(_repositoryPath!, candidateFiles).ToList();

        // ManifestChunker adds infrastructure/manifest files (docker-compose.yml,
        // Dockerfile, package.json, ...) regardless of whether Graphify's macro-pruning
        // surfaced them as candidates — it never can, since its graph is Python-only, so
        // there's no candidate-file gate to apply here (same reasoning as
        // GraphSymbolVectorRetrievalStrategy's identical addition). Concatenated after the
        // fallback check above so a candidate set Graphify's symbol extraction doesn't
        // cover still gets its CodeChunker fallback, not silently skipped because manifest
        // chunks alone made the combined list non-empty.
        var chunks = candidateChunks.Concat(ManifestChunker.ChunkManifestFiles(_repositoryPath!)).ToList();
        if (chunks.Count == 0)
            return ([], string.Empty);

        using var localIndex = new InMemoryVectorIndex();
        const int batchSize = 16;
        for (var i = 0; i < chunks.Count; i += batchSize)
        {
            var batch = chunks.Skip(i).Take(batchSize).ToList();
            var vectors = await _embeddingClient.EmbedAsync(batch.Select(c => c.Text).ToList(), cancellationToken);
            var items = batch.Zip(vectors, (chunk, vector) => (Chunk: chunk, Vector: vector)).ToList();
            await localIndex.AddAsync(items, cancellationToken);
        }

        var queryVector = await _embeddingClient.EmbedOneAsync(question, cancellationToken);
        var seedTopK = ComputeSeedTopK(chunks.Count);
        var ranked = await localIndex.SearchAsync(queryVector, seedTopK, cancellationToken);
        _lastExecutionLog.Add($"[SEED] Scored {chunks.Count} candidate/manifest chunks using in-memory search; requested top K={seedTopK}; returned={ranked.Count}.");
        _lastExecutionLog.AddRange(ObservationLog.Ranked(ranked));

        var files = ranked.Select(r => r.Chunk.FilePath).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        var context = string.Join("\n\n", ranked.Select(r =>
            $"{r.Chunk.FilePath} (lines {r.Chunk.StartLine}-{r.Chunk.EndLine}, distance {r.Distance:F3}):\n{r.Chunk.Text}"));
        return (files, context);
    }

    private string BuildSystemPrompt(IReadOnlyList<string> seedFiles) => $"""
        You are answering a question about a code repository. A macro-pruning pass (graph traversal +
        localized vector scoring) already narrowed the repository down to these candidate files, ranked
        by relevance:

          {(seedFiles.Count == 0 ? "(none found — start with ACTION: escalate to search the whole repository)" : string.Join("\n  ", seedFiles))}

        Use these actions, one per response, in exactly this format (the ACTION line and nothing else):

          ACTION: grep <text>              - case-insensitive substring search, restricted to the candidate files above until you escalate
          ACTION: glob <pattern>            - list files matching a wildcard, restricted the same way until you escalate
          ACTION: read <path> <start> <end> - read lines <start>-<end> of any file (never restricted)
          ACTION: escalate <reason>         - if the candidate files above don't contain what you need, unlock repository-wide grep/glob

        Prefer the candidate files first — they were already narrowed down for you, so start there before
        escalating. Escalate when grep/glob against the candidates genuinely comes up empty or clearly
        points elsewhere (e.g. an unimported "orphan" file the candidates don't mention) — but also
        escalate the moment you notice something INSIDE a candidate file that points outside it: a call to
        a function, class, or import that isn't defined in any candidate file you've seen. That's a direct
        signal the real answer lives in a file the macro-pruning pass missed — don't just answer based on
        what's visible in the candidates alone when you've spotted a concrete lead pointing elsewhere.

        Never grep for the question's own wording verbatim, such as "architecture", "how it works",
        "validate", "access token", "explain", "overview", or "structure" — those are descriptions of
        what you're looking for, not something the code actually contains, and it will usually find
        nothing. Instead grep for syntax you'd expect the CODE itself to contain: a function/class
        definition (`def `, `class `), an import (`import `, `from `), a decorator (`@app.`,
        `@router.`), a config key, or a specific identifier you've already seen in a candidate file.

        If the candidate files above already answer the question, don't call any tools — respond
        directly with no ACTION line. Skipping tools entirely is a good outcome when the candidates
        are enough, not a shortcut to avoid.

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
            if (verb is "grep" or "glob" or "read" or "escalate" && args.Length > 0)
                return (rest, verb, args);
        }

        return null;
    }

    /// <summary>
    /// Models very commonly quote their own search terms (e.g. `ACTION: grep "architecture"`,
    /// matching normal shell/grep conventions) — confirmed via a real run where every quoted
    /// grep/glob silently matched nothing because the literal quote characters were part of the
    /// pattern, which then drove spurious escalations instead of genuine "the candidates don't
    /// have it" ones. Strip one layer of symmetric wrapping quotes before using the argument.
    /// </summary>
    private static string StripWrappingQuotes(string args) =>
        args.Length >= 2 && ((args[0] == '"' && args[^1] == '"') || (args[0] == '\'' && args[^1] == '\''))
            ? args[1..^1]
            : args;

    /// <summary>
    /// Models also commonly format grep like a real shell command, with a leading flag
    /// (e.g. `ACTION: grep -i "ffmpeg"`) — confirmed via a real run of
    /// GrepGlobReadRetrievalStrategy's identical ACTION-parsing pattern, where "-i \"ffmpeg\""
    /// was searched for literally, failing every time, since grep/glob here are already
    /// case-insensitive substring search and have no flags to honor. Strips one leading
    /// flag-shaped token ("-i", "--ignore-case", etc.) before the pattern, then re-applies
    /// quote-stripping to whatever's left.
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

    private (string Observation, bool Found) ExecuteAction((string Raw, string Verb, string Args) action, HashSet<string>? allowedFiles, SortedSet<string> touchedFiles, string question)
    {
        try
        {
            return action.Verb switch
            {
                "grep" => Grep(CleanSearchPattern(action.Args), allowedFiles, touchedFiles, question),
                "glob" => Glob(CleanSearchPattern(action.Args), allowedFiles, touchedFiles),
                "read" => (Read(action.Args, touchedFiles), true),
                _ => ("Unknown action.", false),
            };
        }
        catch (Exception ex)
        {
            return ($"Error: {ex.Message}", false);
        }
    }

    /// <summary>
    /// Real bug found via live testing (fastapi_signin, "how does the app
    /// validate an access token" question): the system prompt already says
    /// not to grep the question's own wording verbatim, but a real run
    /// still greped "validate"/"access token" literally, found nothing (the
    /// real code says decode_access_token/get_current_user), and confidently
    /// reported "this repository doesn't implement that" — a real confound
    /// for the research comparison itself, not a genuine finding about the
    /// repository (see docs/research-methodology.md). Prompt wording alone
    /// already failed once; this is a deterministic backstop that only
    /// fires when BOTH the grep found nothing AND the pattern was lifted
    /// straight from the question — a pattern that's also a real code
    /// identifier still succeeds normally and never reaches this branch.
    /// Same helper as GrepGlobReadRetrievalStrategy's identical fix.
    /// </summary>
    private static bool LooksLikeQuestionEcho(string pattern, string question) =>
        pattern.Length >= 4 && question.Contains(pattern, StringComparison.OrdinalIgnoreCase);

    /// <summary>Restricted (allowedFiles non-null): scans only the candidate files directly — cheap, matching Tier 2's "don't walk the whole repo" goal. Unrestricted (post-escalation): walks the whole tree, same as GrepGlobReadRetrievalStrategy.Grep. Found is only meaningful for restricted-scope miss tracking — always true once unrestricted.</summary>
    private (string Observation, bool Found) Grep(string pattern, HashSet<string>? allowedFiles, SortedSet<string> touchedFiles, string question)
    {
        var candidateFiles = allowedFiles is null
            ? EnumerateFiles(_repositoryPath!).Select(f => Path.GetRelativePath(_repositoryPath!, f))
            : allowedFiles;

        var matches = new List<string>();
        foreach (var relativePath in candidateFiles)
        {
            if (matches.Count >= MaxMatches)
                break;

            string[] lines;
            try
            {
                lines = File.ReadAllLines(Path.Combine(_repositoryPath!, relativePath));
            }
            catch (IOException)
            {
                continue;
            }

            for (var i = 0; i < lines.Length && matches.Count < MaxMatches; i++)
            {
                if (lines[i].Contains(pattern, StringComparison.OrdinalIgnoreCase))
                {
                    var text = lines[i].Length > MaxMatchLineLength ? lines[i][..MaxMatchLineLength] + "…" : lines[i];
                    matches.Add($"{relativePath}:{i + 1}: {text}");
                    // Real bug found while auditing the seedFiles fix above:
                    // in restricted mode, relativePath comes straight from
                    // allowedFiles — built from seedFiles, still forward-
                    // slash at this point regardless of that fix, since
                    // that fix only normalized what's added to touchedFiles
                    // directly, not allowedFiles itself. Normalize here too
                    // so a restricted-mode grep match can't produce a
                    // second, differently-separated entry for a file
                    // graphFiles (Tier 1a, backslash) already touched.
                    touchedFiles.Add(NormalizePath(relativePath));
                }
            }
        }

        var scopeNote = allowedFiles is null ? string.Empty : " (restricted to candidate files — ACTION: escalate to search the whole repository)";
        if (matches.Count > 0)
            return (string.Join('\n', matches) + (matches.Count >= MaxMatches ? "\n(truncated)" : string.Empty), true);

        var echoNote = LooksLikeQuestionEcho(pattern, question)
            ? " — that's wording from the question itself, not a code identifier. Search for something the CODE would actually contain instead: a function/class name, an import, a decorator, or a filename pattern."
            : ".";
        return ($"No matches for \"{pattern}\"{scopeNote}{echoNote}", false);
    }

    /// <summary>Restricted: filters the candidate files by name pattern directly, no tree walk. Unrestricted: walks the whole tree, same as GrepGlobReadRetrievalStrategy.Glob. Found is only meaningful for restricted-scope miss tracking.</summary>
    private (string Observation, bool Found) Glob(string pattern, HashSet<string>? allowedFiles, SortedSet<string> touchedFiles)
    {
        var filePattern = pattern.StartsWith("**/", StringComparison.Ordinal) ? pattern[3..] : pattern;

        // Real bug found via live testing (Gemini run): a pattern like
        // "\*routes\*" throws "Second path fragment must not be a drive or
        // UNC name" from Directory.EnumerateFiles — a leading/embedded
        // backslash makes the search pattern look like a rooted path
        // fragment. Patterns here are filename globs, never real paths, so
        // strip stray slashes entirely rather than trying to interpret them.
        filePattern = filePattern.Replace('\\', ' ').Replace('/', ' ').Trim().Replace(" ", "");

        List<string> matches;
        if (allowedFiles is null)
        {
            matches = EnumerateFiles(_repositoryPath!, filePattern)
                .Select(f => Path.GetRelativePath(_repositoryPath!, f))
                .Take(MaxMatches)
                .ToList();
        }
        else
        {
            // Same filename-only matching Directory.EnumerateFiles(dir, filePattern) does in the
            // unrestricted branch above — consistent behavior, just against the small candidate set.
            matches = allowedFiles
                .Where(f => System.IO.Enumeration.FileSystemName.MatchesSimpleExpression(filePattern, Path.GetFileName(f)))
                .Take(MaxMatches)
                .ToList();
        }

        // Same reasoning as Grep above: matches can come from allowedFiles
        // (forward-slash, from seedFiles) in restricted mode, so normalize
        // before adding to touchedFiles regardless of source.
        foreach (var relativePath in matches)
            touchedFiles.Add(NormalizePath(relativePath));

        var scopeNote = allowedFiles is null ? string.Empty : " (restricted to candidate files — ACTION: escalate to search the whole repository)";
        return matches.Count == 0
            ? ($"No files match \"{pattern}\"{scopeNote}.", false)
            : (string.Join('\n', matches), true);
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

        // Real bug found via live testing (same root cause as
        // GrepGlobReadRetrievalStrategy's identical fix): Grep/Glob add
        // paths via Path.GetRelativePath (native separator — backslash on
        // Windows), but this used to add whatever raw path the model typed
        // in its own ACTION line — a model-typed forward-slash path never
        // matched the backslash version of the same file already in the
        // set, showing the identical file twice in "files touched".
        // NormalizePath (already used above for Graphify's forward-slash
        // output) is the same fix in the direction Hybrid already
        // standardizes on.
        touchedFiles.Add(NormalizePath(relativePath));
        var sb = new StringBuilder();
        for (var i = clampedStart; i <= clampedEnd; i++)
            sb.AppendLine($"{i}: {lines[i - 1]}");
        return sb.ToString();
    }

    /// <summary>Same path-traversal guard as GrepGlobReadRetrievalStrategy.ResolveSafePath — the model's own tool arguments aren't trusted input.</summary>
    private string? ResolveSafePath(string relativePath)
    {
        var repoFullPath = Path.GetFullPath(_repositoryPath!);
        var candidate = Path.GetFullPath(Path.Combine(repoFullPath, relativePath));
        return candidate.StartsWith(repoFullPath, StringComparison.OrdinalIgnoreCase) ? candidate : null;
    }

    private static string NormalizePath(string path) => path.Replace('/', Path.DirectorySeparatorChar);

    /// <summary>Same scaling formula as GraphSymbolVectorRetrievalStrategy.ComputeTopK — see that method's doc comment for the real-world evidence (REOS) motivating it. Applied here to Tier 1b's own candidate-file re-scoring, which has the identical "fixed top-5 doesn't scale" problem.</summary>
    private static int ComputeSeedTopK(int candidateChunkCount) =>
        Math.Clamp((int)Math.Ceiling(candidateChunkCount * SeedTopKFraction), MinSeedTopK, MaxSeedTopK);

    /// <summary>
    /// Real bug found via live testing: BaseToolLoopSeconds (10s) was tuned
    /// entirely against a 36-node test repository and never re-validated at
    /// a real large-repo scale. A real 4,232-node repository (REOS) gave
    /// the agentic loop the same 10 seconds a 36-node repo gets — nowhere
    /// near enough room to meaningfully explore a codebase two orders of
    /// magnitude larger. Scales the cap off the graph's own already-known
    /// node count (no extra cost to obtain) rather than a constant;
    /// unaffected on the small test repo (36 nodes → still clamps to the
    /// original 10s), meaningfully more room on a large one (4,232 nodes →
    /// 31s), capped so a bad run still can't run away indefinitely. The
    /// divisor and ceiling are a reasoned starting point, not a
    /// proven-optimal constant — re-verify against a real large-repo
    /// benchmark before trusting the resulting numbers.
    /// </summary>
    private static int ComputeMaxToolLoopSeconds(int graphNodeCount) =>
        Math.Clamp(BaseToolLoopSeconds + graphNodeCount / NodesPerExtraSecond, BaseToolLoopSeconds, MaxToolLoopSecondsCeiling);

    /// <summary>
    /// Real bug found via live testing against a large, densely-connected
    /// real repository (REOS: 4,232 nodes, 12,022 edges): Hybrid's own
    /// exported answers showed the same handful of lines (e.g. a symbol's
    /// description) repeated verbatim dozens of times in a row — most
    /// plausibly because Graphify's own BFS traversal on a dense graph
    /// revisits the same node via multiple paths, emitting the same
    /// NODE/EDGE line more than once, which this method's context-building
    /// never deduplicated before handing it to the model. In one observed
    /// case the model's own final answer mirrored that repetition (the same
    /// four bullet points repeated ~40 times); in another, its answer
    /// degenerated into repeating two paragraphs ~15 times before cutting
    /// off — a real quality failure, not just a cost one. Deliberately
    /// scoped to Hybrid's own copy of the graph context, not
    /// GraphRetrievalStrategy itself — Method A (Graph) reads that context
    /// too and is explicitly out of scope for this fix, so Graph's own
    /// output is completely unaffected; this only cleans the copy Hybrid
    /// builds its own answer from. Exact-line dedup (not fuzzy/semantic) —
    /// a byte-identical repeated line carries no information the first
    /// occurrence didn't already provide, so removing it can't lose
    /// anything a fuzzier match might have wrongly discarded.
    /// </summary>
    private static string DeduplicateLines(string text)
    {
        var seen = new HashSet<string>(StringComparer.Ordinal);
        var result = new List<string>();
        foreach (var line in text.Split('\n'))
        {
            if (seen.Add(line))
                result.Add(line);
        }
        return string.Join('\n', result);
    }

    private static string Summarize(string observation)
    {
        var firstLine = observation.Split('\n', 2)[0];
        return firstLine.Length > 100 ? firstLine[..100] + "…" : firstLine;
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
