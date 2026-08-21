using System;
using System.Security.Cryptography;
using System.Text;

namespace CodeAnalyzer.Desktop.Services.Graphify;

/// <summary>
/// Phase 3/4's starting fingerprint: path + database input descriptor + git
/// commit + Graphify version. Deliberately doesn't hash working-tree file
/// state yet — per architecture.md's "Snapshot invalidation", the exact
/// strategy is expected to evolve, and this is enough to support multiple
/// distinct snapshots from the start.
/// </summary>
public static class ContentFingerprint
{
    /// <param name="databaseDescriptor">
    /// A non-secret description of the database input, if any — e.g.
    /// "none", "sqlfile:schema.sql", or "postgres:host/dbname". Never
    /// include credentials here; the fingerprint may end up in logs.
    /// </param>
    public static string Compute(
        string sourcePath, string databaseDescriptor, string? gitCommit, string? graphifyVersion)
    {
        var key = $"{sourcePath}|{databaseDescriptor}|{gitCommit}|{graphifyVersion}";
        var hash = SHA256.HashData(Encoding.UTF8.GetBytes(key));
        return Convert.ToHexStringLower(hash)[..24];
    }
}
