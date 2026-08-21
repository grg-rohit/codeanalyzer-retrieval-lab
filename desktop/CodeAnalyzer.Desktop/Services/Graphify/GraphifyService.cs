using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;

namespace CodeAnalyzer.Desktop.Services.Graphify;

/// <param name="executablePath">
/// Overrides the "graphify" PATH-resolved command — set from the
/// app_settings "graphify_path" key when the user has configured one via
/// the setup wizard (Phase 6), since a desktop app should never tell a
/// user to manually edit their PATH.
/// </param>
public sealed partial class GraphifyService(string? executablePath = null) : IGraphifyService
{
    private readonly string _executable = executablePath ?? "graphify";

    public async Task<bool> CheckInstallationAsync(CancellationToken cancellationToken = default)
    {
        var version = await GetVersionAsync(cancellationToken);
        return version is not null;
    }

    public async Task<string?> GetVersionAsync(CancellationToken cancellationToken = default)
    {
        try
        {
            var (exitCode, stdout, _) = await RunAsync(
                "--version", workingDirectory: null, progress: null, cancellationToken);
            return exitCode == 0 ? stdout.Trim() : null;
        }
        catch (Win32Exception)
        {
            // Executable not found on PATH.
            return null;
        }
    }

    public async Task<GraphBuildResult> BuildGraphAsync(
        string sourcePath,
        string destinationDirectory,
        IProgress<string> progress,
        string? postgresDsn = null,
        string? sqlSchemaFilePath = null,
        CancellationToken cancellationToken = default)
    {
        if (!Directory.Exists(sourcePath) && !File.Exists(sourcePath))
        {
            return GraphBuildResult.Failure(
                GraphifyErrorCodes.RepositoryUnavailable,
                $"Source path no longer exists: {sourcePath}");
        }

        if (!await CheckInstallationAsync(cancellationToken))
        {
            return GraphBuildResult.Failure(
                GraphifyErrorCodes.GraphifyNotInstalled,
                "The 'graphify' command isn't on PATH. Install it with: uv tool install graphifyy");
        }

        // Every line reported anywhere below — including raw subprocess
        // stdout/stderr — passes through here first, so a DSN can never
        // reach the (user-visible) progress log unmasked, even if a future
        // Graphify version ever echoes it back in some message.
        var rawProgress = progress;
        progress = new Progress<string>(line => rawProgress.Report(MaskDsn(line)));

        string? stagingDir = null;
        try
        {
            // ── 1. Extract the repository, with --postgres attached if given ──
            // Built as an ArgumentList, not an interpolated quoted string —
            // ProcessStartInfo.Arguments' manual quoting mishandles a path
            // ending in a backslash (Windows argv-parsing rule: a backslash
            // right before a closing quote escapes the quote instead of
            // closing it, silently swallowing the next argument into the
            // path). Verified: a real folder path ending in "\" caused
            // exactly this — "--code-only" got absorbed into the path
            // argument and graphify reported "path not found". ArgumentList
            // passes each argument as its own array element, no quoting
            // involved, so this can't happen regardless of the path's shape.
            var extractArgs = new List<string> { "extract", sourcePath, "--code-only" };
            if (!string.IsNullOrWhiteSpace(postgresDsn))
            {
                extractArgs.Add("--postgres");
                extractArgs.Add(postgresDsn);
            }

            progress.Report($"Running: graphify extract \"{sourcePath}\" --code-only{(postgresDsn is null ? "" : " --postgres " + MaskDsn(postgresDsn))}");
            var (extractExitCode, _, extractStderr) = await RunAsync(
                extractArgs, sourcePath, progress, cancellationToken);

            if (extractExitCode != 0)
            {
                return GraphBuildResult.Failure(
                    GraphifyErrorCodes.GraphBuildFailed,
                    $"graphify extract failed (exit {extractExitCode}): {MaskDsn(extractStderr)}");
            }

            var mainGraphJson = Path.Combine(sourcePath, "graphify-out", "graph.json");

            // ── 2. A schema file outside sourcePath: extract it separately, merge in ──
            if (!string.IsNullOrWhiteSpace(sqlSchemaFilePath))
            {
                if (!File.Exists(sqlSchemaFilePath))
                {
                    return GraphBuildResult.Failure(
                        GraphifyErrorCodes.RepositoryUnavailable,
                        $"SQL schema file no longer exists: {sqlSchemaFilePath}");
                }

                stagingDir = Path.Combine(Path.GetTempPath(), "codeanalyzer-sql-" + Guid.NewGuid().ToString("n"));
                Directory.CreateDirectory(stagingDir);
                File.Copy(sqlSchemaFilePath, Path.Combine(stagingDir, Path.GetFileName(sqlSchemaFilePath)));

                progress.Report($"Running: graphify extract \"{stagingDir}\" --code-only (schema file)");
                var (schemaExitCode, _, schemaStderr) = await RunAsync(
                    ["extract", stagingDir, "--code-only", "--force"], stagingDir, progress, cancellationToken);

                if (schemaExitCode != 0)
                {
                    return GraphBuildResult.Failure(
                        GraphifyErrorCodes.GraphBuildFailed,
                        $"graphify extract (schema file) failed (exit {schemaExitCode}): {schemaStderr}");
                }

                var schemaGraphJson = Path.Combine(stagingDir, "graphify-out", "graph.json");
                if (!File.Exists(schemaGraphJson))
                {
                    return GraphBuildResult.Failure(
                        GraphifyErrorCodes.GraphArtifactMissing,
                        $"Schema file extraction reported success but produced no graph.json under {stagingDir}");
                }

                progress.Report("Running: graphify merge-graphs (combining schema file into repository graph)");
                var (mergeExitCode, _, mergeStderr) = await RunAsync(
                    ["merge-graphs", mainGraphJson, schemaGraphJson, "--out", mainGraphJson],
                    sourcePath, progress, cancellationToken);

                if (mergeExitCode != 0)
                {
                    return GraphBuildResult.Failure(
                        GraphifyErrorCodes.GraphBuildFailed,
                        $"graphify merge-graphs failed (exit {mergeExitCode}): {mergeStderr}");
                }
            }

            // ── 3. Cluster (regenerates graph.html/report from graph.json, ──
            // ──    including anything just merged in) ──────────────────────
            progress.Report($"Running: graphify cluster-only \"{sourcePath}\"");
            var (clusterExitCode, _, clusterStderr) = await RunAsync(
                ["cluster-only", sourcePath], sourcePath, progress, cancellationToken);

            if (clusterExitCode != 0)
            {
                return GraphBuildResult.Failure(
                    GraphifyErrorCodes.GraphBuildFailed,
                    $"graphify cluster-only failed (exit {clusterExitCode}): {clusterStderr}");
            }
        }
        catch (Win32Exception ex)
        {
            return GraphBuildResult.Failure(GraphifyErrorCodes.GraphifyNotInstalled, ex.Message);
        }
        catch (OperationCanceledException)
        {
            throw;
        }
        finally
        {
            if (stagingDir is not null && Directory.Exists(stagingDir))
            {
                try { Directory.Delete(stagingDir, recursive: true); }
                catch { /* best-effort cleanup, not worth failing the build over */ }
            }
        }

        return CopyArtifactsToCache(sourcePath, destinationDirectory, progress);
    }

