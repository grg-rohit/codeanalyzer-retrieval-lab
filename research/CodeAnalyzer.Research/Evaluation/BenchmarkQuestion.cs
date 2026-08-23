using System.Collections.Generic;
using System.IO;
using System.Text.Json;

namespace CodeAnalyzer.Research.Evaluation;

public sealed class BenchmarkQuestion
{
    public required string Repository { get; init; }

    public required string Question { get; init; }

    public IReadOnlyList<string> ExpectedFiles { get; init; } = [];

    public IReadOnlyList<string> ExpectedSymbols { get; init; } = [];

    public string Difficulty { get; init; } = "medium";
}

public static class BenchmarkQuestionLoader
{
    private static readonly JsonSerializerOptions Options = new(JsonSerializerDefaults.Web);

    /// <summary>
    /// Loads a JSON array of benchmark questions, e.g.:
    /// [{"repository":"my-repo","question":"How does authentication work?","expectedSymbols":["AuthService","JWTMiddleware"],"difficulty":"medium"}]
    /// </summary>
    public static List<BenchmarkQuestion> LoadFromFile(string path) =>
        JsonSerializer.Deserialize<List<BenchmarkQuestion>>(File.ReadAllText(path), Options) ?? [];
}
