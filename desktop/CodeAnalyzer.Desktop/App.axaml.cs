using System;
using System.Net.Http;
using System.Threading.Tasks;
using Avalonia;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Markup.Xaml;
using CodeAnalyzer.Desktop.Services;
using CodeAnalyzer.Desktop.Services.Graphify;
using CodeAnalyzer.Desktop.Services.Persistence;
using CodeAnalyzer.Desktop.Services.Repositories;
using CodeAnalyzer.Desktop.ViewModels;
using CodeAnalyzer.Desktop.Views;

namespace CodeAnalyzer.Desktop;

public partial class App : Application
{
    public override void Initialize()
    {
        AvaloniaXamlLoader.Load(this);
    }

    public override void OnFrameworkInitializationCompleted()
    {
        InitializeDatabase();

        if (ApplicationLifetime is IClassicDesktopStyleApplicationLifetime desktop)
        {
            // Fire-and-forget from this synchronous override is the standard
            // pattern for "async work before the first window appears" in
            // Avalonia — there's no caller above this to await into.
            _ = RunStartupAsync(desktop);
        }

        base.OnFrameworkInitializationCompleted();
    }

    private static void InitializeDatabase()
    {
        using var connection = SqliteConnectionFactory.Open();
        DatabaseMigrator.Migrate(connection);

        // Phase 7: cheap, silent startup check — hard-delete chat sessions
        // archived more than 30 days ago. Not worth its own async dance;
        // one DELETE against an indexed column on an already-open connection.
        new SqliteChatSessionRepository().PurgeExpiredArchivedAsync().GetAwaiter().GetResult();
    }

    /// <summary>
    /// Runs dependency diagnostics before the main window ever appears
    /// (Phase 6's first-run setup wizard). Deliberately does not assign
    /// desktop.MainWindow until the wizard (if shown) has closed — doing
    /// so earlier would let Avalonia's default "exit when MainWindow
    /// closes" behavior quit the app the moment the wizard closes, before
    /// the real main window ever gets a chance to open.
    /// </summary>
    private static async Task RunStartupAsync(IClassicDesktopStyleApplicationLifetime desktop)
    {
        string? graphifyPath = null;
        try
        {
            var settingsStore = new SqliteAppSettingsStore();
            graphifyPath = await settingsStore.GetAsync(AppSettingsKeys.GraphifyPath);
            var graphifyService = new GraphifyService(graphifyPath);
            var statusStore = new SqliteAppDependencyStatusStore();
            // See MainWindow.axaml.cs's HttpClient for why this is 10
            // minutes, not the 100-second default — DependencyService's own
            // calls all impose their own short explicit timeouts already,
            // so this ceiling never affects them; kept consistent anyway.
            var dependencyService = new DependencyService(
                graphifyService, new HttpClient { Timeout = TimeSpan.FromMinutes(10) }, statusStore);

            var diagnostics = await dependencyService.RunSetupDiagnosticsAsync();

            if (!diagnostics.AllHealthy)
            {
                var wizardViewModel = new SetupWizardViewModel(dependencyService, statusStore);
                var wizard = new SetupWizardWindow(wizardViewModel);

                var closedTcs = new TaskCompletionSource();
                wizard.Closed += (_, _) => closedTcs.TrySetResult();
                wizard.Show();
                await closedTcs.Task;
            }
        }
        catch
        {
            // Diagnostics failing shouldn't block the app from starting —
            // the main window's own error handling (e.g. GraphifyNotInstalled
            // from a build attempt) is the fallback if setup couldn't run.
        }

        var mainWindow = new MainWindow(graphifyPath);
        desktop.MainWindow = mainWindow;
        mainWindow.Show();
    }
}
