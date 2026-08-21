using System.Collections.Generic;
using System.Threading.Tasks;

namespace CodeAnalyzer.Desktop.Services;

/// <summary>
/// Native folder/file selection, abstracted so ViewModels don't depend on a
/// live Window/TopLevel directly.
/// </summary>
public interface IFilePickerService
{
    Task<string?> PickFolderAsync(string title);

    Task<string?> PickFileAsync(string title, IReadOnlyList<string>? extensions = null);
}
