using Avalonia.Controls;
using Avalonia.Input.Platform;
using Avalonia.Interactivity;
using CodeAnalyzer.Research.ViewModels;
namespace CodeAnalyzer.Research.Views.Controls;
public partial class AnswerPanel : UserControl
{
    public AnswerPanel() => InitializeComponent();
    private async void CopyAnswer(object? sender, RoutedEventArgs e)
    {
        if (DataContext is AnswerViewModel answer && TopLevel.GetTopLevel(this)?.Clipboard is { } clipboard)
            await clipboard.SetTextAsync(answer.Answer);
    }
}
