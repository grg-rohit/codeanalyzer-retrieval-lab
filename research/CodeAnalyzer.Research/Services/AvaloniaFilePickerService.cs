using System;
using System.Threading.Tasks;
using Avalonia.Controls;
using Avalonia.Platform.Storage;

namespace CodeAnalyzer.Research.Services;

/// <summary>Same pattern as the product app's own AvaloniaFilePickerService — takes a delegate so it can be constructed before the window is fully initialized.</summary>
public sealed class AvaloniaFilePickerService(Func<TopLevel?> getTopLevel) : IFilePickerService
{
    public async Task<string?> PickFolderAsync(string title)
    {
        var storageProvider = getTopLevel()?.StorageProvider;
        if (storageProvider is null || !storageProvider.CanPickFolder)
            return null;

        var result = await storageProvider.OpenFolderPickerAsync(new FolderPickerOpenOptions
        {
            Title = title,
            AllowMultiple = false,
        });

        return result.Count > 0 ? result[0].Path.LocalPath : null;
    }

    public async Task<string?> PickFileAsync(string title, string? extension = null)
    {
        var storageProvider = getTopLevel()?.StorageProvider;
        if (storageProvider is null)
            return null;

        var options = new FilePickerOpenOptions { Title = title, AllowMultiple = false };
        if (extension is not null)
        {
            options.FileTypeFilter = new[]
            {
                new FilePickerFileType("Supported files") { Patterns = [$"*.{extension}"] },
            };
        }

        var result = await storageProvider.OpenFilePickerAsync(options);
        return result.Count > 0 ? result[0].Path.LocalPath : null;
    }

    public async Task<string?> PickSaveFileAsync(string title, string suggestedFileName, string? extension = null)
    {
        var storageProvider = getTopLevel()?.StorageProvider;
        if (storageProvider is null || !storageProvider.CanSave)
            return null;

        var options = new FilePickerSaveOptions
        {
            Title = title,
            SuggestedFileName = suggestedFileName,
        };

        if (extension is not null)
        {
            options.FileTypeChoices = new[]
            {
                new FilePickerFileType("Supported files") { Patterns = [$"*.{extension}"] },
            };
            options.DefaultExtension = extension;
        }

        var result = await storageProvider.SaveFilePickerAsync(options);
        return result?.Path.LocalPath;
    }
}
