using System.Diagnostics;
using System.Threading.Tasks;

namespace CodeAnalyzer.Research.Services.Credentials;

/// <summary>Linux Secret Service via `secret-tool` — ported standalone from the product app's own LinuxCredentialStore. Not verified on actual hardware.</summary>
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
