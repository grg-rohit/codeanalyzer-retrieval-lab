using System.Threading.Tasks;

namespace CodeAnalyzer.Desktop.Services.Credentials;

/// <summary>
/// OS-native secure credential storage — Windows Credential Manager,
/// macOS Keychain, Linux Secret Service. Hosted-provider API keys go here,
/// never into SQLite or a plaintext file. See architecture.md's
/// "Secret storage".
/// </summary>
public interface ICredentialStore
{
    Task SaveAsync(string key, string secret);

    /// <summary>Null if no credential is stored for <paramref name="key"/>.</summary>
    Task<string?> GetAsync(string key);

    Task DeleteAsync(string key);
}
