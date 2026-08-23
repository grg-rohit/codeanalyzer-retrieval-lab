using System.Diagnostics;
using System.Threading.Tasks;

namespace CodeAnalyzer.Research.Services.Credentials;

/// <summary>macOS Keychain via the `security` CLI — ported standalone from the product app's own MacOsCredentialStore. Not verified on actual hardware.</summary>
public sealed class MacOsCredentialStore : ICredentialStore
{
    private const string ServiceName = "CodeAnalyzer";

    public async Task SaveAsync(string key, string secret)
    {
        await RunAsync("security", $"add-generic-password -U -a \"{key}\" -s \"{ServiceName}\" -w \"{secret}\"");
    }

    public async Task<string?> GetAsync(string key)
    {
        var (exitCode, stdout) = await RunAsync(
            "security", $"find-generic-password -a \"{key}\" -s \"{ServiceName}\" -w");
        return exitCode == 0 ? stdout.Trim() : null;
    }

    public async Task DeleteAsync(string key)
    {
        await RunAsync("security", $"delete-generic-password -a \"{key}\" -s \"{ServiceName}\"");
    }

    private static async Task<(int ExitCode, string Stdout)> RunAsync(string fileName, string arguments)
    {
        var startInfo = new ProcessStartInfo
        {
            FileName = fileName,
            Arguments = arguments,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
        };

        using var process = Process.Start(startInfo);
        if (process is null)
            return (-1, string.Empty);

        var stdout = await process.StandardOutput.ReadToEndAsync();
        await process.WaitForExitAsync();
        return (process.ExitCode, stdout);
    }
}
