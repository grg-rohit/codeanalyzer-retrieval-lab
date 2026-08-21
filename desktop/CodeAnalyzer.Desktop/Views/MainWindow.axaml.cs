using Avalonia.Controls;
using CodeAnalyzer.Desktop.Services;
using CodeAnalyzer.Desktop.Services.Graphify;
using CodeAnalyzer.Desktop.Services.Repositories;
using CodeAnalyzer.Desktop.ViewModels;

namespace CodeAnalyzer.Desktop.Views;

public partial class MainWindow : Window
{
    public MainWindow()
    {
        InitializeComponent();

        var filePicker = new AvaloniaFilePickerService(() => this);
        var settingsStore = new SqliteAppSettingsStore();
        var repositoryRepository = new SqliteRepositoryRepository();
        var snapshotRepository = new SqliteSnapshotRepository();
        var graphifyService = new GraphifyService();

        var viewModel = new MainWindowViewModel(
            filePicker, settingsStore, repositoryRepository, snapshotRepository, graphifyService);
        DataContext = viewModel;

        Loaded += async (_, _) => await viewModel.InitializeAsync();
    }
}
