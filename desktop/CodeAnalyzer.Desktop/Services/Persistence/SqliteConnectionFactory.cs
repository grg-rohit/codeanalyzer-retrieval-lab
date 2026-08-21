using Microsoft.Data.Sqlite;

namespace CodeAnalyzer.Desktop.Services.Persistence;

/// <summary>
/// Opens connections to the application database with foreign-key
/// enforcement and WAL mode set on every connection — per architecture.md's
/// "Persistence reliability" section, this isn't optional/one-time setup.
/// </summary>
public static class SqliteConnectionFactory
{
    public static SqliteConnection Open()
    {
        AppDataPaths.EnsureDirectoriesExist();

        var connectionString = new SqliteConnectionStringBuilder
        {
            DataSource = AppDataPaths.DatabasePath,
            ForeignKeys = true,
        }.ToString();

        var connection = new SqliteConnection(connectionString);
        connection.Open();

        using (var pragma = connection.CreateCommand())
        {
            pragma.CommandText = "PRAGMA journal_mode = WAL;";
            pragma.ExecuteNonQuery();
        }

        return connection;
    }
}
