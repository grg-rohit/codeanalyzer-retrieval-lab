using Avalonia.Controls;
using Avalonia.Interactivity;
using CodeAnalyzer.Desktop.ViewModels;

namespace CodeAnalyzer.Desktop.Views;

public partial class SetupWizardWindow : Window
{
    /// <summary>Design-time/XAML-tooling only — actual runtime always uses the other constructor.</summary>
    public SetupWizardWindow()
    {
        InitializeComponent();
    }

    public SetupWizardWindow(SetupWizardViewModel viewModel)
    {
        InitializeComponent();
        DataContext = viewModel;
        Loaded += async (_, _) =>
        {
            await viewModel.LoadCachedStatusAsync();
            await viewModel.CheckAsync();
        };
    }

    private void OnContinueClick(object? sender, RoutedEventArgs e) => Close();
}
