using System;
using System.Collections.Generic;
using System.Globalization;
using CodeAnalyzer.Research.Embeddings;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>Bounded diagnostics only; never added to the model's context.</summary>
public static class ObservationLog
{
    public static string Preview(string text, int limit = 3000) =>
        text.Length <= limit ? text : text[..limit] + $"\n[log preview truncated; original {text.Length} characters]";

    public static IEnumerable<string> Ranked(IReadOnlyList<(CodeChunk Chunk, double Distance)> hits)
    {
        for (var i = 0; i < hits.Count; i++)
        {
            var (chunk, distance) = hits[i];
            yield return $"[HIT {i + 1}] {chunk.FilePath}:{chunk.StartLine}-{chunk.EndLine}; symbol={chunk.SymbolLabel ?? "(line chunk)"}; cosine distance={distance.ToString("F6", CultureInfo.InvariantCulture)}";
        }
    }
}