    public async Task<GraphBuildResult> UpdateGraphAsync(
        string sourcePath,
        string cachedGraphJsonPath,
        string destinationDirectory,
        IProgress<string> progress,
        CancellationToken cancellationToken = default)
    {
        if (!Directory.Exists(sourcePath))
        {
            return GraphBuildResult.Failure(
                GraphifyErrorCodes.RepositoryUnavailable,
                $"Source path no longer exists: {sourcePath}");
        }

        if (!await CheckInstallationAsync(cancellationToken))
        {
            return GraphBuildResult.Failure(
                GraphifyErrorCodes.GraphifyNotInstalled,
                "The 'graphify' command isn't on PATH. Install it with: uv tool install graphifyy");
        }

        var outputDir = Path.Combine(sourcePath, "graphify-out");
        var graphJson = Path.Combine(outputDir, "graph.json");

        // `graphify update` re-extracts against sourcePath/graphify-out/graph.json
        // directly — never assume that survived (a fresh checkout, a different
        // machine, the user deleted it). Reconstruct it from our own cache first;
        // verified this produces the same result as if it had never been touched.
        if (!File.Exists(graphJson))
        {
            if (!File.Exists(cachedGraphJsonPath))
            {
                return GraphBuildResult.Failure(
                    GraphifyErrorCodes.GraphArtifactMissing,
                    $"Neither {graphJson} nor the cached snapshot {cachedGraphJsonPath} exist. Use Rebuild Index instead.");
            }

            Directory.CreateDirectory(outputDir);
            File.Copy(cachedGraphJsonPath, graphJson, overwrite: true);
            progress.Report($"Restored graph.json from cache into {outputDir} (original was missing)");
        }

        try
        {
            progress.Report($"Running: graphify update \"{sourcePath}\"");
            var (exitCode, _, stderr) = await RunAsync(
                ["update", sourcePath], sourcePath, progress, cancellationToken);

            if (exitCode != 0)
            {
                return GraphBuildResult.Failure(
                    GraphifyErrorCodes.GraphBuildFailed,
                    $"graphify update failed (exit {exitCode}): {stderr}");
            }
        }
        catch (Win32Exception ex)
        {
            return GraphBuildResult.Failure(GraphifyErrorCodes.GraphifyNotInstalled, ex.Message);
        }

        return CopyArtifactsToCache(sourcePath, destinationDirectory, progress);
    }

