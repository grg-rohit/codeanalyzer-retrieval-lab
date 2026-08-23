using Avalonia.Controls;
using CodeAnalyzer.Research.Services;
using CodeAnalyzer.Research.ViewModels;

namespace CodeAnalyzer.Research.Views;

public partial class MainWindow : Window
{
    public MainWindow()
    {
        InitializeComponent();

        // Real AvaloniaFilePickerService bound to this window, same pattern
        // as the product app's own MainWindow — constructing it here (not
        // in App.axaml.cs) means it always has a live TopLevel to resolve
        // against, never the null-returning design-time stub.
        var filePicker = new AvaloniaFilePickerService(() => this);
        DataContext = new MainWindowViewModel(filePicker);
    }
}
