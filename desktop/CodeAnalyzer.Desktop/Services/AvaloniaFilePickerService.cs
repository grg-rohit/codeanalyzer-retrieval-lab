using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Avalonia.Controls;
using Avalonia.Platform.Storage;

namespace CodeAnalyzer.Desktop.Services;

/// <summary>
/// Real implementation backed by Avalonia's StorageProvider API. Takes a
/// delegate rather than a Window reference so it can be constructed before
/// the window is fully initialized, and swapped for a fake in tests.
/// </summary>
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

    public async Task<string?> PickFileAsync(string title, IReadOnlyList<string>? extensions = null)
    {
        var storageProvider = getTopLevel()?.StorageProvider;
        if (storageProvider is null)
            return null;

        var options = new FilePickerOpenOptions
        {
            Title = title,
            AllowMultiple = false,
        };

        if (extensions is { Count: > 0 })
        {
            options.FileTypeFilter = new[]
            {
                new FilePickerFileType("Supported files")
                {
                    Patterns = extensions.Select(e => $"*.{e}").ToArray(),
                },
            };
        }

        var result = await storageProvider.OpenFilePickerAsync(options);
        return result.Count > 0 ? result[0].Path.LocalPath : null;
    }
}
