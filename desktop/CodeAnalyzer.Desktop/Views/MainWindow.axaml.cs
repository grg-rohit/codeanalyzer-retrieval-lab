using System;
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
    private readonly ILlmConfigurationStore _llmConfigurationStore;
    private readonly HttpClient _httpClient;

    private bool _isRepositoryPaneExpanded = true;
    private GridLength _lastExpandedRepositoryWidth = new(300);

    private bool _isGraphPaneVisible = true;
    private GridLength _lastGraphColumnWidth = new(1, GridUnitType.Star);
    private GridLength _lastGraphSplitterColumnWidth = new(5);
    private GridLength _lastChatColumnWidthBeforeGraphHidden = new(360);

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
        _llmConfigurationStore = new SqliteLlmConfigurationStore();
        // Chat streaming (and, on first use, a local model loading into
        // memory) is genuinely long-running and open-ended — real-world
        // verified: a real Ollama request to an unloaded ~3GB model was
        // killed by HttpClient's 100-second default Timeout before the
        // model even finished loading. Quick calls (TestConnectionAsync,
        // dependency checks) already impose their own short explicit
        // per-call timeouts via a linked CancellationTokenSource, so they
        // stay fast-failing regardless of this ceiling.
        _httpClient = new HttpClient { Timeout = TimeSpan.FromMinutes(10) };
        var repositoryRepository = new SqliteRepositoryRepository();
        var snapshotRepository = new SqliteSnapshotRepository();
        var graphifyService = new GraphifyService(graphifyPath);
        var sourceTextIndexRepository = new SqliteSourceTextIndexRepository();
        var chatViewModel = new ChatViewModel(
            new SqliteChatSessionRepository(), new SqliteChatMessageRepository(),
            graphifyService, sourceTextIndexRepository, _settingsStore, _credentialStore,
            _llmConfigurationStore, _httpClient);

        var viewModel = new MainWindowViewModel(
            filePicker, _settingsStore, repositoryRepository, snapshotRepository, graphifyService,
            sourceTextIndexRepository, chatViewModel);
        DataContext = viewModel;

        Loaded += async (_, _) => await viewModel.InitializeAsync();
    }

    private void OnSettingsClick(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        var settingsViewModel = new SettingsViewModel(_settingsStore, _credentialStore, _llmConfigurationStore, _httpClient);
        var settingsWindow = new SettingsWindow(settingsViewModel);
        settingsWindow.ShowDialog(this);
    }

    /// <summary>
    /// Collapses the repository pane to a thin hamburger-only strip (48px,
    /// matching RepositoryColumnDef's MinWidth) or restores it to whatever
    /// width it was at before collapsing — including a width the user
    /// dragged via the GridSplitter, not just the original default.
    /// </summary>
    private void OnToggleRepositoryPane(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        var repositoryColumn = RootGrid.ColumnDefinitions[0];

        if (_isRepositoryPaneExpanded)
        {
            _lastExpandedRepositoryWidth = repositoryColumn.Width;
            repositoryColumn.Width = new GridLength(48);
            RepositoryContent.IsVisible = false;
            RepositoryTitle.IsVisible = false;
        }
        else
        {
            repositoryColumn.Width = _lastExpandedRepositoryWidth;
            RepositoryContent.IsVisible = true;
            RepositoryTitle.IsVisible = true;
        }

        _isRepositoryPaneExpanded = !_isRepositoryPaneExpanded;
    }

    /// <summary>
    /// Hides the graph pane entirely and lets chat expand to fill the
    /// freed space (Graph's Width drops to 0, Chat's switches from its
    /// fixed pixel width to "*") — or restores both to whatever they were
    /// sized to before, including anything the user dragged via a splitter.
    /// </summary>
    private void OnToggleGraphPane(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        var graphColumn = RootGrid.ColumnDefinitions[2];
        var graphSplitterColumn = RootGrid.ColumnDefinitions[3];
        var chatColumn = RootGrid.ColumnDefinitions[4];

        if (_isGraphPaneVisible)
        {
            _lastGraphColumnWidth = graphColumn.Width;
            _lastGraphSplitterColumnWidth = graphSplitterColumn.Width;
            _lastChatColumnWidthBeforeGraphHidden = chatColumn.Width;

            graphColumn.MinWidth = 0;
            graphColumn.Width = new GridLength(0);
            graphSplitterColumn.Width = new GridLength(0);
            chatColumn.MinWidth = 0;
            chatColumn.Width = new GridLength(1, GridUnitType.Star);

            GraphSplitter.IsVisible = false;
            ToggleGraphButton.Content = "⛶ Show Graph";
            ToolTip.SetTip(ToggleGraphButton, "Show the graph pane again");
        }
        else
        {
            graphColumn.Width = _lastGraphColumnWidth;
            graphColumn.MinWidth = 200;
            graphSplitterColumn.Width = _lastGraphSplitterColumnWidth;
            chatColumn.Width = _lastChatColumnWidthBeforeGraphHidden;
            chatColumn.MinWidth = 280;

            GraphSplitter.IsVisible = true;
            ToggleGraphButton.Content = "⛶ Hide Graph";
            ToolTip.SetTip(ToggleGraphButton, "Hide the graph pane and expand chat");
        }

        _isGraphPaneVisible = !_isGraphPaneVisible;
    }
}
