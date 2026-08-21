using System;

namespace CodeAnalyzer.Desktop.Services.Providers;

/// <summary>
/// Non-blocking version-compatibility check for a locally-running Ollama —
/// CodeAnalyzer must keep working across Ollama upgrades (it talks to
/// Ollama's HTTP API, never anything version-specific), so this only warns
/// about versions *older* than what's been tested, and never about newer
/// ones: a newer Ollama is the expected, desired case for a version-resilient
/// design, not a compatibility risk to flag.
/// </summary>
public static class OllamaCompatibility
{
    /// <summary>Oldest Ollama version CodeAnalyzer has actually been tested against.</summary>
    public const string MinSupportedVersion = "0.4.0";

    /// <summary>
    /// Returns a user-facing warning if <paramref name="detectedVersion"/> is
    /// older than <see cref="MinSupportedVersion"/>, or null if it's
    /// current enough, unparsable (never guess-block on a format we don't
    /// recognize — e.g. a future Ollama version scheme), or unknown.
    /// </summary>
    public static string? CheckCompatibility(string? detectedVersion)
    {
        if (detectedVersion is null)
            return null;

        if (!TryParseVersion(detectedVersion, out var detected) ||
            !TryParseVersion(MinSupportedVersion, out var minimum))
            return null;

        return detected < minimum
            ? $"Ollama {detectedVersion} is older than the version CodeAnalyzer has been tested against " +
              $"({MinSupportedVersion}+). It will likely still work, but some features may behave unexpectedly."
            : null;
    }

    private static bool TryParseVersion(string raw, out Version version)
    {
        // Ollama versions look like "0.5.4" or "v0.5.4-rc1" — strip a leading
        // "v" and anything from the first non-numeric-dot character onward.
        var trimmed = raw.TrimStart('v', 'V');
        var end = 0;
        while (end < trimmed.Length && (char.IsDigit(trimmed[end]) || trimmed[end] == '.'))
            end++;

        return Version.TryParse(trimmed[..end], out version!);
    }
}
