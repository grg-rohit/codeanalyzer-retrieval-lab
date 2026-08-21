using Avalonia.Controls;
using CodeAnalyzer.Desktop.ViewModels;

namespace CodeAnalyzer.Desktop.Views;

public partial class SettingsWindow : Window
{
    /// <summary>Design-time/XAML-tooling only — actual runtime always uses the other constructor.</summary>
    public SettingsWindow()
    {
        InitializeComponent();
    }

    public SettingsWindow(SettingsViewModel viewModel)
    {
        InitializeComponent();
        DataContext = viewModel;
        Loaded += async (_, _) => await viewModel.InitializeAsync();
    }
}
