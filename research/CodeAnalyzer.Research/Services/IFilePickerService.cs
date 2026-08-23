using System.Threading.Tasks;

namespace CodeAnalyzer.Research.Services;

public interface IFilePickerService
{
    Task<string?> PickFolderAsync(string title);

    Task<string?> PickFileAsync(string title, string? extension = null);

    Task<string?> PickSaveFileAsync(string title, string suggestedFileName, string? extension = null);
}
