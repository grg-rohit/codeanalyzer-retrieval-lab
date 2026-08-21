using System.Diagnostics;

namespace CodeAnalyzer.Desktop.Services.Graphify;

/// <summary>
/// Best-effort Git detection for snapshot metadata and change detection.
/// Returns null/false for anything not a Git repo, or if git itself isn't
/// installed — this is optional context, not a hard requirement (see
/// architecture.md's "Snapshot invalidation": HEAD alone isn't the whole
/// fingerprint anyway).
/// </summary>
public static class GitInfo
{
    public static string? TryGetHeadCommit(string path) =>
        Run(path, "rev-parse HEAD") is { ExitCode: 0 } r && r.Output.Length > 0 ? r.Output : null;

    /// <summary>
    /// True if the working tree has uncommitted changes (staged or not) —
    /// per phases.md's Phase 5, HEAD alone can look unchanged while the
    /// user has edited files without committing.
    /// </summary>
    public static bool IsWorkingTreeDirty(string path) =>
        Run(path, "status --porcelain") is { ExitCode: 0 } r && r.Output.Length > 0;

    private static (int ExitCode, string Output)? Run(string path, string arguments)
    {
        try
        {
            var startInfo = new ProcessStartInfo
            {
                FileName = "git",
                Arguments = arguments,
                WorkingDirectory = System.IO.Directory.Exists(path)
                    ? path
                    : System.IO.Path.GetDirectoryName(path) ?? path,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
                CreateNoWindow = true,
            };

            using var process = Process.Start(startInfo);
            if (process is null)
                return null;

            var output = process.StandardOutput.ReadToEnd().Trim();
            process.WaitForExit();

            return (process.ExitCode, output);
        }
        catch
        {
            // git not installed, path inaccessible, etc. — non-fatal.
            return null;
        }
    }
}
