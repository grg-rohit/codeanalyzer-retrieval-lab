using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Research.Retrieval;
using CodeAnalyzer.Research.Services.Providers;

namespace CodeAnalyzer.Research.Evaluation;

/// <summary>
/// Runs one question through every retrieval strategy given to it, using
/// identical prompt construction and the same answer-generation
/// provider/model each time — per the spec, "only retrieval strategy
/// changes." Using one provider for both sides is deliberate, not just a
/// simplification: if Graph and Vector were answered by different LLMs, a
/// difference between the two answers could be the LLM talking, not the
/// retrieval method — that would break the comparison this tool exists to
/// make. Indexing is a separate step (<see cref="IndexAsync"/>) run once,
/// not per question: a chat-driven flow sends many messages against the
/// same indexed repository, and re-indexing on every message would be both
/// wrong and slow.
/// </summary>
public sealed class ExperimentRunner(
    IReadOnlyList<IRetrievalStrategy> strategies, ILLMProvider chatProvider, string chatModel)
{
    public async Task<IndexingStats> IndexAsync(
        string repositoryPath, IProgress<string>? progress = null, CancellationToken cancellationToken = default)
    {
        long graphMs = 0, vectorMs = 0, hybridMs = 0, graphSymbolMs = 0;

        foreach (var strategy in strategies)
        {
            progress?.Report($"[{strategy.Name}] Indexing repository...");

            var stopwatch = Stopwatch.StartNew();
            await strategy.IndexRepositoryAsync(repositoryPath, cancellationToken);
            stopwatch.Stop();

            if (strategy is GraphRetrievalStrategy)
                graphMs = stopwatch.ElapsedMilliseconds;
            else if (strategy is VectorRetrievalStrategy)
                vectorMs = stopwatch.ElapsedMilliseconds;
            else if (strategy is HybridRetrievalStrategy)
                hybridMs = stopwatch.ElapsedMilliseconds;
            else if (strategy is GraphSymbolVectorRetrievalStrategy)
                graphSymbolMs = stopwatch.ElapsedMilliseconds;
        }

        var graph = strategies.OfType<GraphRetrievalStrategy>().FirstOrDefault();
        var vector = strategies.OfType<VectorRetrievalStrategy>().FirstOrDefault();
        var graphSymbolVector = strategies.OfType<GraphSymbolVectorRetrievalStrategy>().FirstOrDefault();

        return new IndexingStats(
            GraphNodes: graph?.GraphStats?.Nodes,
            GraphEdges: graph?.GraphStats?.Edges,
            GraphCommunities: graph?.GraphStats?.Communities,
            GraphIndexingMs: graphMs,
            VectorChunks: vector?.ChunkCount ?? 0,
            VectorBackend: vector?.VectorBackendName ?? "none",
            VectorIndexingMs: vectorMs,
            HybridIndexingMs: hybridMs,
            GraphSymbolChunks: graphSymbolVector?.ChunkCount ?? 0,
            GraphSymbolIndexingMs: graphSymbolMs);
    }

    /// <summary>One question through every strategy — the unit both a typed chat message and one benchmark-file question run through.</summary>
    public async Task<List<ExperimentResult>> RunQuestionAsync(
        BenchmarkQuestion question, IProgress<string>? progress = null, CancellationToken cancellationToken = default,
        Action<ExperimentResult>? onMethodCompleted = null)
    {
        var results = new List<ExperimentResult>();

        foreach (var strategy in strategies)
        {
            progress?.Report($"[{strategy.Name}] {question.Question}");

            var stopwatch = Stopwatch.StartNew();
            var context = await strategy.RetrieveContextAsync(question.Question, cancellationToken);
            stopwatch.Stop();

            var sources = strategy.GetRetrievedSources();
            var (filePrecision, fileRecall) = RetrievalMetrics.ComputeByFiles(sources, question.ExpectedFiles);
            var symbolRecall = RetrievalMetrics.ComputeSymbolRecall(sources, question.ExpectedSymbols);

            var prompt = BuildPrompt(context, question.Question);
            var answer = await chatProvider.GenerateAsync(chatModel, prompt, cancellationToken);

            results.Add(new ExperimentResult
            {
                Method = strategy.Name,
                Question = question.Question,
                RetrievedSources = sources,
                ContextTokens = EstimateTokenCount(context),
                LatencyMs = stopwatch.ElapsedMilliseconds,
                Answer = answer,
                FilePrecision = filePrecision,
                FileRecall = fileRecall,
                SymbolRecall = symbolRecall,
                VectorBackend = strategy is VectorRetrievalStrategy vectorStrategy ? vectorStrategy.VectorBackendName : null,
                ExecutionLog = strategy.GetExecutionLog().Concat(new[] {
                    $"[SYNTHESIS INPUT] {EstimateTokenCount(context)} whitespace words; {sources.Count} reported sources. Context includes any exploration transcript.",
                    $"[FINAL GENERATION] Completed with common model {chatModel}; {answer.Length} output characters. Output is model-generated, not proof of source verification."
                }).ToList(),
            });
            // Notify before starting the next method; retain sequential timing and
            // let callers show a complete answer without awaiting the full turn.
            onMethodCompleted?.Invoke(results[^1]);
        }

        return results;
    }

    private static string BuildPrompt(string context, string question) => $"""
        Answer the question using only the following repository context. If the context doesn't support an answer, say so rather than guessing.

        Context:
        {context}

        Question: {question}
        """;

    /// <summary>
    /// A whitespace-split word count, not a real tokenizer — good enough
    /// for a relative context-size comparison between the two methods,
    /// which is all "context efficiency" needs here.
    /// </summary>
    private static int EstimateTokenCount(string text) =>
        text.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries).Length;
}
