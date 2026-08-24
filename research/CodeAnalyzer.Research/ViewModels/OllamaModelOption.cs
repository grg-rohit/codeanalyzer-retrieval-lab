using CommunityToolkit.Mvvm.ComponentModel;

namespace CodeAnalyzer.Research.ViewModels;

/// <summary>One entry in the Ollama answer-model dropdown — carries its own installed state so the list can show a checkmark per model instead of only checking whichever one is currently typed/selected.</summary>
public sealed partial class OllamaModelOption(string name) : ObservableObject
{
    public string Name { get; } = name;

    [ObservableProperty]
    private bool _isInstalled;

    /// <summary>Avalonia's editable ComboBox populates its text box from the selected item's ToString() when no explicit text-binding is configured — this makes selecting a dropdown entry set the field to the plain model name, never the object's type name.</summary>
    public override string ToString() => Name;
}