    public async Task<GraphQueryResult> QueryAsync(
        string graphJsonPath, string question, int? budget = null, CancellationToken cancellationToken = default)
    {
        if (!File.Exists(graphJsonPath))
        {
            return GraphQueryResult.Failure(
                GraphifyErrorCodes.GraphArtifactMissing,
                $"Cached graph not found: {graphJsonPath}");
        }

        // Built as an ArgumentList (not an interpolated arguments string like
        // the other commands) — a user's chat question is arbitrary text and
        // may contain quotes or other characters that would otherwise need
        // manual shell-escaping.
        var args = new List<string> { "query", question, "--graph", graphJsonPath };
        if (budget is > 0)
        {
            args.Add("--budget");
            args.Add(budget.Value.ToString());
        }

        try
        {
            var (exitCode, stdout, stderr) = await RunAsync(args, workingDirectory: null, progress: null, cancellationToken);
            if (exitCode != 0)
            {
                return GraphQueryResult.Failure(
                    GraphifyErrorCodes.GraphQueryFailed, $"graphify query failed (exit {exitCode}): {stderr}");
            }

            return GraphQueryResult.Ok(stdout.Trim());
        }
        catch (Win32Exception ex)
        {
            return GraphQueryResult.Failure(GraphifyErrorCodes.GraphifyNotInstalled, ex.Message);
        }
    }

    private static GraphBuildResult CopyArtifactsToCache(
        string sourcePath, string destinationDirectory, IProgress<string> progress)
    {
        var outputDir = Path.Combine(sourcePath, "graphify-out");
        var sourceJson = Path.Combine(outputDir, "graph.json");
        var sourceHtml = Path.Combine(outputDir, "graph.html");
        var sourceReport = Path.Combine(outputDir, "GRAPH_REPORT.md");

        if (!File.Exists(sourceJson) || !File.Exists(sourceHtml))
        {
            return GraphBuildResult.Failure(
                GraphifyErrorCodes.GraphArtifactMissing,
                $"Graphify reported success but expected artifacts are missing under {outputDir}");
        }

        Directory.CreateDirectory(destinationDirectory);

        var destJson = Path.Combine(destinationDirectory, "graph.json");
        var destHtml = Path.Combine(destinationDirectory, "graph.html");
        var destReport = Path.Combine(destinationDirectory, "GRAPH_REPORT.md");

        File.Copy(sourceJson, destJson, overwrite: true);
        File.Copy(sourceHtml, destHtml, overwrite: true);
        if (File.Exists(sourceReport))
            File.Copy(sourceReport, destReport, overwrite: true);

        progress.Report($"Cached artifacts under {destinationDirectory}");

        return GraphBuildResult.Ok(destJson, destHtml, File.Exists(destReport) ? destReport : "");
    }

    /// <summary>Redacts the password in a DSN before it ever reaches a log line the UI displays.</summary>
    private static string MaskDsn(string text) => DsnPasswordPattern().Replace(text, "$1***$3");

    [GeneratedRegex(@"(://[^:@/\s]+:)([^@/\s]+)(@)")]
    private static partial Regex DsnPasswordPattern();

    private Task<(int ExitCode, string Stdout, string Stderr)> RunAsync(
        string arguments, string? workingDirectory, IProgress<string>? progress, CancellationToken cancellationToken)
    {
        var startInfo = new ProcessStartInfo
        {
            FileName = _executable,
            Arguments = arguments,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
        };

        if (workingDirectory is not null)
            startInfo.WorkingDirectory = workingDirectory;

        return RunAsync(startInfo, progress, cancellationToken);
    }

    private Task<(int ExitCode, string Stdout, string Stderr)> RunAsync(
        IReadOnlyList<string> arguments, string? workingDirectory, IProgress<string>? progress, CancellationToken cancellationToken)
    {
        var startInfo = new ProcessStartInfo
        {
            FileName = _executable,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
        };

        foreach (var arg in arguments)
            startInfo.ArgumentList.Add(arg);

        if (workingDirectory is not null)
            startInfo.WorkingDirectory = workingDirectory;

        return RunAsync(startInfo, progress, cancellationToken);
    }

    private async Task<(int ExitCode, string Stdout, string Stderr)> RunAsync(
        ProcessStartInfo startInfo, IProgress<string>? progress, CancellationToken cancellationToken)
    {
        using var process = new Process { StartInfo = startInfo, EnableRaisingEvents = true };

        var stdout = new StringBuilder();
        var stderr = new StringBuilder();

        process.OutputDataReceived += (_, e) =>
        {
            if (e.Data is null) return;
            stdout.AppendLine(e.Data);
            progress?.Report(e.Data);
        };
        process.ErrorDataReceived += (_, e) =>
        {
            if (e.Data is null) return;
            stderr.AppendLine(e.Data);
            progress?.Report(e.Data);
        };

        process.Start();
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();

        await process.WaitForExitAsync(cancellationToken);

        return (process.ExitCode, stdout.ToString(), stderr.ToString());
    }
}
