using CommunityToolkit.Mvvm.ComponentModel;

namespace CodeAnalyzer.Research.ViewModels;

public partial class ResearchChatViewModel
{
    [ObservableProperty] private TurnViewModel? _selectedTurn;
    [ObservableProperty] private bool _inputsLocked;
    [ObservableProperty] private bool _sessionActionsLocked;
    partial void OnInputsLockedChanged(bool value) => SendCommand.NotifyCanExecuteChanged();
    partial void OnSessionActionsLockedChanged(bool value)
    {
        NewChatCommand.NotifyCanExecuteChanged();
        RenameCommand.NotifyCanExecuteChanged();
        DeleteCommand.NotifyCanExecuteChanged();
    }
    public void RefreshScores() => RefreshAggregateStats();
}
