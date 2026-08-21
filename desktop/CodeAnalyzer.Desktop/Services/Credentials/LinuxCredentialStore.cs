using System.Diagnostics;
using System.Threading.Tasks;

namespace CodeAnalyzer.Desktop.Services.Credentials;

/// <summary>
/// Linux Secret Service via the `secret-tool` CLI (from libsecret-tools —
/// commonly available on GNOME-based desktops) rather than raw D-Bus/
/// libsecret P/Invoke, for the same reason as <see cref="MacOsCredentialStore"/>:
/// far more reliable to get right without a Linux machine to verify
/// against. Not verified on actual hardware.
/// </summary>
public sealed class LinuxCredentialStore : ICredentialStore
{
    private const string ServiceName = "CodeAnalyzer";

    public async Task SaveAsync(string key, string secret)
    {
        var startInfo = new ProcessStartInfo
        {
            FileName = "secret-tool",
            ArgumentList = { "store", "--label", $"{ServiceName}: {key}", "service", ServiceName, "account", key },
            RedirectStandardInput = true,
            UseShellExecute = false,
            CreateNoWindow = true,
        };

        using var process = Process.Start(startInfo);
        if (process is null)
            return;

        // secret-tool store reads the secret from stdin, not an argument —
        // keeps it out of the process list / shell history.
        await process.StandardInput.WriteAsync(secret);
        process.StandardInput.Close();
        await process.WaitForExitAsync();
    }

    public async Task<string?> GetAsync(string key)
    {
        var startInfo = new ProcessStartInfo
        {
            FileName = "secret-tool",
            ArgumentList = { "lookup", "service", ServiceName, "account", key },
            RedirectStandardOutput = true,
            UseShellExecute = false,
            CreateNoWindow = true,
        };

        using var process = Process.Start(startInfo);
        if (process is null)
            return null;

        var output = await process.StandardOutput.ReadToEndAsync();
        await process.WaitForExitAsync();
        return process.ExitCode == 0 ? output : null;
    }

    public async Task DeleteAsync(string key)
    {
        var startInfo = new ProcessStartInfo
        {
            FileName = "secret-tool",
            ArgumentList = { "clear", "service", ServiceName, "account", key },
            UseShellExecute = false,
            CreateNoWindow = true,
        };

        using var process = Process.Start(startInfo);
        if (process is not null)
            await process.WaitForExitAsync();
    }
}
