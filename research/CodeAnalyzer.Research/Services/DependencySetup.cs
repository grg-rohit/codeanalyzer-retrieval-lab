using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;

namespace CodeAnalyzer.Research.Services;

public static class DependencySetup
{
    // Explorer-launched apps retain their original PATH after an installer changes it.
    public static string Resolve(string name)
    {
        var executable = OperatingSystem.IsWindows() ? name + ".exe" : name;
        var paths = (Environment.GetEnvironmentVariable("PATH") ?? "")
            .Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries).ToList();
        if (OperatingSystem.IsWindows())
        {
            foreach (var target in new[] { EnvironmentVariableTarget.User, EnvironmentVariableTarget.Machine })
                paths.AddRange((Environment.GetEnvironmentVariable("PATH", target) ?? "")
                    .Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries));
            paths.Add(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Ollama"));
        }
        paths.Add(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".local", "bin"));
        return paths.Select(p => Path.Combine(Environment.ExpandEnvironmentVariables(p.Trim().Trim('"')), executable))
            .FirstOrDefault(File.Exists) ?? name;
    }

    public static async Task<(bool Success, string Output)> RunAsync(string name, string[] arguments, TimeSpan timeout)
    {
        using var cancellation = new CancellationTokenSource(timeout);
        var info = new ProcessStartInfo(Resolve(name))
        {
            UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardOutput = true, RedirectStandardError = true,
        };
        foreach (var argument in arguments) info.ArgumentList.Add(argument);
        using var process = new Process { StartInfo = info };
        try
        {
            process.Start();
            var stdout = process.StandardOutput.ReadToEndAsync();
            var stderr = process.StandardError.ReadToEndAsync();
            try { await process.WaitForExitAsync(cancellation.Token); }
            catch (OperationCanceledException)
            {
                if (!process.HasExited) process.Kill(entireProcessTree: true);
                await process.WaitForExitAsync();
                return (false, "The command timed out. Recheck setup before trying again.");
            }
            return (process.ExitCode == 0, ((await stdout) + "\n" + (await stderr)).Trim());
        }
        catch (Exception ex) when (ex is Win32Exception or IOException or InvalidOperationException)
        {
            return (false, ex.Message);
        }
    }
}
