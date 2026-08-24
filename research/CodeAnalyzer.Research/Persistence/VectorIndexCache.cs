using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.Data.Sqlite;

namespace CodeAnalyzer.Research.Persistence;

/// <summary>Real, on-disk record of what a cached vector-index file actually contains — lets a later app launch decide "reuse this" vs "stale, rebuild" without trusting the .db file's contents alone.</summary>
public sealed record VectorIndexCacheManifest(string RepositoryPath, string EmbeddingModel, string Backend, int ChunkCount, DateTimeOffset IndexedAt);

/// <summary>
/// Where vector-index files live so "Index Repository" can reuse embeddings
/// across app restarts instead of always recomputing them — sibling to
/// research.db, under the same CodeAnalyzer app-data root, never inside
/// the target repository and never touching codeanalyzer.db. Only
/// sqlite-vec and LangChain get real persistence here (both already
/// SQLite-backed, so pointing them at a real file instead of ":memory:" is
/// a natural fit); in-memory and FAISS stay session-only by deliberate
/// choice — see docs/research-architecture.md.
/// </summary>
public static class VectorIndexCache
{
    public static string ResolveCacheDirectory()
    {
        string root;
        if (OperatingSystem.IsWindows())
        {
            root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CodeAnalyzer");
        }
        else if (OperatingSystem.IsMacOS())
        {
            root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Library", "Application Support", "CodeAnalyzer");
        }
        else
        {
            var xdgDataHome = Environment.GetEnvironmentVariable("XDG_DATA_HOME");
            root = !string.IsNullOrEmpty(xdgDataHome)
                ? Path.Combine(xdgDataHome, "CodeAnalyzer")
                : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".local", "share", "CodeAnalyzer");
        }

        var cacheDir = Path.Combine(root, "research-index-cache");
        Directory.CreateDirectory(cacheDir);
        return cacheDir;
    }

    /// <summary>A stable, filesystem-safe key so the same repository+model+backend combination always maps to the same cache file, without leaking the real repo path into a filename.</summary>
    public static string ComputeCacheKey(string repositoryPath, string embeddingModel, string backend)
    {
        var normalized = $"{Path.GetFullPath(repositoryPath).ToLowerInvariant()}|{embeddingModel.Trim().ToLowerInvariant()}|{backend}";
        var hash = SHA256.HashData(Encoding.UTF8.GetBytes(normalized));
        return Convert.ToHexString(hash)[..24];
    }

    public static string GetDatabasePath(string repositoryPath, string embeddingModel, string backend) =>
        Path.Combine(ResolveCacheDirectory(), $"{ComputeCacheKey(repositoryPath, embeddingModel, backend)}.db");

    public static string GetManifestPath(string repositoryPath, string embeddingModel, string backend) =>
        Path.Combine(ResolveCacheDirectory(), $"{ComputeCacheKey(repositoryPath, embeddingModel, backend)}.manifest.json");

    public static VectorIndexCacheManifest? TryReadManifest(string repositoryPath, string embeddingModel, string backend)
    {
        var manifestPath = GetManifestPath(repositoryPath, embeddingModel, backend);
        var dbPath = GetDatabasePath(repositoryPath, embeddingModel, backend);
        if (!File.Exists(manifestPath) || !File.Exists(dbPath))
            return null;

        try
        {
            return JsonSerializer.Deserialize<VectorIndexCacheManifest>(File.ReadAllText(manifestPath));
        }
        catch (JsonException)
        {
            return null; // corrupt/partial manifest — treat as "no usable cache", caller re-indexes.
        }
    }

    public static void WriteManifest(VectorIndexCacheManifest manifest) =>
        File.WriteAllText(GetManifestPath(manifest.RepositoryPath, manifest.EmbeddingModel, manifest.Backend), JsonSerializer.Serialize(manifest));

    /// <summary>
    /// Deletes both the .db file and its manifest for one repository+model+
    /// backend combination — used by "Rebuild Index" to force a fresh
    /// embed. The caller is expected to have already disposed whatever
    /// IVectorIndex was pointed at this file, but disposing a
    /// SqliteConnection doesn't actually release its OS file handle —
    /// Microsoft.Data.Sqlite pools connections by default, so the handle
    /// stays open for reuse until the pool itself is cleared. Found via a
    /// real Rebuild-after-Index test that threw a genuine IOException
    /// here without this call, not assumed from documentation.
    /// </summary>
    public static void DeleteCache(string repositoryPath, string embeddingModel, string backend)
    {
        SqliteConnection.ClearAllPools();

        var dbPath = GetDatabasePath(repositoryPath, embeddingModel, backend);
        var manifestPath = GetManifestPath(repositoryPath, embeddingModel, backend);
        if (File.Exists(dbPath)) File.Delete(dbPath);
        if (File.Exists(manifestPath)) File.Delete(manifestPath);
    }
}
