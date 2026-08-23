using System.Threading.Tasks;

namespace CodeAnalyzer.Research.Services.Credentials;

/// <summary>OS-native secure credential storage — ported standalone from the product app's own ICredentialStore.</summary>
public interface ICredentialStore
{
    Task SaveAsync(string key, string secret);

    /// <summary>Null if no credential is stored for <paramref name="key"/>.</summary>
    Task<string?> GetAsync(string key);

    Task DeleteAsync(string key);
}
