using System.Net;
using CodeAnalyzer.Research.Embeddings;
using CodeAnalyzer.Research.Models;
using CodeAnalyzer.Research.Retrieval;
using CodeAnalyzer.Research.Services.Providers;

internal static class ObservationChecks
{
    public static async Task Run()
    {
        Check(ToolActionParser.Parse("grep 'access_token'", false)?.Verb == "grep", "Bare single tool command accepted");
        Check(ToolActionParser.Parse("```text\nread app/service.py 1 40\n```", false)?.Verb == "read", "Fenced single tool command accepted");
        Check(ToolActionParser.Parse("I suggest grep login", false) is null &&
              ToolActionParser.Parse("grep login\ngrep user", false) is null &&
              ToolActionParser.Parse("grep login && del file", false) is null, "Prose, multiple commands and shell chains rejected");
        Check(ToolActionParser.SearchPattern("-i `auth`") == "auth", "Backticks and conventional flags normalized");
        var fixture = Path.GetFullPath("artifacts/observation-fixture");
        Directory.CreateDirectory(fixture);
        await File.WriteAllTextAsync(Path.Combine(fixture, "sample.py"), "def login():\n    return True\n");
        var provider = new ScriptedProvider();
        var direct = new GrepGlobReadRetrievalStrategy(provider, "fixture");
        await direct.IndexRepositoryAsync(fixture);
        var context = await direct.RetrieveContextAsync("Explain login");
        Check(context.Contains("def login") && direct.GetExecutionLog().Any(x => x.Contains("[EXECUTED]")), "Direct logs real read observations");
        Check(direct.GetExecutionLog().Any(x => x.Contains("[STOP]")), "Direct records stop reason");
        var repeated = new GrepGlobReadRetrievalStrategy(new RepeatProvider(), "fixture");
        await repeated.IndexRepositoryAsync(fixture);
        await repeated.RetrieveContextAsync("Explain login");
        Check(repeated.GetExecutionLog().Count(x => x.StartsWith("[EXECUTED]")) == 1 &&
              repeated.GetExecutionLog().Any(x => x.StartsWith("[NO PROGRESS]")), "Repeated successful search executes once");
        await direct.RetrieveContextAsync("Second question");
        Check(!direct.GetExecutionLog().Any(x => x.Contains("[EXECUTED]")), "Logs reset between questions");
        Check(direct.GetExecutionLog().Any(x => x.Contains("[CORRECTION]")), "No-action corrections are observable");
        Check(ObservationLog.Preview(new string('x', 4000)).Contains("truncated"), "Large observation previews are bounded");

        using var http = new HttpClient(new EmbeddingHandler());
        Directory.CreateDirectory(Path.Combine(fixture, "app"));
        await File.WriteAllTextAsync(Path.Combine(fixture, "app", "sample.py"), "def login():\n    return True\n");
        Directory.CreateDirectory(Path.Combine(fixture, "graphify-out"));
        await File.WriteAllTextAsync(Path.Combine(fixture, "graphify-out", "graph.json"),
            "{\"nodes\":[{\"id\":\"login\",\"label\":\"login()\",\"source_file\":\"app/sample.py\",\"source_location\":\"L1\",\"_callable\":true}],\"links\":[]}");
        var hybrid = new HybridRetrievalStrategy("fixture", http, new RepeatProvider(), "fixture");
        await hybrid.IndexRepositoryAsync(fixture);
        var score = typeof(HybridRetrievalStrategy).GetMethod("ScoreCandidateFilesAsync", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!;
        var seedTask = (Task<(IReadOnlyList<string> Files, string Context)>)score.Invoke(hybrid,
            new object[] { new[] { Path.Combine("app", "sample.py") }, "login", CancellationToken.None })!;
        var seed = await seedTask;
        Check(seed.Context.Contains("def login") && hybrid.GetExecutionLog().Any(x => x.Contains("symbol=login()")), "Hybrid retains symbol chunks across native/graph path separators");
        using var index = new InMemoryVectorIndex();
        await index.AddAsync([(new CodeChunk("sample.py", 1, 2, "def login():", "login"), new float[] { 1, 0 })]);
        using var vector = new VectorRetrievalStrategy("fixture", http, index);
        await vector.RetrieveContextAsync("login");
        Check(vector.GetExecutionLog().Any(x => x.Contains("[HIT 1] sample.py:1-2") && x.Contains("cosine distance=0.000000")), "Vector logs ranks, ranges and distances");
        var symbols = new GraphSymbolVectorRetrievalStrategy("fixture", http);
        await symbols.RetrieveContextAsync("empty index");
        Check(symbols.GetExecutionLog().Any(x => x.Contains("returned=0")), "Symbol-vector logs empty search results");
        // Exercise the real LangChain/Semantic Kernel integration after security
        // dependency upgrades; use only test-owned storage and fixed vectors.
        var database = Path.Combine(fixture, $"langchain-{Guid.NewGuid():N}.sqlite");
        using (var langchain = new LangChainVectorIndex(database))
        {
            await langchain.AddAsync([
                (new CodeChunk("same.py", 2, 4, "matching content"), new float[] { 1, 0 }),
                (new CodeChunk("other.py", 5, 7, "orthogonal content"), new float[] { 0, 1 })
            ]);
            var hits = await langchain.SearchAsync([1, 0], 2);
            Check(langchain.Count == 2 && hits.Count == 2 && hits[0].Chunk.FilePath == "same.py"
                  && hits[0].Chunk.Text == "matching content" && hits[0].Chunk.StartLine == 2
                  && Math.Abs(hits[0].Distance) < 0.0001 && Math.Abs(hits[1].Distance - 1) < 0.001,
                  "Patched LangChain dependency preserves vector search, metadata and cosine conversion");
        }
        using (var reopened = new LangChainVectorIndex(database, knownChunkCount: 2))
        {
            var hits = await reopened.SearchAsync([1, 0], 1);
            Check(hits.Count == 1 && hits[0].Chunk.FilePath == "same.py", "Patched LangChain reopens persisted vector data");
        }
    }
    private static void Check(bool condition, string label)
    {
        if (!condition) throw new Exception(label);
        Console.WriteLine("PASS " + label);
    }
    private sealed class EmbeddingHandler : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) =>
            Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent("{\"embeddings\":[[1,0]]}") });
    }
    private sealed class ScriptedProvider : ILLMProvider
    {
        private int _calls;
        public Task<ProviderConnectionResult> TestConnectionAsync(CancellationToken cancellationToken = default) => Task.FromResult(ProviderConnectionResult.Ok());
        public Task<string?> GetVersionAsync(CancellationToken cancellationToken = default) => Task.FromResult<string?>(null);
        public Task<IReadOnlyList<string>> GetModelsAsync(CancellationToken cancellationToken = default) => Task.FromResult<IReadOnlyList<string>>([]);
        public async IAsyncEnumerable<string> StreamChatAsync(string model, IReadOnlyList<ChatMessage> messages, [System.Runtime.CompilerServices.EnumeratorCancellation] CancellationToken cancellationToken = default)
        {
            await Task.CompletedTask;
            yield return _calls++ == 0 ? "ACTION: read sample.py 1 2" : "Done.";
        }
    }
    private sealed class RepeatProvider : ILLMProvider
    {
        public Task<ProviderConnectionResult> TestConnectionAsync(CancellationToken cancellationToken = default) => Task.FromResult(ProviderConnectionResult.Ok());
        public Task<string?> GetVersionAsync(CancellationToken cancellationToken = default) => Task.FromResult<string?>(null);
        public Task<IReadOnlyList<string>> GetModelsAsync(CancellationToken cancellationToken = default) => Task.FromResult<IReadOnlyList<string>>([]);
        public async IAsyncEnumerable<string> StreamChatAsync(string model, IReadOnlyList<ChatMessage> messages, [System.Runtime.CompilerServices.EnumeratorCancellation] CancellationToken cancellationToken = default)
        {
            await Task.CompletedTask;
            yield return "grep `login`";
        }
    }
}
