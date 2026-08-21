using System;
using System.IO;
using System.Runtime.InteropServices;

namespace CodeAnalyzer.Desktop.Services.Persistence;

/// <summary>
/// Platform-appropriate application-data locations, per architecture.md's
/// "Local application-data layout" — not a single hard-coded Unix path.
/// </summary>
public static class AppDataPaths
{
    private const string AppFolderName = "CodeAnalyzer";

    public static string RootDirectory { get; } = ResolveRootDirectory();

    public static string DatabasePath => Path.Combine(RootDirectory, "codeanalyzer.db");

    public static string ReposDirectory => Path.Combine(RootDirectory, "repos");

    public static string LogsDirectory => Path.Combine(RootDirectory, "logs");

    public static string GetSnapshotDirectory(string repositoryId, string snapshotId) =>
        Path.Combine(ReposDirectory, repositoryId, snapshotId);

    public static void EnsureDirectoriesExist()
    {
        Directory.CreateDirectory(RootDirectory);
        Directory.CreateDirectory(ReposDirectory);
        Directory.CreateDirectory(LogsDirectory);
    }

    private static string ResolveRootDirectory()
    {
        if (RuntimeInformation.IsOSPlatform(OSPlatform.Windows))
        {
            // %LOCALAPPDATA%\CodeAnalyzer
            var localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            return Path.Combine(localAppData, AppFolderName);
        }

        if (RuntimeInformation.IsOSPlatform(OSPlatform.OSX))
        {
            // ~/Library/Application Support/CodeAnalyzer
            // (.NET's SpecialFolder.LocalApplicationData resolves to ~/.local/share
            // on macOS, not the Apple-conventional location, so this is built explicitly.)
            var home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            return Path.Combine(home, "Library", "Application Support", AppFolderName);
        }

        // Linux and anything else POSIX-like: $XDG_DATA_HOME/CodeAnalyzer,
        // falling back to ~/.local/share/CodeAnalyzer per the XDG base dir spec.
        var xdgDataHome = Environment.GetEnvironmentVariable("XDG_DATA_HOME");
        if (!string.IsNullOrEmpty(xdgDataHome))
            return Path.Combine(xdgDataHome, AppFolderName);

        var homeDir = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        return Path.Combine(homeDir, ".local", "share", AppFolderName);
    }
}
