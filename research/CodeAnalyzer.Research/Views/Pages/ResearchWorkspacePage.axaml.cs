using Avalonia.Controls;
using CodeAnalyzer.Research.ViewModels;
namespace CodeAnalyzer.Research.Views.Pages;
public partial class ResearchWorkspacePage : UserControl
{
    public ResearchWorkspacePage()
    {
        InitializeComponent();
        SizeChanged += (_, _) => UpdateColumns();
        DataContextChanged += (_, _) => { if (DataContext is MainWindowViewModel vm) vm.Chat.PropertyChanged += (_, e) => { if (e.PropertyName == nameof(vm.Chat.SelectedTurn)) UpdateColumns(); }; };
    }
    private void UpdateColumns() { if (DataContext is MainWindowViewModel vm && vm.Chat.SelectedTurn is { } turn) turn.CompactAnswers = Bounds.Width < 950; }
}
