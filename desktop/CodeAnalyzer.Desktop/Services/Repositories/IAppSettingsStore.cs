using System.Threading.Tasks;

namespace CodeAnalyzer.Desktop.Services.Repositories;

/// <summary>
/// Non-secret key/value settings (last repository, last scope, window
/// state, etc.) — never API keys; those go through a credential-store
/// service instead (Phase 6).
/// </summary>
public interface IAppSettingsStore
{
    Task<string?> GetAsync(string key);

    Task SetAsync(string key, string? value);
}
