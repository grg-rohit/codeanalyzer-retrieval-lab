using System;
using System.Threading.Tasks;
using CodeAnalyzer.Desktop.Models;
using CodeAnalyzer.Desktop.Services.Persistence;

namespace CodeAnalyzer.Desktop.Services.Repositories;

public sealed class SqliteLlmConfigurationStore : ILlmConfigurationStore
{
    public Task<LlmConfiguration?> GetAsync(string provider)
    {
        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            SELECT provider, model_name, endpoint, last_verified_at
            FROM llm_configuration
            WHERE provider = $provider;
            """;
        command.Parameters.AddWithValue("$provider", provider);

        using var reader = command.ExecuteReader();
        if (!reader.Read())
            return Task.FromResult<LlmConfiguration?>(null);

        return Task.FromResult<LlmConfiguration?>(new LlmConfiguration
        {
            Provider = reader.GetString(0),
            ModelName = reader.IsDBNull(1) ? null : reader.GetString(1),
            Endpoint = reader.IsDBNull(2) ? null : reader.GetString(2),
            LastVerifiedAt = reader.IsDBNull(3) ? null : DateTimeOffset.Parse(reader.GetString(3)),
        });
    }

    public Task SaveAsync(string provider, string? modelName, string? endpoint)
    {
        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            INSERT INTO llm_configuration (provider, model_name, endpoint)
            VALUES ($provider, $modelName, $endpoint)
            ON CONFLICT(provider) DO UPDATE SET
                model_name = excluded.model_name,
                endpoint = excluded.endpoint;
            """;
        command.Parameters.AddWithValue("$provider", provider);
        command.Parameters.AddWithValue("$modelName", (object?)modelName ?? DBNull.Value);
        command.Parameters.AddWithValue("$endpoint", (object?)endpoint ?? DBNull.Value);
        command.ExecuteNonQuery();
        return Task.CompletedTask;
    }

    public Task MarkVerifiedAsync(string provider)
    {
        using var connection = SqliteConnectionFactory.Open();
        using var command = connection.CreateCommand();
        command.CommandText = """
            INSERT INTO llm_configuration (provider, last_verified_at)
            VALUES ($provider, $now)
            ON CONFLICT(provider) DO UPDATE SET
                last_verified_at = excluded.last_verified_at;
            """;
        command.Parameters.AddWithValue("$provider", provider);
        command.Parameters.AddWithValue("$now", DateTimeOffset.UtcNow.ToString("O"));
        command.ExecuteNonQuery();
        return Task.CompletedTask;
    }
}
