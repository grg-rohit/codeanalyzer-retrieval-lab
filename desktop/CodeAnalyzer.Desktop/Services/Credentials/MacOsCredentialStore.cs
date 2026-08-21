using System.Diagnostics;
using System.Threading.Tasks;

namespace CodeAnalyzer.Desktop.Services.Credentials;

/// <summary>
/// macOS Keychain via the `security` CLI (always present on macOS) rather
/// than raw Security.framework P/Invoke — the CFDictionary marshaling
/// needed for SecItemAdd/SecItemCopyMatching is a lot to get right blind
/// with no macOS machine to verify against; shelling out to the same CLI
/// Keychain Access itself uses is far more reliable. Not verified on
/// actual hardware — implemented per `security`'s documented usage, same
/// caveat as any code in this repo that can't be tested cross-platform
/// from a Windows dev machine.
/// </summary>
public sealed class MacOsCredentialStore : ICredentialStore
{
    private const string ServiceName = "CodeAnalyzer";

    public async Task SaveAsync(string key, string secret)
    {
        // -U: update in place if it already exists, instead of erroring.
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
