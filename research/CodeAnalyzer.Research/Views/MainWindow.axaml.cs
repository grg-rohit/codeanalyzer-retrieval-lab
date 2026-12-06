using System.Threading.Tasks;
using Avalonia;
using Avalonia.Controls;
using CodeAnalyzer.Research.Services;
using CodeAnalyzer.Research.ViewModels;
namespace CodeAnalyzer.Research.Views;
public partial class MainWindow : Window
{
    private bool _closingForReal;
    private bool _closing;
    private double _inspectorWidth = 350;
    private bool _inspectorWasVisible;
    private readonly MainWindowViewModel _viewModel;
    public MainWindow() : this(null) { }
    public MainWindow(MainWindowViewModel? viewModel)
    {
        InitializeComponent();
        _viewModel = viewModel ?? new MainWindowViewModel(new AvaloniaFilePickerService(() => this));
        _viewModel.ConfirmAsync = ConfirmAsync;
        DataContext = _viewModel;
        _viewModel.PropertyChanged += (_, e) => {
            if (e.PropertyName is nameof(_viewModel.IsSidebarExpanded) or nameof(_viewModel.IsInspectorOpen) or nameof(_viewModel.SelectedPage)) UpdateLayoutColumns();
        };
        Opened += (_, _) => { if (Bounds.Width < 1500) _viewModel.IsInspectorOpen = false; UpdateLayoutColumns(); };
        Closing += OnClosing;
        SizeChanged += (_, _) => UpdateLayoutColumns();
    }
    private void UpdateLayoutColumns()
    {
        if (_inspectorWasVisible && RootGrid.ColumnDefinitions[3].Width.Value > 0)
            _inspectorWidth = System.Math.Clamp(RootGrid.ColumnDefinitions[3].Width.Value, 280, 500);
        RootGrid.ColumnDefinitions[0].Width = new GridLength(_viewModel.IsSidebarExpanded ? 240 : 64);
        var full = _viewModel.IsGraphPage;
        var hasRoom = Bounds.Width - RootGrid.ColumnDefinitions[0].Width.Value - _inspectorWidth >= 700;
        var visible = full || (_viewModel.IsInspectorOpen && _viewModel.IsResearchPage && hasRoom);
        Workspace.IsVisible = !full; GraphHost.IsVisible = visible; GraphSplitter.IsVisible = visible && !full;
        Grid.SetColumn(GraphHost, full ? 1 : 3); Grid.SetColumnSpan(GraphHost, full ? 3 : 1);
        RootGrid.ColumnDefinitions[2].Width = new GridLength(visible && !full ? 5 : 0);
        RootGrid.ColumnDefinitions[3].Width = new GridLength(visible && !full ? _inspectorWidth : 0);
        _inspectorWasVisible = visible && !full;
    }
    private async Task<bool> ConfirmAsync(string title, string message)
    {
        var dialog = new Window { Title = title, Width = 500, SizeToContent = SizeToContent.Height, CanResize = false, WindowStartupLocation = WindowStartupLocation.CenterOwner };
        var cancel = new Button { Content = "Cancel" }; var proceed = new Button { Content = "Confirm" };
        cancel.Click += (_, _) => dialog.Close(false); proceed.Click += (_, _) => dialog.Close(true);
        var buttons = new StackPanel { Orientation = Avalonia.Layout.Orientation.Horizontal, Spacing = 12, HorizontalAlignment = Avalonia.Layout.HorizontalAlignment.Right };
        buttons.Children.Add(cancel); buttons.Children.Add(proceed);
        var body = new StackPanel { Margin = new Thickness(24), Spacing = 20 };
        body.Children.Add(new TextBlock { Text = message, TextWrapping = Avalonia.Media.TextWrapping.Wrap }); body.Children.Add(buttons);
        dialog.Content = body; dialog.Opened += (_, _) => cancel.Focus();
        return await dialog.ShowDialog<bool>(this);
    }
    private async void OnClosing(object? sender, WindowClosingEventArgs e)
    {
        if (_closingForReal) return;
        e.Cancel = true; if (_closing) return; _closing = true;
        await _viewModel.UnloadModelsOnExitAsync(); _closingForReal = true; Close();
    }
}
