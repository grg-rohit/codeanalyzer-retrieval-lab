using Avalonia;
using Avalonia.Headless;
using Avalonia.Threading;
using Avalonia.Controls;
using CodeAnalyzer.Research.Persistence;
using CodeAnalyzer.Research.Services;
using CodeAnalyzer.Research.ViewModels;
using CodeAnalyzer.Research.Views;
using CodeAnalyzer.Research.Evaluation;
using CodeAnalyzer.Research.Retrieval;
using CodeAnalyzer.Research.Services.Providers;
using CodeAnalyzer.Research.Models;

ObservationChecks.Run().GetAwaiter().GetResult();
var gate = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
var reported = new List<ExperimentResult>();
var runner = new ExperimentRunner([new FakeStrategy("Graph", Task.FromResult("first context")), new FakeStrategy("Vector", gate.Task)], new FakeProvider(), "fixture");
var run = runner.RunQuestionAsync(new BenchmarkQuestion { Repository = "fixture", Question = "Explain" }, onMethodCompleted: reported.Add);
Assert(!run.IsCompleted && reported.Count == 1 && reported[0].Answer == "complete answer", "First complete answer is reported while next method is blocked");
gate.SetResult("second context");
var finished = run.GetAwaiter().GetResult();
Assert(finished.Count == 2 && reported.Select(r => r.Method).SequenceEqual(new[] { "Graph", "Vector" }), "Incremental results preserve sequential order without duplicates");
Assert(finished.All(r => r.ExecutionLog.Any(x => x.StartsWith("[SYNTHESIS INPUT]"))), "All methods include synthesis observations");
var failureGate = new TaskCompletionSource<string>();
var partial = new List<ExperimentResult>();
var failing = new ExperimentRunner([new FakeStrategy("Graph", Task.FromResult("context")), new FakeStrategy("Vector", failureGate.Task)], new FakeProvider(), "fixture")
    .RunQuestionAsync(new BenchmarkQuestion { Repository = "fixture", Question = "Explain" }, onMethodCompleted: partial.Add);
failureGate.SetException(new InvalidOperationException("fixture failure"));
try { failing.GetAwaiter().GetResult(); throw new Exception("Expected failure"); }
catch (InvalidOperationException) { Assert(partial.Count == 1, "Later failure retains already reported answer"); }

AppBuilder.Configure<CodeAnalyzer.Research.App>().UseHeadless(new AvaloniaHeadlessPlatformOptions { UseHeadlessDrawing = false }).UseSkia().WithInterFont().SetupWithoutStarting();
var vm = new MainWindowViewModel(new NoPicker(), initialize: false);
var turn = new TurnViewModel { Question = "Explain the repository architecture and request flow.", IsLoading = false };
foreach (var method in new[] { "Graph", "Vector", "Direct", "Vector+Graph (Agentic)", "Vector (graph-symbol)" })
    turn.Answers.Add(new AnswerViewModel(new ResearchChatRepository(), "ui-check-only", method) {
        MethodLabel = method, RetrievedSources = ["app/main.py", "app/routes/auth.py"], ContextTokens = 180, LatencyMs = 1250,
        Answer = "## Overview\nThe application connects **routing**, persistence and authentication.\n\n1. Initialize the app.\n2. Register routes.\n\n```python\napp.include_router(auth.router)\n```",
        ExecutionLog = ["[TEST OBSERVATION] fixture result"], FilePrecision = double.NaN, FileRecall = double.NaN, SymbolRecall = double.NaN
    });
