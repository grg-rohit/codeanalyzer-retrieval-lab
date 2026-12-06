using System.Net;
using CodeAnalyzer.Research.Embeddings;
using CodeAnalyzer.Research.Models;
using CodeAnalyzer.Research.Retrieval;
using CodeAnalyzer.Research.Services.Providers;

internal static class ObservationChecks
{
    public static async Task Run()
    {
        var fixture = Path.GetFullPath("artifacts/observation-fixture");
        Directory.CreateDirectory(fixture);
        await File.WriteAllTextAsync(Path.Combine(fixture, "sample.py"), "def login():\n    return True\n");
        var provider = new ScriptedProvider();
        var direct = new GrepGlobReadRetrievalStrategy(provider, "fixture");
        await direct.IndexRepositoryAsync(fixture);
        var context = await direct.RetrieveContextAsync("Explain login");
        Check(context.Contains("def login") && direct.GetExecutionLog().Any(x => x.Contains("[EXECUTED]")), "Direct logs real read observations");
        Check(direct.GetExecutionLog().Any(x => x.Contains("[STOP]")), "Direct records stop reason");
        await direct.RetrieveContextAsync("Second question");
        Check(!direct.GetExecutionLog().Any(x => x.Contains("[EXECUTED]")), "Logs reset between questions");
        Check(direct.GetExecutionLog().Any(x => x.Contains("[CORRECTION]")), "No-action corrections are observable");
        Check(ObservationLog.Preview(new string('x', 4000)).Contains("truncated"), "Large observation previews are bounded");

        using var http = new HttpClient(new EmbeddingHandler());
        using var index = new InMemoryVectorIndex();
        await index.AddAsync([(new CodeChunk("sample.py", 1, 2, "def login():", "login"), new float[] { 1, 0 })]);
        using var vector = new VectorRetrievalStrategy("fixture", http, index);
        await vector.RetrieveContextAsync("login");
        Check(vector.GetExecutionLog().Any(x => x.Contains("[HIT 1] sample.py:1-2") && x.Contains("cosine distance=0.000000")), "Vector logs ranks, ranges and distances");
        var symbols = new GraphSymbolVectorRetrievalStrategy("fixture", http);
        await symbols.RetrieveContextAsync("empty index");
        Check(symbols.GetExecutionLog().Any(x => x.Contains("returned=0")), "Symbol-vector logs empty search results");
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
}
