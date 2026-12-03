using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Threading;
using System.Threading.Tasks;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>
/// Minimal, research-scoped wrapper around the real `graphify` CLI. Honors
/// "do not replace Graphify" by still shelling out to the actual tool —
/// this just doesn't reuse the product's GraphifyService, since that class
/// carries product-only concerns (Postgres/DSN masking, multi-source
/// merge, artifact caching) research never needs; here it's always one
/// repository path, extract + cluster-only + query.
///
/// Arguments are passed via ProcessStartInfo.ArgumentList, not an
/// interpolated string — a real bug in the product's own GraphifyService
/// (found this same day) showed that manual string-quoting mishandles a
/// source path ending in a trailing backslash on Windows.
/// </summary>
public sealed class GraphifyRunner
{
    public async Task BuildGraphAsync(string repositoryPath, CancellationToken cancellationToken = default)
    {
        var (extractExit, _, extractErr) = await RunAsync(
            ["extract", repositoryPath, "--code-only"], repositoryPath, cancellationToken);
        if (extractExit != 0)
            throw new InvalidOperationException($"graphify extract failed (exit {extractExit}): {extractErr}");

        var (clusterExit, _, clusterErr) = await RunAsync(
            ["cluster-only", repositoryPath, "--no-label"], repositoryPath, cancellationToken);
        if (clusterExit != 0)
            throw new InvalidOperationException($"graphify cluster-only failed (exit {clusterExit}): {clusterErr}");
    }

    public async Task<string> QueryAsync(string graphJsonPath, string question, CancellationToken cancellationToken = default)
    {
        var (exitCode, stdout, stderr) = await RunAsync(
            ["query", question, "--graph", graphJsonPath], workingDirectory: null, cancellationToken);
        if (exitCode != 0)
            throw new InvalidOperationException($"graphify query failed (exit {exitCode}): {stderr}");
        return stdout.Trim();
    }

    private static async Task<(int ExitCode, string Stdout, string Stderr)> RunAsync(
        IReadOnlyList<string> arguments, string? workingDirectory, CancellationToken cancellationToken)
    {
        var startInfo = new ProcessStartInfo
        {
            FileName = CodeAnalyzer.Research.Services.DependencySetup.Resolve("graphify"),
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        foreach (var arg in arguments)
            startInfo.ArgumentList.Add(arg);
        if (workingDirectory is not null)
            startInfo.WorkingDirectory = workingDirectory;

        try
        {
            using var process = new Process { StartInfo = startInfo };
            process.Start();
            var stdoutTask = process.StandardOutput.ReadToEndAsync(cancellationToken);
            var stderrTask = process.StandardError.ReadToEndAsync(cancellationToken);
            await process.WaitForExitAsync(cancellationToken);
            return (process.ExitCode, await stdoutTask, await stderrTask);
        }
        catch (Win32Exception ex)
        {
            throw new InvalidOperationException(
                "The 'graphify' command isn't on PATH. Install it with: uv tool install graphifyy", ex);
        }
    }
}