Assert(turn.PrimaryAnswer == turn.Answers[0] && turn.SecondaryAnswer == turn.Answers[1], "Default comparison A/B");
turn.PrimaryAnswer = turn.Answers[1];
Assert(turn.SecondaryAnswer == turn.Answers[0], "Duplicate choices swap");
turn.PrimaryAnswer = turn.Answers[3];
Assert(turn.VisibleAnswers.First() == turn.Answers[3], "Primary order is preserved");
turn.CompactAnswers = true; Assert(turn.AnswerColumns == 1, "Narrow comparison stacks");
turn.SetModeCommand.Execute("All"); turn.SelectMethodCommand.Execute(turn.Answers[2]);
Assert(turn.ComparisonMode == "Single" && turn.VisibleAnswers.Count() == 1, "All-results inspection");
Assert(turn.Answers[0].ScoreLabel == "Unscored" && turn.Answers[0].PrecisionDisplay == "N/A", "Missing values stay missing");
var zeroScore = new AnswerViewModel(new ResearchChatRepository(), "ui-check-only", "Graph", initialScore: 0) {
    MethodLabel = "Graph", RetrievedSources = [], ContextTokens = 0, LatencyMs = 0, Answer = "", ExecutionLog = []
};
Assert(zeroScore.ScoreLabel == "Score 0" && zeroScore.IsScoreZero, "Score zero hydration is distinct and requires no database write");
var provisional = new AnswerViewModel(new ResearchChatRepository(), "", "Graph") {
    MethodLabel = "Graph", RetrievedSources = [], ContextTokens = 0, LatencyMs = 0, Answer = "", ExecutionLog = []
};
Assert(!provisional.SetScoreCommand.CanExecute("0"), "Scoring disabled until partial answer is saved");
provisional.AttachToSavedQuestion("fixture-only");
Assert(provisional.SetScoreCommand.CanExecute("0"), "Saving enables scoring on same answer instance");
Assert(!vm.DeleteSessionCommand.CanExecute(null), "No-session deletion disabled");
vm.BenchmarkCompleted = 2; vm.BenchmarkFailed = 1;
Assert(vm.BenchmarkProcessed == 3, "Benchmark progress includes failed questions");
vm.Chat.NewMessageText = "question"; vm.Chat.IsIndexed = true;
Assert(vm.Chat.SendCommand.CanExecute(null), "Ready send");
vm.Chat.InputsLocked = true; Assert(!vm.Chat.SendCommand.CanExecute(null), "Pending/busy lock");
vm.Chat.InputsLocked = false;
vm.ActiveConfigurationKey = "different"; Assert(vm.HasPendingConfiguration && !vm.Chat.SendCommand.CanExecute(null), "Draft configuration blocks old runner");
vm.ActiveConfigurationKey = null;
vm.Chat.Turns.Add(turn); vm.Chat.SelectedTurn = turn;
var report = (string)typeof(MainWindowViewModel).GetMethod("BuildMarkdownReport", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.Invoke(vm, null)!;
Assert(report.Contains("#### Observation log") && report.Contains("> [TEST OBSERVATION] fixture result"), "Markdown report includes observation logs");
var window = new MainWindow(vm);
// Native WebView2 requires a Windows desktop/STA message loop. Headless checks
// cover the shell only; real Graphify navigation remains a desktop check.
window.FindControl<CodeAnalyzer.Research.Views.Controls.GraphHostControl>("GraphHost")!.Content =
    new TextBlock { Text = "Native graph host: desktop verification required" };
window.Show(); Dispatcher.UIThread.RunJobs();
Directory.CreateDirectory("artifacts/ui-checks");
foreach (var page in new[] { "Research", "Repository", "Settings", "Statistics", "Benchmarks", "Graph" }) {
    vm.SelectedPage = page; Dispatcher.UIThread.RunJobs();
    Assert(window.IsVisible, $"Page renders: {page}");
    window.CaptureRenderedFrame()?.Save($"artifacts/ui-checks/{page.ToLowerInvariant()}.png");
}
turn.SetModeCommand.Execute("Compare"); turn.PrimaryAnswer = turn.Answers[0]; turn.SecondaryAnswer = turn.Answers[1];
vm.SelectedPage = "Research"; vm.IsInspectorOpen = true; Dispatcher.UIThread.RunJobs();
Assert(turn.AnswerColumns == 2, "Wide comparison uses two columns");
window.CaptureRenderedFrame()?.Save("artifacts/ui-checks/compare-wide.png");
vm.SelectedPage = "Research"; vm.IsInspectorOpen = false; vm.IsSidebarExpanded = false; Dispatcher.UIThread.RunJobs();
window.Width = 1100; window.Height = 800; Dispatcher.UIThread.RunJobs();
var screenshot = window.CaptureRenderedFrame();
if (screenshot is not null) { Directory.CreateDirectory("artifacts/ui-checks"); screenshot.Save("artifacts/ui-checks/research-workspace.png"); }
Console.WriteLine("PASS: isolated regression checks and all six page layouts. Only test-owned vector storage; no user database access or live model calls.");

static void Assert(bool condition, string label) { if (!condition) throw new Exception(label); Console.WriteLine($"PASS {label}"); }
sealed class NoPicker : IFilePickerService
{
    public Task<string?> PickFolderAsync(string title) => Task.FromResult<string?>(null);
    public Task<string?> PickFileAsync(string title, string? extension = null) => Task.FromResult<string?>(null);
    public Task<string?> PickSaveFileAsync(string title, string suggestedFileName, string? extension = null) => Task.FromResult<string?>(null);
}
sealed class FakeStrategy(string name, Task<string> context) : IRetrievalStrategy
{
    public string Name => name;
    public Task IndexRepositoryAsync(string repositoryPath, CancellationToken cancellationToken = default) => Task.CompletedTask;
    public Task<string> RetrieveContextAsync(string question, CancellationToken cancellationToken = default) => context;
    public IReadOnlyList<string> GetRetrievedSources() => ["fixture.py"];
}
sealed class FakeProvider : ILLMProvider
{
    public Task<ProviderConnectionResult> TestConnectionAsync(CancellationToken cancellationToken = default) => Task.FromResult(ProviderConnectionResult.Ok());
    public Task<string?> GetVersionAsync(CancellationToken cancellationToken = default) => Task.FromResult<string?>(null);
    public Task<IReadOnlyList<string>> GetModelsAsync(CancellationToken cancellationToken = default) => Task.FromResult<IReadOnlyList<string>>([]);
    public async IAsyncEnumerable<string> StreamChatAsync(string model, IReadOnlyList<ChatMessage> messages, [System.Runtime.CompilerServices.EnumeratorCancellation] CancellationToken cancellationToken = default)
    {
        await Task.CompletedTask;
        yield return "complete ";
        yield return "answer";
    }
}
