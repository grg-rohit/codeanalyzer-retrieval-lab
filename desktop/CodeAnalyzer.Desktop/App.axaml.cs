using Avalonia;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Markup.Xaml;
using CodeAnalyzer.Desktop.Services.Persistence;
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
            desktop.MainWindow = new MainWindow();
        }

        base.OnFrameworkInitializationCompleted();
    }

    private static void InitializeDatabase()
    {
        using var connection = SqliteConnectionFactory.Open();
        DatabaseMigrator.Migrate(connection);
    }
}