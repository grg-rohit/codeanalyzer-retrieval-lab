using System.Net.Http;
using Avalonia.Controls;
using CodeAnalyzer.Desktop.Services;
using CodeAnalyzer.Desktop.Services.Credentials;
using CodeAnalyzer.Desktop.Services.Graphify;
using CodeAnalyzer.Desktop.Services.Repositories;
using CodeAnalyzer.Desktop.ViewModels;

namespace CodeAnalyzer.Desktop.Views;

public partial class MainWindow : Window
{
    private readonly IAppSettingsStore _settingsStore;
    private readonly ICredentialStore _credentialStore;
    private readonly HttpClient _httpClient;

    /// <summary>Design-time/XAML-tooling only — actual runtime always uses the other constructor.</summary>
    public MainWindow() : this(null)
    {
    }

    /// <param name="graphifyPath">
    /// The already-resolved "graphify_path" setting, passed in from
    /// App.axaml.cs's startup dependency check rather than read again here
    /// — avoids the two places disagreeing about which graphify binary to use.
    /// </param>
    public MainWindow(string? graphifyPath)
    {
        InitializeComponent();

        var filePicker = new AvaloniaFilePickerService(() => this);
        _settingsStore = new SqliteAppSettingsStore();
        _credentialStore = CredentialStoreFactory.Create();
        _httpClient = new HttpClient();
        var repositoryRepository = new SqliteRepositoryRepository();
        var snapshotRepository = new SqliteSnapshotRepository();
        var graphifyService = new GraphifyService(graphifyPath);
        var sourceTextIndexRepository = new SqliteSourceTextIndexRepository();
        var chatViewModel = new ChatViewModel(
            new SqliteChatSessionRepository(), new SqliteChatMessageRepository(),
            graphifyService, sourceTextIndexRepository, _settingsStore, _credentialStore, _httpClient);

        var viewModel = new MainWindowViewModel(
            filePicker, _settingsStore, repositoryRepository, snapshotRepository, graphifyService,
            sourceTextIndexRepository, chatViewModel);
        DataContext = viewModel;

        Loaded += async (_, _) => await viewModel.InitializeAsync();
    }

    private void OnSettingsClick(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        var settingsViewModel = new SettingsViewModel(_settingsStore, _credentialStore, _httpClient);
        var settingsWindow = new SettingsWindow(settingsViewModel);
        settingsWindow.ShowDialog(this);
    }
}
