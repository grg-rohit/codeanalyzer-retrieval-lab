using Avalonia.Controls;
using Avalonia.Input.Platform;
using CodeAnalyzer.Research.Services;
using CodeAnalyzer.Research.ViewModels;

namespace CodeAnalyzer.Research.Views;

public partial class MainWindow : Window
{
    private bool _isGraphPaneVisible = true;
    private bool _closingForReal;
    private GridLength _lastGraphColumnWidth = new(1.1, GridUnitType.Star);
    private GridLength _lastGraphSplitterColumnWidth = new(5);
    private GridLength _lastChatColumnWidthBeforeGraphHidden = new(2, GridUnitType.Star);

    public MainWindow()
    {
        InitializeComponent();

        // Real AvaloniaFilePickerService bound to this window, same pattern
        // as the product app's own MainWindow — constructing it here (not
        // in App.axaml.cs) means it always has a live TopLevel to resolve
        // against, never the null-returning design-time stub.
        var filePicker = new AvaloniaFilePickerService(() => this);
        DataContext = new MainWindowViewModel(filePicker);

        Closing += OnClosing;
    }

    /// <summary>
    /// Unloads any loaded Ollama model(s) before the app actually exits, so
    /// a model doesn't keep sitting in memory after the window closes. The
    /// default ShutdownMode (OnMainWindowClose) can tear the process down
    /// before an un-awaited HTTP call finishes, so this cancels the first
    /// Closing, awaits the unload, then closes for real — verified against
    /// the real Avalonia API that WindowClosingEventArgs.Cancel supports
    /// exactly this pattern.
    /// </summary>
    private async void OnClosing(object? sender, WindowClosingEventArgs e)
    {
        if (_closingForReal)
            return;

        e.Cancel = true;
        await ((MainWindowViewModel)DataContext!).UnloadModelsOnExitAsync();
        _closingForReal = true;
        Close();
    }

    /// <summary>
    /// Ported from the product app's own OnToggleGraphPane (same column-
    /// manipulation approach — ColumnDefinition elements don't participate
    /// in Avalonia's XAML name scope, so the Grid itself needs x:Name and
    /// columns are addressed by index): hides the graph pane entirely and
    /// lets chat expand to fill the freed space, or restores both to
    /// whatever they were sized to before, including anything the user
    /// dragged via a splitter.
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
            chatColumn.MinWidth = 560;

            GraphSplitter.IsVisible = true;
            ToggleGraphButton.Content = "⛶ Hide Graph";
            ToolTip.SetTip(ToggleGraphButton, "Hide the graph pane and expand chat");
        }

        _isGraphPaneVisible = !_isGraphPaneVisible;
    }

    /// <summary>Copies one answer card's full text — added so answers can be pasted elsewhere to compare side by side outside the app.</summary>
    private async void OnCopyAnswerClick(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        if (sender is Control { DataContext: AnswerViewModel answer } && TopLevel.GetTopLevel(this)?.Clipboard is { } clipboard)
            await clipboard.SetTextAsync(answer.Answer);
    }

    /// <summary>Copies the question text for one turn, same reason as OnCopyAnswerClick.</summary>
    private async void OnCopyQuestionClick(object? sender, Avalonia.Interactivity.RoutedEventArgs e)
    {
        if (sender is Control { DataContext: TurnViewModel turn } && TopLevel.GetTopLevel(this)?.Clipboard is { } clipboard)
            await clipboard.SetTextAsync(turn.Question);
    }
}
