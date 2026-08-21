using System;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;
using CodeAnalyzer.Desktop.Services.Persistence;

namespace CodeAnalyzer.Desktop.Services.Repositories;

public sealed class SqliteAppDependencyStatusStore : IAppDependencyStatusStore
{
    public Task<CachedDependencyStatus?> GetAsync(string dependencyName)
    {
        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            SELECT dependency_name, version, path, status, last_checked_at
            FROM app_dependencies
            WHERE dependency_name = $name;
            """;
        command.Parameters.AddWithValue("$name", dependencyName);

        using var reader = command.ExecuteReader();
        if (!reader.Read())
            return Task.FromResult<CachedDependencyStatus?>(null);

        return Task.FromResult<CachedDependencyStatus?>(new CachedDependencyStatus
        {
            DependencyName = reader.GetString(0),
            Version = reader.IsDBNull(1) ? null : reader.GetString(1),
            Path = reader.IsDBNull(2) ? null : reader.GetString(2),
            Status = reader.GetString(3),
            LastCheckedAt = DateTimeOffset.Parse(reader.GetString(4)),
        });
    }

    public Task SaveAsync(string dependencyName, string? version, string? path, string status)
    {
        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            INSERT INTO app_dependencies (dependency_name, version, path, status, last_checked_at)
            VALUES ($name, $version, $path, $status, $now)
            ON CONFLICT(dependency_name) DO UPDATE SET
                version = excluded.version,
                path = excluded.path,
                status = excluded.status,
                last_checked_at = excluded.last_checked_at;
            """;
        command.Parameters.AddWithValue("$name", dependencyName);
        command.Parameters.AddWithValue("$version", (object?)version ?? DBNull.Value);
        command.Parameters.AddWithValue("$path", (object?)path ?? DBNull.Value);
        command.Parameters.AddWithValue("$status", status);
        command.Parameters.AddWithValue("$now", DateTimeOffset.UtcNow.ToString("O"));
        command.ExecuteNonQuery();
        return Task.CompletedTask;
    }
}
